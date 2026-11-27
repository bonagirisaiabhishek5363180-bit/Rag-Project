import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { api } from '../api/client';
import { neonAuth } from '../api/neonAuth';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState(null);

  const fetchCurrentUser = useCallback(async () => {
    try {
      const data = await api.auth.getMe();
      setUser(data.user);
      setAuthError(null);
    } catch (err) {
      setUser(null);
      // 401 is normal for unauthenticated guests
      if (err.status !== 401) {
        setAuthError(err.message);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchCurrentUser();
  }, [fetchCurrentUser]);

  const signup = async (email, password) => {
    setLoading(true);
    setAuthError(null);
    try {
      // Register with Neon Managed Better Auth SDK
      try {
        await neonAuth.signUp.email({
          email,
          password,
          name: email.split('@')[0],
        });
      } catch (neonErr) {
        // Log info without failing local flow if offline
        console.info('Neon Managed Auth note:', neonErr);
      }

      const res = await api.auth.signup({ email, password });
      setUser(res.user);
      return res.user;
    } catch (err) {
      setAuthError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  };

  const login = async (email, password) => {
    setLoading(true);
    setAuthError(null);
    try {
      const res = await api.auth.login({ email, password });
      setUser(res.user);
      return res.user;
    } catch (err) {
      setAuthError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  };

  const logout = async () => {
    try {
      await api.auth.logout();
    } catch (err) {
      console.warn('Logout network error:', err);
    } finally {
      setUser(null);
    }
  };

  const refreshProfile = async () => {
    try {
      const res = await api.profile.get();
      setUser((prev) => (prev ? { ...prev, profile: res.profile } : null));
      return res.profile;
    } catch (err) {
      console.error('Failed to refresh profile:', err);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        authError,
        signup,
        login,
        logout,
        refreshProfile,
        setUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
