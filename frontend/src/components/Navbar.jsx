import React, { useState } from 'react';
import { NavLink, Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import ProfileAvatar from './ProfileAvatar';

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
        >
          <img src="/favicon-docsage.svg" alt="" width="32" height="32" />
          <span>DocSage</span>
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
            <div className="nav-user-group">
              <Link
                to="/profile"
                onClick={closeMobile}
                className="nav-profile-link"
                title={displayName}
              >
                <ProfileAvatar avatarUrl={avatarUrl} displayName={displayName} />
                <span className="nav-user-name desktop-only" title={displayName}>
                  {displayName}
                </span>
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="btn-nav-logout"
              >
                Log out
              </button>
            </div>
          ) : (
            <div className="nav-auth-actions">
              <Link
                to="/login"
                onClick={closeMobile}
                className="nav-login-link"
              >
                Log in
              </Link>
              <Link
                to="/signup"
                className="btn-primary nav-signup-btn"
                onClick={closeMobile}
              >
                Sign up
              </Link>
            </div>
          )}

          <Link to="/try" className="btn-primary nav-try-btn desktop-only" onClick={closeMobile} aria-label="Launch interactive RAG query engine">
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
