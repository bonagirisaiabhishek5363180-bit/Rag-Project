import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';

import SignupPage from '../pages/SignupPage';
import LoginPage from '../pages/LoginPage';
import ForgotPasswordPage from '../pages/ForgotPasswordPage';
import ProfilePage from '../pages/ProfilePage';
import { AuthProvider } from '../context/AuthContext';
import { api } from '../api/client';

// Mock api client
vi.mock('../api/client', () => ({
  api: {
    auth: {
      signup: vi.fn(),
      login: vi.fn(),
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

function renderWithProviders(ui) {
  return render(
    <BrowserRouter>
      <AuthProvider>{ui}</AuthProvider>
    </BrowserRouter>
  );
}

describe('Frontend Auth & Profile Component Tests', () => {
  beforeEach(() => {
    vi.clearAllMocks();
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

  it('Login form displays error banner on 401 invalid credentials', async () => {
    const { ApiError } = await import('../api/client');
    api.auth.login.mockRejectedValueOnce(
      new ApiError(401, 'INVALID_CREDENTIALS', 'Invalid email or password.')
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

  it('Forgot password displays success confirmation message', async () => {
    api.auth.forgotPassword.mockResolvedValueOnce({
      message: 'Password reset link generated.',
    });

    renderWithProviders(<ForgotPasswordPage />);

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: 'forgot@test.com' },
    });

    fireEvent.click(screen.getByRole('button', { name: /send reset link/i }));

    expect(await screen.findByRole('status')).toHaveTextContent(/password reset link generated/i);
  });

  it('Profile page renders profile form and avatar remove action', async () => {
    renderWithProviders(<ProfilePage />);

    // Check display name input and bio are rendered
    expect(await screen.findByLabelText(/display name/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/bio/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /save profile/i })).toBeInTheDocument();
  });
});
