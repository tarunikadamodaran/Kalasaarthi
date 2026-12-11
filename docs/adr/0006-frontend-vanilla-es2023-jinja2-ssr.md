# ADR-0006: Frontend Architecture — Vanilla ES2023 Web Components + Jinja2 SSR

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
Hard constraints forbid TypeScript, React, Vue, and Tailwind CDN, while requiring JSDoc typing checked by `tsc --checkJs`, crawlable SEO buyer product pages, a low-literacy icon/voice-first seller PWA with offline draft queue, Chart.js analytics, < 150 KB gzipped JS per route, and WCAG 2.2 AA compliance.

## Decision
- **Buyer Product Pages & Catalog Entry:** Server-rendered HTML via FastAPI **Jinja2** templates with JSON-LD `Product` schema, OpenGraph, `hreflang` (`en`/`hi`/`ta`), `sitemap.xml`, and `robots.txt`, progressively enhanced with lightweight ES2023 modules (SSE live stock updates, cart actions).
- **Seller Studio & Interactive App:** Vanilla **ES2023** modules bundled by **Vite** (strictly < 150 KB gzipped JS per route):
  - `js/api/client.js`: fetch wrapper, `AbortController` timeouts, single-flight 401 refresh-and-retry queue, normalized error taxonomy.
  - `js/state/store.js`: minimal observable pub-sub store.
  - `js/router/`: History-API SPA router for seller flows.
  - `js/components/`: Custom Elements (Web Components) using `textContent` or safe DOM builders (no untrusted `innerHTML`, enforced by `eslint-plugin-no-unsanitized`).
  - `js/i18n/`: JSON catalogs (`en`, `hi`, `ta`), pluralization, and `Intl` number/currency formatting.
  - `js/pwa/`: Service Worker + IndexedDB offline draft queue with Background Sync fallback.
- **Styling & Fonts:** Hand-written modern CSS3 (`@layer`, custom properties, container queries, logical properties, dark mode, `prefers-reduced-motion`) and self-hosted subsetted Noto Sans Tamil & Noto Sans Devanagari.

## Consequences
- Search engines index full product markup without JS execution.
- Low-end Android devices get fast LCP (< 2.5s) and offline tolerance without framework bundle bloat.
