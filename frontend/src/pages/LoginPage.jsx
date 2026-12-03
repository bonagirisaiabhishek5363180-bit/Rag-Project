import React, { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { AlertTriangleIcon } from '../components/Icons';
import { useAuth } from '../context/AuthContext';
import '../styles/auth.css';

export default function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState({});
  const [serverError, setServerError] = useState('');
  const [needsVerification, setNeedsVerification] = useState(false);
  const [pending, setPending] = useState(false);
  const [googlePending, setGooglePending] = useState(false);

  const { login, signInWithGoogle } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  // Remember the previous page user was trying to access
  const targetDestination = location.state?.from?.pathname || '/dashboard';

  const handleGoogleSignIn = async () => {
    setServerError('');
    setNeedsVerification(false);
    setGooglePending(true);
    try {
      await signInWithGoogle();
    } catch (err) {
      setServerError(err.message || 'Google sign-in could not be completed.');
      setGooglePending(false);
    }
  };

  const validate = () => {
    const errs = {};
    if (!email.trim()) {
      errs.email = 'Email address is required.';
    }
    if (!password) {
      errs.password = 'Password is required.';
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
      await login(email, password);
      navigate(targetDestination, { replace: true });
    } catch (err) {
      setServerError(err.message || 'Login failed. Please check your credentials.');
      const code = err.code || err.error?.code;
      setNeedsVerification(code === 'EMAIL_NOT_VERIFIED' || code === 'email_not_confirmed');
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
            <h1 className="auth-title">Welcome back</h1>
            <p className="auth-subtitle">Log in to manage your profile and access services</p>
          </div>

          {serverError && (
            <div className="error-banner" role="alert">
              <AlertTriangleIcon size={16} />
              <span>
                {serverError}
                {needsVerification && (
                  <>
                    {' '}
                    <Link to="/verify-email" state={{ email: email.trim() }}>
                      Verify your email
                    </Link>
                  </>
                )}
              </span>
            </div>
          )}

          <button
            type="button"
            className="btn-google"
            onClick={handleGoogleSignIn}
            disabled={pending || googlePending}
            aria-label="Continue with Google"
          >
            <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
              <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
              <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
              <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
              <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
            </svg>
            <span>{googlePending ? 'Connecting to Google...' : 'Continue with Google'}</span>
          </button>

          <div className="auth-divider">
            <span>or continue with email</span>
          </div>

          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="login-email">
                Email address
              </label>
              <input
                id="login-email"
                type="email"
                className={`form-input ${errors.email ? 'has-error' : ''}`}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@domain.com"
                disabled={pending}
                autoComplete="email"
                required
              />
              {errors.email && <span className="field-error">{errors.email}</span>}
            </div>

            <div className="form-group">
              <div className="form-label">
                <label htmlFor="login-password">Password</label>
                <Link
                  to="/forgot-password"
                  style={{
                    fontSize: '12px',
                    color: 'var(--sw-ink-soft, #A4A29B)',
                    textDecoration: 'none',
                  }}
                >
                  Forgot password?
                </Link>
              </div>
              <input
                id="login-password"
                type="password"
                className={`form-input ${errors.password ? 'has-error' : ''}`}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
                disabled={pending}
                autoComplete="current-password"
                required
              />
              {errors.password && <span className="field-error">{errors.password}</span>}
            </div>

            <button type="submit" className="btn-submit" disabled={pending}>
              {pending ? 'Logging in...' : 'Log in'}
            </button>
          </form>

          <div className="auth-footer">
            Don't have an account? <Link to="/signup">Sign up here</Link>
          </div>
        </div>
      </main>
      <Footer />
    </>
  );
}
