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
      // If local session is not found, check if Neon Auth has an active session (e.g. from Google OAuth)
      try {
        const neonSession = await neonAuth.getSession();
        if (neonSession?.data?.user) {
          const nu = neonSession.data.user;
          const neonToken = neonSession.data.session?.token || neonSession.data.session?.id || null;
          // Synchronize with local backend to create/retrieve user & issue docsage_session cookie
          try {
            const syncRes = await api.auth.oauthSync({
              email: nu.email,
              name: nu.name || nu.email.split('@')[0],
              avatar_url: nu.image || null,
              neon_token: neonToken,
            });
            if (syncRes?.user) {
              const mergedUser = {
                ...syncRes.user,
                profile: {
                  ...syncRes.user.profile,
                  avatar_url: syncRes.user.profile?.avatar_url || nu.image || null,
                },
              };
              setUser(mergedUser);
              setAuthError(null);
              return;
            }
          } catch (syncErr) {
            console.warn('OAuth sync notice:', syncErr);
          }

          // If sync was unavailable or offline, set user representation gracefully
          setUser({
            id: nu.id,
            email: nu.email,
            email_verified: nu.emailVerified ?? true,
            created_at: nu.createdAt,
            profile: {
              display_name: nu.name || nu.email.split('@')[0],
              avatar_url: nu.image || null,
            },
          });
          setAuthError(null);
          return;
        }
      } catch (nErr) {
        // Ignore Neon Auth session check error in offline/local dev
      }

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

  const signInWithGoogle = async () => {
    setLoading(true);
    setAuthError(null);
    try {
      const callbackURL = `${window.location.origin}/dashboard`;
      await neonAuth.signIn.social({
        provider: 'google',
        callbackURL,
      });
    } catch (err) {
      setAuthError(err.message || 'Failed to initiate Google sign-in.');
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
    }
    try {
      await neonAuth.signOut();
    } catch (err) {
      console.warn('Neon signOut notice:', err);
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
        signInWithGoogle,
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
