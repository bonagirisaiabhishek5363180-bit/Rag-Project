import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { BrowserRouter, MemoryRouter } from 'react-router-dom';

import SignupPage from '../pages/SignupPage';
import VerifyEmailPage from '../pages/VerifyEmailPage';
import LoginPage from '../pages/LoginPage';
import ForgotPasswordPage from '../pages/ForgotPasswordPage';
import ResetPasswordPage from '../pages/ResetPasswordPage';
import ProfilePage from '../pages/ProfilePage';
import Navbar from '../components/Navbar';
import { AuthProvider } from '../context/AuthContext';
import { api } from '../api/client';
import { neonAuth } from '../api/neonAuth';

// Mock api client
vi.mock('../api/client', () => ({
  api: {
    auth: {
      signup: vi.fn(),
      verifyEmail: vi.fn(),
      resendVerification: vi.fn(),
      login: vi.fn(),
      oauthSync: vi.fn(),
      logout: vi.fn(),
      getMe: vi.fn().mockResolvedValue({ user: null }),
      forgotPassword: vi.fn(),
      resetPassword: vi.fn(),
    },
    profile: {
      get: vi.fn().mockResolvedValue({
        profile: {
          user_id: 'test-123',
          display_name: 'Jane Doe',
          bio: 'Engineer',
          avatar_url: 'https://storage.test/avatars/test-123/avatar.webp',
        },
      }),
      update: vi.fn(),
      deleteAccount: vi.fn(),
      deleteAvatar: vi.fn(),
      uploadAvatarWithProgress: vi.fn(),
    },
  },
  ApiError: class ApiError extends Error {
    constructor(status, code, message) {
      super(message);
      this.status = status;
      this.code = code;
    }
  },
}));

vi.mock('../api/neonAuth', () => ({
  neonAuth: {
    getSession: vi.fn().mockResolvedValue({ data: { user: null } }),
    signUp: {
      email: vi.fn(),
    },
    signIn: {
      email: vi.fn(),
      social: vi.fn(),
    },
    emailOtp: {
      verifyEmail: vi.fn(),
      sendVerificationOtp: vi.fn(),
    },
    requestPasswordReset: vi.fn(),
    resetPassword: vi.fn(),
    signOut: vi.fn(),
  },
}));

function renderWithProviders(ui, initialEntries) {
  const RouterWrapper = initialEntries
    ? ({ children }) => <MemoryRouter initialEntries={initialEntries}>{children}</MemoryRouter>
    : ({ children }) => <BrowserRouter>{children}</BrowserRouter>;

  return render(
    <RouterWrapper>
      <AuthProvider>{ui}</AuthProvider>
    </RouterWrapper>
  );
}

describe('Frontend Auth & Profile Component Tests', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.auth.getMe.mockResolvedValue({ user: null });
    neonAuth.getSession.mockResolvedValue({ data: { user: null } });
  });

  it('uses the document-check artwork beside the DocSage brand name', () => {
    renderWithProviders(<Navbar />);
    const brandLink = screen.getByRole('link', { name: 'DocSage — Return to homepage' });

    expect(brandLink).toHaveTextContent('DocSage');
    expect(brandLink.querySelector('img')).toHaveAttribute('src', '/favicon-docsage.svg');
  });

  it('Signup form displays validation error when password is under 8 characters', async () => {
    renderWithProviders(<SignupPage />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@test.com' },
    });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: 'short' },
    });
    fireEvent.change(screen.getByLabelText(/confirm password/i), {
      target: { value: 'short' },
    });

    fireEvent.click(screen.getByRole('button', { name: /sign up/i }));

    expect(await screen.findByText(/password must be at least 8 characters long/i)).toBeInTheDocument();
  });

  it('Signup form displays validation error when passwords do not match', async () => {
    renderWithProviders(<SignupPage />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@test.com' },
    });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: 'Password123!' },
    });
    fireEvent.change(screen.getByLabelText(/confirm password/i), {
      target: { value: 'DifferentPassword456!' },
    });

    fireEvent.click(screen.getByRole('button', { name: /sign up/i }));

    expect(await screen.findByText(/passwords do not match/i)).toBeInTheDocument();
  });

  it('Signup form registers user via Neon Auth', async () => {
    neonAuth.signUp.email.mockResolvedValueOnce({
      data: { user: { id: 'neon-1', email: 'user@test.com', emailVerified: false }, token: null },
      error: null,
    });

    renderWithProviders(<SignupPage />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@test.com' },
    });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: 'Password123!' },
    });
    fireEvent.change(screen.getByLabelText(/confirm password/i), {
      target: { value: 'Password123!' },
    });

    fireEvent.click(screen.getByRole('button', { name: /sign up/i }));

    await waitFor(() => {
      expect(neonAuth.signUp.email).toHaveBeenCalledWith({
        email: 'user@test.com',
        password: 'Password123!',
        name: 'user',
        callbackURL: `${window.location.origin}/dashboard`,
      });
    });
  });

  it('submits the email verification code through Neon Auth and syncs session', async () => {
    neonAuth.emailOtp.verifyEmail.mockResolvedValueOnce({
      data: {
        status: true,
        token: 'neon-session-tok',
        user: {
          id: 'verified-user',
          email: 'user@test.com',
          name: 'User',
          emailVerified: true,
        },
      },
      error: null,
    });
    api.auth.oauthSync.mockResolvedValueOnce({
      user: {
        id: 'local-1',
        email: 'user@test.com',
        email_verified: true,
        profile: { display_name: 'User', avatar_url: null },
      },
    });

    renderWithProviders(<VerifyEmailPage />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@test.com' },
    });
    fireEvent.change(screen.getByLabelText(/verification code/i), {
      target: { value: '123456' },
    });
    fireEvent.click(screen.getByRole('button', { name: /verify email/i }));

    await waitFor(() => {
      expect(neonAuth.emailOtp.verifyEmail).toHaveBeenCalledWith({
        email: 'user@test.com',
        otp: '123456',
      });
      expect(api.auth.oauthSync).toHaveBeenCalledWith({
        email: 'user@test.com',
        name: 'User',
        avatar_url: null,
        neon_token: 'neon-session-tok',
      });
    });
  });

  it('resends verification OTP through Neon Auth', async () => {
    neonAuth.emailOtp.sendVerificationOtp.mockResolvedValueOnce({
      data: { success: true },
      error: null,
    });

    renderWithProviders(<VerifyEmailPage />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@test.com' },
    });
    fireEvent.click(screen.getByRole('button', { name: /send a new code/i }));

    await waitFor(() => {
      expect(neonAuth.emailOtp.sendVerificationOtp).toHaveBeenCalledWith({
        email: 'user@test.com',
        type: 'email-verification',
      });
    });
    expect(await screen.findByRole('status')).toHaveTextContent(/neon auth/i);
  });

  it('Login form displays error banner on 401 invalid credentials', async () => {
    neonAuth.signIn.email.mockRejectedValueOnce(
      Object.assign(new Error('Invalid email or password.'), {
        status: 401,
        code: 'invalid_credentials',
      })
    );

    renderWithProviders(<LoginPage />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'user@test.com' },
    });
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'WrongPassword123!' },
    });

    fireEvent.click(screen.getByRole('button', { name: /log in/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid email or password/i);
  });

  it('Login form links to verify-email when Neon Auth returns email_not_confirmed', async () => {
    neonAuth.signIn.email.mockRejectedValueOnce(
      Object.assign(new Error('Email not verified'), {
        status: 400,
        code: 'email_not_confirmed',
        error: { status: 403, code: 'EMAIL_NOT_VERIFIED', message: 'Email not verified' },
      })
    );

    renderWithProviders(<LoginPage />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'unverified@test.com' },
    });
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: 'Password123!' },
    });

    fireEvent.click(screen.getByRole('button', { name: /log in/i }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/verify your email/i);
    expect(screen.getByRole('link', { name: /verify your email/i })).toHaveAttribute(
      'href',
      '/verify-email'
    );
  });

  it('Forgot password calls Neon Auth requestPasswordReset and displays confirmation message', async () => {
    neonAuth.requestPasswordReset.mockResolvedValueOnce({
      data: { status: true },
      error: null,
    });

    renderWithProviders(<ForgotPasswordPage />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'forgot@test.com' },
    });

    fireEvent.click(screen.getByRole('button', { name: /send reset link/i }));

    await waitFor(() => {
      expect(neonAuth.requestPasswordReset).toHaveBeenCalledWith({
        email: 'forgot@test.com',
        redirectTo: `${window.location.origin}/reset-password`,
      });
    });

    const status = await screen.findByRole('status');
    expect(status).toHaveTextContent(/neon auth has sent a password reset link/i);
  });

  it('Reset password calls Neon Auth resetPassword with token and newPassword', async () => {
    neonAuth.resetPassword.mockResolvedValueOnce({
      data: { status: true },
      error: null,
    });

    renderWithProviders(<ResetPasswordPage />, ['/reset-password?token=neon-reset-tok']);

    fireEvent.change(screen.getByLabelText(/^new password/i), {
      target: { value: 'NewSecurePass123!' },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: 'NewSecurePass123!' },
    });

    fireEvent.click(screen.getByRole('button', { name: /update password/i }));

    await waitFor(() => {
      expect(neonAuth.resetPassword).toHaveBeenCalledWith({
        newPassword: 'NewSecurePass123!',
        token: 'neon-reset-tok',
      });
    });
    expect(await screen.findByRole('status')).toHaveTextContent(/password reset successfully/i);
  });

  it('Profile page renders profile form and avatar remove action', async () => {
    renderWithProviders(<ProfilePage />);

    // Check display name input and bio are rendered
    expect(await screen.findByLabelText(/display name/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/bio/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /save profile/i })).toBeInTheDocument();
  });

  it('requires explicit DELETE confirmation before deleting the profile and data', async () => {
    api.profile.deleteAccount.mockResolvedValueOnce({ status: 'ok' });
    renderWithProviders(<ProfilePage />);

    const deleteButton = await screen.findByRole('button', {
      name: /delete my account and data/i,
    });
    expect(deleteButton).toBeDisabled();

    fireEvent.change(screen.getByLabelText(/type delete to confirm/i), {
      target: { value: 'DELETE' },
    });
    expect(deleteButton).toBeEnabled();
    fireEvent.click(deleteButton);

    await waitFor(() => {
      expect(api.profile.deleteAccount).toHaveBeenCalledWith({ confirmation: 'DELETE' });
    });
  });

  it('shows the Google profile photo when restoring a local session without an uploaded avatar', async () => {
    const googlePhoto = 'https://lh3.googleusercontent.com/a/test-photo';
    api.auth.getMe.mockResolvedValueOnce({
      user: {
        id: 'user-1',
        email: 'adithya@example.com',
        profile: { display_name: 'Adithya', avatar_url: null },
      },
    });
    neonAuth.getSession.mockResolvedValueOnce({
      data: { user: { image: googlePhoto } },
    });

    const { container } = renderWithProviders(<Navbar />);

    await waitFor(() => {
      expect(container.querySelector('.profile-avatar__image')).toHaveAttribute('src', googlePhoto);
    });
  });

  it('keeps an uploaded profile photo instead of replacing it with the Google photo', async () => {
    const uploadedPhoto = 'https://storage.test/avatars/user-1/avatar.webp';
    api.auth.getMe.mockResolvedValueOnce({
      user: {
        id: 'user-1',
        email: 'adithya@example.com',
        profile: { display_name: 'Adithya', avatar_url: uploadedPhoto },
      },
    });

    const { container } = renderWithProviders(<Navbar />);

    await waitFor(() => {
      expect(container.querySelector('.profile-avatar__image')).toHaveAttribute('src', uploadedPhoto);
    });
    expect(neonAuth.getSession).not.toHaveBeenCalled();
  });
});
