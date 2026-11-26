import React, { useEffect } from 'react';
import { Link } from 'react-router-dom';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { useRevealOnScroll } from '../hooks/useRevealOnScroll';

export default function ProductPage() {
  useEffect(() => {
    document.body.className = 'page-product';
    window.scrollTo(0, 0);
  }, []);

  useRevealOnScroll();

  return (
    <>
      <Navbar />

      <main id="main-content" className="product-page">
        {/* 1. HERO */}
        <header className="product-hero reveal-on-scroll">
          <div className="product-hero__eyebrow">PRODUCT</div>
          <h1 className="product-hero__title">
            Knowledge,<br />with context.
          </h1>
          <p className="product-hero__body">
            Mondroid turns your documents into a searchable knowledge system that can retrieve,
            rank, and synthesize relevant information.
          </p>
          <div>
            <Link to="/try" className="btn-primary" style={{ display: 'inline-block' }}>
              Try Mondroid ↗
            </Link>
          </div>
        </header>

        {/* 2. THE PROBLEM */}
        <section className="product-section">
          <h2 className="problem-statement reveal-on-scroll">
            Finding information isn't the same as understanding it.
          </h2>
          <p className="problem-desc reveal-on-scroll">
            Knowledge is distributed across documents, reports, research papers, and
            scattered notes. Mondroid allows you to ask questions across your entire document
            repository, surfacing the exact context needed to answer complex questions instantly.
          </p>
        </section>

        {/* 3. CAPABILITIES */}
        <section className="product-section">
          <h2 className="product-section__heading reveal-on-scroll">WHAT IT DOES</h2>

          <div className="pipeline-container reveal-on-scroll">
            <div className="pipeline-step is-active" data-step>
              <div className="step-num">01</div>
              <h3>Turns documents into a searchable system.</h3>
              <p>Upload your unstructured data securely. We index it so it's ready to be queried at a moment's notice.</p>
            </div>
            <div className="pipeline-step is-active" data-step>
              <div className="step-num">02</div>
              <h3>Finds relevant information instantly.</h3>
              <p>Ask natural language questions across all your documents to pinpoint the exact paragraphs that matter.</p>
            </div>
            <div className="pipeline-step is-active" data-step>
              <div className="step-num">03</div>
              <h3>Delivers context-aware answers.</h3>
              <p>Get clear, hallucination-free answers perfectly tailored to your query, fully cited with references.</p>
            </div>
          </div>
        </section>

        {/* 4. VISUAL FLOW */}
        <section className="product-section">
          <h2 className="product-section__heading reveal-on-scroll">FROM CHAOS TO CLARITY</h2>

          <div className="diagram reveal-on-scroll" style={{ alignItems: 'flex-start', marginTop: '48px' }}>
            <div className="diagram-row" style={{ gap: '24px' }}>
              <div className="diagram-node">DOCUMENTS</div>
              <div className="diagram-arrow">→</div>
              <div className="diagram-node" style={{ borderColor: 'var(--sw-accent)' }}>KNOWLEDGE</div>
              <div className="diagram-arrow">→</div>
              <div className="diagram-node" style={{ background: 'var(--sw-ink)', color: 'var(--sw-bg)' }}>ANSWER</div>
            </div>
          </div>
        </section>

        {/* 5. FINAL CTA */}
        <section className="product-section" style={{ textAlign: 'center', borderBottom: 'none', paddingBottom: '200px' }}>
          <h2 className="product-hero__title reveal-on-scroll" style={{ margin: '0 auto 16px auto' }}>READY TO ASK?</h2>
          <p className="problem-desc reveal-on-scroll" style={{ margin: '0 auto 48px auto' }}>Your knowledge is already there.</p>
          <div className="reveal-on-scroll">
            <Link to="/try" className="btn-primary" style={{ display: 'inline-block' }}>
              Try Mondroid ↗
            </Link>
          </div>
        </section>
      </main>

      <Footer />
    </>
  );
}
