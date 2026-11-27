import React, { useState, useEffect } from 'react';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { useRevealOnScroll } from '../hooks/useRevealOnScroll';

const STAGE_DETAILS = {
  0: {
    specs: 'Chunk Size: 500 characters • Overlap: 50 characters • Recursive Character Splitting',
    tech: 'doc_loader.py (PyPDF2, python-pptx, LangChain TextSplitter)',
  },
  1: {
    specs: 'Dense Vectors: 384 dimensions • Model: sentence-transformers/all-MiniLM-L6-v2',
    tech: 'HuggingFace Embeddings / Fast Embeddings Cache',
  },
  2: {
    specs: 'Reciprocal Rank Fusion (RRF) • Formula: Score = 1 / (60 + rank_chroma) + 1 / (60 + rank_bm25)',
    tech: 'ChromaDB Persistent Index + RankBM25 Lexical Engine',
  },
  3: {
    specs: 'Cross-Attention Evaluation • ms-marco-MiniLM-L-6-v2 • Top-K: 3 optimal chunks',
    tech: 'SentenceTransformers CrossEncoder Singleton (105 tensors cached)',
  },
  4: {
    specs: 'Context Injection • Temperature: 0.2 • Grounded Synthesizer with automatic Groq fallback',
    tech: 'Gemini 2.5 Flash / Groq Llama-3.3-70b-versatile',
  },
};

export default function HowItWorksPage() {
  const [selectedStage, setSelectedStage] = useState(0);

  useEffect(() => {
    document.body.className = 'page-how';
    window.scrollTo(0, 0);

    const steps = document.querySelectorAll('.pipeline-step');
    const stepObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            const idx = Array.from(steps).indexOf(entry.target);
            if (idx !== -1) {
              setSelectedStage(idx);
            }
          }
        });
      },
      {
        threshold: 0.5,
        rootMargin: '-10% 0px -10% 0px',
      }
    );
    steps.forEach((step) => stepObserver.observe(step));

    return () => {
      stepObserver.disconnect();
    };
  }, []);

  useRevealOnScroll();

  return (
    <>
      <Navbar />

      <main id="main-content" className="product-page">
        <header className="product-hero reveal-on-scroll">
          <div className="product-hero__eyebrow">HOW IT WORKS</div>
          <h1 className="product-hero__title">
            Built for deeper<br />understanding.
          </h1>
          <p className="product-hero__body">
            Explore the internal RAG architecture that powers DocSage's retrieval and synthesis engine.
          </p>
        </header>

        <section className="product-section">
          <h2 className="product-section__heading reveal-on-scroll">THE ARCHITECTURE</h2>

          <div className="pipeline-container reveal-on-scroll" style={{ marginTop: '64px' }}>
            <div
              className={`pipeline-step ${selectedStage === 0 ? 'is-active' : ''}`}
              data-step
              onClick={() => setSelectedStage(0)}
              style={{ cursor: 'pointer' }}
              role="button"
              tabIndex="0"
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && setSelectedStage(0)}
              aria-label="01 Ingestion and Chunking Details"
            >
              <div className="step-num">01 INGESTION & CHUNKING</div>
              <h3>Process unstructured text.</h3>
              <p>Documents are ingested and semantically split into manageable chunks optimized for embeddings.</p>
              {selectedStage === 0 && (
                <div style={{ marginTop: '14px', padding: '12px', background: 'rgba(215, 255, 79, 0.05)', border: '1px solid rgba(215, 255, 79, 0.2)', borderRadius: '8px', fontSize: '0.74rem' }}>
                  <div style={{ color: 'var(--sw-accent)', fontWeight: 600, marginBottom: '4px' }}>{STAGE_DETAILS[0].specs}</div>
                  <div style={{ color: 'var(--sw-ink-soft)', fontFamily: 'var(--sw-font-mono)' }}>{STAGE_DETAILS[0].tech}</div>
                </div>
              )}
            </div>

            <div
              className={`pipeline-step ${selectedStage === 1 ? 'is-active' : ''}`}
              data-step
              onClick={() => setSelectedStage(1)}
              style={{ cursor: 'pointer' }}
              role="button"
              tabIndex="0"
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && setSelectedStage(1)}
              aria-label="02 Embeddings Details"
            >
              <div className="step-num">02 EMBEDDINGS</div>
              <h3>Map meaning to vectors.</h3>
              <p>Chunks are passed through an embedding model to create dense vector representations.</p>
              {selectedStage === 1 && (
                <div style={{ marginTop: '14px', padding: '12px', background: 'rgba(215, 255, 79, 0.05)', border: '1px solid rgba(215, 255, 79, 0.2)', borderRadius: '8px', fontSize: '0.74rem' }}>
                  <div style={{ color: 'var(--sw-accent)', fontWeight: 600, marginBottom: '4px' }}>{STAGE_DETAILS[1].specs}</div>
                  <div style={{ color: 'var(--sw-ink-soft)', fontFamily: 'var(--sw-font-mono)' }}>{STAGE_DETAILS[1].tech}</div>
                </div>
              )}
            </div>

            <div
              className={`pipeline-step ${selectedStage === 2 ? 'is-active' : ''}`}
              data-step
              onClick={() => setSelectedStage(2)}
              style={{ cursor: 'pointer' }}
              role="button"
              tabIndex="0"
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && setSelectedStage(2)}
              aria-label="03 Hybrid Retrieval Details"
            >
              <div className="step-num">03 HYBRID RETRIEVAL</div>
              <h3>Chroma + BM25</h3>
              <p>
                Queries execute a semantic vector search in ChromaDB alongside a lexical BM25 search for exact keywords.
                The results are merged.
              </p>
              {selectedStage === 2 && (
                <div style={{ marginTop: '14px', padding: '12px', background: 'rgba(215, 255, 79, 0.05)', border: '1px solid rgba(215, 255, 79, 0.2)', borderRadius: '8px', fontSize: '0.74rem' }}>
                  <div style={{ color: 'var(--sw-accent)', fontWeight: 600, marginBottom: '4px' }}>{STAGE_DETAILS[2].specs}</div>
                  <div style={{ color: 'var(--sw-ink-soft)', fontFamily: 'var(--sw-font-mono)' }}>{STAGE_DETAILS[2].tech}</div>
                </div>
              )}
            </div>

            <div
              className={`pipeline-step ${selectedStage === 3 ? 'is-active' : ''}`}
              data-step
              onClick={() => setSelectedStage(3)}
              style={{ cursor: 'pointer' }}
              role="button"
              tabIndex="0"
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && setSelectedStage(3)}
              aria-label="04 Reranking Details"
            >
              <div className="step-num">04 RERANKING</div>
              <h3>CrossEncoder Precision</h3>
              <p>
                A specialized CrossEncoder scores the merged candidates against the query, pushing the strongest evidence
                to the top.
              </p>
              {selectedStage === 3 && (
                <div style={{ marginTop: '14px', padding: '12px', background: 'rgba(215, 255, 79, 0.05)', border: '1px solid rgba(215, 255, 79, 0.2)', borderRadius: '8px', fontSize: '0.74rem' }}>
                  <div style={{ color: 'var(--sw-accent)', fontWeight: 600, marginBottom: '4px' }}>{STAGE_DETAILS[3].specs}</div>
                  <div style={{ color: 'var(--sw-ink-soft)', fontFamily: 'var(--sw-font-mono)' }}>{STAGE_DETAILS[3].tech}</div>
                </div>
              )}
            </div>

            <div
              className={`pipeline-step ${selectedStage === 4 ? 'is-active' : ''}`}
              data-step
              onClick={() => setSelectedStage(4)}
              style={{ cursor: 'pointer' }}
              role="button"
              tabIndex="0"
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && setSelectedStage(4)}
              aria-label="05 Generation Details"
            >
              <div className="step-num">05 GENERATION</div>
              <h3>Synthesize the answer.</h3>
              <p>The top context is injected into the LLM prompt. The generator synthesizes a grounded answer.</p>
              {selectedStage === 4 && (
                <div style={{ marginTop: '14px', padding: '12px', background: 'rgba(215, 255, 79, 0.05)', border: '1px solid rgba(215, 255, 79, 0.2)', borderRadius: '8px', fontSize: '0.74rem' }}>
                  <div style={{ color: 'var(--sw-accent)', fontWeight: 600, marginBottom: '4px' }}>{STAGE_DETAILS[4].specs}</div>
                  <div style={{ color: 'var(--sw-ink-soft)', fontFamily: 'var(--sw-font-mono)' }}>{STAGE_DETAILS[4].tech}</div>
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Technical Flow Diagram */}
        <section className="product-section" style={{ borderBottom: 'none', paddingBottom: '200px' }}>
          <h2 className="product-section__heading reveal-on-scroll">DATA PIPELINE</h2>

          <div className="diagram reveal-on-scroll" style={{ alignItems: 'flex-start' }}>
            <div className="diagram-node" style={{ borderColor: 'var(--sw-accent)' }}>DOCUMENTS</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">INGESTION & CHUNKING</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">EMBEDDINGS</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-row">
              <div className="diagram-node">
                CHROMA<br />
                <span style={{ color: 'var(--sw-ink-soft)', fontSize: '0.7rem' }}>SEMANTIC</span>
              </div>
              <div style={{ fontSize: '1.5rem', color: 'var(--sw-ink-soft)' }}>+</div>
              <div className="diagram-node">
                BM25<br />
                <span style={{ color: 'var(--sw-ink-soft)', fontSize: '0.7rem' }}>KEYWORD</span>
              </div>
            </div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">MERGE</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node" style={{ borderColor: 'var(--sw-accent)' }}>CROSSENCODER RERANKING</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">TOP CONTEXT</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">GENERATION</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node" style={{ background: 'var(--sw-ink)', color: 'var(--sw-bg)' }}>ANSWER</div>
          </div>
        </section>
      </main>

      <Footer />
    </>
  );
}
