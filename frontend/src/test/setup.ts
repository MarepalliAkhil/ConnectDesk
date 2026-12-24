import '@testing-library/jest-dom/vitest';
import { afterEach, beforeAll, vi } from 'vitest';
import { cleanup, configure } from '@testing-library/react';
import product from '@shared/product.json';

// ConnectDesk ships with the starter's example module off; the starter's own tests use it as their example page.
product.features.notes = true;

// Whole-app renders load many modules on first use; on a busy or slow machine "find…" queries need more than
// the default 1 s.
configure({ asyncUtilTimeout: 5000 });

// matchMedia that honours "(min-width: Npx)" against window.innerWidth. The test browser also
// "prefers reduced motion", so the glass UI renders every animated element in its final state.
function matchMedia(query: string): MediaQueryList {
  const min = /min-width:\s*(\d+)px/.exec(query);
  const matches = min ? window.innerWidth >= Number(min[1]) : /prefers-reduced-motion:\s*reduce/.test(query);
  return {
    matches,
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  } as MediaQueryList;
}

Object.defineProperty(window, 'matchMedia', { writable: true, value: matchMedia });
window.scrollTo = () => undefined;
// No real sockets in unit tests.
class FakeSocket {
  onmessage: ((e: MessageEvent) => void) | null = null;
  onclose: (() => void) | null = null;
  close() {}
}
Object.defineProperty(window, 'WebSocket', { writable: true, value: FakeSocket });
// jsdom has no canvas; axe only uses it to detect icon fonts.
HTMLCanvasElement.prototype.getContext = (() => null) as unknown as HTMLCanvasElement['getContext'];
// Recharts' ResponsiveContainer needs ResizeObserver, which jsdom lacks.
class FakeResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
Object.defineProperty(window, 'ResizeObserver', { writable: true, value: FakeResizeObserver });
document.documentElement.lang = 'en';

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

// Pages load on demand in the app; tests render them synchronously, so fetch every page first.
beforeAll(async () => {
  const { preloadAllPages } = await import('@/lib/lazyPage');
  await import('@/App');
  await preloadAllPages();
}, 60_000);
