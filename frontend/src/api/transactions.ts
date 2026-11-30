import { apiRequest } from './client';
import type { Transaction, TransactionCategory, TransactionListResponse } from '../types';

export interface ListTransactionsParams {
  search?: string;
  category?: TransactionCategory;
  accountId?: string;
  type?: 'income' | 'expense';
  isAnomaly?: boolean;
  startDate?: string;
  endDate?: string;
  sortBy?: 'occurred_on' | 'amount' | 'created_at';
  sortOrder?: 'asc' | 'desc';
  limit?: number;
  offset?: number;
}

export interface CreateTransactionPayload {
  accountId: string;
  title: string;
  category: TransactionCategory;
  amount: string | number;
  type: 'income' | 'expense';
  occurredOn: string;
  status?: 'completed' | 'pending' | 'flagged';
}

export interface UpdateTransactionPayload {
  accountId?: string;
  title?: string;
  category?: TransactionCategory;
  amount?: string | number;
  type?: 'income' | 'expense';
  occurredOn?: string;
  status?: 'completed' | 'pending' | 'flagged';
}

const buildQuery = (params: ListTransactionsParams): string => {
  const sp = new URLSearchParams();
  if (params.search) sp.set('search', params.search);
  if (params.category) sp.set('category', params.category);
  if (params.accountId) sp.set('account_id', params.accountId);
  if (params.type) sp.set('type', params.type);
  if (params.isAnomaly !== undefined) sp.set('is_anomaly', String(params.isAnomaly));
  if (params.startDate) sp.set('start_date', params.startDate);
  if (params.endDate) sp.set('end_date', params.endDate);
  if (params.sortBy) sp.set('sort_by', params.sortBy);
  if (params.sortOrder) sp.set('sort_order', params.sortOrder);
  if (params.limit !== undefined) sp.set('limit', String(params.limit));
  if (params.offset !== undefined) sp.set('offset', String(params.offset));
  const qs = sp.toString();
  return qs ? `?${qs}` : '';
};

export const transactionsApi = {
  list: (params: ListTransactionsParams = {}, signal?: AbortSignal) =>
    apiRequest<TransactionListResponse>(`/transactions${buildQuery(params)}`, {
      method: 'GET',
      signal,
    }),

  getById: (id: string, signal?: AbortSignal) =>
    apiRequest<Transaction>(`/transactions/${id}`, { method: 'GET', signal }),

  create: (payload: CreateTransactionPayload, signal?: AbortSignal) =>
    apiRequest<Transaction>('/transactions', { method: 'POST', body: payload, signal }),

  update: (id: string, payload: UpdateTransactionPayload, signal?: AbortSignal) =>
    apiRequest<Transaction>(`/transactions/${id}`, { method: 'PATCH', body: payload, signal }),

  delete: (id: string, signal?: AbortSignal) =>
    apiRequest<void>(`/transactions/${id}`, { method: 'DELETE', signal }),
};
