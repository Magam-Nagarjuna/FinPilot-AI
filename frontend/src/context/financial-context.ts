import { createContext, useContext } from 'react';
import type {
  ContributeGoalPayload,
  CreateAccountPayload,
  CreateGoalPayload,
  CreateTransactionPayload,
  UpdateAccountPayload,
  UpdateGoalPayload,
  UpdateTransactionPayload,
} from '../api';
import type {
  ActionPlan,
  ActionPlanStepExecutionResponse,
  AlertNotification,
  AnalyticsOverview,
  CashflowPoint,
  CategoryBreakdownItem,
  DashboardSummary,
  FinancialAccount,
  FinancialTab,
  GoalContribution,
  GoalContributionResult,
  SavingsGoal,
  Transaction,
} from '../types';

export interface FinancialContextType {
  dashboard: DashboardSummary | null;
  cashflow: CashflowPoint[];
  categories: CategoryBreakdownItem[];
  accounts: FinancialAccount[];
  goals: SavingsGoal[];
  alerts: AlertNotification[];
  unreadAlertCount: number;
  analyticsOverview: AnalyticsOverview | null;
  actionPlans: ActionPlan[];
  activePlan: ActionPlan | null;
  activeTab: FinancialTab;
  setActiveTab: (tab: FinancialTab) => void;
  draftAgentObjective: string;
  setDraftAgentObjective: (objective: string) => void;
  openActionAgentWithObjective: (objective?: string) => void;
  isLoading: boolean;
  error: string | null;
  refreshAll: () => Promise<void>;
  refreshDashboard: () => Promise<void>;
  retrainAnalytics: () => Promise<void>;
  createAccount: (payload: CreateAccountPayload) => Promise<FinancialAccount>;
  updateAccount: (id: string, payload: UpdateAccountPayload) => Promise<FinancialAccount>;
  deleteAccount: (id: string) => Promise<void>;
  createTransaction: (payload: CreateTransactionPayload) => Promise<Transaction>;
  updateTransaction: (id: string, payload: UpdateTransactionPayload) => Promise<Transaction>;
  deleteTransaction: (id: string) => Promise<void>;
  createGoal: (payload: CreateGoalPayload) => Promise<SavingsGoal>;
  updateGoal: (id: string, payload: UpdateGoalPayload) => Promise<SavingsGoal>;
  deleteGoal: (id: string) => Promise<void>;
  contributeToGoal: (goalId: string, payload: ContributeGoalPayload) => Promise<GoalContributionResult>;
  fetchGoalContributions: (goalId: string) => Promise<GoalContribution[]>;
  markAlertRead: (alertId: string) => Promise<void>;
  markAllAlertsRead: () => Promise<void>;
  executePlanStep: (planId: string, stepId: string) => Promise<ActionPlanStepExecutionResponse>;
  dismissPlanStep: (planId: string, stepId: string) => Promise<ActionPlan>;
  triggerCelebration: () => void;
}

export const FinancialContext = createContext<FinancialContextType | undefined>(undefined);

export const useFinancial = (): FinancialContextType => {
  const context = useContext(FinancialContext);
  if (!context) {
    throw new Error('useFinancial must be used within a FinancialProvider');
  }
  return context;
};
