import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import ProfileAvatar from '../components/ProfileAvatar';
import { apiUrl } from '../api/config';
import { useAuth } from '../context/AuthContext';
import '../styles/dashboard.css';

export default function DashboardPage() {
  const { user } = useAuth();
  const displayName = user?.profile?.display_name || user?.email?.split('@')[0] || 'User';
  const avatarUrl = user?.profile?.avatar_url;
  const [indexState, setIndexState] = useState({ status: 'loading' });
  const indexedDocuments = indexState.documents ?? [];

  const loadIndexSummary = useCallback(async () => {
    setIndexState({ status: 'loading' });

    try {
      const response = await fetch(apiUrl('/api/documents'), { credentials: 'include' });
      if (!response.ok) {
        throw new Error(`Knowledge base request failed (${response.status}).`);
      }

      const data = await response.json();
      if (!Array.isArray(data.documents) || !Number.isFinite(data.total_chunks)) {
        throw new Error('Knowledge base response was incomplete.');
      }

      setIndexState({
        status: 'ready',
        chunkCount: data.total_chunks,
        documents: data.documents,
      });
    } catch (error) {
      console.error('Failed to load dashboard knowledge base summary:', error);
      setIndexState({ status: 'error' });
    }
  }, []);

  useEffect(() => {
    loadIndexSummary();
  }, [loadIndexSummary]);

  return (
    <>
      <Navbar />
      <main className="dashboard-page" id="main-content">
        <div className="dashboard-content">
          <header className="dashboard-heading">
            <div>
              <h1>Dashboard</h1>
              <p>Welcome back, {displayName}. Your DocSage workspace is ready.</p>
            </div>
          </header>

          <div className="dashboard-grid">
            <section className="dashboard-workspace" aria-labelledby="workspace-title">
              <div className="dashboard-workspace__copy">
                <h2 id="workspace-title">Ask your documents</h2>
                <p>
                  DocSage keeps section structure intact, helping answers stay grounded in the right
                  context.
                </p>
              </div>

              <ol className="dashboard-flow" aria-label="How DocSage answers a question">
                <li className="dashboard-flow__step">
                  <h3>Your question</h3>
                  <p>Ask in your own words.</p>
                </li>
                <li className="dashboard-flow__step dashboard-flow__step--stair">
                  <h3>STAIR retrieval</h3>
                  <p>Find relevant sections without losing their structure.</p>
                </li>
                <li className="dashboard-flow__step">
                  <h3>Grounded answer</h3>
                  <p>Review the response with its supporting sources.</p>
                </li>
              </ol>

              <Link to="/try" className="dashboard-primary">
                Open RAG Studio
                <span aria-hidden="true">↗</span>
              </Link>
            </section>

            <div className="dashboard-side">
              <section className="dashboard-account" aria-labelledby="account-title">
                <div className="dashboard-account__identity">
                  <ProfileAvatar
                    avatarUrl={avatarUrl}
                    displayName={displayName}
                    size="dashboard"
                    className="dashboard-avatar"
                    initialClassName="dashboard-avatar--initial"
                  />
                  <div className="dashboard-account__details">
                    <h2 id="account-title">{displayName}</h2>
                    <p>{user?.email}</p>
                  </div>
                </div>
                <Link to="/profile" className="dashboard-secondary">
                  Edit profile
                  <span aria-hidden="true">↗</span>
                </Link>
              </section>

              <section className="dashboard-index" aria-labelledby="index-title">
                <div className="dashboard-index__heading">
                  <div>
                    <h2 id="index-title">Your private knowledge base</h2>
                    <p>Only you can access your indexed documents.</p>
                  </div>
                </div>

                {indexState.status === 'loading' && (
                  <div className="dashboard-index__state" role="status">
                    <span className="dashboard-skeleton" aria-hidden="true" />
                    <span className="dashboard-skeleton dashboard-skeleton--short" aria-hidden="true" />
                    <span className="dashboard-visually-hidden">Loading knowledge base totals</span>
                  </div>
                )}

                {indexState.status === 'error' && (
                  <div className="dashboard-index__state" role="alert">
                    <p>Couldn’t load the knowledge base summary.</p>
                    <button type="button" className="dashboard-text-link" onClick={loadIndexSummary}>
                      Retry
                    </button>
                  </div>
                )}

                {indexState.status === 'ready' && (
                  <dl className="dashboard-stats">
                    <div className="dashboard-stat">
                      <dt>Indexed chunks</dt>
                      <dd>{indexState.chunkCount.toLocaleString()}</dd>
                    </div>
                  </dl>
                )}
              </section>
            </div>
          </div>

          <section className="dashboard-sources" aria-labelledby="sources-title">
            <header className="dashboard-sources__heading">
              <div>
                <h2 id="sources-title">Available source documents</h2>
                <p>Shared across your DocSage workspace</p>
              </div>
              <Link to="/try" className="dashboard-text-link">
                Manage documents
              </Link>
            </header>

            {indexState.status === 'loading' && (
              <div className="dashboard-source-list" role="status">
                {[0, 1, 2].map((item) => (
                  <span className="dashboard-source-skeleton" key={item} aria-hidden="true" />
                ))}
                <span className="dashboard-visually-hidden">Loading source documents</span>
              </div>
            )}

            {indexState.status === 'error' && (
              <p className="dashboard-sources__message" role="status">
                Source documents are unavailable. Retry the knowledge base summary above.
              </p>
            )}

            {indexState.status === 'ready' && indexedDocuments.length === 0 && (
              <p className="dashboard-sources__message">
                No source documents are indexed yet. Open RAG Studio to add one.
              </p>
            )}

            {indexState.status === 'ready' && indexedDocuments.length > 0 && (
              <ul className="dashboard-source-list">
                {indexedDocuments.slice(0, 3).map((document) => (
                  <li className="dashboard-source" key={document.name}>
                    <span className="dashboard-source__name" title={document.name}>
                      {document.name}
                    </span>
                    <span className="dashboard-source__meta">
                      {[document.type?.toUpperCase(), document.meta].filter(Boolean).join(' · ')}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </main>
      <Footer />
    </>
  );
}
