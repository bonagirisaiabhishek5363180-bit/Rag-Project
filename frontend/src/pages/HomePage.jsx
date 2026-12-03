import React, { useEffect, useState, useRef } from 'react';
import Navbar from '../components/Navbar';
import { mountLetsScroll } from '../utils/scrub-engine';

export default function HomePage() {
  const [activeStep, setActiveStep] = useState(0);
  const worldRef = useRef(null);

  useEffect(() => {
    document.body.className = 'page-home';
    window.scrollTo(0, 0);

    let cleanupScroll = null;
    if (worldRef.current) {
      cleanupScroll = mountLetsScroll(worldRef.current, {
        brand: null,
        nav: false,
        atmosphere: false,
        diveScroll: 1.5,
        hint: 'SCROLL',
        sections: [
          {
            id: 'scene1',
            label: '01 Ingest',
            still: '/assets/rag_library_base.jpg',
            clip: '/assets/scene1.mp4',
            accent: '#D7FF4F',
            eyebrow: '01 / INGEST',
            title: 'Your knowledge. Deeper answers.',
            body: 'Ask questions across your documents and get accurate, context-aware answers powered by RAG.',
            tags: [],
            cta: {
              primary: { label: 'Try DocSage ↗', href: '/try' },
              secondary: { label: 'Explore ↓', href: '#scene2', jumpTo: 1 },
            },
          },
          {
            id: 'scene2',
            label: '02 Retrieve',
            still: '/assets/rag_library_base.jpg',
            clip: '/assets/scene2.mp4',
            accent: '#D7FF4F',
            eyebrow: '02 / RETRIEVE',
            title: 'Find the context that matters.',
            body: 'Combine semantic vector search with keyword-based BM25 to find the most relevant context, no matter how obscure.',
            tags: ['Vector', 'BM25'],
          },
          {
            id: 'scene3',
            label: '03 Rerank',
            still: '/assets/rag_library_base.jpg',
            clip: '/assets/scene3.mp4',
            accent: '#D7FF4F',
            eyebrow: '03 / RERANK',
            title: 'Keep the strongest evidence.',
            body: 'Our cross-encoder reranking model evaluates every document chunk to ensure only the highest quality context makes it to the LLM.',
            tags: [],
          },
          {
            id: 'scene4',
            label: '04 Generate',
            still: '/assets/rag_library_base.jpg',
            clip: '/assets/scene4.mp4',
            accent: '#D7FF4F',
            eyebrow: '04 / GENERATE',
            title: 'Turn context into an answer.',
            body: 'Powered by Gemini models with high-speed Groq fallback, ensuring ultra-low latency and highly accurate generation.',
            tags: [],
          },
          {
            id: 'scene5',
            label: '05 Answer',
            still: '/assets/rag_library_base.jpg',
            clip: '/assets/scene5.mp4',
            accent: '#D7FF4F',
            eyebrow: '05 / ANSWER',
            title: 'Ask. Understand. Move forward.',
            body: 'Actionable answers perfectly tailored to your query, fully cited with references back to your original source material.',
            tags: [],
          },
        ],
        connectors: [],
      });
    }

    const jumpToScene = (idx) => {
      const divePx = 1.5 * window.innerHeight;
      const targetY = idx * divePx + (idx === 0 ? 0 : divePx * 0.5);
      const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      window.scrollTo({ top: targetY, behavior: reduce ? 'auto' : 'smooth' });
    };

    const handleWorldClick = (e) => {
      const exploreBtn = e.target.closest('a[href="#scene2"]');
      if (exploreBtn) {
        e.preventDefault();
        jumpToScene(1);
      }
    };

    const worldEl = worldRef.current;
    worldEl?.addEventListener('click', handleWorldClick);

    const titleTimer = setTimeout(() => {
      const titles = document.querySelectorAll('.sw-copy__title');
      if (titles.length > 0) {
        titles[0].innerHTML =
          'Your knowledge.<br><span style="color: #B8B6AE">Deeper answers.</span>';
      }
    }, 50);

    const handleScroll = () => {
      const totalDiveHeight = 5 * 1.5 * window.innerHeight;
      if (totalDiveHeight > 0) {
        const scrollProgress = Math.max(0, window.scrollY / totalDiveHeight);
        const stepIndex = Math.min(4, Math.floor(scrollProgress * 5));
        setActiveStep((prev) => (prev !== stepIndex ? stepIndex : prev));
      }
    };

    window.addEventListener('scroll', handleScroll, { passive: true });

    return () => {
      clearTimeout(titleTimer);
      window.removeEventListener('scroll', handleScroll);
      worldEl?.removeEventListener('click', handleWorldClick);
      if (typeof cleanupScroll === 'function') {
        cleanupScroll();
      } else if (worldRef.current) {
        worldRef.current.innerHTML = '';
      }
    };
  }, []);

  const jumpToBottomStep = (idx) => {
    const divePx = 1.5 * window.innerHeight;
    const targetY = idx * divePx + (idx === 0 ? 0 : divePx * 0.5);
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.scrollTo({ top: targetY, behavior: reduce ? 'auto' : 'smooth' });
  };

  return (
    <>
      <div id="top"></div>
      <Navbar showBuiltFor={true} />

      <div className="bottom-footer">
        <div className="footer-left">
          <p className="eyebrow">A CLEARER PATH</p>
          <p>FROM DOCUMENTS TO ANSWERS.</p>
        </div>
        <div className="footer-steps">
          <button type="button" className={`f-step ${activeStep === 0 ? 'active' : ''}`} id="f-step-1" onClick={() => jumpToBottomStep(0)}>
            <div className="step-num">01</div>
            <h4>INGEST</h4>
            <p>Bring your knowledge in.</p>
          </button>
          <button type="button" className={`f-step ${activeStep === 1 ? 'active' : ''}`} id="f-step-2" onClick={() => jumpToBottomStep(1)}>
            <div className="step-num">02</div>
            <h4>RETRIEVE</h4>
            <p>Find the context that matters.</p>
          </button>
          <button type="button" className={`f-step ${activeStep === 2 ? 'active' : ''}`} id="f-step-3" onClick={() => jumpToBottomStep(2)}>
            <div className="step-num">03</div>
            <h4>RERANK</h4>
            <p>Keep the strongest evidence.</p>
          </button>
          <button type="button" className={`f-step ${activeStep === 3 ? 'active' : ''}`} id="f-step-4" onClick={() => jumpToBottomStep(3)}>
            <div className="step-num">04</div>
            <h4>GENERATE</h4>
            <p>Turn context into an answer.</p>
          </button>
          <button type="button" className={`f-step ${activeStep === 4 ? 'active' : ''}`} id="f-step-5" onClick={() => jumpToBottomStep(4)}>
            <div className="step-num">05</div>
            <h4>ANSWER</h4>
            <p>Ask. Understand. Move forward.</p>
          </button>
        </div>
      </div>

      <main id="main-content">
        <div id="world" ref={worldRef}></div>
      </main>
    </>
  );
}
