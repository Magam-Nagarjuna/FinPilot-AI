import type {
  CopilotMessage,
  CopilotSendMessageResponse,
  CopilotSession,
  CopilotSessionDetail,
} from '../types';
import { apiRequest } from './client';

export interface SendCopilotMessagePayload {
  content: string;
  idempotencyKey?: string;
}

export const copilotApi = {
  listSessions: (signal?: AbortSignal) =>
    apiRequest<CopilotSession[]>('/copilot/sessions', { signal }),

  createSession: (title = 'Financial Copilot', signal?: AbortSignal) =>
    apiRequest<CopilotSession>('/copilot/sessions', {
      method: 'POST',
      body: { title },
      signal,
    }),

  getSession: (sessionId: string, signal?: AbortSignal) =>
    apiRequest<CopilotSessionDetail>(`/copilot/sessions/${sessionId}`, { signal }),

  renameSession: (sessionId: string, title: string) =>
    apiRequest<CopilotSession>(`/copilot/sessions/${sessionId}`, {
      method: 'PATCH',
      body: { title },
    }),

  deleteSession: (sessionId: string) =>
    apiRequest<void>(`/copilot/sessions/${sessionId}`, {
      method: 'DELETE',
    }),

  listMessages: (sessionId: string, signal?: AbortSignal) =>
    apiRequest<CopilotMessage[]>(`/copilot/sessions/${sessionId}/messages`, { signal }),

  sendMessage: (
    sessionId: string,
    payload: SendCopilotMessagePayload,
    signal?: AbortSignal
  ) =>
    apiRequest<CopilotSendMessageResponse>(`/copilot/sessions/${sessionId}/messages`, {
      method: 'POST',
      body: {
        content: payload.content,
        ...(payload.idempotencyKey ? { idempotencyKey: payload.idempotencyKey } : {}),
      },
      headers: payload.idempotencyKey
        ? { 'Idempotency-Key': payload.idempotencyKey }
        : undefined,
      idempotent: Boolean(payload.idempotencyKey),
      signal,
    }),
};
