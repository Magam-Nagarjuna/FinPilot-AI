import React, { useCallback, useEffect, useState } from 'react';
import {
  Zap,
  CheckCircle2,
  XCircle,
  Lock,
  RefreshCw,
  AlertTriangle,
  Info,
  ShieldAlert,
  RotateCcw,
  Ban,
  Sparkles,
} from 'lucide-react';
import { agentApi, ApiError } from '../api';
import { useAuth } from '../context/auth-context';
import { useFinancial } from '../context/financial-context';
import {
  formatInr,
  toDecimalNumber,
  type ActionPlan,
  type ActionPlanStepExecutionResponse,
  type AgentRun,
} from '../types';

const PRESET_OBJECTIVES = [
  'Help me save ₹5,000 every month.',
  'Reduce unnecessary expenses.',
  'Build an emergency fund.',
  'Create a monthly budget.',
  'Review recurring expenses.',
];

const WORKFLOW_STAGES = [
  { id: 'retrieve_financial_context', label: 'Retrieve Context' },
  { id: 'analyze_finances', label: 'Analyze' },
  { id: 'generate_action_plan', label: 'Draft Plan' },
  { id: 'validate_calculations', label: 'Validate Math' },
  { id: 'evaluate_risk', label: 'Risk Policy' },
  { id: 'persist_plan', label: 'Persist Plan' },
  { id: 'human_approval_interrupt', label: 'Human Approval' },
  { id: 'audit_results', label: 'Execute & Audit' },
];

const riskBadgeClasses = (level?: string): string => {
  switch (level) {
    case 'high':
      return 'bg-red-50 text-[#DC2626] border-red-200 dark:bg-red-950/40 dark:text-red-300 dark:border-red-500/35';
    case 'medium':
      return 'bg-amber-50 text-[#D97706] border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-500/35';
    default:
      return 'bg-emerald-50 text-[#059669] border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-500/35';
  }
};

const statusBadgeClasses = (status: string): string => {
  switch (status) {
    case 'awaiting_approval':
      return 'bg-amber-50 text-[#D97706] border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-500/35';
    case 'completed':
      return 'bg-emerald-50 text-[#059669] border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-500/35';
    case 'rejected':
    case 'failed':
      return 'bg-red-50 text-[#DC2626] border-red-200 dark:bg-red-950/40 dark:text-red-300 dark:border-red-500/35';
    case 'cancelled':
    case 'insufficient_data':
      return 'bg-[#F1F5F9] text-slate-700 border-slate-300 dark:bg-slate-700/60 dark:text-slate-300 dark:border-slate-600';
    default:
      return 'bg-[#F3E8FF] text-[#7E22CE] border-purple-200 dark:bg-purple-500/15 dark:text-purple-300 dark:border-purple-500/35';
  }
};

const makeIdempotencyKey = (prefix: string): string => {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
};

export const ActionAgentView: React.FC = () => {
  const { user } = useAuth();
  const {
    actionPlans,
    activePlan,
    analyticsOverview,
    executePlanStep,
    dismissPlanStep,
    refreshAll,
    draftAgentObjective,
    setDraftAgentObjective,
  } = useFinancial();

  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [selectedPlanId, setSelectedPlanId] = useState(activePlan?.id ?? actionPlans[0]?.id ?? '');

  const [objectiveInput, setObjectiveInput] = useState(() => draftAgentObjective.trim());
  const [revisionFeedback, setRevisionFeedback] = useState('');
  const [showRevisionForm, setShowRevisionForm] = useState(false);
  const [selectedStepIds, setSelectedStepIds] = useState<Record<string, boolean>>({});

  const [isLoadingRuns, setIsLoadingRuns] = useState(Boolean(user?.id));
  const [isGenerating, setIsGenerating] = useState(false);
  const [isSubmittingDecision, setIsSubmittingDecision] = useState(false);
  const [executingStepId, setExecutingStepId] = useState<string | null>(null);
  const [dismissingStepId, setDismissingStepId] = useState<string | null>(null);
  const [lastExecution, setLastExecution] = useState<ActionPlanStepExecutionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const activeRun = runs.find((r) => r.id === selectedRunId) ?? runs[0] ?? null;

  const syncSelectedStepsFromRun = useCallback((run: AgentRun | null) => {
    const steps = run?.actionPlan?.steps ?? [];
    const next: Record<string, boolean> = {};
    for (const step of steps) {
      if (step.status === 'pending' || step.status === 'approved') {
        next[step.id] = true;
      }
    }
    setSelectedStepIds(next);
  }, []);

  const loadRuns = useCallback(
    async (signal?: AbortSignal, showSpinner = true) => {
      if (!user?.id) return;
      if (showSpinner) {
        setIsLoadingRuns(true);
      }
      try {
        const list = await agentApi.listRuns(signal);
        setRuns(list);
        if (list.length > 0) {
          setSelectedRunId((prev) => (prev && list.some((r) => r.id === prev) ? prev : list[0].id));
          const initial = list[0];
          syncSelectedStepsFromRun(initial);
          if (initial.actionPlanId) {
            setSelectedPlanId(initial.actionPlanId);
          }
        }
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(err instanceof ApiError ? err.message : 'Unable to load LangGraph agent runs.');
      } finally {
        setIsLoadingRuns(false);
      }
    },
    [user?.id, syncSelectedStepsFromRun]
  );

  useEffect(() => {
    if (!user?.id) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      void loadRuns(controller.signal, false);
    }, 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [user?.id, loadRuns]);

  const handleGeneratePlan = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = objectiveInput.trim();
    if (!trimmed || isGenerating || isSubmittingDecision) return;

    if (draftAgentObjective) {
      setDraftAgentObjective('');
    }

    setError(null);
    setLastExecution(null);
    setShowRevisionForm(false);
    setIsGenerating(true);

    try {
      const created = await agentApi.startRun({
        objective: trimmed,
        idempotencyKey: makeIdempotencyKey('agent-start'),
      });
      setRuns((prev) => [created, ...prev.filter((r) => r.id !== created.id)]);
      setSelectedRunId(created.id);
      syncSelectedStepsFromRun(created);
      if (created.actionPlanId) {
        setSelectedPlanId(created.actionPlanId);
      }
      if (created.status === 'failed') {
        setError(created.errorMessage || 'Agent workflow failed while planning.');
      }
      await refreshAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to start Financial Action Agent.');
    } finally {
      setIsGenerating(false);
    }
  };

  const applyUpdatedRun = async (updated: AgentRun) => {
    setRuns((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    setSelectedRunId(updated.id);
    syncSelectedStepsFromRun(updated);
    if (updated.actionPlanId) {
      setSelectedPlanId(updated.actionPlanId);
    }
    if (updated.status === 'failed') {
      setError(updated.errorMessage || 'Agent workflow encountered an error.');
    }
    await refreshAll();
  };

  const handleApproveSelected = async () => {
    if (!activeRun || isSubmittingDecision || activeRun.status !== 'awaiting_approval') return;
    const steps = activeRun.actionPlan?.steps ?? [];
    const approvedIds = steps
      .filter((s) => s.status === 'pending' && selectedStepIds[s.id])
      .map((s) => s.id);
    const rejectedIds = steps
      .filter((s) => s.status === 'pending' && !selectedStepIds[s.id])
      .map((s) => s.id);

    if (approvedIds.length === 0) {
      setError('Select at least one pending step to approve, or use Reject / Cancel instead.');
      return;
    }

    setError(null);
    setIsSubmittingDecision(true);
    try {
      const updated = await agentApi.approveRun(activeRun.id, {
        approvedStepIds: approvedIds,
        rejectedStepIds: rejectedIds,
        planVersion: activeRun.planVersion,
        idempotencyKey: makeIdempotencyKey('agent-approve'),
      });
      await applyUpdatedRun(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to approve agent plan.');
    } finally {
      setIsSubmittingDecision(false);
    }
  };

  const handleRejectRun = async () => {
    if (!activeRun || isSubmittingDecision || activeRun.status !== 'awaiting_approval') return;
    setError(null);
    setIsSubmittingDecision(true);
    try {
      const updated = await agentApi.rejectRun(activeRun.id, {
        reason: 'Rejected by user during human-in-the-loop review.',
        planVersion: activeRun.planVersion,
      });
      await applyUpdatedRun(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to reject agent plan.');
    } finally {
      setIsSubmittingDecision(false);
    }
  };

  const handleReviseRun = async (e: React.FormEvent) => {
    e.preventDefault();
    const fb = revisionFeedback.trim();
    if (!activeRun || !fb || isSubmittingDecision || activeRun.status !== 'awaiting_approval') {
      return;
    }
    setError(null);
    setIsSubmittingDecision(true);
    try {
      const updated = await agentApi.reviseRun(activeRun.id, {
        feedback: fb,
        planVersion: activeRun.planVersion,
      });
      setRevisionFeedback('');
      setShowRevisionForm(false);
      await applyUpdatedRun(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to revise agent plan.');
    } finally {
      setIsSubmittingDecision(false);
    }
  };

  const handleCancelRun = async () => {
    if (!activeRun || isSubmittingDecision || activeRun.status !== 'awaiting_approval') return;
    setError(null);
    setIsSubmittingDecision(true);
    try {
      const updated = await agentApi.cancelRun(activeRun.id, {
        reason: 'Cancelled by user.',
      });
      await applyUpdatedRun(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to cancel agent workflow.');
    } finally {
      setIsSubmittingDecision(false);
    }
  };

  const handleExecuteWithConfirmation = async (planId: string, stepId: string) => {
    if (executingStepId || dismissingStepId || isSubmittingDecision) return;
    setError(null);
    setExecutingStepId(stepId);
    try {
      const response = await executePlanStep(planId, stepId);
      setLastExecution(response);
      await loadRuns();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to approve action step.');
    } finally {
      setExecutingStepId(null);
    }
  };

  const handleDismiss = async (planId: string, stepId: string) => {
    if (executingStepId || dismissingStepId || isSubmittingDecision) return;
    setError(null);
    setDismissingStepId(stepId);
    try {
      await dismissPlanStep(planId, stepId);
      await loadRuns();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to dismiss action step.');
    } finally {
      setDismissingStepId(null);
    }
  };

  const currentPlan: ActionPlan | null =
    (activeRun?.actionPlan ?? actionPlans.find((p) => p.id === selectedPlanId) ?? actionPlans[0]) ||
    null;

  const completedStepsCount =
    currentPlan?.steps.filter((s) => s.status === 'executed').length ?? 0;
  const totalStepsCount = currentPlan?.steps.length || 1;
  const progressPercent = currentPlan
    ? Math.round((completedStepsCount / totalStepsCount) * 100)
    : 0;

  const totalEstimatedApprovedSavings =
    currentPlan?.steps
      .filter((s) => s.status === 'executed')
      .reduce((sum, s) => sum + toDecimalNumber(s.estimatedSaving), 0) ?? 0;

  const nodeHistory = new Set(activeRun?.stateSnapshot?.nodeHistory ?? []);
  const proposedStepsByOrder = new Map(
    (activeRun?.proposedPlan?.steps ?? []).map((s) => [s.stepOrder, s])
  );

  return (
    <div className="space-y-6 pb-12">
      {/* Header Banner + Natural-Language Agent Objective Composer */}
      <div className="relative overflow-hidden rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 p-6 md:p-8 shadow-2xs">
        <div className="flex flex-col lg:flex-row items-start lg:items-center justify-between gap-6">
          <div className="max-w-2xl">
            <div className="flex flex-wrap items-center gap-2 mb-2">
              <span className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#F3E8FF] dark:bg-purple-500/20 border border-purple-200 dark:border-purple-500/35 text-xs font-bold text-[#7E22CE] dark:text-purple-300">
                <Zap className="w-4 h-4 fill-current text-[#9333EA] dark:text-purple-300" />
                Action Agent (LangGraph + HITL)
              </span>
              <span className="text-xs font-semibold text-[#059669] dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-500/15 px-2.5 py-1 rounded-full border border-emerald-200 dark:border-emerald-500/35 flex items-center gap-1">
                <Lock className="w-3 h-3" /> Checkpointed Human-in-the-Loop
              </span>
            </div>
            <h2 className="text-2xl md:text-3xl font-extrabold text-slate-900 dark:text-slate-50 tracking-tight">
              Generate & Approve Financial Action Plans Safely.
            </h2>
            <p className="text-sm text-slate-600 dark:text-slate-300 mt-2 leading-relaxed">
              Enter a financial objective to launch a durable LangGraph workflow grounded in your
              PostgreSQL ledger. Every step pauses for explicit approval, external actions require
              manual completion, and estimates never alter account balances.
            </p>
          </div>

          <div className="p-4 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 flex items-center gap-5 shrink-0">
            <div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 font-bold uppercase">
                Approved (Estimated)
              </p>
              <p className="text-xl font-bold font-mono text-[#7E22CE] dark:text-purple-300">
                ₹{totalEstimatedApprovedSavings.toLocaleString('en-IN')}
              </p>
            </div>
            <div className="h-8 w-px bg-slate-200 dark:bg-slate-700" />
            <div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 font-bold uppercase">
                Realized Savings
              </p>
              <p className="text-xl font-bold font-mono text-[#059669] dark:text-emerald-400">₹0</p>
            </div>
            <div className="h-8 w-px bg-slate-200 dark:bg-slate-700" />
            <div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 font-bold uppercase">
                Plan Progress
              </p>
              <p className="text-xl font-bold font-mono text-slate-900 dark:text-slate-50">
                {progressPercent}%
              </p>
            </div>
          </div>
        </div>

        {/* Natural-language objective input */}
        <form onSubmit={handleGeneratePlan} className="mt-6 space-y-3">
          <div className="flex flex-col sm:flex-row gap-2.5">
            <input
              type="text"
              value={objectiveInput}
              onChange={(e) => setObjectiveInput(e.target.value)}
              disabled={isGenerating}
              maxLength={600}
              placeholder="e.g. Help me save ₹5,000 every month or build an emergency fund..."
              className="flex-1 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-4 py-2.5 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:outline-none focus:ring-2 focus:ring-purple-600/20 disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={!objectiveInput.trim() || isGenerating || isSubmittingDecision}
              className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-sm font-bold shadow-2xs transition cursor-pointer disabled:opacity-50"
            >
              {isGenerating ? (
                <>
                  <RefreshCw className="w-4 h-4 animate-spin" />
                  <span>Running LangGraph...</span>
                </>
              ) : (
                <>
                  <Sparkles className="w-4 h-4" />
                  <span>Generate Action Plan</span>
                </>
              )}
            </button>
          </div>

          <div className="flex flex-wrap gap-2">
            {PRESET_OBJECTIVES.map((preset) => (
              <button
                key={preset}
                type="button"
                disabled={isGenerating}
                onClick={() => setObjectiveInput(preset)}
                className="text-[11px] font-medium px-3 py-1 rounded-full bg-[#F1F5F9] hover:bg-[#F3E8FF] text-slate-700 hover:text-[#7E22CE] border border-slate-200 hover:border-purple-200 dark:bg-slate-900 dark:hover:bg-purple-500/15 dark:text-slate-300 dark:hover:text-purple-200 dark:border-slate-700 dark:hover:border-purple-500/35 transition cursor-pointer disabled:opacity-50"
              >
                {preset}
              </button>
            ))}
          </div>

          {analyticsOverview && (
            <div className="pt-2 flex flex-wrap gap-3 text-[11px] font-mono text-slate-600 dark:text-slate-300">
              <span className="px-2.5 py-1 rounded-lg bg-[#F1F5F9] dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
                Wellness Score: {analyticsOverview.financialHealth.overallScore}/100
              </span>
              <span className="px-2.5 py-1 rounded-lg bg-[#F1F5F9] dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
                Next-Mo Expense Forecast: ₹{formatInr(analyticsOverview.expenseForecast.nextMonthExpense)}
              </span>
              <span className="px-2.5 py-1 rounded-lg bg-[#F1F5F9] dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
                Recurring Commitments: ₹
                {formatInr(analyticsOverview.recurringExpenses.estimatedMonthlyCommitments)}/mo
              </span>
              <span className="px-2.5 py-1 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-500/35 text-[#059669] dark:text-emerald-300">
                Est. Budget Savings Room: ₹
                {formatInr(analyticsOverview.budgetRecommendations.totalEstimatedSavings)}/mo
              </span>
            </div>
          )}
        </form>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-500/35 text-xs font-medium text-[#DC2626] dark:text-red-200 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {lastExecution && (
        <div
          className={`p-4 rounded-xl border text-xs flex items-start gap-2.5 ${
            lastExecution.manualActionRequired
              ? 'bg-amber-50 dark:bg-amber-950/40 border-amber-200 dark:border-amber-500/35 text-amber-900 dark:text-amber-200'
              : 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-500/35 text-emerald-900 dark:text-emerald-200'
          }`}
        >
          <Info className="w-4 h-4 shrink-0 mt-0.5" />
          <div>
            <p className="font-bold">
              {lastExecution.manualActionRequired
                ? 'Manual Action Required (External Step)'
                : 'Advisory Approval Recorded'}
            </p>
            <p className="mt-0.5">{lastExecution.message}</p>
            <p className="mt-1 font-mono text-[11px]">
              Estimated: ₹{formatInr(lastExecution.estimatedSaving)} • Realized ledger savings: ₹
              {formatInr(lastExecution.realizedSaving)}
            </p>
          </div>
        </div>
      )}

      {/* Agent Runs Selector */}
      {runs.length > 0 && (
        <div className="flex items-center gap-2 overflow-x-auto pb-1">
          {runs.map((run) => (
            <button
              key={run.id}
              type="button"
              onClick={() => {
                setSelectedRunId(run.id);
                syncSelectedStepsFromRun(run);
                if (run.actionPlanId) setSelectedPlanId(run.actionPlanId);
              }}
              className={`px-3.5 py-2 rounded-xl text-xs font-semibold whitespace-nowrap border transition cursor-pointer flex items-center gap-2 ${
                run.id === activeRun?.id
                  ? 'bg-[#9333EA] dark:bg-[#A855F7] text-white border-[#9333EA] dark:border-[#A855F7] shadow-2xs'
                  : 'bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-700'
              }`}
            >
              <span className="truncate max-w-[180px]">{run.objective}</span>
              <span className="text-[10px] font-mono opacity-90 uppercase">
                v{run.planVersion} • {run.status.replace('_', ' ')}
              </span>
            </button>
          ))}
        </div>
      )}

      {/* LangGraph Workflow Progress & Risk Evaluation */}
      {activeRun && (
        <div className="p-5 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-bold text-slate-900 dark:text-slate-50">
                  Workflow Run • v{activeRun.planVersion} (Revisions: {activeRun.revisionCount})
                </h3>
                <span
                  className={`text-[10px] font-bold uppercase px-2.5 py-0.5 rounded-full border ${statusBadgeClasses(
                    activeRun.status
                  )}`}
                >
                  {activeRun.status.replace('_', ' ')}
                </span>
                {activeRun.riskAssessment && (
                  <span
                    className={`inline-flex items-center gap-1 text-[10px] font-bold uppercase px-2.5 py-0.5 rounded-full border ${riskBadgeClasses(
                      activeRun.riskAssessment.riskLevel
                    )}`}
                  >
                    <ShieldAlert className="w-3 h-3" />
                    Risk: {activeRun.riskAssessment.riskLevel}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                Objective: {activeRun.objective}
              </p>
            </div>

            {activeRun.status === 'awaiting_approval' && (
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={isSubmittingDecision}
                  onClick={() => void handleApproveSelected()}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#059669] hover:bg-emerald-700 text-white text-xs font-bold cursor-pointer disabled:opacity-50"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Approve Selected Steps
                </button>
                <button
                  type="button"
                  disabled={isSubmittingDecision}
                  onClick={() => setShowRevisionForm((prev) => !prev)}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-[#F3E8FF] hover:bg-purple-200/70 text-[#7E22CE] border border-purple-200 dark:bg-purple-500/15 dark:hover:bg-purple-500/25 dark:text-purple-200 dark:border-purple-500/35 text-xs font-semibold cursor-pointer disabled:opacity-50"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  Revise Plan
                </button>
                <button
                  type="button"
                  disabled={isSubmittingDecision}
                  onClick={() => void handleRejectRun()}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-red-50 hover:bg-red-100 text-[#DC2626] border border-red-200 dark:bg-red-950/40 dark:hover:bg-red-950/60 dark:text-red-300 dark:border-red-500/35 text-xs font-semibold cursor-pointer disabled:opacity-50"
                >
                  <XCircle className="w-3.5 h-3.5" />
                  Reject
                </button>
                <button
                  type="button"
                  disabled={isSubmittingDecision}
                  onClick={() => void handleCancelRun()}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-[#F1F5F9] hover:bg-slate-200 text-slate-700 border border-slate-200 dark:bg-slate-700 dark:hover:bg-slate-600 dark:text-slate-200 dark:border-slate-600 text-xs font-semibold cursor-pointer disabled:opacity-50"
                >
                  <Ban className="w-3.5 h-3.5" />
                  Cancel
                </button>
              </div>
            )}
          </div>

          {/* Graph Node Progress Pills */}
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2">
            {WORKFLOW_STAGES.map((stage) => {
              const visited = nodeHistory.has(stage.id);
              const isCurrent = activeRun.currentNode === stage.id;
              return (
                <div
                  key={stage.id}
                  className={`px-2.5 py-1.5 rounded-lg border text-[11px] font-medium text-center truncate ${
                    isCurrent
                      ? 'bg-[#9333EA] dark:bg-[#A855F7] text-white border-[#9333EA] dark:border-[#A855F7] font-bold'
                      : visited
                      ? 'bg-emerald-50 text-[#059669] border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-500/35'
                      : 'bg-[#F1F5F9] text-slate-500 border-slate-200 dark:bg-slate-900 dark:text-slate-400 dark:border-slate-700'
                  }`}
                >
                  {stage.label}
                </div>
              );
            })}
          </div>

          {/* Revision Feedback Form */}
          {showRevisionForm && activeRun.status === 'awaiting_approval' && (
            <form
              onSubmit={handleReviseRun}
              className="p-3.5 rounded-xl bg-[#F3E8FF]/70 dark:bg-purple-950/30 border border-purple-200 dark:border-purple-500/35 space-y-2.5"
            >
              <label className="block text-xs font-bold text-[#7E22CE] dark:text-purple-200">
                Revision Instructions (re-generates plan & invalidates prior draft)
              </label>
              <div className="flex flex-col sm:flex-row gap-2">
                <input
                  type="text"
                  value={revisionFeedback}
                  onChange={(e) => setRevisionFeedback(e.target.value)}
                  disabled={isSubmittingDecision}
                  placeholder="e.g. Focus only on food & dining caps and avoid transfers..."
                  className="flex-1 rounded-lg border border-purple-200 dark:border-purple-500/40 bg-white dark:bg-slate-900 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={!revisionFeedback.trim() || isSubmittingDecision}
                  className="px-4 py-2 rounded-lg bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs font-bold cursor-pointer disabled:opacity-50"
                >
                  {isSubmittingDecision ? 'Revising...' : 'Submit Revision'}
                </button>
              </div>
            </form>
          )}

          {/* Insufficient Data / Terminal Summary / Risk Reasons */}
          {activeRun.stateSnapshot?.finalSummary && (
            <div className="p-3 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 text-xs text-slate-700 dark:text-slate-200">
              <span className="font-bold text-slate-900 dark:text-slate-50">Workflow Summary: </span>
              {activeRun.stateSnapshot.finalSummary}
            </div>
          )}

          {activeRun.riskAssessment?.reasons && activeRun.riskAssessment.reasons.length > 0 && (
            <div className="text-xs text-slate-600 dark:text-slate-300 flex flex-wrap gap-x-4 gap-y-1">
              {activeRun.riskAssessment.reasons.map((reason, idx) => (
                <span key={idx}>• {reason}</span>
              ))}
            </div>
          )}

          {activeRun.executionResults && activeRun.executionResults.length > 0 && (
            <div className="p-3.5 rounded-xl bg-emerald-50/80 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-500/35 space-y-1.5 text-xs text-emerald-900 dark:text-emerald-200">
              <p className="font-bold">Execution Audit Results ({activeRun.executionResults.length})</p>
              {activeRun.executionResults.map((res, idx) => (
                <p key={idx} className="font-mono text-[11px]">
                  • {String(res.message ?? 'Recorded')} (Estimated: ₹
                  {formatInr(String(res.estimatedSaving ?? '0.00'))}, Realized: ₹
                  {formatInr(String(res.realizedSaving ?? '0.00'))})
                </p>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Legacy / Manual Action Plan Selector when browsing standalone plans */}
      {!activeRun && actionPlans.length > 1 && (
        <div className="flex gap-2 overflow-x-auto pb-1">
          {actionPlans.map((plan) => (
            <button
              key={plan.id}
              type="button"
              onClick={() => setSelectedPlanId(plan.id)}
              className={`px-4 py-2 rounded-xl text-xs font-semibold whitespace-nowrap transition cursor-pointer border ${
                plan.id === currentPlan?.id
                  ? 'bg-[#9333EA] dark:bg-[#A855F7] text-white border-[#9333EA] dark:border-[#A855F7] shadow-2xs'
                  : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-700'
              }`}
            >
              {plan.goalTitle} (Est. ₹{formatInr(plan.targetSavings)})
            </button>
          ))}
        </div>
      )}

      {/* Plan Detail & Step Cards */}
      {isLoadingRuns && !currentPlan && !activeRun ? (
        <div className="p-10 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-center text-sm text-slate-500 dark:text-slate-400">
          Loading LangGraph workflow history...
        </div>
      ) : !currentPlan ? (
        <div className="p-10 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-center text-sm text-slate-500 dark:text-slate-400">
          Enter a financial objective above and click <strong>Generate Action Plan</strong> to create
          your first LangGraph optimization plan.
        </div>
      ) : (
        <div className="space-y-4">
          <div className="p-5 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <h3 className="text-lg font-bold text-slate-900 dark:text-slate-50">
                    {currentPlan.goalTitle}
                  </h3>
                  <span
                    className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded border ${
                      currentPlan.status === 'completed'
                        ? 'bg-emerald-50 text-[#059669] border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-500/35'
                        : 'bg-[#F3E8FF] text-[#7E22CE] border-purple-200 dark:bg-purple-500/15 dark:text-purple-300 dark:border-purple-500/35'
                    }`}
                  >
                    {currentPlan.status}
                  </span>
                </div>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-1 max-w-3xl leading-relaxed">
                  {currentPlan.summary}
                </p>
                {activeRun?.proposedPlan?.expectedImpact && (
                  <p className="text-xs text-[#7E22CE] dark:text-purple-300 font-medium mt-1.5">
                    Expected Impact: {activeRun.proposedPlan.expectedImpact}
                  </p>
                )}
              </div>

              <div className="text-right">
                <span className="text-xs text-slate-500 dark:text-slate-400">Projected Target</span>
                <p className="text-xl font-bold font-mono text-[#7E22CE] dark:text-purple-300">
                  ₹{formatInr(currentPlan.targetSavings)}
                </p>
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-mono">
                  Timeframe: {currentPlan.timeframe}
                </span>
              </div>
            </div>

            {activeRun?.proposedPlan?.identifiedProblems &&
              activeRun.proposedPlan.identifiedProblems.length > 0 && (
                <div className="mt-3 pt-3 border-t border-slate-200 dark:border-slate-700 flex flex-wrap gap-2">
                  {activeRun.proposedPlan.identifiedProblems.map((problem, idx) => (
                    <span
                      key={idx}
                      className="text-[11px] px-2.5 py-1 rounded-lg bg-[#F1F5F9] dark:bg-slate-900 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700"
                    >
                      {problem}
                    </span>
                  ))}
                </div>
              )}

            <div className="mt-4 pt-4 border-t border-slate-200 dark:border-slate-700">
              <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400 mb-1.5">
                <span>
                  Approval Progress ({completedStepsCount} of {totalStepsCount} steps approved)
                </span>
                <span className="font-mono text-[#7E22CE] dark:text-purple-300 font-bold">
                  {progressPercent}%
                </span>
              </div>
              <div className="w-full bg-[#F1F5F9] dark:bg-slate-900 h-2.5 rounded-full overflow-hidden">
                <div
                  className="bg-[#9333EA] dark:bg-[#A855F7] h-full rounded-full transition-all duration-500"
                  style={{ width: `${progressPercent}%` }}
                />
              </div>
            </div>
          </div>

          {/* Action Step Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {currentPlan.steps.map((step, idx) => {
              const isExecuting = executingStepId === step.id;
              const isDismissing = dismissingStepId === step.id;
              const isExecuted = step.status === 'executed';
              const isDismissed = step.status === 'dismissed';
              const isExternal = ['freeze_subscription', 'auto_transfer', 'negotiate_bill'].includes(
                step.actionType
              );
              const draftMeta = proposedStepsByOrder.get(step.stepOrder);
              const canSelectInRun =
                activeRun?.status === 'awaiting_approval' &&
                activeRun.actionPlanId === currentPlan.id &&
                step.status === 'pending';

              return (
                <div
                  key={step.id}
                  className={`p-5 rounded-2xl border transition-all relative flex flex-col justify-between ${
                    isExecuted
                      ? 'bg-emerald-50/70 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-500/35'
                      : isDismissed
                      ? 'bg-[#F1F5F9] dark:bg-slate-800/50 border-slate-200 dark:border-slate-700 opacity-75'
                      : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 hover:border-purple-300 dark:hover:border-purple-500/50 shadow-2xs'
                  }`}
                >
                  <div>
                    <div className="flex items-center justify-between mb-3">
                      <div className="flex items-center gap-1.5">
                        {canSelectInRun && (
                          <input
                            type="checkbox"
                            checked={Boolean(selectedStepIds[step.id])}
                            onChange={(e) =>
                              setSelectedStepIds((prev) => ({
                                ...prev,
                                [step.id]: e.target.checked,
                              }))
                            }
                            aria-label={`Select ${step.title}`}
                            className="w-4 h-4 rounded border-slate-300 dark:border-slate-600 text-[#9333EA] focus:ring-purple-500"
                          />
                        )}
                        <span className="w-5 h-5 rounded-full bg-[#F1F5F9] dark:bg-slate-700 flex items-center justify-center text-[10px] font-bold text-slate-700 dark:text-slate-200 font-mono">
                          {idx + 1}
                        </span>
                        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300 border border-purple-200 dark:border-purple-500/30">
                          {step.impactBadge}
                        </span>
                      </div>
                      <span className="text-sm font-bold font-mono text-[#059669] dark:text-emerald-400">
                        Est. +₹{formatInr(step.estimatedSaving)}
                      </span>
                    </div>

                    <h4 className="text-sm font-bold text-slate-900 dark:text-slate-50 mb-1.5">
                      {step.title}
                    </h4>
                    <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed mb-3">
                      {step.description}
                    </p>

                    {draftMeta?.manualInstructions && (
                      <div className="mb-3 p-2.5 rounded-lg bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-500/35 text-[11px] text-amber-900 dark:text-amber-200">
                        <span className="font-bold">Manual Instruction: </span>
                        {draftMeta.manualInstructions}
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-2 mb-4 text-[11px] text-slate-600 dark:text-slate-300 font-mono">
                      <span className="px-2 py-0.5 rounded bg-[#F1F5F9] dark:bg-slate-900 border border-slate-200 dark:border-slate-700">
                        Category: {step.category}
                      </span>
                      {isExternal && (
                        <span className="px-2 py-0.5 rounded bg-amber-50 dark:bg-amber-950/40 text-[#D97706] dark:text-amber-300 border border-amber-200 dark:border-amber-500/35">
                          Manual provider step
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Individual Step Controls */}
                  <div className="pt-3 border-t border-slate-200 dark:border-slate-700">
                    {isExecuted ? (
                      <div className="flex items-center justify-between py-1.5 px-2.5 rounded-lg bg-emerald-100/80 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-200 text-xs font-bold border border-emerald-200 dark:border-emerald-500/35">
                        <span className="flex items-center gap-1.5">
                          <CheckCircle2 className="w-4 h-4 text-[#059669] dark:text-emerald-400" />
                          {isExternal ? 'Approved (Manual Action Required)' : 'Approved'}
                        </span>
                      </div>
                    ) : isDismissed ? (
                      <div className="flex items-center justify-between py-1.5 px-2.5 rounded-lg bg-[#F1F5F9] dark:bg-slate-700/60 text-slate-600 dark:text-slate-300 text-xs font-medium">
                        <span className="flex items-center gap-1.5">
                          <XCircle className="w-4 h-4" /> Skipped by User
                        </span>
                      </div>
                    ) : (
                      <div className="space-y-2">
                        <button
                          type="button"
                          onClick={() =>
                            void handleExecuteWithConfirmation(currentPlan.id, step.id)
                          }
                          disabled={isExecuting || isDismissing || isSubmittingDecision}
                          className="w-full py-2.5 px-4 bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white rounded-xl text-xs font-bold shadow-2xs flex items-center justify-center gap-2 transition cursor-pointer disabled:opacity-50"
                        >
                          {isExecuting ? (
                            <>
                              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                              <span>Approving...</span>
                            </>
                          ) : (
                            <>
                              <Zap className="w-3.5 h-3.5 fill-current" />
                              <span>Authorize Step</span>
                            </>
                          )}
                        </button>
                        <button
                          type="button"
                          disabled={isExecuting || isDismissing || isSubmittingDecision}
                          onClick={() => void handleDismiss(currentPlan.id, step.id)}
                          className="w-full py-1 text-[11px] text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200 transition cursor-pointer text-center disabled:opacity-50"
                        >
                          {isDismissing ? 'Dismissing...' : 'Skip recommendation'}
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Compliance Card */}
          <div className="p-4 rounded-xl bg-[#F1F5F9] dark:bg-slate-800 border border-slate-200 dark:border-slate-700 flex items-start gap-3 text-xs text-slate-600 dark:text-slate-300">
            <Lock className="w-4 h-4 text-[#9333EA] dark:text-purple-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold text-slate-900 dark:text-slate-100">
                FinPilot AI Zero-Unilateral-Debit Guarantee
              </p>
              <p className="mt-0.5">
                FinPilot AI never executes external bank transfers, subscription cancellations, or
                investments automatically, and never reports estimated savings as realized balances.
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
