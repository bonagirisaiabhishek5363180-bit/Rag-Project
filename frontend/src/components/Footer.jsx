import React from 'react';
import { Link } from 'react-router-dom';

export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="footer-content">
        <div className="footer-logo">
          <img src="/favicon-docsage.svg" alt="" width="32" height="32" />
          DocSage
        </div>
        <div className="footer-links">
          <Link to="/product">Product</Link>
          <Link to="/how-it-works">How it works</Link>
          <Link to="/docs">Docs</Link>
          <Link to="/about">About</Link>
        </div>
      </div>
      <div className="footer-bottom">
        &copy; 2026 DocSage. All rights reserved.
      </div>
    </footer>
  );
}
