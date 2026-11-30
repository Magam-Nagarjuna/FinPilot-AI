import { apiRequest } from './client';
import type { AuthResponse, AuthUser, TokenPairResponse } from '../types';

export interface RegisterPayload {
  email: string;
  password: string;
  fullName: string;
  planLabel?: string;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface UpdateProfilePayload {
  fullName?: string;
  planLabel?: string;
}

export interface ChangePasswordPayload {
  currentPassword: string;
  newPassword: string;
}

export const authApi = {
  register: (payload: RegisterPayload, signal?: AbortSignal) =>
    apiRequest<AuthResponse>('/auth/register', {
      method: 'POST',
      body: payload,
      skipAuth: true,
      signal,
    }),

  login: (payload: LoginPayload, signal?: AbortSignal) =>
    apiRequest<AuthResponse>('/auth/login', {
      method: 'POST',
      body: payload,
      skipAuth: true,
      signal,
    }),

  refresh: (signal?: AbortSignal) =>
    apiRequest<TokenPairResponse>('/auth/refresh', {
      method: 'POST',
      skipAuth: true,
      signal,
    }),

  logout: (signal?: AbortSignal) =>
    apiRequest<{ message: string }>('/auth/logout', {
      method: 'POST',
      idempotent: true,
      signal,
    }),

  getMe: (signal?: AbortSignal) =>
    apiRequest<AuthUser>('/auth/me', {
      method: 'GET',
      signal,
    }),

  updateMe: (payload: UpdateProfilePayload, signal?: AbortSignal) =>
    apiRequest<AuthUser>('/auth/me', {
      method: 'PATCH',
      body: payload,
      signal,
    }),

  changePassword: (payload: ChangePasswordPayload, signal?: AbortSignal) =>
    apiRequest<{ message: string }>('/auth/change-password', {
      method: 'POST',
      body: payload,
      signal,
    }),
};
