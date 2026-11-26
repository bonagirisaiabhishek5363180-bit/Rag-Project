import React from 'react';
import { Link } from 'react-router-dom';

export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="footer-content">
        <div className="footer-logo">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M4 16L12 4L20 16H16L12 10L8 16H4Z" fill="currentColor" />
          </svg>
          mondroid
        </div>
        <div className="footer-links">
          <Link to="/product">Product</Link>
          <Link to="/how-it-works">How it works</Link>
          <Link to="/docs">Docs</Link>
          <Link to="/about">About</Link>
        </div>
      </div>
      <div className="footer-bottom">
        &copy; 2026 Mondroid. All rights reserved.
      </div>
    </footer>
  );
}
