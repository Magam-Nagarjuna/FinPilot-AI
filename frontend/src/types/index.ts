export type FinancialTab =
  | 'dashboard'
  | 'copilot'
  | 'action-agent'
  | 'transactions'
  | 'goals'
  | 'alerts';

export type AccountCategory = 'bank' | 'upi' | 'savings' | 'cash';

export type TransactionCategory =
  | 'Food & Dining'
  | 'Shopping'
  | 'Education & Books'
  | 'Housing & Rent'
  | 'Entertainment'
  | 'Transport'
  | 'Utilities'
  | 'Freelance / Income'
  | 'Investments'
  | 'Health & Fitness';

export type UserRole = 'user' | 'admin';

export interface AuthUser {
  id: string;
  email: string;
  fullName: string;
  planLabel: string;
  role: UserRole;
  creditScore: number;
  isActive: boolean;
  isDemo: boolean;
  createdAt: string;
}

export interface AuthResponse {
  user: AuthUser;
  accessToken: string;
  refreshToken: string;
  tokenType: string;
  expiresIn: number;
}

export interface TokenPairResponse {
  accessToken: string;
  refreshToken: string;
  tokenType: string;
  expiresIn: number;
}

export interface FinancialAccount {
  id: string;
  userId: string;
  name: string;
  accountType: AccountCategory;
  currency: string;
  currentBalance: string;
  isDemo: boolean;
  createdAt: string;
}

export interface Transaction {
  id: string;
  userId: string;
  accountId: string;
  accountName: string | null;
  title: string;
  category: TransactionCategory;
  amount: string;
  type: 'income' | 'expense';
  occurredOn: string;
  status: 'completed' | 'pending' | 'flagged';
  isAnomaly: boolean;
  anomalyScore: number | null;
  anomalyReason: string | null;
  isDemo: boolean;
  createdAt: string;
}

export interface TransactionListResponse {
  items: Transaction[];
  total: number;
  limit: number;
  offset: number;
}

export interface SavingsGoal {
  id: string;
  userId: string;
  name: string;
  targetAmount: string;
  currentAmount: string;
  deadline: string;
  category: string;
  icon: string;
  color: string;
  monthlyContributionTarget: string;
  progressPercent: number;
  isDemo: boolean;
  createdAt: string;
}

export interface GoalContribution {
  id: string;
  userId: string;
  goalId: string;
  accountId: string | null;
  transactionId: string | null;
  amount: string;
  contributedAt: string;
  note: string | null;
}

export interface GoalContributionResult {
  contribution: GoalContribution;
  goal: SavingsGoal;
  accountBalance: string;
  transaction: Transaction;
}

export interface ActionPlanStep {
  id: string;
  planId: string;
  stepOrder: number;
  title: string;
  description: string;
  estimatedSaving: string;
  category: TransactionCategory | 'General';
  status: 'pending' | 'approved' | 'executed' | 'dismissed';
  actionType:
    | 'freeze_subscription'
    | 'set_budget_cap'
    | 'auto_transfer'
    | 'negotiate_bill'
    | 'swap_expense';
  impactBadge: 'High' | 'Medium' | 'Quick Win';
  executedAt: string | null;
}

export interface ActionPlan {
  id: string;
  userId: string;
  goalTitle: string;
  targetSavings: string;
  timeframe: string;
  summary: string;
  status: 'active' | 'completed' | 'in_progress';
  isDemo: boolean;
  createdAt: string;
  steps: ActionPlanStep[];
}

export interface ActionPlanStepExecutionResponse {
  planId: string;
  planStatus: 'active' | 'completed' | 'in_progress';
  step: ActionPlanStep;
  executionMode: 'manual_action_required' | 'advisory_recorded';
  manualActionRequired: boolean;
  message: string;
  estimatedSaving: string;
  realizedSaving: string;
}

export interface AlertNotification {
  id: string;
  userId: string;
  title: string;
  message: string;
  type: 'warning' | 'alert' | 'tip' | 'info';
  isRead: boolean;
  actionLabel: string | null;
  actionPlanId: string | null;
  isDemo: boolean;
  createdAt: string;
}

export interface CategoryBreakdownItem {
  category: string;
  amount: string;
  percentage: number;
  transactionCount: number;
}

export interface CashflowPoint {
  month: string;
  monthLabel: string;
  income: string;
  expense: string;
  savings: string;
}

export interface DashboardSummary {
  totalBalance: string;
  monthlyIncome: string;
  monthlyExpenses: string;
  monthlySavings: string;
  savingsRate: number;
  emergencyReserveDays: number;
  periodMonth: string;
  spendingCategories: CategoryBreakdownItem[];
  cashflowHistory: CashflowPoint[];
  recentTransactions: Transaction[];
  savingsGoals: SavingsGoal[];
  activeActionPlans: ActionPlan[];
  anomalyCount: number;
  accountCount: number;
}

export interface ChatMessage {
  id: string;
  sender: 'user' | 'copilot';
  text: string;
  timestamp: string;
  suggestedPrompts?: string[];
  actionPlanTrigger?: ActionPlan;
  dataCard?: {
    type: 'breakdown' | 'anomaly' | 'projection';
    title: string;
    details: Array<{ label: string; value: string }>;
  };
}

export type CopilotDataCardType =
  | 'breakdown'
  | 'anomaly'
  | 'projection'
  | 'income_vs_expenses'
  | 'savings_rate'
  | 'spending_categories'
  | 'goal_progress'
  | 'emergency_reserves'
  | 'savings_opportunities';

export interface CopilotDataCardDetail {
  label: string;
  value: string;
}

export interface CopilotDataCard {
  type: CopilotDataCardType;
  title: string;
  details: CopilotDataCardDetail[];
}

export interface CopilotSession {
  id: string;
  userId: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  messageCount: number;
  lastMessagePreview: string | null;
}

export interface CopilotMessage {
  id: string;
  messageId: string;
  sessionId: string;
  userId: string;
  sender: 'user' | 'copilot';
  role: 'user' | 'assistant';
  content: string;
  dataCard: CopilotDataCard | null;
  dataCards: CopilotDataCard[];
  insights: string[];
  recommendations: string[];
  disclaimers: string[];
  suggestedPrompts: string[] | null;
  suggestedQuestions: string[];
  actionPlanId: string | null;
  createdAt: string;
}

export interface CopilotSessionDetail extends CopilotSession {
  messages: CopilotMessage[];
}

export interface CopilotSendMessageResponse {
  messageId: string;
  sessionId: string;
  role: 'assistant';
  content: string;
  dataCards: CopilotDataCard[];
  insights: string[];
  recommendations: string[];
  disclaimers: string[];
  suggestedQuestions: string[];
  createdAt: string;
  userMessage: CopilotMessage;
  assistantMessage: CopilotMessage;
  idempotentReplay: boolean;
}

export type AgentRunStatus =
  | 'running'
  | 'awaiting_approval'
  | 'completed'
  | 'rejected'
  | 'cancelled'
  | 'failed'
  | 'insufficient_data';

export interface AgentProposedStep {
  id?: string;
  stepOrder: number;
  title: string;
  description: string;
  estimatedSaving: string;
  category: TransactionCategory | 'General';
  actionType: ActionPlanStep['actionType'];
  impactBadge: ActionPlanStep['impactBadge'];
  status?: ActionPlanStep['status'];
  executionMode?: 'manual_action_required' | 'advisory_recorded';
  manualActionRequired?: boolean;
  manualInstructions?: string | null;
}

export interface AgentProposedPlan {
  planId?: string;
  planVersion?: number;
  goalTitle: string;
  objective?: string;
  timeframe: string;
  summary: string;
  identifiedProblems?: string[];
  expectedImpact?: string;
  targetSavings: string;
  steps: AgentProposedStep[];
}

export interface AgentRiskAssessment {
  riskLevel: 'low' | 'medium' | 'high';
  reasons: string[];
  requiresApproval: boolean;
  externalManualStepsCount?: number;
  policyViolations?: string[];
}

export interface AgentRun {
  id: string;
  userId: string;
  threadId: string;
  objective: string;
  status: AgentRunStatus;
  currentNode: string;
  planVersion: number;
  revisionCount: number;
  actionPlanId: string | null;
  actionPlan: ActionPlan | null;
  proposedPlan: AgentProposedPlan | null;
  riskAssessment: AgentRiskAssessment | null;
  interruptionPayload: Record<string, unknown> | null;
  executionResults: Array<Record<string, unknown>> | null;
  stateSnapshot: {
    currentNode?: string;
    nodeHistory?: string[];
    analysis?: Record<string, unknown>;
    policyViolations?: string[];
    validationErrors?: string[];
    insufficientData?: boolean;
    insufficientReason?: string | null;
    finalSummary?: string | null;
  } | null;
  errorCode: string | null;
  errorMessage: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface AgentCreatePayload {
  objective: string;
  idempotencyKey?: string;
}

export interface AgentApprovePayload {
  approvedStepIds?: string[];
  rejectedStepIds?: string[];
  planVersion?: number;
  idempotencyKey?: string;
}

export interface AgentRejectPayload {
  reason?: string;
  planVersion?: number;
}

export interface AgentRevisePayload {
  feedback: string;
  planVersion?: number;
}

export interface AgentCancelPayload {
  reason?: string;
}

export interface AnomalyPredictionItem {
  transactionId: string;
  title: string;
  category: string;
  amount: string;
  occurredOn: string;
  anomalyScore: number;
  severity: 'low' | 'medium' | 'high';
  explanation: string;
  detectionMethod: 'isolation_forest' | 'rule_based_fallback';
  isFraudConfirmed: boolean;
}

export interface AnomalyDetectionResponse {
  detectionMethod: 'isolation_forest' | 'rule_based_fallback' | 'insufficient_data';
  modelVersion: string;
  sufficientData: boolean;
  minimumTransactionsRequired: number;
  analyzedTransactionCount: number;
  anomalies: AnomalyPredictionItem[];
  disclaimer: string;
}

export interface ExpenseForecastPoint {
  month: string;
  monthLabel: string;
  predictedExpense: string;
  predictedIncome: string;
  predictedCashflow: string;
  potentialSavings: string;
  lowerBound: string | null;
  upperBound: string | null;
}

export interface CategoryForecastItem {
  category: string;
  currentMonthlyAverage: string;
  predictedNextMonth: string;
  trendDirection: 'up' | 'down' | 'stable';
}

export interface ForecastEvaluationMetrics {
  modelName: string;
  baselineName: string;
  mae: string;
  rmse: string;
  mape: number | null;
  baselineMae: string;
  baselineRmse: string;
  testMonthsEvaluated: number;
  beatsBaseline: boolean;
}

export interface ExpenseForecastResponse {
  method:
    | 'linear_regression_with_seasonal_baseline'
    | 'statistical_average_fallback'
    | 'insufficient_data';
  sufficientData: boolean;
  minimumMonthsRequired: number;
  historyMonthsAvailable: number;
  nextMonthExpense: string;
  upcomingThreeMonthTotal: string;
  monthlyPoints: ExpenseForecastPoint[];
  categoryForecasts: CategoryForecastItem[];
  evaluation: ForecastEvaluationMetrics | null;
  modelVersion: string;
  disclaimer: string;
}

export interface RecurringExpenseItem {
  normalizedDescription: string;
  category: string;
  recurringAmount: string;
  frequency: 'weekly' | 'biweekly' | 'monthly' | 'quarterly';
  averageIntervalDays: number;
  occurrenceCount: number;
  lastPaidOn: string;
  estimatedNextPaymentDate: string;
  confidence: number;
}

export interface RecurringExpensesResponse {
  items: RecurringExpenseItem[];
  estimatedMonthlyCommitments: string;
  detectionMethod: string;
  disclaimer: string;
}

export interface SpendingClusterSummary {
  clusterId: number;
  label: string;
  patternType: string;
  transactionCount: number;
  totalAmount: string;
  averageAmount: string;
  sharePercent: number;
  topCategories: string[];
}

export interface SpendingPatternsResponse {
  method: 'kmeans_clustering' | 'descriptive_statistics_fallback' | 'insufficient_data';
  sufficientData: boolean;
  clusterCount: number;
  silhouetteScore: number | null;
  clusters: SpendingClusterSummary[];
  insights: string[];
}

export interface CategoryBudgetRecommendation {
  category: string;
  currentMonthlySpend: string;
  recommendedBudget: string;
  potentialReduction: string;
  utilizationPercent: number;
  isEssential: boolean;
}

export interface BudgetRecommendationsResponse {
  monthlyIncome: string;
  forecastedExpenses: string;
  essentialSpending: string;
  discretionarySpending: string;
  recurringCommitments: string;
  totalRecommendedBudget: string;
  totalEstimatedSavings: string;
  recommendations: CategoryBudgetRecommendation[];
  disclaimer: string;
}

export interface GoalScenario {
  name: string;
  monthlyContribution: string;
  estimatedCompletionDate: string | null;
  monthsToComplete: number | null;
}

export interface GoalProjectionItem {
  goalId: string;
  goalName: string;
  currentAmount: string;
  targetAmount: string;
  remainingAmount: string;
  deadline: string;
  requiredMonthlyContribution: string;
  currentMonthlyContribution: string;
  expectedShortfall: string;
  estimatedCompletionDate: string | null;
  onTrack: boolean;
  scenarios: GoalScenario[];
  projectionNote: string;
}

export interface GoalProjectionsResponse {
  availableMonthlySavings: string;
  projections: GoalProjectionItem[];
  disclaimer: string;
}

export interface HealthScoreFactor {
  key: string;
  name: string;
  weightPercent: number;
  score: number;
  weightedContribution: number;
  available: boolean;
  explanation: string;
}

export interface FinancialHealthResponse {
  overallScore: number;
  statusLabel: 'Strong' | 'Healthy' | 'Fair' | 'Needs Attention' | 'Insufficient Data';
  factors: HealthScoreFactor[];
  disclaimer: string;
}

export interface ModelArtifactMetadata {
  modelName: string;
  modelVersion: string;
  trainedAt: string | null;
  sampleCount: number;
  cacheHit: boolean;
  invalidated: boolean;
  sufficientData: boolean;
  evaluationMetrics: Record<string, unknown>;
}

export interface RetrainAnalyticsResponse {
  retrainedAt: string;
  dataFingerprint: string;
  models: ModelArtifactMetadata[];
}

export interface AnalyticsOverview {
  anomalies: AnomalyDetectionResponse;
  expenseForecast: ExpenseForecastResponse;
  recurringExpenses: RecurringExpensesResponse;
  spendingPatterns: SpendingPatternsResponse;
  budgetRecommendations: BudgetRecommendationsResponse;
  goalProjections: GoalProjectionsResponse;
  financialHealth: FinancialHealthResponse;
  models: ModelArtifactMetadata[];
}

/** Parse backend Decimal JSON string safely for display or charting only. */
export const toDecimalNumber = (value: string | number | null | undefined): number => {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : 0;
  }
  if (typeof value === 'string') {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  return 0;
};

/** Format backend Decimal JSON string into INR display string without floating-point arithmetic. */
export const formatInr = (value: string | number | null | undefined): string => {
  const num = toDecimalNumber(value);
  return num.toLocaleString('en-IN', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });
};
