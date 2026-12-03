import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { AlertTriangleIcon, CheckCircleIcon } from '../components/Icons';
import { useAuth } from '../context/AuthContext';
import '../styles/auth.css';

export default function VerifyEmailPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { verifyEmail, resendVerification } = useAuth();
  const [email, setEmail] = useState(location.state?.email || '');
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [pending, setPending] = useState(false);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError('');
    setStatus('');
    if (!/^\d{6}$/.test(code)) {
      setError('Enter the six-digit code from your email.');
      return;
    }

    setPending(true);
    try {
      await verifyEmail(email.trim(), code);
      navigate('/dashboard', { replace: true });
    } catch (err) {
      setError(err.message || 'Unable to verify your email. Request a new code and try again.');
    } finally {
      setPending(false);
    }
  };

  const handleResend = async () => {
    setError('');
    setStatus('');
    if (!/\S+@\S+\.\S+/.test(email)) {
      setError('Enter a valid email address first.');
      return;
    }

    setPending(true);
    try {
      const result = await resendVerification(email.trim());
      setStatus(result.message || 'If the account needs verification, a code has been sent.');
    } catch (err) {
      setError(err.message || 'Unable to send a new verification code.');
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
            <h1 className="auth-title">Verify your email</h1>
            <p className="auth-subtitle">Enter the six-digit code we sent to your email address.</p>
          </div>

          {error && (
            <div className="error-banner" role="alert">
              <AlertTriangleIcon size={16} />
              <span>{error}</span>
            </div>
          )}
          {status && (
            <div className="success-banner" role="status">
              <CheckCircleIcon size={16} />
              <span>{status}</span>
            </div>
          )}

          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="verification-email">Email address</label>
              <input
                id="verification-email"
                type="email"
                className="form-input"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="email"
                required
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="verification-code">Verification code</label>
              <input
                id="verification-code"
                type="text"
                className="form-input"
                value={code}
                onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))}
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                required
              />
            </div>
            <button type="submit" className="btn-submit" disabled={pending}>
              {pending ? 'Verifying...' : 'Verify email'}
            </button>
          </form>

          <div className="auth-footer">
            <button type="button" className="text-button" onClick={handleResend} disabled={pending}>
              Send a new code
            </button>
            <br />
            <Link to="/login">Back to log in</Link>
          </div>
        </div>
      </main>
      <Footer />
    </>
  );
}
