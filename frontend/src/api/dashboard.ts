import { apiRequest } from './client';
import type { CashflowPoint, CategoryBreakdownItem, DashboardSummary } from '../types';

export const dashboardApi = {
  getSummary: (month?: string, signal?: AbortSignal) => {
    const qs = month ? `?month=${encodeURIComponent(month)}` : '';
    return apiRequest<DashboardSummary>(`/dashboard/summary${qs}`, { method: 'GET', signal });
  },

  getCashflow: (months = 6, month?: string, signal?: AbortSignal) => {
    const sp = new URLSearchParams({ months: String(months) });
    if (month) sp.set('month', month);
    return apiRequest<CashflowPoint[]>(`/dashboard/cashflow?${sp.toString()}`, {
      method: 'GET',
      signal,
    });
  },

  getCategories: (month?: string, signal?: AbortSignal) => {
    const qs = month ? `?month=${encodeURIComponent(month)}` : '';
    return apiRequest<CategoryBreakdownItem[]>(`/dashboard/categories${qs}`, {
      method: 'GET',
      signal,
    });
  },
};
