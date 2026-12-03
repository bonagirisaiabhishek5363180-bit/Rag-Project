import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { AlertTriangleIcon, CheckCircleIcon } from '../components/Icons';
import { useAuth } from '../context/AuthContext';
import '../styles/auth.css';

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [serverError, setServerError] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const [pending, setPending] = useState(false);

  const { requestPasswordReset } = useAuth();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setServerError('');
    setSuccessMessage('');

    if (!email.trim() || !/\S+@\S+\.\S+/.test(email)) {
      setServerError('Please provide a valid email address.');
      return;
    }

    setPending(true);
    try {
      await requestPasswordReset(email.trim());
      setSuccessMessage(
        'If this email is registered, Neon Auth has sent a password reset link.'
      );
    } catch (err) {
      setServerError(err.message || 'Unable to process reset request.');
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
            <h1 className="auth-title">Reset password</h1>
            <p className="auth-subtitle">
              Enter your email to receive a password reset link via Neon Auth
            </p>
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
              <div className="success-banner__content">
                <span>{successMessage}</span>
              </div>
            </div>
          )}

          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="forgot-email">
                Email address
              </label>
              <input
                id="forgot-email"
                type="email"
                className="form-input"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@domain.com"
                disabled={pending || !!successMessage}
                required
              />
            </div>

            <button type="submit" className="btn-submit" disabled={pending || !!successMessage}>
              {pending ? 'Sending reset link...' : 'Send reset link'}
            </button>
          </form>

          <div className="auth-footer">
            Remembered your password? <Link to="/login">Back to log in</Link>
          </div>
        </div>
      </main>
      <Footer />
    </>
  );
}
