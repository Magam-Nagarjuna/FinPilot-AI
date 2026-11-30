import { apiRequest } from './client';
import type { ActionPlan, ActionPlanStepExecutionResponse } from '../types';

export const actionPlansApi = {
  list: (signal?: AbortSignal) =>
    apiRequest<ActionPlan[]>('/action-plans', { method: 'GET', signal }),

  getById: (id: string, signal?: AbortSignal) =>
    apiRequest<ActionPlan>(`/action-plans/${id}`, { method: 'GET', signal }),

  executeStep: (planId: string, stepId: string, signal?: AbortSignal) =>
    apiRequest<ActionPlanStepExecutionResponse>(
      `/action-plans/${planId}/steps/${stepId}/execute`,
      {
        method: 'POST',
        signal,
      }
    ),

  dismissStep: (planId: string, stepId: string, signal?: AbortSignal) =>
    apiRequest<ActionPlan>(`/action-plans/${planId}/steps/${stepId}/dismiss`, {
      method: 'POST',
      signal,
    }),
};
