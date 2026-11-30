import { apiRequest } from './client';
import type { AccountCategory, FinancialAccount } from '../types';

export interface CreateAccountPayload {
  name: string;
  accountType: AccountCategory;
  currency?: string;
  currentBalance: string | number;
}

export interface UpdateAccountPayload {
  name?: string;
  accountType?: AccountCategory;
}

export const accountsApi = {
  list: (signal?: AbortSignal) =>
    apiRequest<FinancialAccount[]>('/accounts', { method: 'GET', signal }),

  getById: (id: string, signal?: AbortSignal) =>
    apiRequest<FinancialAccount>(`/accounts/${id}`, { method: 'GET', signal }),

  create: (payload: CreateAccountPayload, signal?: AbortSignal) =>
    apiRequest<FinancialAccount>('/accounts', { method: 'POST', body: payload, signal }),

  update: (id: string, payload: UpdateAccountPayload, signal?: AbortSignal) =>
    apiRequest<FinancialAccount>(`/accounts/${id}`, { method: 'PATCH', body: payload, signal }),

  delete: (id: string, signal?: AbortSignal) =>
    apiRequest<void>(`/accounts/${id}`, { method: 'DELETE', signal }),
};
