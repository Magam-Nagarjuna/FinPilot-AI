import { apiRequest } from './client';
import type { AlertNotification } from '../types';

export const alertsApi = {
  list: (unreadOnly = false, signal?: AbortSignal) =>
    apiRequest<AlertNotification[]>(`/alerts?unread_only=${unreadOnly}`, {
      method: 'GET',
      signal,
    }),

  getUnreadCount: (signal?: AbortSignal) =>
    apiRequest<{ unreadCount: number }>('/alerts/unread-count', {
      method: 'GET',
      signal,
    }),

  markRead: (alertId: string, signal?: AbortSignal) =>
    apiRequest<AlertNotification>(`/alerts/${alertId}/read`, {
      method: 'PATCH',
      idempotent: true,
      signal,
    }),

  markAllRead: (signal?: AbortSignal) =>
    apiRequest<{ markedCount: number }>('/alerts/read-all', {
      method: 'POST',
      idempotent: true,
      signal,
    }),
};
