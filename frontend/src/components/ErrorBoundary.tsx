import { Component, type ReactNode } from 'react';
import { buttonClass } from './ui';

/** The last resort: a page that crashed, or a page file that is gone after a new release. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="mx-auto flex min-h-dvh max-w-md flex-col items-start justify-center gap-4 px-6">
        <h1 className="font-display text-2xl font-semibold text-ink">This page stopped working</h1>
        <p className="text-ink-soft">There may be a new version of the site. Reloading usually fixes it.</p>
        <button type="button" className={buttonClass('primary')} onClick={() => window.location.reload()}>
          Reload the page
        </button>
      </main>
    );
  }
}
