"""LangGraph StateGraph compilation and thread-safe PostgreSQL checkpointer adapter."""

from __future__ import annotations

import asyncio
import atexit
from collections.abc import AsyncIterator, Sequence
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.agents.nodes import (
    analyze_finances_node,
    audit_results_node,
    evaluate_risk_node,
    execute_approved_actions_node,
    final_summary_node,
    generate_action_plan_node,
    human_approval_interrupt_node,
    persist_plan_node,
    retrieve_financial_context_node,
    validate_calculations_node,
)
from app.agents.state import AgentWorkflowState
from app.core.config import settings
from app.core.database import should_require_db_ssl


def to_psycopg_dsn(sqlalchemy_dsn: str) -> str:
    """Convert a SQLAlchemy PostgreSQL DSN into a TLS-aware postgresql:// DSN for psycopg."""
    parsed = urlparse(sqlalchemy_dsn)
    scheme = parsed.scheme.split("+")[0] if "+" in parsed.scheme else parsed.scheme
    if scheme == "postgres":
        scheme = "postgresql"

    query_params = parse_qsl(parsed.query, keep_blank_values=True)
    param_keys = {k.lower() for k, _ in query_params}
    if should_require_db_ssl(sqlalchemy_dsn) and "sslmode" not in param_keys:
        query_params.append(("sslmode", "require"))

    return urlunparse(
        parsed._replace(scheme=scheme, query=urlencode(query_params, doseq=True))
    )


class AsyncBridgePostgresSaver(PostgresSaver):
    """Thread-pooled PostgresSaver supporting async LangGraph runs on Windows ProactorEventLoop."""

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await asyncio.to_thread(self.get_tuple, config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        items = await asyncio.to_thread(
            lambda: list(self.list(config, filter=filter, before=before, limit=limit))
        )
        for item in items:
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return await asyncio.to_thread(self.put, config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        await asyncio.to_thread(self.delete_thread, thread_id)


_POOL_CACHE: dict[str, tuple[ConnectionPool, AsyncBridgePostgresSaver]] = {}


def get_postgres_checkpointer(dsn: str | None = None) -> AsyncBridgePostgresSaver:
    """Return an initialized PostgreSQL LangGraph checkpointer bound to the target DSN."""
    psycopg_dsn = to_psycopg_dsn(dsn or settings.DATABASE_URL)
    cached = _POOL_CACHE.get(psycopg_dsn)
    if cached is not None:
        return cached[1]

    pool = ConnectionPool(
        conninfo=psycopg_dsn,
        min_size=0,
        max_size=10,
        max_idle=240.0,
        check=ConnectionPool.check_connection,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    )
    saver = AsyncBridgePostgresSaver(pool)
    saver.setup()
    _POOL_CACHE[psycopg_dsn] = (pool, saver)
    return saver


def close_all_checkpointer_pools() -> None:
    """Close pooled PostgreSQL checkpoint connections cleanly on shutdown."""
    for pool, _ in list(_POOL_CACHE.values()):
        try:
            pool.close()
        except Exception:
            pass
    _POOL_CACHE.clear()


atexit.register(close_all_checkpointer_pools)


def _route_after_analysis(state: AgentWorkflowState) -> str:
    if state.get("insufficient_data"):
        return "insufficient_data"
    return "generate_action_plan"


def _route_after_generation(state: AgentWorkflowState) -> str:
    if state.get("error_code"):
        return "failed"
    return "validate_calculations"


def _route_after_validation(state: AgentWorkflowState) -> str:
    if state.get("error_code"):
        return "failed"
    if state.get("validation_errors"):
        return "retry_generate"
    return "evaluate_risk"


def _route_after_risk(state: AgentWorkflowState) -> str:
    if state.get("policy_violations"):
        return "policy_violation"
    return "persist_plan"


def _route_after_human_interrupt(state: AgentWorkflowState) -> str:
    decision = state.get("human_decision") or {}
    action = str(decision.get("decision") or "cancel").lower()
    if action == "approve":
        return "execute_approved_actions"
    if action == "revise":
        max_rev = int(state.get("max_revisions") or settings.AGENT_MAX_REVISIONS)
        if int(state.get("revision_count") or 0) <= max_rev:
            return "revise"
    return "audit_results"


def create_agent_graph(checkpointer: Any | None = None):
    """Build and compile the FinPilot LangGraph Financial Action Agent StateGraph."""
    builder = StateGraph(AgentWorkflowState)

    builder.add_node("retrieve_financial_context", retrieve_financial_context_node)
    builder.add_node("analyze_finances", analyze_finances_node)
    builder.add_node("generate_action_plan", generate_action_plan_node)
    builder.add_node("validate_calculations", validate_calculations_node)
    builder.add_node("evaluate_risk", evaluate_risk_node)
    builder.add_node("persist_plan", persist_plan_node)
    builder.add_node("human_approval_interrupt", human_approval_interrupt_node)
    builder.add_node("execute_approved_actions", execute_approved_actions_node)
    builder.add_node("audit_results", audit_results_node)
    builder.add_node("final_summary", final_summary_node)

    builder.add_edge(START, "retrieve_financial_context")
    builder.add_edge("retrieve_financial_context", "analyze_finances")

    builder.add_conditional_edges(
        "analyze_finances",
        _route_after_analysis,
        {
            "insufficient_data": "final_summary",
            "generate_action_plan": "generate_action_plan",
        },
    )

    builder.add_conditional_edges(
        "generate_action_plan",
        _route_after_generation,
        {
            "failed": "final_summary",
            "validate_calculations": "validate_calculations",
        },
    )

    builder.add_conditional_edges(
        "validate_calculations",
        _route_after_validation,
        {
            "failed": "final_summary",
            "retry_generate": "generate_action_plan",
            "evaluate_risk": "evaluate_risk",
        },
    )

    builder.add_conditional_edges(
        "evaluate_risk",
        _route_after_risk,
        {
            "policy_violation": "final_summary",
            "persist_plan": "persist_plan",
        },
    )

    builder.add_edge("persist_plan", "human_approval_interrupt")

    builder.add_conditional_edges(
        "human_approval_interrupt",
        _route_after_human_interrupt,
        {
            "execute_approved_actions": "execute_approved_actions",
            "revise": "generate_action_plan",
            "audit_results": "audit_results",
        },
    )

    builder.add_edge("execute_approved_actions", "audit_results")
    builder.add_edge("audit_results", "final_summary")
    builder.add_edge("final_summary", END)

    active_cp = checkpointer if checkpointer is not None else get_postgres_checkpointer()
    return builder.compile(checkpointer=active_cp)


def get_agent_graph(dsn: str | None = None):
    """Return compiled LangGraph workflow backed by the PostgreSQL checkpointer."""
    cp = get_postgres_checkpointer(dsn)
    return create_agent_graph(cp)
