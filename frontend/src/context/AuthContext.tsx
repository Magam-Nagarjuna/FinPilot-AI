import React, { useCallback, useEffect, useState } from 'react';
import {
  ApiError,
  authApi,
  clearAuthTokens,
  refreshAccessToken,
  setAccessToken,
  subscribeAuthCleared,
} from '../api';
import type { AuthUser } from '../types';
import { AuthContext } from './auth-context';

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);

  useEffect(() => {
    const unsubscribe = subscribeAuthCleared(() => {
      setUser((prev) => {
        if (prev !== null) {
          setSessionNotice('Your session ended or expired. Please sign in again.');
        }
        return null;
      });
    });
    return unsubscribe;
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    const bootstrapSession = async () => {
      try {
        const refreshedToken = await refreshAccessToken();
        if (!active || controller.signal.aborted) return;

        if (refreshedToken) {
          const me = await authApi.getMe(controller.signal);
          if (!active || controller.signal.aborted) return;
          setUser(me);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        clearAuthTokens(false);
        if (active) setUser(null);
      } finally {
        if (active) setIsInitializing(false);
      }
    };

    void bootstrapSession();

    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  const clearSessionNotice = useCallback(() => {
    setSessionNotice(null);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    setSessionNotice(null);
    const res = await authApi.login({ email, password });
    setAccessToken(res.accessToken, res.expiresIn);
    setUser(res.user);
  }, []);

  const register = useCallback(
    async (email: string, password: string, fullName: string, planLabel?: string) => {
      setSessionNotice(null);
      const res = await authApi.register({ email, password, fullName, planLabel });
      setAccessToken(res.accessToken, res.expiresIn);
      setUser(res.user);
    },
    []
  );

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) {
        // Ignore transient logout errors after clearing local state
      }
    } finally {
      setSessionNotice(null);
      clearAuthTokens(true);
      setUser(null);
    }
  }, []);

  const updateProfile = useCallback(
    async (payload: { fullName?: string; planLabel?: string }) => {
      const updated = await authApi.updateMe(payload);
      setUser(updated);
      return updated;
    },
    []
  );

  const changePassword = useCallback(async (currentPassword: string, newPassword: string) => {
    const res = await authApi.changePassword({ currentPassword, newPassword });
    return res.message;
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: user !== null,
        isInitializing,
        sessionNotice,
        clearSessionNotice,
        login,
        register,
        logout,
        updateProfile,
        changePassword,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};
