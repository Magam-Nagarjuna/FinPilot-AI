import type {
  AnalyticsOverview,
  AnomalyDetectionResponse,
  BudgetRecommendationsResponse,
  ExpenseForecastResponse,
  FinancialHealthResponse,
  GoalProjectionsResponse,
  RecurringExpensesResponse,
  RetrainAnalyticsResponse,
  SpendingPatternsResponse,
} from '../types';
import { apiRequest } from './client';

export const analyticsApi = {
  getOverview: (syncAlerts = false, signal?: AbortSignal) =>
    apiRequest<AnalyticsOverview>(
      `/analytics/overview?sync_alerts=${syncAlerts ? 'true' : 'false'}`,
      { method: 'GET', signal }
    ),

  getAnomalies: (syncAlerts = false, signal?: AbortSignal) =>
    apiRequest<AnomalyDetectionResponse>(
      `/analytics/anomalies?sync_alerts=${syncAlerts ? 'true' : 'false'}`,
      { method: 'GET', signal }
    ),

  getExpenseForecast: (months = 3, signal?: AbortSignal) =>
    apiRequest<ExpenseForecastResponse>(`/analytics/expense-forecast?months=${months}`, {
      method: 'GET',
      signal,
    }),

  getRecurringExpenses: (signal?: AbortSignal) =>
    apiRequest<RecurringExpensesResponse>('/analytics/recurring-expenses', {
      method: 'GET',
      signal,
    }),

  getSpendingPatterns: (signal?: AbortSignal) =>
    apiRequest<SpendingPatternsResponse>('/analytics/spending-patterns', {
      method: 'GET',
      signal,
    }),

  getBudgetRecommendations: (signal?: AbortSignal) =>
    apiRequest<BudgetRecommendationsResponse>('/analytics/budget-recommendations', {
      method: 'GET',
      signal,
    }),

  getGoalProjections: (signal?: AbortSignal) =>
    apiRequest<GoalProjectionsResponse>('/analytics/goal-projections', {
      method: 'GET',
      signal,
    }),

  getFinancialHealth: (signal?: AbortSignal) =>
    apiRequest<FinancialHealthResponse>('/analytics/financial-health', {
      method: 'GET',
      signal,
    }),

  retrain: () =>
    apiRequest<RetrainAnalyticsResponse>('/analytics/retrain', {
      method: 'POST',
      idempotent: true,
    }),
};
