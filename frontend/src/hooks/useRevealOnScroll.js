import { useEffect } from 'react';

export function useRevealOnScroll() {
  useEffect(() => {
    const revealElements = Array.from(document.querySelectorAll('.reveal-on-scroll'));
    if (!revealElements.length) return;

    const revealVisible = () => {
      const viewportBottom = window.innerHeight * 0.96;
      revealElements.forEach((el) => {
        if (el.classList.contains('is-visible')) return;
        const rect = el.getBoundingClientRect();
        if (rect.top <= viewportBottom) {
          el.classList.add('is-visible');
        }
      });
    };

    revealVisible();

    const revealObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
          }
        });
      },
      {
        threshold: 0.01,
        rootMargin: '80px 0px 40px 0px',
      }
    );

    revealElements.forEach((el) => revealObserver.observe(el));
    window.addEventListener('scroll', revealVisible, { passive: true });
    window.addEventListener('resize', revealVisible, { passive: true });

    return () => {
      revealObserver.disconnect();
      window.removeEventListener('scroll', revealVisible);
      window.removeEventListener('resize', revealVisible);
    };
  }, []);
}
