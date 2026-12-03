import React, { useState, useEffect } from 'react';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { useRevealOnScroll } from '../hooks/useRevealOnScroll';

const PIPELINE_STAGES = [
  {
    id: 'ingestion',
    stepNum: '01 INGESTION & CHUNKING',
    ariaLabel: '01 Ingestion and Chunking Details',
    title: 'Process structure-aware documents.',
    description:
      'Documents are parsed cleanly with section paths and tables preserved into overlapping chunks per workspace.',
    specs: 'Structure-Aware Chunking (size: 800 chars, overlap: 150) • Preserves headers, units & Markdown tables',
    tech: 'doc_loader.py & retrieval/structure.py (PDF, PPTX, DOCX, MD, TXT)',
  },
  {
    id: 'embeddings',
    stepNum: '02 EMBEDDINGS',
    ariaLabel: '02 Embeddings Details',
    title: 'Map meaning to dense vectors.',
    description:
      'Chunks and structural section headers are encoded into dense vector embeddings inside tenant-isolated indices.',
    specs: 'Dense Vectors: 384 dimensions • Model: sentence-transformers/all-MiniLM-L6-v2',
    tech: 'HuggingFace Embeddings + Leaf Section-Path Index (retrieval/vector_search.py)',
  },
  {
    id: 'retrieval',
    stepNum: '03 STAIR HYBRID RETRIEVAL',
    ariaLabel: '03 STAIR Hybrid Retrieval Details',
    title: 'Section-Aware Chroma + BM25',
    description:
      'STAIR scores leaf sections first, then fuses section-focused and global Chroma + BM25 results with Reciprocal Rank Fusion.',
    specs: 'Reciprocal Rank Fusion (K=60) • Section + Global Pool + List Continuation Expansion',
    tech: 'retrieval/structure_retrieval.py + retrieval/bm25_search.py + retrieval/continuation.py',
  },
  {
    id: 'reranking',
    stepNum: '04 RERANKING & ANSWER GATE',
    ariaLabel: '04 Reranking and Answer Gate Details',
    title: 'Max-Passage Precision & Gate',
    description:
      'Overlapping passage windows are scored by a CrossEncoder and checked against relevance floor and document-margin gates.',
    specs: 'Cross-Attention • ms-marco-MiniLM-L-6-v2 • Top-K: 8 • Margin Gate (ROUTE_MARGIN=3.5)',
    tech: 'retrieval/reranker.py (passage_windows) + retrieval/gate.py',
  },
  {
    id: 'generation',
    stepNum: '05 GENERATION & VERIFICATION',
    ariaLabel: '05 Generation and Verification Details',
    title: 'Synthesize and verify every claim.',
    description:
      'Evidence-labelled excerpts feed Gemini (with automatic Groq fallback), followed by anchor and claim-level verification.',
    specs: 'Gemini Primary + Groq Fallback • Subject Anchor Check • Second-Look & Sentence Verification',
    tech: 'rag_pipe_line.py (gemini-3.1-flash-lite / openai/gpt-oss-20b) + retrieval/anchors.py + retrieval/llm_verify.py',
  },
];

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
        threshold: 0.4,
        rootMargin: '-15% 0px -30% 0px',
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
            Explore the STAIR hybrid retrieval, confidence gating, and multi-layer verification architecture behind DocSage.
          </p>
        </header>

        <section className="product-section">
          <h2 className="product-section__heading reveal-on-scroll">THE ARCHITECTURE</h2>

          <div className="pipeline-container reveal-on-scroll" style={{ marginTop: '48px' }}>
            {PIPELINE_STAGES.map((stage, index) => {
              const isActive = selectedStage === index;
              return (
                <div
                  key={stage.id}
                  className={`pipeline-step ${isActive ? 'is-active' : ''}`}
                  data-step
                  onClick={() => setSelectedStage(index)}
                  style={{ cursor: 'pointer' }}
                  role="button"
                  tabIndex="0"
                  aria-expanded={isActive}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      setSelectedStage(index);
                    }
                  }}
                  aria-label={stage.ariaLabel}
                >
                  <div className="step-num">{stage.stepNum}</div>
                  <h3>{stage.title}</h3>
                  <p>{stage.description}</p>
                  {isActive && (
                    <div className="pipeline-stage-detail">
                      <div className="pipeline-stage-detail__specs">{stage.specs}</div>
                      <div className="pipeline-stage-detail__tech">{stage.tech}</div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>

        {/* Technical Flow Diagram */}
        <section className="product-section" style={{ borderBottom: 'none', paddingBottom: '140px' }}>
          <h2 className="product-section__heading reveal-on-scroll">DATA PIPELINE</h2>

          <div className="diagram reveal-on-scroll" style={{ alignItems: 'flex-start' }}>
            <div className="diagram-node diagram-node--accent">DOCUMENTS</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">STRUCTURE-AWARE CHUNKING (800 CHARS)</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">EMBEDDINGS &amp; LEAF SECTION INDEX</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-row">
              <div className="diagram-node">
                CHROMA
                <span className="diagram-node__sub">SEMANTIC VECTOR</span>
              </div>
              <div style={{ fontSize: '1.5rem', color: 'var(--sw-ink-soft)' }}>+</div>
              <div className="diagram-node">
                BM25
                <span className="diagram-node__sub">LEXICAL KEYWORD</span>
              </div>
            </div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">STAIR RRF MERGE + CONTINUATION</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node diagram-node--accent">MAX-PASSAGE CROSS-ENCODER RERANKING</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">CONFIDENCE ANSWER GATE</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node">GEMINI / GROQ + ANCHOR &amp; CLAIM VERIFICATION</div>
            <div className="diagram-arrow">↓</div>
            <div className="diagram-node diagram-node--solid">GROUNDED ANSWER + CITATIONS</div>
          </div>
        </section>
      </main>

      <Footer />
    </>
  );
}
