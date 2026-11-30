import React, { useMemo, useState } from 'react';
import {
  TrendingUp,
  TrendingDown,
  Wallet,
  PiggyBank,
  AlertTriangle,
  ArrowUpRight,
  Sparkles,
  ChevronRight,
  ShieldCheck,
  Zap,
  CreditCard,
  RefreshCw,
} from 'lucide-react';
import { useFinancial } from '../context/financial-context';
import { useTheme } from '../context/theme-context';
import { ApiError } from '../api';
import { formatInr, toDecimalNumber } from '../types';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  PieChart,
  Pie,
  Cell,
} from 'recharts';

const CATEGORY_COLORS: Record<string, string> = {
  'Housing & Rent': '#6366f1',
  'Food & Dining': '#ec4899',
  Shopping: '#f59e0b',
  Investments: '#10b981',
  'Education & Books': '#8b5cf6',
  'Health & Fitness': '#06b6d4',
  Transport: '#64748b',
  Utilities: '#0ea5e9',
  Entertainment: '#e11d48',
  'Freelance / Income': '#22c55e',
};

interface DashboardViewProps {
  onManageAccounts: () => void;
}

export const DashboardView: React.FC<DashboardViewProps> = ({ onManageAccounts }) => {
  const {
    dashboard,
    cashflow,
    categories,
    accounts,
    goals,
    activePlan,
    analyticsOverview,
    isLoading,
    error,
    refreshAll,
    retrainAnalytics,
    setActiveTab,
    executePlanStep,
  } = useFinancial();

  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const axisTickColor = isDark ? '#94A3B8' : '#64748B';
  const tooltipStyle = useMemo(
    () => ({
      backgroundColor: isDark ? '#1E293B' : '#FFFFFF',
      borderColor: isDark ? '#334155' : '#E2E8F0',
      borderRadius: '12px',
      color: isDark ? '#F8FAFC' : '#0F172A',
      boxShadow: isDark ? '0 4px 12px rgba(0,0,0,0.35)' : '0 4px 12px rgba(15,23,42,0.08)',
      fontSize: '12px',
    }),
    [isDark]
  );

  const [executingStepId, setExecutingStepId] = useState<string | null>(null);
  const [actionFeedback, setActionFeedback] = useState<string | null>(null);
  const [retraining, setRetraining] = useState(false);

  const chartForecast = useMemo(
    () =>
      (analyticsOverview?.expenseForecast.monthlyPoints ?? []).map((pt) => ({
        month: pt.monthLabel,
        expense: toDecimalNumber(pt.predictedExpense),
        income: toDecimalNumber(pt.predictedIncome),
        savings: toDecimalNumber(pt.potentialSavings),
      })),
    [analyticsOverview]
  );

  const handleRetrain = async () => {
    if (retraining) return;
    setRetraining(true);
    setActionFeedback(null);
    try {
      await retrainAnalytics();
      setActionFeedback('Per-user predictive ML models retrained against your latest PostgreSQL ledger.');
    } catch (err) {
      setActionFeedback(err instanceof ApiError ? err.message : 'Unable to retrain ML models.');
    } finally {
      setRetraining(false);
    }
  };

  const chartCashflow = useMemo(
    () =>
      cashflow.map((pt) => ({
        month: pt.monthLabel,
        income: toDecimalNumber(pt.income),
        expense: toDecimalNumber(pt.expense),
        savings: toDecimalNumber(pt.savings),
      })),
    [cashflow]
  );

  const chartCategories = useMemo(
    () =>
      categories.map((cat) => ({
        name: cat.category,
        amount: toDecimalNumber(cat.amount),
        percentage: cat.percentage,
        color: CATEGORY_COLORS[cat.category] ?? '#64748b',
      })),
    [categories]
  );

  const handleQuickExecute = async (planId: string, stepId: string) => {
    if (executingStepId) return;
    setActionFeedback(null);
    setExecutingStepId(stepId);
    try {
      const res = await executePlanStep(planId, stepId);
      setActionFeedback(res.message);
    } catch (err) {
      setActionFeedback(err instanceof ApiError ? err.message : 'Unable to execute step.');
    } finally {
      setExecutingStepId(null);
    }
  };

  if (isLoading && !dashboard) {
    return (
      <div className="space-y-6 pb-12 animate-pulse">
        <div className="h-40 rounded-2xl bg-slate-200 dark:bg-slate-800" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-32 rounded-2xl bg-slate-200 dark:bg-slate-800" />
          ))}
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 h-80 rounded-2xl bg-slate-200 dark:bg-slate-800" />
          <div className="h-80 rounded-2xl bg-slate-200 dark:bg-slate-800" />
        </div>
      </div>
    );
  }

  if (error && !dashboard) {
    return (
      <div className="p-8 rounded-2xl bg-white dark:bg-slate-800 border border-red-200 dark:border-red-500/35 shadow-2xs text-center space-y-3">
        <AlertTriangle className="w-8 h-8 text-[#DC2626] dark:text-red-400 mx-auto" />
        <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">
          Unable to Load Financial Dashboard
        </h3>
        <p className="text-xs text-slate-600 dark:text-slate-300 max-w-md mx-auto">{error}</p>
        <button
          type="button"
          onClick={() => void refreshAll()}
          className="px-4 py-2 rounded-xl bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Retry</span>
        </button>
      </div>
    );
  }

  const pendingSteps = activePlan?.steps.filter((s) => s.status === 'pending') ?? [];
  const totalBalance = dashboard?.totalBalance ?? '0.00';
  const monthlyIncome = dashboard?.monthlyIncome ?? '0.00';
  const monthlyExpenses = dashboard?.monthlyExpenses ?? '0.00';
  const monthlySavings = dashboard?.monthlySavings ?? '0.00';
  const savingsRate = dashboard?.savingsRate ?? 0;
  const reserveDays = dashboard?.emergencyReserveDays ?? 0;
  const recentTransactions = dashboard?.recentTransactions ?? [];
  const incomeNum = toDecimalNumber(monthlyIncome);
  const expenseNum = toDecimalNumber(monthlyExpenses);
  const expenseRatio = incomeNum > 0 ? Math.round((expenseNum / incomeNum) * 100) : 0;

  return (
    <div className="space-y-6 pb-12">
      {/* Top Banner with Autonomous Agent callout */}
      <div className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-[#9333EA] to-[#7E22CE] dark:from-[#7E22CE] dark:to-[#6B21A8] p-6 md:p-7 shadow-md text-white">
        <div className="relative z-10 flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-purple-950/35 text-[11px] font-bold text-white border border-white/25">
                <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                FinPilot Intelligence Active
              </span>
              <span className="text-xs text-purple-100 font-mono">
                Reserve Runway: {reserveDays} Days
              </span>
            </div>
            <h2 className="text-2xl font-extrabold tracking-tight text-white">
              Financial Intelligence Dashboard
            </h2>
            <p className="text-sm text-purple-100 max-w-xl mt-1 leading-relaxed">
              Current monthly savings rate is{' '}
              <span className="font-bold text-emerald-200">{savingsRate}%</span>.{' '}
              {activePlan ? (
                <>
                  Projected action plan target is{' '}
                  <span className="font-bold text-white">
                    ₹{formatInr(activePlan.targetSavings)}
                  </span>
                  .
                </>
              ) : (
                'All KPIs and charts reflect your live PostgreSQL accounts and ledger.'
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={onManageAccounts}
              className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-purple-950/35 hover:bg-purple-950/50 text-white border border-white/25 font-semibold text-xs md:text-sm transition cursor-pointer"
            >
              <CreditCard className="w-4 h-4" />
              <span>Accounts ({accounts.length})</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('action-agent')}
              className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white text-[#7E22CE] hover:bg-[#F3E8FF] font-bold text-xs md:text-sm shadow-sm transition-all cursor-pointer"
            >
              <Zap className="w-4 h-4 fill-[#7E22CE] text-[#7E22CE]" />
              <span>Action Plans ({pendingSteps.length})</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('copilot')}
              className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-purple-950/45 hover:bg-purple-950/65 text-white border border-white/25 font-semibold text-xs md:text-sm transition cursor-pointer"
            >
              <span>Ask Copilot</span>
            </button>
          </div>
        </div>
      </div>

      {/* KPI Cards Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Total Net Balance */}
        <div className="p-5 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs relative overflow-hidden group hover:border-purple-300 dark:hover:border-purple-500/50 transition">
          <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 mb-2">
            <span className="text-xs font-bold uppercase tracking-wider">Total Net Balance</span>
            <div className="p-2 rounded-xl bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300">
              <Wallet className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-extrabold text-slate-900 dark:text-slate-50 tracking-tight font-mono">
            ₹{formatInr(totalBalance)}
          </div>
          <div className="flex items-center gap-1.5 mt-2 text-xs text-[#059669] dark:text-emerald-400 font-semibold">
            <TrendingUp className="w-3.5 h-3.5" />
            <span>{reserveDays} days reserve runway</span>
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            Across {accounts.length} account{accounts.length === 1 ? '' : 's'}
          </div>
        </div>

        {/* Monthly Income */}
        <div className="p-5 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs relative overflow-hidden group hover:border-emerald-300 dark:hover:border-emerald-500/50 transition">
          <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 mb-2">
            <span className="text-xs font-bold uppercase tracking-wider">Monthly Income</span>
            <div className="p-2 rounded-xl bg-emerald-50 dark:bg-emerald-500/15 text-[#059669] dark:text-emerald-300">
              <ArrowUpRight className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-extrabold text-slate-900 dark:text-slate-50 tracking-tight font-mono">
            ₹{formatInr(monthlyIncome)}
          </div>
          <div className="flex items-center gap-1.5 mt-2 text-xs text-[#059669] dark:text-emerald-400 font-semibold">
            <TrendingUp className="w-3.5 h-3.5" />
            <span>Period: {dashboard?.periodMonth ?? 'Current'}</span>
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            Recorded inflows for active month
          </div>
        </div>

        {/* Monthly Expenses */}
        <div className="p-5 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs relative overflow-hidden group hover:border-red-300 dark:hover:border-red-500/50 transition">
          <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 mb-2">
            <span className="text-xs font-bold uppercase tracking-wider">Monthly Outflow</span>
            <div className="p-2 rounded-xl bg-red-50 dark:bg-red-500/15 text-[#DC2626] dark:text-red-300">
              <TrendingDown className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-extrabold text-slate-900 dark:text-slate-50 tracking-tight font-mono">
            ₹{formatInr(monthlyExpenses)}
          </div>
          <div className="flex items-center gap-1.5 mt-2 text-xs text-[#D97706] dark:text-amber-400 font-semibold">
            <span>{expenseRatio}% of monthly income</span>
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            {dashboard?.anomalyCount ?? 0} flagged anomal
            {(dashboard?.anomalyCount ?? 0) === 1 ? 'y' : 'ies'} • Excludes goal transfers
          </div>
        </div>

        {/* Monthly Savings */}
        <div className="p-5 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs relative overflow-hidden group hover:border-purple-300 dark:hover:border-purple-500/50 transition">
          <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 mb-2">
            <span className="text-xs font-bold uppercase tracking-wider">Monthly Savings</span>
            <div className="p-2 rounded-xl bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300">
              <PiggyBank className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-extrabold text-[#7E22CE] dark:text-purple-300 tracking-tight font-mono">
            ₹{formatInr(monthlySavings)}
          </div>
          <div className="flex items-center gap-1.5 mt-2 text-xs text-[#9333EA] dark:text-purple-400 font-semibold">
            <Sparkles className="w-3.5 h-3.5" />
            <span>Savings rate: {savingsRate}%</span>
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            {activePlan
              ? `Projected plan target: ₹${formatInr(activePlan.targetSavings)}`
              : 'Authoritative net monthly surplus'}
          </div>
        </div>
      </div>

      {/* Main Charts & Analytics Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Cashflow Trend Chart */}
        <div className="lg:col-span-2 p-6 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs flex flex-col justify-between">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-6">
            <div>
              <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">
                Cashflow & Savings Trajectory
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                6-Month PostgreSQL income vs ordinary expenses in ₹
              </p>
            </div>
            <div className="flex items-center gap-4 text-xs font-semibold">
              <span className="flex items-center gap-1.5 text-slate-700 dark:text-slate-300">
                <span className="w-3 h-3 rounded-full bg-[#059669] dark:bg-emerald-400 inline-block" />{' '}
                Income
              </span>
              <span className="flex items-center gap-1.5 text-slate-700 dark:text-slate-300">
                <span className="w-3 h-3 rounded-full bg-[#9333EA] dark:bg-[#A855F7] inline-block" />{' '}
                Outflow
              </span>
            </div>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartCashflow} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="colorIncome" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#059669" stopOpacity={0.25} />
                    <stop offset="95%" stopColor="#059669" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="colorExpense" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#9333EA" stopOpacity={0.25} />
                    <stop offset="95%" stopColor="#9333EA" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <XAxis dataKey="month" stroke={axisTickColor} fontSize={11} tickLine={false} />
                <YAxis
                  stroke={axisTickColor}
                  fontSize={11}
                  tickLine={false}
                  tickFormatter={(v) => `₹${v / 1000}k`}
                />
                <Tooltip
                  contentStyle={tooltipStyle}
                  formatter={(value) => [`₹${Number(value ?? 0).toLocaleString('en-IN')}`, '']}
                />
                <Area
                  type="monotone"
                  dataKey="income"
                  stroke={isDark ? '#10B981' : '#059669'}
                  strokeWidth={2.5}
                  fillOpacity={1}
                  fill="url(#colorIncome)"
                  name="Income"
                />
                <Area
                  type="monotone"
                  dataKey="expense"
                  stroke={isDark ? '#A855F7' : '#9333EA'}
                  strokeWidth={2.5}
                  fillOpacity={1}
                  fill="url(#colorExpense)"
                  name="Expense"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Category Breakdown Donut */}
        <div className="p-6 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs flex flex-col justify-between">
          <div>
            <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">
              Spending Breakdown
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Ordinary expenses for {dashboard?.periodMonth ?? 'current month'}
            </p>
          </div>

          <div className="h-48 w-full my-2 flex items-center justify-center">
            {chartCategories.length === 0 ? (
              <p className="text-xs text-slate-500 dark:text-slate-400">
                No ordinary expenses in this period.
              </p>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={chartCategories}
                    cx="50%"
                    cy="50%"
                    innerRadius={50}
                    outerRadius={75}
                    paddingAngle={3}
                    dataKey="amount"
                  >
                    {chartCategories.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={tooltipStyle}
                    formatter={(value) => [
                      `₹${Number(value ?? 0).toLocaleString('en-IN')}`,
                      'Amount',
                    ]}
                  />
                </PieChart>
              </ResponsiveContainer>
            )}
          </div>

          <div className="space-y-2 max-h-36 overflow-y-auto pr-1">
            {chartCategories.slice(0, 4).map((cat, idx) => (
              <div key={idx} className="flex items-center justify-between text-xs">
                <div className="flex items-center gap-2">
                  <span
                    className="w-2.5 h-2.5 rounded-sm"
                    style={{ backgroundColor: cat.color }}
                  />
                  <span className="text-slate-700 dark:text-slate-300 font-medium">{cat.name}</span>
                </div>
                <span className="font-bold text-slate-900 dark:text-slate-50 font-mono">
                  ₹{cat.amount.toLocaleString('en-IN')}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Autonomous Action Agent Live Strip */}
      {activePlan && (
        <div className="p-6 rounded-2xl bg-[#F3E8FF]/65 dark:bg-purple-950/25 border border-purple-200 dark:border-purple-500/35 shadow-2xs">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-xl bg-[#9333EA] dark:bg-[#A855F7] text-white shadow-2xs">
                <Zap className="w-5 h-5 fill-current" />
              </div>
              <div>
                <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">
                  Action Agent Plan:{' '}
                  <span className="text-[#7E22CE] dark:text-purple-300">{activePlan.goalTitle}</span>
                </h3>
                <p className="text-xs text-slate-600 dark:text-slate-300">
                  Projected optimizations. External actions require manual provider completion.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab('action-agent')}
              className="flex items-center gap-1 text-xs text-[#7E22CE] dark:text-purple-300 hover:text-[#9333EA] dark:hover:text-purple-200 font-bold transition cursor-pointer"
            >
              <span>Open Planner</span>
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>

          {actionFeedback && (
            <div className="mb-3 p-3 rounded-xl bg-white dark:bg-slate-800 border border-purple-200 dark:border-purple-500/35 text-xs text-slate-700 dark:text-slate-200">
              {actionFeedback}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {activePlan.steps.map((step) => (
              <div
                key={step.id}
                className={`p-4 rounded-xl border transition ${
                  step.status === 'executed'
                    ? 'bg-emerald-50 dark:bg-emerald-950/35 border-emerald-200 dark:border-emerald-500/35 text-slate-800 dark:text-slate-100'
                    : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 hover:border-purple-300 dark:hover:border-purple-500/50 text-slate-800 dark:text-slate-100 shadow-2xs'
                }`}
              >
                <div className="flex items-center justify-between mb-2">
                  <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300 border border-purple-200 dark:border-purple-500/30">
                    {step.impactBadge}
                  </span>
                  <span className="text-xs font-mono font-bold text-[#059669] dark:text-emerald-400">
                    Est. +₹{formatInr(step.estimatedSaving)}
                  </span>
                </div>
                <h4 className="text-xs font-bold text-slate-900 dark:text-slate-50 mb-1 line-clamp-1">
                  {step.title}
                </h4>
                <p className="text-[11px] text-slate-600 dark:text-slate-300 mb-3 line-clamp-2 leading-relaxed">
                  {step.description}
                </p>

                {step.status === 'executed' ? (
                  <div className="flex items-center gap-1.5 text-[11px] text-[#059669] dark:text-emerald-300 font-bold bg-emerald-100/70 dark:bg-emerald-950/50 px-2 py-1.5 rounded-lg border border-emerald-200 dark:border-emerald-500/35">
                    <ShieldCheck className="w-3.5 h-3.5" />
                    <span>Approved</span>
                  </div>
                ) : step.status === 'dismissed' ? (
                  <div className="text-[11px] text-slate-500 dark:text-slate-400 font-semibold bg-[#F1F5F9] dark:bg-slate-700 px-2 py-1.5 rounded-lg">
                    Dismissed
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={executingStepId === step.id}
                    onClick={() => void handleQuickExecute(activePlan.id, step.id)}
                    className="w-full py-1.5 px-3 rounded-lg bg-[#9333EA] hover:bg-[#7E22CE] dark:bg-[#A855F7] dark:hover:bg-[#9333EA] text-white text-xs font-semibold transition cursor-pointer shadow-2xs flex items-center justify-center gap-1.5 disabled:opacity-50"
                  >
                    <Zap className="w-3 h-3 fill-current" />
                    <span>{executingStepId === step.id ? 'Approving...' : 'Approve Step'}</span>
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Two columns: Recent Transactions & Savings Goals */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Recent Transactions */}
        <div className="p-6 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">
                Recent Transactions
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Audited with rule-based outlier detection
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab('transactions')}
              className="text-xs text-[#7E22CE] dark:text-purple-300 hover:text-[#9333EA] dark:hover:text-purple-200 font-bold flex items-center gap-1 cursor-pointer"
            >
              <span>View All</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {recentTransactions.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400 py-8 text-center">
              No transactions recorded yet. Add an account and log your first transaction.
            </p>
          ) : (
            <div className="space-y-2.5">
              {recentTransactions.map((tx) => (
                <div
                  key={tx.id}
                  className="p-3 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600 transition flex items-center justify-between gap-3"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div
                      className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 font-bold text-sm ${
                        tx.type === 'income'
                          ? 'bg-emerald-50 text-[#059669] dark:bg-emerald-500/15 dark:text-emerald-300'
                          : tx.isAnomaly
                          ? 'bg-amber-50 text-[#D97706] border border-amber-300 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/35'
                          : 'bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 border border-slate-200 dark:border-slate-700'
                      }`}
                    >
                      {tx.type === 'income' ? '+' : '−'}
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-bold text-slate-900 dark:text-slate-100 truncate">
                          {tx.title}
                        </span>
                        {tx.isAnomaly && (
                          <span className="shrink-0 flex items-center gap-1 px-1.5 py-0.2 text-[9px] font-bold bg-amber-100 text-amber-800 border border-amber-300 dark:bg-amber-950/50 dark:text-amber-200 dark:border-amber-500/40 rounded">
                            <AlertTriangle className="w-2.5 h-2.5" /> Anomaly
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                        {tx.category} • <span className="font-mono">{tx.occurredOn}</span> •{' '}
                        {tx.accountName ?? 'Account'}
                      </p>
                    </div>
                  </div>

                  <div className="text-right shrink-0">
                    <div
                      className={`text-sm font-bold font-mono ${
                        tx.type === 'income'
                          ? 'text-[#059669] dark:text-emerald-400'
                          : 'text-slate-900 dark:text-slate-100'
                      }`}
                    >
                      {tx.type === 'income' ? '+' : '−'}₹{formatInr(tx.amount)}
                    </div>
                    <span className="text-[10px] text-slate-500 dark:text-slate-400 capitalize">
                      {tx.status}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Goal-Based Savings Progress */}
        <div className="p-6 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">
                Savings Vaults & Targets
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Track target deadlines and contributions
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab('goals')}
              className="text-xs text-[#7E22CE] dark:text-purple-300 hover:text-[#9333EA] dark:hover:text-purple-200 font-bold flex items-center gap-1 cursor-pointer"
            >
              <span>Manage Goals</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {goals.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400 py-8 text-center">
              No savings goals yet. Visit Savings Goals to create a target vault.
            </p>
          ) : (
            <div className="space-y-4">
              {goals.slice(0, 3).map((goal) => (
                <div
                  key={goal.id}
                  className="p-3.5 rounded-xl bg-[#F1F5F9] dark:bg-slate-900/70 border border-slate-200 dark:border-slate-700"
                >
                  <div className="flex items-center justify-between text-xs mb-2">
                    <span className="font-bold text-slate-900 dark:text-slate-100">{goal.name}</span>
                    <span className="font-mono text-[#7E22CE] dark:text-purple-300 font-extrabold">
                      {goal.progressPercent}%
                    </span>
                  </div>
                  <div className="w-full bg-slate-200 dark:bg-slate-700 rounded-full h-2.5 overflow-hidden mb-2">
                    <div
                      className="h-full rounded-full transition-all duration-500"
                      style={{
                        width: `${goal.progressPercent}%`,
                        backgroundColor: goal.color,
                      }}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400 font-mono">
                    <span>₹{formatInr(goal.currentAmount)} saved</span>
                    <span>Target: ₹{formatInr(goal.targetAmount)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Phase 10 ML Predictive Financial Analytics Row */}
      {analyticsOverview && (
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h3 className="text-base md:text-lg font-bold text-slate-900 dark:text-slate-50">
                Predictive Analytics & Financial Wellness
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Per-user Scikit-learn models & statistical baselines (never an official credit score)
              </p>
            </div>
            <button
              type="button"
              onClick={() => void handleRetrain()}
              disabled={retraining}
              className="px-3.5 py-2 rounded-xl bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-200 flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50 self-start sm:self-auto"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 text-[#9333EA] dark:text-purple-400 ${
                  retraining ? 'animate-spin' : ''
                }`}
              />
              <span>{retraining ? 'Retraining...' : 'Retrain ML Models'}</span>
            </button>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Wellness Score */}
            <div className="p-6 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-xs font-bold uppercase text-slate-500 dark:text-slate-400">
                    Wellness Score
                  </p>
                  <p className="text-3xl font-extrabold font-mono text-[#7E22CE] dark:text-purple-300 mt-1">
                    {analyticsOverview.financialHealth.overallScore}
                    <span className="text-sm text-slate-400 dark:text-slate-500 font-normal">
                      {' '}
                      / 100
                    </span>
                  </p>
                </div>
                <span className="px-3 py-1 rounded-full text-xs font-bold bg-[#F3E8FF] dark:bg-purple-500/20 text-[#7E22CE] dark:text-purple-300 border border-purple-200 dark:border-purple-500/35">
                  {analyticsOverview.financialHealth.statusLabel}
                </span>
              </div>

              <div className="space-y-2.5">
                {analyticsOverview.financialHealth.factors.map((f) => (
                  <div key={f.key} className="text-xs">
                    <div className="flex items-center justify-between text-slate-700 dark:text-slate-300 mb-1">
                      <span>
                        {f.name} ({f.weightPercent}%)
                      </span>
                      <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                        {f.available ? `${f.score.toFixed(0)}/100` : 'N/A'}
                      </span>
                    </div>
                    <div className="w-full h-1.5 rounded-full bg-[#F1F5F9] dark:bg-slate-900 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-[#9333EA] dark:bg-[#A855F7]"
                        style={{ width: `${Math.min(100, Math.max(0, f.score))}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
                {analyticsOverview.financialHealth.disclaimer}
              </p>
            </div>

            {/* Expense Forecast Chart */}
            <div className="p-6 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs space-y-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-xs font-bold uppercase text-slate-500 dark:text-slate-400">
                    3-Month Expense Forecast
                  </p>
                  <p className="text-2xl font-extrabold font-mono text-slate-900 dark:text-slate-50 mt-1">
                    ₹{formatInr(analyticsOverview.expenseForecast.nextMonthExpense)}
                    <span className="text-xs text-slate-500 dark:text-slate-400 font-normal">
                      {' '}
                      next mo
                    </span>
                  </p>
                </div>
                <span className="text-[10px] font-mono px-2 py-1 rounded bg-[#F1F5F9] dark:bg-slate-900 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                  {analyticsOverview.expenseForecast.sufficientData
                    ? 'Ridge Regression'
                    : 'Baseline Estimate'}
                </span>
              </div>

              {chartForecast.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400 py-10 text-center">
                  {analyticsOverview.expenseForecast.disclaimer}
                </p>
              ) : (
                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={chartForecast}>
                      <XAxis dataKey="month" tick={{ fontSize: 11, fill: axisTickColor }} />
                      <YAxis tick={{ fontSize: 10, fill: axisTickColor }} width={52} />
                      <Tooltip
                        contentStyle={tooltipStyle}
                        formatter={(val) => `₹${formatInr(Number(val ?? 0))}`}
                      />
                      <Area
                        type="monotone"
                        dataKey="expense"
                        name="Projected Expense"
                        stroke={isDark ? '#A855F7' : '#9333EA'}
                        fill={isDark ? '#A855F7' : '#9333EA'}
                        fillOpacity={0.16}
                      />
                      <Area
                        type="monotone"
                        dataKey="savings"
                        name="Potential Savings"
                        stroke={isDark ? '#10B981' : '#059669'}
                        fill={isDark ? '#10B981' : '#059669'}
                        fillOpacity={0.16}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}

              {analyticsOverview.expenseForecast.evaluation && (
                <p className="text-[11px] font-mono text-slate-500 dark:text-slate-400">
                  Holdout MAE: ₹{formatInr(analyticsOverview.expenseForecast.evaluation.mae)} vs
                  Baseline ₹{formatInr(analyticsOverview.expenseForecast.evaluation.baselineMae)}
                </p>
              )}
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                {analyticsOverview.expenseForecast.disclaimer}
              </p>
            </div>

            {/* Spending Behavior & Grounded Budget Recommendations */}
            <div className="p-6 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-2xs space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-xs font-bold uppercase text-slate-500 dark:text-slate-400">
                    Spending Insights & Budgets
                  </p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Est. monthly budget savings: ₹
                    {formatInr(analyticsOverview.budgetRecommendations.totalEstimatedSavings)}
                  </p>
                </div>
                <span className="text-[10px] font-mono px-2 py-1 rounded bg-emerald-50 dark:bg-emerald-950/40 text-[#059669] dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/35">
                  {analyticsOverview.spendingPatterns.sufficientData ? 'K-Means' : 'Descriptive'}
                </span>
              </div>

              {analyticsOverview.spendingPatterns.insights.length > 0 && (
                <div className="space-y-1 text-xs text-slate-700 dark:text-slate-200 bg-[#F1F5F9] dark:bg-slate-900/70 p-3 rounded-xl border border-slate-200 dark:border-slate-700">
                  {analyticsOverview.spendingPatterns.insights.map((ins, idx) => (
                    <p key={idx}>• {ins}</p>
                  ))}
                </div>
              )}

              {analyticsOverview.budgetRecommendations.recommendations.length > 0 ? (
                <div className="space-y-2 max-h-44 overflow-y-auto pr-1">
                  {analyticsOverview.budgetRecommendations.recommendations.slice(0, 5).map((rec) => (
                    <div
                      key={rec.category}
                      className="flex items-center justify-between gap-2 text-xs py-1.5 border-b border-slate-200/80 dark:border-slate-700 last:border-b-0"
                    >
                      <span className="font-medium text-slate-700 dark:text-slate-200 truncate">
                        {rec.category}
                      </span>
                      <span className="font-mono text-slate-600 dark:text-slate-300 shrink-0">
                        ₹{formatInr(rec.currentMonthlySpend)} / ₹{formatInr(rec.recommendedBudget)}{' '}
                        ({rec.utilizationPercent}%)
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-500 dark:text-slate-400 py-4 text-center">
                  {analyticsOverview.budgetRecommendations.disclaimer}
                </p>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
