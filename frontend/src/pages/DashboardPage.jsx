import React from 'react';
import { Link } from 'react-router-dom';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { useAuth } from '../context/AuthContext';
import '../styles/auth.css';

export default function DashboardPage() {
  const { user } = useAuth();
  const displayName = user?.profile?.display_name || user?.email?.split('@')[0] || 'User';
  const avatarUrl = user?.profile?.avatar_url;

  return (
    <>
      <Navbar />
      <main className="auth-container" id="main-content" style={{ alignItems: 'flex-start' }}>
        <div style={{ width: '100%', maxWidth: '800px', margin: '0 auto' }}>
          <div style={{
            background: 'var(--surface, #121210)',
            border: '1px solid var(--border, rgba(241, 240, 235, 0.10))',
            borderRadius: '12px',
            padding: '36px',
            marginBottom: '24px',
            display: 'flex',
            alignItems: 'center',
            gap: '24px',
          }}>
            <div style={{
              width: '80px',
              height: '80px',
              borderRadius: '50%',
              background: 'var(--surface-raised, #1A1A17)',
              border: '2px solid var(--sw-accent, #D7FF4F)',
              overflow: 'hidden',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
            }}>
              {avatarUrl ? (
                <img
                  src={avatarUrl}
                  alt={displayName}
                  style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                />
              ) : (
                <span style={{ fontSize: '28px', fontWeight: 700, color: 'var(--sw-accent, #D7FF4F)' }}>
                  {displayName.charAt(0).toUpperCase()}
                </span>
              )}
            </div>

            <div>
              <h1 style={{
                fontFamily: 'var(--sw-font-display, "Space Grotesk", sans-serif)',
                fontSize: '28px',
                fontWeight: 700,
                color: 'var(--sw-ink, #F1F0EB)',
                marginBottom: '6px',
              }}>
                Welcome back, {displayName}
              </h1>
              <p style={{ color: 'var(--sw-ink-soft, #A4A29B)', fontSize: '14px' }}>
                Signed in as <code style={{ color: 'var(--sw-accent, #D7FF4F)' }}>{user?.email}</code>
              </p>
            </div>
          </div>

          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
            gap: '20px',
          }}>
            <div style={{
              background: 'var(--surface, #121210)',
              border: '1px solid var(--border, rgba(241, 240, 235, 0.10))',
              borderRadius: '10px',
              padding: '24px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
            }}>
              <div>
                <h2 style={{ fontSize: '18px', color: 'var(--sw-ink, #F1F0EB)', marginBottom: '8px' }}>
                  User Profile
                </h2>
                <p style={{ color: 'var(--sw-ink-soft, #A4A29B)', fontSize: '13px', lineHeight: 1.5, marginBottom: '16px' }}>
                  Manage your display name, bio, and upload a persistent WebP profile picture stored in Neon.
                </p>
              </div>
              <Link to="/profile" className="btn-secondary" style={{ textAlign: 'center', textDecoration: 'none' }}>
                Edit Profile ↗
              </Link>
            </div>

            <div style={{
              background: 'var(--surface, #121210)',
              border: '1px solid var(--border, rgba(241, 240, 235, 0.10))',
              borderRadius: '10px',
              padding: '24px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
            }}>
              <div>
                <h2 style={{ fontSize: '18px', color: 'var(--sw-ink, #F1F0EB)', marginBottom: '8px' }}>
                  Interactive RAG Engine
                </h2>
                <p style={{ color: 'var(--sw-ink-soft, #A4A29B)', fontSize: '13px', lineHeight: 1.5, marginBottom: '16px' }}>
                  Ask questions across syllabus units, project specs, and operating system slides with STAIR.
                </p>
              </div>
              <Link to="/try" className="btn-secondary" style={{ textAlign: 'center', textDecoration: 'none' }}>
                Open RAG Studio ↗
              </Link>
            </div>
          </div>
        </div>
      </main>
      <Footer />
    </>
  );
}
