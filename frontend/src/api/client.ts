import type { TokenPairResponse } from '../types';

export const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000/api/v1';

const resolveApiBaseUrl = (): string => {
  const viteUrl =
    typeof import.meta !== 'undefined' && import.meta.env
      ? (import.meta.env.VITE_API_BASE_URL as string | undefined)
      : undefined;
  const globalProcess = (
    globalThis as { process?: { env?: Record<string, string | undefined> } }
  ).process;
  const nodeUrl = globalProcess?.env?.VITE_API_BASE_URL;
  const raw = (viteUrl || nodeUrl || DEFAULT_API_BASE_URL).trim();
  return raw.replace(/\/+$/, '');
};

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: unknown;

  constructor(message: string, status: number, code = 'api_error', details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  skipAuth?: boolean;
  /** Only safe methods (GET/HEAD) or explicitly idempotent mutations retry once after 401 refresh. */
  idempotent?: boolean;
  _retried?: boolean;
}

type FetchLike = typeof fetch;

let customFetchImpl: FetchLike | null = null;
let accessToken: string | null = null;
let accessTokenExpiresAtMs: number | null = null;
let refreshPromise: Promise<string | null> | null = null;
const authClearedListeners = new Set<() => void>();

const getFetch = (): FetchLike => customFetchImpl ?? fetch;

export const setFetchImplForTests = (fn: FetchLike | null): void => {
  customFetchImpl = fn;
};

export const getAccessToken = (): string | null => accessToken;

export const setAccessToken = (token: string | null, expiresInSeconds?: number): void => {
  accessToken = token;
  accessTokenExpiresAtMs =
    token && expiresInSeconds && Number.isFinite(expiresInSeconds)
      ? Date.now() + expiresInSeconds * 1000
      : null;
};

export const clearAuthTokens = (notify = false): void => {
  accessToken = null;
  accessTokenExpiresAtMs = null;
  if (notify) {
    authClearedListeners.forEach((cb) => cb());
  }
};

export const subscribeAuthCleared = (listener: () => void): (() => void) => {
  authClearedListeners.add(listener);
  return () => {
    authClearedListeners.delete(listener);
  };
};

export const resetClientStateForTests = (): void => {
  accessToken = null;
  accessTokenExpiresAtMs = null;
  refreshPromise = null;
  authClearedListeners.clear();
  customFetchImpl = null;
};

const parseErrorResponse = async (res: Response): Promise<ApiError> => {
  try {
    const json = (await res.json()) as {
      error?: { code?: string; message?: string; details?: unknown };
      detail?: string;
    };
    if (json?.error) {
      return new ApiError(
        json.error.message || `Request failed (${res.status})`,
        res.status,
        json.error.code || 'api_error',
        json.error.details
      );
    }
    if (typeof json?.detail === 'string') {
      return new ApiError(json.detail, res.status, 'http_error');
    }
  } catch {
    // Response had no JSON body
  }
  return new ApiError(res.statusText || `Request failed (${res.status})`, res.status, 'http_error');
};

/**
 * Single-flight refresh call using the HttpOnly refresh cookie.
 * Concurrent callers share the exact same in-flight promise to avoid token reuse collisions.
 */
export const refreshAccessToken = async (): Promise<string | null> => {
  if (refreshPromise) {
    return refreshPromise;
  }

  refreshPromise = (async () => {
    try {
      const res = await getFetch()(`${resolveApiBaseUrl()}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          'X-Requested-With': 'XMLHttpRequest',
        },
      });

      if (!res.ok) {
        clearAuthTokens(true);
        return null;
      }

      const data = (await res.json()) as TokenPairResponse;
      setAccessToken(data.accessToken, data.expiresIn);
      return data.accessToken;
    } catch {
      clearAuthTokens(true);
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
};

const isRetryableAfterRefresh = (method: string, options: RequestOptions): boolean => {
  if (method === 'GET' || method === 'HEAD') {
    return true;
  }
  if (options.idempotent) {
    return true;
  }
  const headerKey = options.headers?.['Idempotency-Key'] || options.headers?.['idempotency-key'];
  return Boolean(headerKey);
};

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase() as NonNullable<RequestOptions['method']>;

  // Proactively refresh shortly before expiry so mutations succeed on the first attempt
  if (
    !options.skipAuth &&
    accessToken &&
    accessTokenExpiresAtMs !== null &&
    Date.now() >= accessTokenExpiresAtMs - 15_000
  ) {
    await refreshAccessToken();
  }

  const headers: Record<string, string> = {
    'X-Requested-With': 'XMLHttpRequest',
    ...(options.headers ?? {}),
  };

  if (options.body !== undefined && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  if (!options.skipAuth && accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  }

  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const response = await getFetch()(`${resolveApiBaseUrl()}${normalizedPath}`, {
    method,
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    credentials: 'include',
    signal: options.signal,
  });

  if (response.status === 401 && !options.skipAuth) {
    if (!options._retried && isRetryableAfterRefresh(method, options)) {
      const refreshed = await refreshAccessToken();
      if (refreshed) {
        return apiRequest<T>(path, { ...options, _retried: true });
      }
    } else if (!options._retried) {
      // Non-idempotent mutation got 401: attempt refresh only to verify/update session, never replay mutation
      await refreshAccessToken();
    }
    throw await parseErrorResponse(response);
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  if (!text) {
    return undefined as T;
  }
  return JSON.parse(text) as T;
}
