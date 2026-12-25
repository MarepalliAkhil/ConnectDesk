/// <reference types="vitest/config" />
import { copyFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vite';
import product from '../shared/product.json';
import { readVercelConfig, vercelConfigProblems, websocketOrigin } from './build/vercelConfig';

const here = (path: string) => fileURLToPath(new URL(path, import.meta.url));
const vercel = readVercelConfig(here('./vercel.json'));
/** Optional files, used only when they exist: your photo and resume for the About me section. */
const optional = (name: string) => (existsSync(here(`./public/about/${name}`)) ? `/about/${name}` : '');

const escapeHtml = (text: string) => text.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

/** Fills the %PRODUCT_...% placeholders of index.html from shared/product.json. */
function productHtml(): Plugin {
  return {
    name: 'product-html',
    transformIndexHtml(html) {
      return html
        .replaceAll('%PRODUCT_NAME%', escapeHtml(product.name))
        .replaceAll('%PRODUCT_TAGLINE%', escapeHtml(product.tagline))
        .replaceAll('%PRODUCT_DESCRIPTION%', escapeHtml(product.description))
        .replaceAll('%PRODUCT_PRIMARY%', product.colors.primary)
        .replaceAll('%PRODUCT_SLUG%', product.slug);
    },
  };
}

/**
 * On Vercel (VERCEL=1) the build fails while vercel.json still names the placeholder Render address.
 * dist/404.html is a copy of index.html, so unknown addresses get a real 404 status and the app's own
 * "page not found" screen.
 */
function deployment(): Plugin {
  let outDir = 'dist';
  return {
    name: 'deployment',
    apply: 'build',
    configResolved(config) {
      outDir = config.build.outDir;
    },
    buildStart() {
      const problems = vercelConfigProblems(vercel);
      if (!problems.length) return;
      if (process.env.VERCEL === '1') this.error(problems.join(' '));
      this.warn(`Not deployable yet: ${problems.join(' ')}`);
    },
    closeBundle() {
      const index = join(outDir, 'index.html');
      if (existsSync(index)) copyFileSync(index, join(outDir, '404.html'));
    },
  };
}

const backend = process.env.VITE_API_PROXY ?? 'http://127.0.0.1:8000';
const proxy = {
  '/api': { target: backend, changeOrigin: false },
  '/robots.txt': { target: backend, changeOrigin: false },
  '/ws': { target: backend.replace(/^http/, 'ws'), ws: true, changeOrigin: false },
};

export default defineConfig({
  plugins: [react(), productHtml(), deployment()],
  define: {
    // Live updates connect straight to Render (Vercel cannot proxy WebSockets); see build/vercelConfig.ts.
    __RENDER_WS_ORIGIN__: JSON.stringify(websocketOrigin(vercel)),
    __ABOUT_PHOTO__: JSON.stringify(optional('me.webp')),
    __ABOUT_RESUME__: JSON.stringify(optional('resume.pdf')),
  },
  build: { sourcemap: false },
  resolve: { alias: { '@': here('./src'), '@shared': here('../shared') } },
  server: {
    port: 5173,
    strictPort: true, // the backend trusts exactly this address (SITE_URL)
    fs: { allow: ['..'] },
    proxy,
  },
  // npm run build, then npm run preview: the production build on the same address, for Lighthouse.
  preview: { port: 5173, strictPort: true, proxy },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
    testTimeout: 60_000, // generous: the call-centre tests replay whole calls, and some PCs are several times slower
  },
});
