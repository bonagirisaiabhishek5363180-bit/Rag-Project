import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import HomePage from './pages/HomePage';
import ProductPage from './pages/ProductPage';
import HowItWorksPage from './pages/HowItWorksPage';
import DocsPage from './pages/DocsPage';
import AboutPage from './pages/AboutPage';
import TryPage from './pages/TryPage';

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<HomePage />} />
      <Route path="/index.html" element={<Navigate to="/" replace />} />

      <Route path="/product" element={<ProductPage />} />
      <Route path="/product.html" element={<Navigate to="/product" replace />} />

      <Route path="/how-it-works" element={<HowItWorksPage />} />
      <Route path="/how-it-works.html" element={<Navigate to="/how-it-works" replace />} />

      <Route path="/docs" element={<DocsPage />} />
      <Route path="/docs.html" element={<Navigate to="/docs" replace />} />

      <Route path="/about" element={<AboutPage />} />
      <Route path="/about.html" element={<Navigate to="/about" replace />} />

      <Route path="/try" element={<TryPage />} />
      <Route path="/try.html" element={<Navigate to="/try" replace />} />

      {/* Catch-all redirect to home */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
