import type {
  AgentApprovePayload,
  AgentCancelPayload,
  AgentCreatePayload,
  AgentRejectPayload,
  AgentRevisePayload,
  AgentRun,
} from '../types';
import { apiRequest } from './client';

export const agentApi = {
  startRun: (payload: AgentCreatePayload, signal?: AbortSignal) =>
    apiRequest<AgentRun>('/agent/runs', {
      method: 'POST',
      body: {
        objective: payload.objective,
        ...(payload.idempotencyKey ? { idempotencyKey: payload.idempotencyKey } : {}),
      },
      headers: payload.idempotencyKey
        ? { 'Idempotency-Key': payload.idempotencyKey }
        : undefined,
      idempotent: Boolean(payload.idempotencyKey),
      signal,
    }),

  listRuns: (signal?: AbortSignal) =>
    apiRequest<AgentRun[]>('/agent/runs', { method: 'GET', signal }),

  getRun: (runId: string, signal?: AbortSignal) =>
    apiRequest<AgentRun>(`/agent/runs/${runId}`, { method: 'GET', signal }),

  approveRun: (runId: string, payload: AgentApprovePayload) =>
    apiRequest<AgentRun>(`/agent/runs/${runId}/approve`, {
      method: 'POST',
      body: {
        ...(payload.approvedStepIds ? { approvedStepIds: payload.approvedStepIds } : {}),
        ...(payload.rejectedStepIds ? { rejectedStepIds: payload.rejectedStepIds } : {}),
        ...(payload.planVersion !== undefined ? { planVersion: payload.planVersion } : {}),
        ...(payload.idempotencyKey ? { idempotencyKey: payload.idempotencyKey } : {}),
      },
      headers: payload.idempotencyKey
        ? { 'Idempotency-Key': payload.idempotencyKey }
        : undefined,
      idempotent: Boolean(payload.idempotencyKey),
    }),

  rejectRun: (runId: string, payload: AgentRejectPayload) =>
    apiRequest<AgentRun>(`/agent/runs/${runId}/reject`, {
      method: 'POST',
      body: payload,
    }),

  reviseRun: (runId: string, payload: AgentRevisePayload) =>
    apiRequest<AgentRun>(`/agent/runs/${runId}/revise`, {
      method: 'POST',
      body: payload,
    }),

  cancelRun: (runId: string, payload: AgentCancelPayload = {}) =>
    apiRequest<AgentRun>(`/agent/runs/${runId}/cancel`, {
      method: 'POST',
      body: payload,
    }),
};
