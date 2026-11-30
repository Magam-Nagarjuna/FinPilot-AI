import React, { useState } from 'react';
import {
  Target,
  Plus,
  Calendar,
  X,
  Coins,
  Edit3,
  Trash2,
  History,
  Loader2,
} from 'lucide-react';
import { ApiError } from '../api';
import { useFinancial } from '../context/financial-context';
import { formatInr, GoalContribution, SavingsGoal, toDecimalNumber } from '../types';

export const GoalsView: React.FC = () => {
  const {
    goals,
    accounts,
    analyticsOverview,
    createGoal,
    updateGoal,
    deleteGoal,
    contributeToGoal,
    fetchGoalContributions,
  } = useFinancial();

  const projectionByGoalId = React.useMemo(
    () =>
      new Map(
        (analyticsOverview?.goalProjections.projections ?? []).map((item) => [item.goalId, item])
      ),
    [analyticsOverview]
  );

  const [showGoalModal, setShowGoalModal] = useState(false);
  const [editingGoal, setEditingGoal] = useState<SavingsGoal | null>(null);
  const [name, setName] = useState('');
  const [targetAmount, setTargetAmount] = useState('');
  const [deadline, setDeadline] = useState('2026-12-31');
  const [color, setColor] = useState('#8b5cf6');
  const [monthlyTarget, setMonthlyTarget] = useState('');
  const [goalSaving, setGoalSaving] = useState(false);
  const [goalError, setGoalError] = useState<string | null>(null);

  const [contributeGoal, setContributeGoal] = useState<SavingsGoal | null>(null);
  const [contributeAccountId, setContributeAccountId] = useState('');
  const [contributeAmount, setContributeAmount] = useState('1000');
  const [contributeNote, setContributeNote] = useState('');
  const [contributeKey, setContributeKey] = useState('');
  const [contributing, setContributing] = useState(false);
  const [contributeError, setContributeError] = useState<string | null>(null);

  const [historyGoal, setHistoryGoal] = useState<SavingsGoal | null>(null);
  const [historyItems, setHistoryItems] = useState<GoalContribution[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  const [actionError, setActionError] = useState<string | null>(null);
  const [deletingGoalId, setDeletingGoalId] = useState<string | null>(null);

  const totalSaved = goals.reduce((acc, g) => acc + toDecimalNumber(g.currentAmount), 0);
  const totalTarget = goals.reduce((acc, g) => acc + toDecimalNumber(g.targetAmount), 0);
  const completedGoalsCount = goals.filter((g) => g.progressPercent >= 100).length;
  const overallFundingPct =
    totalTarget > 0 ? Math.min(100, Math.round((totalSaved / totalTarget) * 100)) : 0;

  const openCreateModal = () => {
    setEditingGoal(null);
    setName('');
    setTargetAmount('');
    setDeadline('2026-12-31');
    setColor('#8b5cf6');
    setMonthlyTarget('');
    setGoalError(null);
    setShowGoalModal(true);
  };

  const openEditModal = (goal: SavingsGoal) => {
    setEditingGoal(goal);
    setName(goal.name);
    setTargetAmount(goal.targetAmount);
    setDeadline(goal.deadline);
    setColor(goal.color);
    setMonthlyTarget(goal.monthlyContributionTarget);
    setGoalError(null);
    setShowGoalModal(true);
  };

  const handleSaveGoal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (goalSaving) return;

    const trimmedName = name.trim();
    const parsedTarget = Number(targetAmount);
    const parsedMonthly = monthlyTarget.trim()
      ? Number(monthlyTarget)
      : Math.round(parsedTarget / 4);

    if (!trimmedName) {
      setGoalError('Please enter a valid goal name.');
      return;
    }
    if (!Number.isFinite(parsedTarget) || parsedTarget < 100) {
      setGoalError('Target amount must be at least ₹100.');
      return;
    }
    if (!Number.isFinite(parsedMonthly) || parsedMonthly < 0) {
      setGoalError('Monthly contribution target cannot be negative.');
      return;
    }

    setGoalError(null);
    setGoalSaving(true);
    try {
      if (editingGoal) {
        await updateGoal(editingGoal.id, {
          name: trimmedName,
          targetAmount: parsedTarget.toFixed(2),
          deadline,
          color,
          monthlyContributionTarget: parsedMonthly.toFixed(2),
        });
      } else {
        await createGoal({
          name: trimmedName,
          targetAmount: parsedTarget.toFixed(2),
          deadline,
          category: 'Target Asset',
          icon: 'Target',
          color,
          monthlyContributionTarget: parsedMonthly.toFixed(2),
        });
      }
      setShowGoalModal(false);
    } catch (err) {
      setGoalError(err instanceof ApiError ? err.message : 'Unable to save goal.');
    } finally {
      setGoalSaving(false);
    }
  };

  const handleOpenContribute = (goal: SavingsGoal) => {
    setContributeGoal(goal);
    setContributeAccountId(accounts[0]?.id ?? '');
    setContributeAmount('1000');
    setContributeNote('');
    setContributeKey(crypto.randomUUID());
    setContributeError(null);
  };

  const handleContribute = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!contributeGoal || contributing) return;

    const parsedAmount = Number(contributeAmount);
    if (!contributeAccountId) {
      setContributeError('Please select a source financial account.');
      return;
    }
    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setContributeError('Please enter a valid positive deposit amount.');
      return;
    }

    setContributeError(null);
    setContributing(true);
    try {
      await contributeToGoal(contributeGoal.id, {
        accountId: contributeAccountId,
        amount: parsedAmount.toFixed(2),
        note: contributeNote.trim() || undefined,
        idempotencyKey: contributeKey,
      });
      setContributeGoal(null);
    } catch (err) {
      setContributeError(err instanceof ApiError ? err.message : 'Unable to complete deposit.');
    } finally {
      setContributing(false);
    }
  };

  const handleDeleteGoal = async (goalId: string) => {
    if (deletingGoalId) return;
    setActionError(null);
    setDeletingGoalId(goalId);
    try {
      await deleteGoal(goalId);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Unable to delete goal.');
    } finally {
      setDeletingGoalId(null);
    }
  };

  const handleViewHistory = async (goal: SavingsGoal) => {
    setHistoryGoal(goal);
    setHistoryLoading(true);
    try {
      const items = await fetchGoalContributions(goal.id);
      setHistoryItems(items);
    } catch {
      setHistoryItems([]);
    } finally {
      setHistoryLoading(false);
    }
  };

  const selectedSourceAccount = accounts.find((a) => a.id === contributeAccountId);

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl md:text-2xl font-bold text-slate-900 dark:text-slate-50 tracking-tight flex items-center gap-2">
            <Target className="w-6 h-6 text-[#9333EA] dark:text-purple-400" />
            <span>Goal-Based Savings & Micro-SIP Vaults</span>
          </h2>
          <p className="text-xs md:text-sm text-slate-500 dark:text-slate-400">
            Atomic PostgreSQL goal transfers with full ledger audit trails
          </p>
        </div>

        <button
          type="button"
          onClick={openCreateModal}
          className="px-4 py-2.5 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs md:text-sm font-bold flex items-center gap-2 shadow-2xs transition cursor-pointer self-start md:self-auto"
        >
          <Plus className="w-4 h-4" />
          <span>Create New Goal</span>
        </button>
      </div>

      {actionError && (
        <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-500/35 text-xs font-medium text-[#DC2626] dark:text-red-200">
          {actionError}
        </div>
      )}

      {/* Goal Summary Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="p-4 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs">
          <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">Total Goals Active</p>
          <p className="text-xl font-bold text-slate-900 dark:text-slate-50 mt-1">{goals.length} Vaults</p>
          <p className="text-[11px] text-[#7E22CE] dark:text-purple-300 font-medium mt-1">
            Atomic account-to-goal transfers
          </p>
        </div>
        <div className="p-4 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs">
          <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">
            Total Saved Across Vaults
          </p>
          <p className="text-xl font-bold text-[#059669] dark:text-emerald-400 font-mono mt-1">
            ₹{totalSaved.toLocaleString('en-IN')}
          </p>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            {completedGoalsCount} of {goals.length} goal{goals.length === 1 ? '' : 's'} reached
          </p>
        </div>
        <div className="p-4 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs">
          <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">
            Target Capital Needed
          </p>
          <p className="text-xl font-bold text-slate-900 dark:text-slate-50 font-mono mt-1">
            ₹{totalTarget.toLocaleString('en-IN')}
          </p>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            {overallFundingPct}% of total target funded
          </p>
        </div>
      </div>

      {/* Goals Cards Grid */}
      {goals.length === 0 ? (
        <div className="p-10 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-center text-sm text-slate-500 dark:text-slate-400">
          No savings goals created yet. Click &quot;Create New Goal&quot; to start saving toward a target.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {goals.map((goal) => {
            const remaining = Math.max(
              0,
              toDecimalNumber(goal.targetAmount) - toDecimalNumber(goal.currentAmount)
            );
            const projection = projectionByGoalId.get(goal.id);

            return (
              <div
                key={goal.id}
                className="p-6 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs hover:border-purple-300 dark:hover:border-purple-500/50 transition flex flex-col justify-between group"
              >
                <div>
                  <div className="flex items-start justify-between gap-3 mb-4">
                    <div className="flex items-center gap-3">
                      <div
                        className="w-12 h-12 rounded-2xl flex items-center justify-center font-bold text-white shadow-2xs"
                        style={{
                          backgroundColor: `${goal.color}18`,
                          borderColor: `${goal.color}40`,
                          borderWidth: 1,
                        }}
                      >
                        <Target className="w-6 h-6" style={{ color: goal.color }} />
                      </div>
                      <div>
                        <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                          {goal.category}
                        </span>
                        <h3 className="text-base font-bold text-slate-900 dark:text-slate-50 group-hover:text-[#9333EA] dark:group-hover:text-purple-300 transition">
                          {goal.name}
                        </h3>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <span
                        className="text-xs font-bold font-mono px-2.5 py-1 rounded-full"
                        style={{ backgroundColor: `${goal.color}18`, color: goal.color }}
                      >
                        {goal.progressPercent}%
                      </span>
                      <button
                        type="button"
                        onClick={() => openEditModal(goal)}
                        className="p-1.5 text-slate-500 dark:text-slate-400 hover:text-[#7E22CE] dark:hover:text-purple-300 hover:bg-[#F3E8FF] dark:hover:bg-purple-500/15 rounded-lg transition cursor-pointer"
                        title="Edit goal"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={deletingGoalId === goal.id}
                        onClick={() => void handleDeleteGoal(goal.id)}
                        className="p-1.5 text-slate-500 dark:text-slate-400 hover:text-[#DC2626] dark:hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-500/15 rounded-lg transition cursor-pointer disabled:opacity-50"
                        title="Delete unfunded goal"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  {/* Progress Bar */}
                  <div className="w-full bg-[#F1F5F9] dark:bg-slate-900 h-3 rounded-full overflow-hidden mb-3">
                    <div
                      className="h-full rounded-full transition-all duration-700 ease-out"
                      style={{
                        width: `${goal.progressPercent}%`,
                        backgroundColor: goal.color,
                      }}
                    />
                  </div>

                  {/* Metrics */}
                  <div className="grid grid-cols-2 gap-2 text-xs mb-4">
                    <div className="p-2.5 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700">
                      <span className="text-slate-500 dark:text-slate-400 text-[11px]">Saved So Far</span>
                      <p className="font-bold font-mono text-[#059669] dark:text-emerald-400 text-sm mt-0.5">
                        ₹{formatInr(goal.currentAmount)}
                      </p>
                    </div>
                    <div className="p-2.5 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700">
                      <span className="text-slate-500 dark:text-slate-400 text-[11px]">Target Required</span>
                      <p className="font-bold font-mono text-slate-900 dark:text-slate-50 text-sm mt-0.5">
                        ₹{formatInr(goal.targetAmount)}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400 mb-3">
                    <span className="flex items-center gap-1">
                      <Calendar className="w-3.5 h-3.5 text-slate-400" /> Deadline: {goal.deadline}
                    </span>
                    <span className="text-[#7E22CE] dark:text-purple-300 font-mono font-semibold">
                      ₹{formatInr(goal.monthlyContributionTarget)}/mo target
                    </span>
                  </div>

                  {projection && (
                    <div
                      className={`mb-4 p-2.5 rounded-xl border text-[11px] space-y-1 ${
                        projection.onTrack
                          ? 'bg-emerald-50/80 dark:bg-emerald-950/35 border-emerald-200 dark:border-emerald-500/35 text-emerald-900 dark:text-emerald-200'
                          : 'bg-amber-50/80 dark:bg-amber-950/35 border-amber-200 dark:border-amber-500/35 text-amber-900 dark:text-amber-200'
                      }`}
                    >
                      <div className="flex items-center justify-between font-semibold">
                        <span>
                          {projection.onTrack ? 'Projection: On Track' : 'Projection: Shortfall Risk'}
                        </span>
                        <span className="font-mono">
                          Req. ₹{formatInr(projection.requiredMonthlyContribution)}/mo
                        </span>
                      </div>
                      <p className="opacity-90">
                        {projection.projectionNote}
                        {projection.estimatedCompletionDate
                          ? ` • Est. completion: ${projection.estimatedCompletionDate}`
                          : ''}
                      </p>
                    </div>
                  )}
                </div>

                {/* Action Buttons */}
                <div className="pt-3 border-t border-slate-200 dark:border-slate-700 flex items-center justify-between gap-2">
                  <span className="text-[11px] text-slate-500 dark:text-slate-400">
                    {remaining === 0
                      ? 'Target achieved'
                      : `₹${remaining.toLocaleString('en-IN')} remaining`}
                  </span>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => void handleViewHistory(goal)}
                      className="px-2.5 py-1.5 rounded-lg bg-[#F1F5F9] dark:bg-slate-700 hover:bg-slate-200 dark:hover:bg-slate-600 text-slate-700 dark:text-slate-200 font-semibold text-xs flex items-center gap-1 transition cursor-pointer"
                    >
                      <History className="w-3.5 h-3.5" />
                      <span>History</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleOpenContribute(goal)}
                      className="px-3.5 py-1.5 rounded-lg bg-[#F3E8FF] dark:bg-purple-500/20 hover:bg-purple-200/80 dark:hover:bg-purple-500/30 text-[#7E22CE] dark:text-purple-200 border border-purple-200 dark:border-purple-500/35 font-semibold text-xs flex items-center gap-1.5 transition cursor-pointer"
                    >
                      <Coins className="w-3.5 h-3.5" />
                      <span>Deposit Funds</span>
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Create / Edit Goal Modal */}
      {showGoalModal && (
        <div className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl w-full max-w-md p-6 shadow-xl relative">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold text-slate-900 dark:text-slate-50 flex items-center gap-2">
                <Target className="w-5 h-5 text-[#9333EA] dark:text-purple-400" />
                <span>{editingGoal ? 'Edit Savings Target' : 'Create New Savings Target'}</span>
              </h3>
              <button
                type="button"
                aria-label="Close goal dialog"
                onClick={() => setShowGoalModal(false)}
                className="text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white p-1 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveGoal} className="space-y-4">
              {goalError && (
                <div className="p-2.5 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-500/35 text-xs font-medium text-[#DC2626] dark:text-red-200">
                  {goalError}
                </div>
              )}

              <div>
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Goal Name
                </label>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Device Upgrade, Emergency Buffer"
                  className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                    Target Amount (₹)
                  </label>
                  <input
                    type="number"
                    required
                    min="100"
                    step="0.01"
                    value={targetAmount}
                    onChange={(e) => setTargetAmount(e.target.value)}
                    placeholder="25000"
                    className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                    Monthly Target (₹)
                  </label>
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    value={monthlyTarget}
                    onChange={(e) => setMonthlyTarget(e.target.value)}
                    placeholder="Auto"
                    className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                    Target Date
                  </label>
                  <input
                    type="date"
                    required
                    value={deadline}
                    onChange={(e) => setDeadline(e.target.value)}
                    className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] focus:bg-white dark:focus:bg-slate-900"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                    Color Theme
                  </label>
                  <select
                    value={color}
                    onChange={(e) => setColor(e.target.value)}
                    className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] cursor-pointer"
                  >
                    <option value="#8b5cf6">Purple Accent</option>
                    <option value="#06b6d4">Cyan Accent</option>
                    <option value="#10b981">Emerald Accent</option>
                    <option value="#f59e0b">Amber Accent</option>
                  </select>
                </div>
              </div>

              <div className="pt-2 flex items-center justify-end gap-3">
                <button
                  type="button"
                  onClick={() => setShowGoalModal(false)}
                  className="px-4 py-2 rounded-xl text-xs text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={goalSaving}
                  className="px-5 py-2.5 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white font-bold text-xs transition shadow-2xs cursor-pointer disabled:opacity-50 flex items-center gap-1.5"
                >
                  {goalSaving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                  <span>Save Goal</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Deposit Modal */}
      {contributeGoal && (
        <div className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl w-full max-w-sm p-6 shadow-xl relative">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-base font-bold text-slate-900 dark:text-slate-50 flex items-center gap-2">
                <Coins className="w-5 h-5 text-[#059669] dark:text-emerald-400" />
                <span>Deposit Funds</span>
              </h3>
              <button
                type="button"
                aria-label="Close deposit dialog"
                onClick={() => !contributing && setContributeGoal(null)}
                className="text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white p-1 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
              Transfer funds atomically from a financial account into{' '}
              <strong className="text-slate-900 dark:text-slate-100">{contributeGoal.name}</strong>.
            </p>

            <form onSubmit={handleContribute} className="space-y-4">
              {contributeError && (
                <div className="p-2.5 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-500/35 text-xs font-medium text-[#DC2626] dark:text-red-200">
                  {contributeError}
                </div>
              )}

              <div>
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Source Account
                </label>
                <select
                  value={contributeAccountId}
                  onChange={(e) => {
                    setContributeAccountId(e.target.value);
                    setContributeKey(crypto.randomUUID());
                  }}
                  className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-medium text-slate-800 dark:text-slate-100 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7] cursor-pointer"
                >
                  {accounts.length === 0 ? (
                    <option value="">No accounts available</option>
                  ) : (
                    accounts.map((acc) => (
                      <option key={acc.id} value={acc.id}>
                        {acc.name} (₹{formatInr(acc.currentBalance)})
                      </option>
                    ))
                  )}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Deposit Amount (₹)
                </label>
                <input
                  type="number"
                  min="1"
                  step="0.01"
                  value={contributeAmount}
                  onChange={(e) => {
                    setContributeAmount(e.target.value);
                    setContributeKey(crypto.randomUUID());
                  }}
                  className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm text-slate-900 dark:text-slate-100 font-mono focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7]"
                />
                {selectedSourceAccount && (
                  <span className="text-[10px] text-slate-500 dark:text-slate-400 mt-1 block">
                    Available in {selectedSourceAccount.name}: ₹
                    {formatInr(selectedSourceAccount.currentBalance)}
                  </span>
                )}
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Note (optional)
                </label>
                <input
                  type="text"
                  value={contributeNote}
                  onChange={(e) => setContributeNote(e.target.value)}
                  placeholder="Monthly allocation"
                  className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-xs text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-[#9333EA] dark:focus:border-[#A855F7]"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  disabled={contributing}
                  onClick={() => setContributeGoal(null)}
                  className="px-3 py-1.5 text-xs text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={contributing || accounts.length === 0}
                  className="px-4 py-2 bg-[#059669] hover:bg-emerald-700 text-white rounded-xl text-xs font-bold shadow-2xs cursor-pointer disabled:opacity-50 flex items-center gap-1.5"
                >
                  {contributing && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                  <span>Confirm Allocation</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Contribution History Modal */}
      {historyGoal && (
        <div className="fixed inset-0 bg-slate-900/50 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl w-full max-w-md p-6 shadow-xl relative max-h-[80vh] flex flex-col">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-base font-bold text-slate-900 dark:text-slate-50 flex items-center gap-2">
                <History className="w-4 h-4 text-[#9333EA] dark:text-purple-400" />
                <span>Contribution History — {historyGoal.name}</span>
              </h3>
              <button
                type="button"
                aria-label="Close history dialog"
                onClick={() => setHistoryGoal(null)}
                className="text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white p-1 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto space-y-2">
              {historyLoading ? (
                <p className="text-xs text-slate-500 dark:text-slate-400 py-6 text-center">
                  Loading history...
                </p>
              ) : historyItems.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400 py-6 text-center">
                  No contributions recorded for this goal yet.
                </p>
              ) : (
                historyItems.map((c) => (
                  <div
                    key={c.id}
                    className="p-3 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 flex items-center justify-between text-xs"
                  >
                    <div>
                      <p className="font-bold text-[#059669] dark:text-emerald-400 font-mono">
                        +₹{formatInr(c.amount)}
                      </p>
                      {c.note && <p className="text-slate-600 dark:text-slate-300 mt-0.5">{c.note}</p>}
                    </div>
                    <span className="text-[11px] text-slate-500 dark:text-slate-400 font-mono">
                      {new Date(c.contributedAt).toLocaleDateString()}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
