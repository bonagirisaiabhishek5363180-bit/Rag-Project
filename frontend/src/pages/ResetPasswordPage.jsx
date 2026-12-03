import React, { useState } from 'react';
import { Link, useSearchParams, useNavigate } from 'react-router-dom';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { AlertTriangleIcon, CheckCircleIcon } from '../components/Icons';
import { useAuth } from '../context/AuthContext';
import '../styles/auth.css';

export default function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const tokenFromUrl = searchParams.get('token') || '';
  const errorFromUrl = searchParams.get('error') || '';

  const [token, setToken] = useState(tokenFromUrl);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [errors, setErrors] = useState({});
  const [serverError, setServerError] = useState(
    errorFromUrl ? 'The password reset link is invalid or has expired. Please request a new one.' : ''
  );
  const [successMessage, setSuccessMessage] = useState('');
  const [pending, setPending] = useState(false);

  const { resetPassword } = useAuth();
  const navigate = useNavigate();

  const validate = () => {
    const errs = {};
    if (!token.trim()) {
      errs.token = 'Reset token is required.';
    }
    if (!newPassword) {
      errs.newPassword = 'New password is required.';
    } else if (newPassword.length < 8) {
      errs.newPassword = 'Password must be at least 8 characters long.';
    }
    if (newPassword !== confirmPassword) {
      errs.confirmPassword = 'Passwords do not match.';
    }
    return errs;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setServerError('');
    const formErrors = validate();
    if (Object.keys(formErrors).length > 0) {
      setErrors(formErrors);
      return;
    }
    setErrors({});
    setPending(true);

    try {
      await resetPassword(token.trim(), newPassword);
      setSuccessMessage('Password reset successfully! Redirecting to login...');
      setTimeout(() => {
        navigate('/login');
      }, 2000);
    } catch (err) {
      setServerError(err.message || 'Password reset failed. The link may have expired.');
    } finally {
      setPending(false);
    }
  };

  return (
    <>
      <Navbar />
      <main className="auth-container" id="main-content">
        <div className="auth-card">
          <div className="auth-header">
            <h1 className="auth-title">Choose new password</h1>
            <p className="auth-subtitle">Set a fresh, secure password for your account</p>
          </div>

          {serverError && (
            <div className="error-banner" role="alert">
              <AlertTriangleIcon size={16} />
              <span>{serverError}</span>
            </div>
          )}

          {successMessage && (
            <div className="success-banner" role="status">
              <CheckCircleIcon size={16} />
              <span>{successMessage}</span>
            </div>
          )}

          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            {!tokenFromUrl && (
              <div className="form-group">
                <label className="form-label" htmlFor="reset-token">
                  Reset Token
                </label>
                <input
                  id="reset-token"
                  type="text"
                  className={`form-input ${errors.token ? 'has-error' : ''}`}
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="Paste your reset token here"
                  disabled={pending || !!successMessage}
                  required
                />
                {errors.token && <span className="field-error">{errors.token}</span>}
              </div>
            )}

            <div className="form-group">
              <label className="form-label" htmlFor="reset-new-password">
                New Password (min 8 characters)
              </label>
              <input
                id="reset-new-password"
                type="password"
                className={`form-input ${errors.newPassword ? 'has-error' : ''}`}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="••••••••••••"
                disabled={pending || !!successMessage}
                required
              />
              {errors.newPassword && <span className="field-error">{errors.newPassword}</span>}
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="reset-confirm-password">
                Confirm New Password
              </label>
              <input
                id="reset-confirm-password"
                type="password"
                className={`form-input ${errors.confirmPassword ? 'has-error' : ''}`}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="••••••••••••"
                disabled={pending || !!successMessage}
                required
              />
              {errors.confirmPassword && (
                <span className="field-error">{errors.confirmPassword}</span>
              )}
            </div>

            <button type="submit" className="btn-submit" disabled={pending || !!successMessage}>
              {pending ? 'Updating password...' : 'Update password'}
            </button>
          </form>

          <div className="auth-footer">
            <Link to="/login">Back to log in</Link>
          </div>
        </div>
      </main>
      <Footer />
    </>
  );
}
