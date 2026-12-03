import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { mountLetsScroll } from '../utils/scrub-engine';

describe('scroll scene controls', () => {
  let originalMatchMedia;
  let originalRequestAnimationFrame;
  let originalCancelAnimationFrame;
  let originalScrollTo;

  beforeEach(() => {
    originalMatchMedia = window.matchMedia;
    originalRequestAnimationFrame = window.requestAnimationFrame;
    originalCancelAnimationFrame = window.cancelAnimationFrame;
    originalScrollTo = window.scrollTo;
    window.matchMedia = vi.fn(() => ({ matches: false }));
    window.requestAnimationFrame = vi.fn(() => 1);
    window.cancelAnimationFrame = vi.fn();
    window.scrollTo = vi.fn();
  });

  afterEach(() => {
    document.getElementById('sw-css')?.remove();
    document.body.innerHTML = '';
    window.matchMedia = originalMatchMedia;
    window.requestAnimationFrame = originalRequestAnimationFrame;
    window.cancelAnimationFrame = originalCancelAnimationFrame;
    window.scrollTo = originalScrollTo;
  });

  it('moves Explore to the next scene instead of its fixed footer item', () => {
    const container = document.createElement('div');
    document.body.appendChild(container);

    const unmount = mountLetsScroll(container, {
      nav: false,
      atmosphere: false,
      diveScroll: 1,
      sections: [
        {
          title: 'First scene',
          cta: {
            secondary: {
              label: 'Explore',
              href: '#f-step-2',
              jumpTo: 1,
            },
          },
        },
        { title: 'Next scene' },
      ],
    });

    const explore = container.querySelector('.sw-btn--ghost');
    const click = new MouseEvent('click', { bubbles: true, cancelable: true });
    explore.dispatchEvent(click);

    expect(click.defaultPrevented).toBe(true);
    expect(window.scrollTo).toHaveBeenCalledWith({
      top: window.innerHeight * 1.5,
      behavior: 'smooth',
    });

    unmount();
  });
});
