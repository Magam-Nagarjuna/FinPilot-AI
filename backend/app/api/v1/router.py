"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    action_plans,
    agent,
    alerts,
    analytics,
    auth,
    copilot,
    dashboard,
    goals,
    health,
    transactions,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(accounts.router)
api_router.include_router(transactions.router)
api_router.include_router(dashboard.router)
api_router.include_router(goals.router)
api_router.include_router(alerts.router)
api_router.include_router(action_plans.router)
api_router.include_router(copilot.router)
api_router.include_router(agent.router)
api_router.include_router(analytics.router)
