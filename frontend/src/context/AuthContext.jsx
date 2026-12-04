import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { api } from '../api/client';
import { neonAuth } from '../api/neonAuth';

const AuthContext = createContext(null);

async function getNeonSessionSafe() {
  if (typeof neonAuth?.getSession !== 'function') return null;
  return await neonAuth.getSession();
}

async function signOutNeonSafe() {
  if (typeof neonAuth?.signOut !== 'function') return;
  await neonAuth.signOut();
}

async function addProviderAvatar(user) {
  if (!user || user.profile?.avatar_url) return user;

  try {
    const session = await getNeonSessionSafe();
    const image = session?.data?.user?.image;
    if (typeof image !== 'string') return user;

    const imageUrl = new URL(image);
    if (imageUrl.protocol !== 'https:') return user;

    return {
      ...user,
      profile: {
        ...user.profile,
        avatar_url: imageUrl.href,
      },
    };
  } catch {
    console.warn('Unable to load the profile photo from Neon Auth.');
    return user;
  }
}

function normalizeNeonError(err, fallbackMessage) {
  const rawCode = err?.error?.code || err?.code || '';
  const msg = err?.error?.message || err?.message || fallbackMessage;
  const status = err?.error?.status || err?.status;
  const isUnverified =
    rawCode === 'EMAIL_NOT_VERIFIED' ||
    rawCode === 'email_not_confirmed' ||
    (status === 403 && /verif|confirm/i.test(msg));
  const isNetworkError =
    err?.name === 'TypeError' ||
    /failed to fetch|load failed|networkerror/i.test(String(msg));

  const friendlyMsg = isUnverified
    ? 'Verify your email address before logging in. Request a new verification code if needed.'
    : isNetworkError
      ? 'Unable to reach the authentication server — if Render was waking up from sleep, wait 30 seconds and try again.'
      : msg;

  const normalized = new Error(friendlyMsg);
  normalized.code = isUnverified
    ? 'EMAIL_NOT_VERIFIED'
    : isNetworkError
      ? 'NETWORK_ERROR'
      : rawCode || 'AUTH_ERROR';
  normalized.status = status;
  return normalized;
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState(null);

  const syncNeonSession = useCallback(async (sessionPayload) => {
    let nu = sessionPayload?.user || null;
    let neonToken =
      sessionPayload?.token ||
      sessionPayload?.session?.token ||
      sessionPayload?.session?.id ||
      null;

    if (!nu) {
      const neonSession = await getNeonSessionSafe();
      nu = neonSession?.data?.user || null;
      neonToken =
        neonSession?.data?.session?.token ||
        neonSession?.data?.session?.id ||
        null;
    }

    if (!nu?.email) {
      throw new Error('Could not establish an authenticated Neon Auth session.');
    }

    const syncRes = await api.auth.oauthSync({
      email: nu.email,
      name: nu.name || nu.email.split('@')[0],
      avatar_url: nu.image || null,
      neon_token: neonToken,
    });

    if (!syncRes?.user) {
      throw new Error('Failed to synchronize session with backend.');
    }

    const mergedUser = {
      ...syncRes.user,
      profile: {
        ...syncRes.user.profile,
        avatar_url: syncRes.user.profile?.avatar_url || nu.image || null,
      },
    };
    setUser(mergedUser);
    setAuthError(null);
    return mergedUser;
  }, []);

  const fetchCurrentUser = useCallback(async () => {
    try {
      const data = await api.auth.getMe();
      setUser(await addProviderAvatar(data.user));
      setAuthError(null);
    } catch (err) {
      // If local session is not found, check if Neon Auth has an active session
      try {
        const neonSession = await getNeonSessionSafe();
        if (neonSession?.data?.user) {
          await syncNeonSession(neonSession.data);
          return;
        }
      } catch (syncErr) {
        console.warn('Neon Auth session sync notice:', syncErr);
      }

      setUser(null);
      // 401 is normal for unauthenticated guests
      if (err.status !== 401) {
        setAuthError(err.message);
      }
    } finally {
      setLoading(false);
    }
  }, [syncNeonSession]);

  useEffect(() => {
    fetchCurrentUser();
  }, [fetchCurrentUser]);

  const signup = async (email, password) => {
    setLoading(true);
    setAuthError(null);
    const cleanEmail = email.trim();
    try {
      const res = await neonAuth.signUp.email({
        email: cleanEmail,
        password,
        name: cleanEmail.split('@')[0],
        callbackURL: `${window.location.origin}/dashboard`,
      });
      if (res?.error) {
        throw res.error;
      }
      return res?.data || { status: 'verification_required', email: cleanEmail };
    } catch (err) {
      const normalized = normalizeNeonError(err, 'Signup failed. Please try again.');
      setAuthError(normalized.message);
      throw normalized;
    } finally {
      setLoading(false);
    }
  };

  const verifyEmail = async (email, code) => {
    setLoading(true);
    setAuthError(null);
    try {
      const res = await neonAuth.emailOtp.verifyEmail({
        email: email.trim(),
        otp: code.trim(),
      });
      if (res?.error) {
        throw res.error;
      }
      return await syncNeonSession(res?.data);
    } catch (err) {
      const normalized = normalizeNeonError(
        err,
        'Unable to verify your email. Request a new code and try again.'
      );
      setAuthError(normalized.message);
      throw normalized;
    } finally {
      setLoading(false);
    }
  };

  const resendVerification = async (email) => {
    setAuthError(null);
    try {
      const res = await neonAuth.emailOtp.sendVerificationOtp({
        email: email.trim(),
        type: 'email-verification',
      });
      if (res?.error) {
        throw res.error;
      }
      return {
        status: 'ok',
        message: 'If the account needs verification, a code has been sent via Neon Auth.',
      };
    } catch (err) {
      const normalized = normalizeNeonError(err, 'Unable to send a new verification code.');
      setAuthError(normalized.message);
      throw normalized;
    }
  };

  const login = async (email, password) => {
    setLoading(true);
    setAuthError(null);
    try {
      const res = await neonAuth.signIn.email({
        email: email.trim(),
        password,
      });
      if (res?.error) {
        throw res.error;
      }
      return await syncNeonSession(res?.data);
    } catch (err) {
      const normalized = normalizeNeonError(
        err,
        'Invalid email or password.'
      );
      setAuthError(normalized.message);
      throw normalized;
    } finally {
      setLoading(false);
    }
  };

  const requestPasswordReset = async (email) => {
    setAuthError(null);
    try {
      const res = await neonAuth.requestPasswordReset({
        email: email.trim(),
        redirectTo: `${window.location.origin}/reset-password`,
      });
      if (res?.error) {
        throw res.error;
      }
      return res?.data || { status: true };
    } catch (err) {
      const normalized = normalizeNeonError(err, 'Unable to process reset request.');
      setAuthError(normalized.message);
      throw normalized;
    }
  };

  const resetPassword = async (token, newPassword) => {
    setAuthError(null);
    try {
      const res = await neonAuth.resetPassword({
        newPassword,
        token: token.trim(),
      });
      if (res?.error) {
        throw res.error;
      }
      return res?.data || { status: true };
    } catch (err) {
      const normalized = normalizeNeonError(
        err,
        'Password reset failed. The link may have expired.'
      );
      setAuthError(normalized.message);
      throw normalized;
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
      const normalized = normalizeNeonError(err, 'Failed to initiate Google sign-in.');
      setAuthError(normalized.message);
      throw normalized;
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
      await signOutNeonSafe();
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
        verifyEmail,
        resendVerification,
        login,
        requestPasswordReset,
        resetPassword,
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
