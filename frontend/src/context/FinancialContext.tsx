import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  accountsApi,
  actionPlansApi,
  alertsApi,
  analyticsApi,
  ApiError,
  dashboardApi,
  goalsApi,
  transactionsApi,
  type ContributeGoalPayload,
  type CreateAccountPayload,
  type CreateGoalPayload,
  type CreateTransactionPayload,
  type UpdateAccountPayload,
  type UpdateGoalPayload,
  type UpdateTransactionPayload,
} from '../api';
import { useAuth } from './auth-context';
import { FinancialContext } from './financial-context';
import type {
  ActionPlan,
  AlertNotification,
  AnalyticsOverview,
  CashflowPoint,
  CategoryBreakdownItem,
  DashboardSummary,
  FinancialAccount,
  FinancialTab,
  SavingsGoal,
} from '../types';

export const FinancialProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, isAuthenticated } = useAuth();

  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [cashflow, setCashflow] = useState<CashflowPoint[]>([]);
  const [categories, setCategories] = useState<CategoryBreakdownItem[]>([]);
  const [accounts, setAccounts] = useState<FinancialAccount[]>([]);
  const [goals, setGoals] = useState<SavingsGoal[]>([]);
  const [alerts, setAlerts] = useState<AlertNotification[]>([]);
  const [unreadAlertCount, setUnreadAlertCount] = useState(0);
  const [analyticsOverview, setAnalyticsOverview] = useState<AnalyticsOverview | null>(null);
  const [actionPlans, setActionPlans] = useState<ActionPlan[]>([]);
  const [activeTab, setActiveTab] = useState<FinancialTab>('dashboard');
  const [draftAgentObjective, setDraftAgentObjective] = useState('');
  const [isLoading, setIsLoading] = useState(Boolean(isAuthenticated && user));
  const [error, setError] = useState<string | null>(null);

  const sessionEpochRef = useRef(0);
  const activeUserIdRef = useRef<string | null>(null);

  const openActionAgentWithObjective = useCallback((objective?: string) => {
    if (objective && objective.trim()) {
      setDraftAgentObjective(objective.trim());
    }
    setActiveTab('action-agent');
  }, []);

  const refreshAll = useCallback(async (signal?: AbortSignal, showSpinner = true) => {
    if (!isAuthenticated || !user) return;
    const requestEpoch = sessionEpochRef.current;
    const requestUserId = user.id;

    if (showSpinner) {
      setIsLoading(true);
      setError(null);
    }
    try {
      const [
        summaryRes,
        cashflowRes,
        categoriesRes,
        accountsRes,
        goalsRes,
        alertsRes,
        unreadRes,
        plansRes,
        analyticsRes,
      ] = await Promise.all([
        dashboardApi.getSummary(undefined, signal),
        dashboardApi.getCashflow(6, undefined, signal),
        dashboardApi.getCategories(undefined, signal),
        accountsApi.list(signal),
        goalsApi.list(signal),
        alertsApi.list(false, signal),
        alertsApi.getUnreadCount(signal),
        actionPlansApi.list(signal),
        analyticsApi.getOverview(false, signal).catch(() => null),
      ]);

      if (
        signal?.aborted ||
        sessionEpochRef.current !== requestEpoch ||
        activeUserIdRef.current !== requestUserId
      ) {
        return;
      }

      setDashboard(summaryRes);
      setCashflow(cashflowRes);
      setCategories(categoriesRes);
      setAccounts(accountsRes);
      setGoals(goalsRes);
      setAlerts(alertsRes);
      setUnreadAlertCount(unreadRes.unreadCount);
      setActionPlans(plansRes);
      setAnalyticsOverview(analyticsRes);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (sessionEpochRef.current !== requestEpoch || activeUserIdRef.current !== requestUserId) {
        return;
      }
      setError(
        err instanceof ApiError
          ? err.message
          : 'Failed to load financial data from the backend.'
      );
    } finally {
      if (sessionEpochRef.current === requestEpoch && activeUserIdRef.current === requestUserId) {
        setIsLoading(false);
      }
    }
  }, [isAuthenticated, user]);

  useEffect(() => {
    sessionEpochRef.current += 1;

    if (!isAuthenticated || !user) {
      activeUserIdRef.current = null;
      return;
    }

    activeUserIdRef.current = user.id;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      void refreshAll(controller.signal, false);
    }, 0);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [isAuthenticated, user, refreshAll]);

  const refreshDashboard = useCallback(async () => {
    if (!isAuthenticated || !user) return;
    const requestEpoch = sessionEpochRef.current;
    const requestUserId = user.id;
    const [summaryRes, cashflowRes, categoriesRes, accountsRes, unreadRes, alertsRes, analyticsRes] =
      await Promise.all([
        dashboardApi.getSummary(),
        dashboardApi.getCashflow(6),
        dashboardApi.getCategories(),
        accountsApi.list(),
        alertsApi.getUnreadCount(),
        alertsApi.list(false),
        analyticsApi.getOverview(false).catch(() => null),
      ]);

    if (sessionEpochRef.current !== requestEpoch || activeUserIdRef.current !== requestUserId) {
      return;
    }
    setDashboard(summaryRes);
    setCashflow(cashflowRes);
    setCategories(categoriesRes);
    setAccounts(accountsRes);
    setUnreadAlertCount(unreadRes.unreadCount);
    setAlerts(alertsRes);
    setAnalyticsOverview(analyticsRes);
  }, [isAuthenticated, user]);

  const retrainAnalytics = useCallback(async () => {
    if (!isAuthenticated || !user) return;
    await analyticsApi.retrain();
    const fresh = await analyticsApi.getOverview(false);
    setAnalyticsOverview(fresh);
  }, [isAuthenticated, user]);

  const triggerCelebration = useCallback(() => {
    void import('canvas-confetti').then(({ default: confetti }) => {
      confetti({
        particleCount: 80,
        spread: 70,
        origin: { y: 0.6 },
        colors: ['#a855f7', '#06b6d4', '#10b981', '#f59e0b'],
      });
    });
  }, []);

  const createAccount = useCallback(
    async (payload: CreateAccountPayload) => {
      const created = await accountsApi.create(payload);
      await refreshDashboard();
      return created;
    },
    [refreshDashboard]
  );

  const updateAccount = useCallback(
    async (id: string, payload: UpdateAccountPayload) => {
      const updated = await accountsApi.update(id, payload);
      await refreshDashboard();
      return updated;
    },
    [refreshDashboard]
  );

  const deleteAccount = useCallback(
    async (id: string) => {
      await accountsApi.delete(id);
      await refreshDashboard();
    },
    [refreshDashboard]
  );

  const createTransaction = useCallback(
    async (payload: CreateTransactionPayload) => {
      const created = await transactionsApi.create(payload);
      await refreshDashboard();
      return created;
    },
    [refreshDashboard]
  );

  const updateTransaction = useCallback(
    async (id: string, payload: UpdateTransactionPayload) => {
      const updated = await transactionsApi.update(id, payload);
      await refreshDashboard();
      return updated;
    },
    [refreshDashboard]
  );

  const deleteTransaction = useCallback(
    async (id: string) => {
      await transactionsApi.delete(id);
      await refreshDashboard();
    },
    [refreshDashboard]
  );

  const createGoal = useCallback(
    async (payload: CreateGoalPayload) => {
      const created = await goalsApi.create(payload);
      const [goalsRes, summaryRes, alertsRes, unreadRes] = await Promise.all([
        goalsApi.list(),
        dashboardApi.getSummary(),
        alertsApi.list(false),
        alertsApi.getUnreadCount(),
      ]);
      setGoals(goalsRes);
      setDashboard(summaryRes);
      setAlerts(alertsRes);
      setUnreadAlertCount(unreadRes.unreadCount);
      return created;
    },
    []
  );

  const updateGoal = useCallback(
    async (id: string, payload: UpdateGoalPayload) => {
      const updated = await goalsApi.update(id, payload);
      const [goalsRes, summaryRes, alertsRes, unreadRes] = await Promise.all([
        goalsApi.list(),
        dashboardApi.getSummary(),
        alertsApi.list(false),
        alertsApi.getUnreadCount(),
      ]);
      setGoals(goalsRes);
      setDashboard(summaryRes);
      setAlerts(alertsRes);
      setUnreadAlertCount(unreadRes.unreadCount);
      return updated;
    },
    []
  );

  const deleteGoal = useCallback(async (id: string) => {
    await goalsApi.delete(id);
    const [goalsRes, summaryRes] = await Promise.all([goalsApi.list(), dashboardApi.getSummary()]);
    setGoals(goalsRes);
    setDashboard(summaryRes);
  }, []);

  const contributeToGoal = useCallback(
    async (goalId: string, payload: ContributeGoalPayload) => {
      const result = await goalsApi.contribute(goalId, payload);
      if (result.goal.progressPercent >= 100) {
        triggerCelebration();
      }
      const [goalsRes] = await Promise.all([goalsApi.list(), refreshDashboard()]);
      setGoals(goalsRes);
      return result;
    },
    [refreshDashboard, triggerCelebration]
  );

  const fetchGoalContributions = useCallback(
    (goalId: string) => goalsApi.listContributions(goalId),
    []
  );

  const markAlertRead = useCallback(async (alertId: string) => {
    const updated = await alertsApi.markRead(alertId);
    setAlerts((prev) => prev.map((a) => (a.id === alertId ? updated : a)));
    const unread = await alertsApi.getUnreadCount();
    setUnreadAlertCount(unread.unreadCount);
  }, []);

  const markAllAlertsRead = useCallback(async () => {
    await alertsApi.markAllRead();
    setAlerts((prev) => prev.map((a) => ({ ...a, isRead: true })));
    setUnreadAlertCount(0);
  }, []);

  const executePlanStep = useCallback(
    async (planId: string, stepId: string) => {
      const result = await actionPlansApi.executeStep(planId, stepId);
      const [plansRes, summaryRes] = await Promise.all([
        actionPlansApi.list(),
        dashboardApi.getSummary(),
      ]);
      setActionPlans(plansRes);
      setDashboard(summaryRes);
      if (!result.manualActionRequired) {
        triggerCelebration();
      }
      return result;
    },
    [triggerCelebration]
  );

  const dismissPlanStep = useCallback(async (planId: string, stepId: string) => {
    const updatedPlan = await actionPlansApi.dismissStep(planId, stepId);
    const [plansRes, summaryRes] = await Promise.all([
      actionPlansApi.list(),
      dashboardApi.getSummary(),
    ]);
    setActionPlans(plansRes);
    setDashboard(summaryRes);
    return updatedPlan;
  }, []);

  return (
    <FinancialContext.Provider
      value={{
        dashboard,
        cashflow,
        categories,
        accounts,
        goals,
        alerts,
        unreadAlertCount,
        analyticsOverview,
        actionPlans,
        activePlan: actionPlans[0] ?? null,
        activeTab,
        setActiveTab,
        draftAgentObjective,
        setDraftAgentObjective,
        openActionAgentWithObjective,
        isLoading,
        error,
        refreshAll: () => refreshAll(),
        refreshDashboard,
        retrainAnalytics,
        createAccount,
        updateAccount,
        deleteAccount,
        createTransaction,
        updateTransaction,
        deleteTransaction,
        createGoal,
        updateGoal,
        deleteGoal,
        contributeToGoal,
        fetchGoalContributions,
        markAlertRead,
        markAllAlertsRead,
        executePlanStep,
        dismissPlanStep,
        triggerCelebration,
      }}
    >
      {children}
    </FinancialContext.Provider>
  );
};
