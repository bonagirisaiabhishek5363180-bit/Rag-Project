import React, { useState } from 'react';
import { NavLink, Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export default function Navbar({ showBuiltFor = false, style }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const toggleMobile = () => setMobileOpen((prev) => !prev);
  const closeMobile = () => setMobileOpen(false);

  const handleLogout = async () => {
    closeMobile();
    await logout();
    navigate('/login');
  };

  const displayName = user?.profile?.display_name || user?.email?.split('@')[0] || 'User';
  const avatarUrl = user?.profile?.avatar_url;

  return (
    <>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <nav className="custom-navbar" style={style} aria-label="Main Navigation">
        <Link
          to="/"
          className="logo"
          aria-label="DocSage — Return to homepage"
          onClick={closeMobile}
          style={{ textDecoration: 'none', color: 'inherit' }}
        >
          <svg
            width="24"
            height="24"
            viewBox="0 0 24 24"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
            aria-hidden="true"
          >
            <path d="M4 16L12 4L20 16H16L12 10L8 16H4Z" fill="currentColor" />
          </svg>
          <span>docsage</span>
        </Link>

        <div className={`nav-links ${mobileOpen ? 'mobile-open' : ''}`}>
          <NavLink
            to="/"
            end
            onClick={closeMobile}
            className={({ isActive }) => (isActive ? 'active' : '')}
          >
            Home
          </NavLink>
          <NavLink
            to="/product"
            onClick={closeMobile}
            className={({ isActive }) => (isActive ? 'active' : '')}
          >
            Product
          </NavLink>
          <NavLink
            to="/how-it-works"
            onClick={closeMobile}
            className={({ isActive }) => (isActive ? 'active' : '')}
          >
            How it works
          </NavLink>
          <NavLink
            to="/docs"
            onClick={closeMobile}
            className={({ isActive }) => (isActive ? 'active' : '')}
          >
            Docs
          </NavLink>
          <NavLink
            to="/about"
            onClick={closeMobile}
            className={({ isActive }) => (isActive ? 'active' : '')}
          >
            About
          </NavLink>

          {user && (
            <>
              <NavLink
                to="/dashboard"
                onClick={closeMobile}
                className={({ isActive }) => (isActive ? 'active' : '')}
              >
                Dashboard
              </NavLink>
              <NavLink
                to="/profile"
                onClick={closeMobile}
                className={({ isActive }) => (isActive ? 'active' : '')}
              >
                Profile
              </NavLink>
            </>
          )}
        </div>

        <div className="nav-right">
          {showBuiltFor && !user && (
            <span className="built-for">
              Built for<br />deeper understanding.
            </span>
          )}

          {user ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Link
                to="/profile"
                onClick={closeMobile}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  textDecoration: 'none',
                  color: 'var(--sw-ink, #F1F0EB)',
                }}
                title={displayName}
              >
                {avatarUrl ? (
                  <img
                    src={avatarUrl}
                    alt={displayName}
                    style={{
                      width: '28px',
                      height: '28px',
                      borderRadius: '50%',
                      objectFit: 'cover',
                      border: '1.5px solid var(--sw-accent, #D7FF4F)',
                      flexShrink: 0,
                    }}
                  />
                ) : (
                  <div
                    style={{
                      width: '28px',
                      height: '28px',
                      borderRadius: '50%',
                      background: 'var(--surface-raised, #1A1A17)',
                      border: '1px solid var(--border, rgba(241, 240, 235, 0.15))',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontSize: '12px',
                      fontWeight: 600,
                      color: 'var(--sw-accent, #D7FF4F)',
                      flexShrink: 0,
                    }}
                  >
                    {displayName.charAt(0).toUpperCase()}
                  </div>
                )}
                <span className="nav-user-name desktop-only" title={displayName}>
                  {displayName}
                </span>
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                style={{
                  background: 'transparent',
                  border: '1px solid var(--border, rgba(241, 240, 235, 0.15))',
                  borderRadius: '6px',
                  color: 'var(--sw-ink-soft, #A4A29B)',
                  padding: '6px 12px',
                  fontSize: '13px',
                  cursor: 'pointer',
                  transition: 'all 0.2s ease',
                  whiteSpace: 'nowrap',
                  flexShrink: 0,
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.borderColor = 'var(--color-error, #EF4444)';
                  e.currentTarget.style.color = 'var(--color-error, #EF4444)';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.borderColor = 'var(--border, rgba(241, 240, 235, 0.15))';
                  e.currentTarget.style.color = 'var(--sw-ink-soft, #A4A29B)';
                }}
              >
                Log out
              </button>
            </div>
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Link
                to="/login"
                onClick={closeMobile}
                style={{
                  color: 'var(--sw-ink, #F1F0EB)',
                  textDecoration: 'none',
                  fontSize: '14px',
                  padding: '6px 12px',
                  borderRadius: '6px',
                  transition: 'background 0.2s',
                }}
              >
                Log in
              </Link>
              <Link
                to="/signup"
                className="btn-primary"
                onClick={closeMobile}
                style={{ padding: '6px 14px', fontSize: '13px' }}
              >
                Sign up
              </Link>
            </div>
          )}

          <Link to="/try" className="btn-primary desktop-only" onClick={closeMobile} aria-label="Launch interactive RAG query engine" style={{ marginLeft: '4px' }}>
            Try ↗
          </Link>

          <button
            type="button"
            className="mobile-toggle"
            onClick={toggleMobile}
            aria-expanded={mobileOpen}
            aria-label={mobileOpen ? 'Close Navigation Menu' : 'Open Navigation Menu'}
          >
            {mobileOpen ? (
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <line x1="18" y1="6" x2="6" y2="18"></line>
                <line x1="6" y1="6" x2="18" y2="18"></line>
              </svg>
            ) : (
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <line x1="3" y1="12" x2="21" y2="12"></line>
                <line x1="3" y1="6" x2="21" y2="6"></line>
                <line x1="3" y1="18" x2="21" y2="18"></line>
              </svg>
            )}
          </button>
        </div>
      </nav>
    </>
  );
}
