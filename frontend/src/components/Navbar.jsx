import React, { useState } from 'react';
import { NavLink, Link } from 'react-router-dom';

export default function Navbar({ showBuiltFor = false, style }) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const toggleMobile = () => setMobileOpen((prev) => !prev);
  const closeMobile = () => setMobileOpen(false);

  return (
    <>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <nav className="custom-navbar" style={style} aria-label="Main Navigation">
        <Link
          to="/"
          className="logo"
          aria-label="Mondroid — Return to homepage"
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
        <span>mondroid</span>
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
      </div>

      <div className="nav-right">
        {showBuiltFor && (
          <span className="built-for">
            Built for<br />deeper understanding.
          </span>
        )}
        <Link to="/try" className="btn-primary" onClick={closeMobile} aria-label="Launch interactive RAG query engine">
          Try Mondroid ↗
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
