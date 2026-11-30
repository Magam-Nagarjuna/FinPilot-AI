import { apiRequest } from './client';
import type { GoalContribution, GoalContributionResult, SavingsGoal } from '../types';

export interface CreateGoalPayload {
  name: string;
  targetAmount: string | number;
  deadline: string;
  category?: string;
  icon?: string;
  color?: string;
  monthlyContributionTarget?: string | number;
}

export interface UpdateGoalPayload {
  name?: string;
  targetAmount?: string | number;
  deadline?: string;
  category?: string;
  icon?: string;
  color?: string;
  monthlyContributionTarget?: string | number;
}

export interface ContributeGoalPayload {
  accountId: string;
  amount: string | number;
  note?: string;
  idempotencyKey: string;
}

export const goalsApi = {
  list: (signal?: AbortSignal) => apiRequest<SavingsGoal[]>('/goals', { method: 'GET', signal }),

  getById: (id: string, signal?: AbortSignal) =>
    apiRequest<SavingsGoal>(`/goals/${id}`, { method: 'GET', signal }),

  create: (payload: CreateGoalPayload, signal?: AbortSignal) =>
    apiRequest<SavingsGoal>('/goals', { method: 'POST', body: payload, signal }),

  update: (id: string, payload: UpdateGoalPayload, signal?: AbortSignal) =>
    apiRequest<SavingsGoal>(`/goals/${id}`, { method: 'PATCH', body: payload, signal }),

  delete: (id: string, signal?: AbortSignal) =>
    apiRequest<void>(`/goals/${id}`, { method: 'DELETE', signal }),

  contribute: (goalId: string, payload: ContributeGoalPayload, signal?: AbortSignal) =>
    apiRequest<GoalContributionResult>(`/goals/${goalId}/contribute`, {
      method: 'POST',
      body: payload,
      headers: { 'Idempotency-Key': payload.idempotencyKey },
      idempotent: true,
      signal,
    }),

  listContributions: (goalId: string, signal?: AbortSignal) =>
    apiRequest<GoalContribution[]>(`/goals/${goalId}/contributions`, { method: 'GET', signal }),
};
