import { createElement, lazy, type ComponentType } from 'react';

/**
 * Pages load on demand: each page is its own file, fetched the first time it is opened, so the first
 * visit downloads a fraction of the app. Once a page's file is in, it renders straight away (no loading
 * flash on the next visit). `preloadAllPages()` fetches every page up front: the tests use it so pages
 * render synchronously.
 */
const preloaders: Array<() => Promise<unknown>> = [];

export function lazyPage<P extends object>(load: () => Promise<ComponentType<P>>): ComponentType<P> {
  let ready: ComponentType<P> | null = null;
  const preload = () =>
    load().then((component) => {
      ready = component;
      return component;
    });
  const Lazy = lazy(() => preload().then((component) => ({ default: component }))) as unknown as ComponentType<P>;
  function Page(props: P) {
    return createElement(ready ?? Lazy, props);
  }
  preloaders.push(preload);
  return Page;
}

export function preloadAllPages(): Promise<unknown[]> {
  return Promise.all(preloaders.map((preload) => preload()));
}
