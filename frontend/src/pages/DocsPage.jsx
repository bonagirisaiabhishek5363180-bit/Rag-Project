import React, { useEffect, useState } from 'react';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { CheckCircleIcon } from '../components/Icons';

function CodeSnippet({ code }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(code).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  return (
    <div className="code-block-wrapper">
      <code>{code}</code>
      <button
        type="button"
        className="code-copy-btn"
        onClick={handleCopy}
        aria-label={`Copy code: ${code}`}
      >
        {copied ? (
          <>
            <CheckCircleIcon size={14} />
            <span>Copied</span>
          </>
        ) : (
          'Copy'
        )}
      </button>
    </div>
  );
}

export default function DocsPage() {
  const [activeSection, setActiveSection] = useState('intro');

  useEffect(() => {
    document.body.className = 'page-docs';
    window.scrollTo(0, 0);

    const sections = document.querySelectorAll('.docs-content section');

    const handleScroll = () => {
      let current = '';
      sections.forEach((section) => {
        const sectionTop = section.offsetTop;
        if (window.scrollY >= sectionTop - 150) {
          current = section.getAttribute('id');
        }
      });
      if (current) {
        setActiveSection(current);
      }
    };

    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => {
      window.removeEventListener('scroll', handleScroll);
    };
  }, []);

  return (
    <>
      <Navbar />

      <div className="docs-layout">
        <aside className="docs-sidebar" aria-label="Documentation Navigation">
          <h3>Overview</h3>
          <a href="#intro" className={`docs-nav-link ${activeSection === 'intro' ? 'active' : ''}`}>
            Introduction
          </a>
          <a href="#getting-started" className={`docs-nav-link ${activeSection === 'getting-started' ? 'active' : ''}`}>
            Getting Started
          </a>
          <a href="#architecture" className={`docs-nav-link ${activeSection === 'architecture' ? 'active' : ''}`}>
            Architecture
          </a>

          <h3 style={{ marginTop: '24px' }}>Pipeline</h3>
          <a href="#ingestion" className={`docs-nav-link ${activeSection === 'ingestion' ? 'active' : ''}`}>
            Ingestion
          </a>
          <a href="#retrieval" className={`docs-nav-link ${activeSection === 'retrieval' ? 'active' : ''}`}>
            Retrieval
          </a>
          <a href="#reranking" className={`docs-nav-link ${activeSection === 'reranking' ? 'active' : ''}`}>
            Reranking
          </a>
          <a href="#generation" className={`docs-nav-link ${activeSection === 'generation' ? 'active' : ''}`}>
            Generation
          </a>

          <h3 style={{ marginTop: '24px' }}>Reference</h3>
          <a href="#api" className={`docs-nav-link ${activeSection === 'api' ? 'active' : ''}`}>
            API & Deployment
          </a>
        </aside>

        <main id="main-content" className="docs-content">
          <section id="intro">
            <h1>Documentation</h1>
            <p>
              DocSage is an advanced Retrieval-Augmented Generation (RAG) system built to turn static document
              repositories into an interactive, highly precise knowledge graph.
            </p>
            <p>This documentation outlines the core concepts, architecture, and deployment constraints of the system.</p>
          </section>

          <section id="getting-started">
            <h2>Getting Started</h2>
            <p>Ensure you have Python 3.10+ installed. Install the dependencies using pip:</p>
            <CodeSnippet code="pip install -r requirements.txt" />
            <p>
              You must provide the required API keys (Gemini for generation, and any embedding provider configured in your{' '}
              <code>.env</code> file).
            </p>
            <CodeSnippet code="python server.py" />
          </section>

          <section id="architecture">
            <h2>Architecture</h2>
            <p>
              DocSage implements an advanced two-stage retrieval pipeline. It uses ChromaDB for persistent vector
              storage and a local BM25 index for keyword tracking. This hybrid approach guarantees both semantic
              understanding and exact-match precision.
            </p>
          </section>

          <section id="ingestion">
            <h2>Ingestion</h2>
            <p>
              During ingestion, unstructured data is processed via the <code>doc_loader.py</code> module. Documents are
              chunked using recursive character splitting. Overlap is maintained between chunks to preserve context
              boundaries.
            </p>
          </section>

          <section id="retrieval">
            <h2>Retrieval</h2>
            <p>Retrieval occurs in two parallel streams:</p>
            <ul>
              <li>
                <strong>Semantic:</strong> Vector search via ChromaDB using dense embeddings.
              </li>
              <li>
                <strong>Lexical:</strong> BM25 keyword search to ensure domain-specific terminology is not lost.
              </li>
            </ul>
            <p>The results are merged using Reciprocal Rank Fusion (RRF).</p>
          </section>

          <section id="reranking">
            <h2>Reranking</h2>
            <p>
              The merged candidate list often contains noise. A CrossEncoder model evaluates each candidate chunk
              individually against the query, generating an absolute relevance score. The list is then truncated to the
              top-K highest scoring chunks.
            </p>
          </section>

          <section id="generation">
            <h2>Generation</h2>
            <p>
              The top-K chunks are injected into the generation prompt. DocSage uses Gemini models for high-quality
              reasoning and synthesis, with an automatic fallback mechanism to Groq to guarantee low-latency responses.
            </p>
          </section>

          <section id="api">
            <h2>API & Deployment</h2>
            <p>
              The system is exposed via a local FastAPI or Flask endpoint (refer to <code>rag_pipe_line.py</code> and <code>server.py</code>). When
              deploying to production, ensure that your persistent ChromaDB directory is mounted to a permanent volume.
            </p>
          </section>
        </main>
      </div>

      <Footer />
    </>
  );
}
