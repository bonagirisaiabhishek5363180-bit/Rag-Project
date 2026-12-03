import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import ProtectedRoute from './components/ProtectedRoute';

import HomePage from './pages/HomePage';
import ProductPage from './pages/ProductPage';
import HowItWorksPage from './pages/HowItWorksPage';
import DocsPage from './pages/DocsPage';
import AboutPage from './pages/AboutPage';
import TryPage from './pages/TryPage';

import SignupPage from './pages/SignupPage';
import VerifyEmailPage from './pages/VerifyEmailPage';
import LoginPage from './pages/LoginPage';
import ForgotPasswordPage from './pages/ForgotPasswordPage';
import ResetPasswordPage from './pages/ResetPasswordPage';
import DashboardPage from './pages/DashboardPage';
import ProfilePage from './pages/ProfilePage';

export default function App() {
  return (
    <AuthProvider>
      <div className="glass-ambient-backdrop" aria-hidden="true">
        <div className="glass-orb glass-orb--lime" />
        <div className="glass-orb glass-orb--cyan" />
        <div className="glass-orb glass-orb--indigo" />
        <div className="glass-grid-mesh" />
      </div>
      <Routes>
        {/* Core Marketing & RAG Routes */}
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

        <Route
          path="/try"
          element={
            <ProtectedRoute>
              <TryPage />
            </ProtectedRoute>
          }
        />
        <Route path="/try.html" element={<Navigate to="/try" replace />} />

        {/* Full-Stack Authentication & Profile Routes */}
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/verify-email" element={<VerifyEmailPage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />

        {/* Protected Authenticated Routes */}
        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <DashboardPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/profile"
          element={
            <ProtectedRoute>
              <ProfilePage />
            </ProtectedRoute>
          }
        />

        {/* Catch-all redirect to home */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  );
}
