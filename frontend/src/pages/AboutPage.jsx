import React, { useEffect } from 'react';
import { Link } from 'react-router-dom';
import Navbar from '../components/Navbar';
import Footer from '../components/Footer';
import { useRevealOnScroll } from '../hooks/useRevealOnScroll';

export default function AboutPage() {
  useEffect(() => {
    document.body.className = 'page-about';
    window.scrollTo(0, 0);
  }, []);

  useRevealOnScroll();

  return (
    <>
      <Navbar />

      <main id="main-content" className="about-layout">
        <article className="about-content">
          <h1 className="reveal-on-scroll">The Project</h1>

          <h2 className="reveal-on-scroll">What is Mondroid?</h2>
          <p className="reveal-on-scroll">
            Mondroid is an advanced Retrieval-Augmented Generation (RAG) system. At its core, it is a bridge between
            static text repositories and intelligent synthesis, designed to parse complex documents and answer questions
            with high precision and citations.
          </p>

          <h2 className="reveal-on-scroll">The Problem</h2>
          <p className="reveal-on-scroll">
            Information overload is a persistent challenge. While generative AI models are incredibly articulate, they
            suffer from hallucinations and lack context regarding private, specialized, or up-to-date data. Finding an
            exact answer buried in thousands of pages of documentation using standard keyword searches is inefficient and
            prone to error.
          </p>

          <h2 className="reveal-on-scroll">The Idea</h2>
          <p className="reveal-on-scroll">
            The project was born out of the necessity to ground generative AI in reality. By combining semantic
            understanding with exact-match retrieval, the goal was to build a system that not only reads your documents
            but understands the nuance and context behind every paragraph, delivering answers rather than search results.
          </p>

          <h2 className="reveal-on-scroll">The Technology</h2>
          <p className="reveal-on-scroll">
            Mondroid leverages a hybrid retrieval architecture. It uses ChromaDB for dense vector embeddings and BM25 for
            sparse keyword matching. These streams are merged and rescored using a CrossEncoder model, guaranteeing that
            the context provided to the final generative layer (powered by models like Gemini) is of the highest possible
            quality.
          </p>

          <div className="reveal-on-scroll" style={{ marginTop: '80px', textAlign: 'center' }}>
            <Link to="/try" className="btn-primary" style={{ display: 'inline-block' }}>
              Explore the Product ↗
            </Link>
          </div>
        </article>
      </main>

      <Footer />
    </>
  );
}
