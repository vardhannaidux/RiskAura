# Frontend plan (Phase 9)

## Audit (2026-12-13)

**Kept (works today):** React 18 + Vite + TS + Tailwind; one shared session (`lib/api.ts` `useToken`/`useSession`);
one shared WebSocket (`LiveProvider`); lazy-loaded routes; Cytoscape ring graph; Mapbox map (token from root `.env`);
Recharts sparklines + ECharts PSI; AutoAnimate/Framer Motion with reduced-motion support; 44 Vitest tests;
Playwright attack e2e (`dashboard/e2e`).

**Backend API that exists:** gateway `POST /v1/auth/login`, `POST /v1/transactions`, `POST /v1/score`;
case `GET/POST /v1/cases`, `GET /v1/cases/{id}`, `POST /v1/cases/{id}/assign|label`, `GET /v1/accounts/{id}`,
`GET /v1/audit` (admin); scoring `GET /v1/models/health`; attack `GET /v1/attacks`, `POST /v1/attacks/{scenario}`;
realtime `WS /ws` (txn.decision, alerts); every service `/healthz`, `/metrics`.

**Gaps for the brief (no fake data allowed, so these become real endpoints, T59-T62):** paginated transaction
list and detail; coordinates for the map; network-wide mule rings; system health (services, Kafka lag, Redis,
Postgres); model versions and retraining history; per-entity audit; live case updates.

## Library decisions

Added: axios, @tanstack/react-query, zustand, @tanstack/react-table, @tanstack/react-virtual, react-hook-form, zod,
@hookform/resolvers, sonner, date-fns, cmdk, Radix primitives, cytoscape-dagre, @turf/distance + helpers (not the
whole of @turf/turf), @fontsource-variable/inter.

Not added, on purpose: `motion` (framer-motion 15 is already installed; same library, one copy), graphology
(Cytoscape already provides the graph algorithms we need; two graph models would duplicate state), D3 (ECharts +
Recharts cover every chart here), Lottie (no vector animation asset is needed for a data product), Lenis (smooth
scrolling fights scroll-heavy tables and maps; only considered for the static How-it-works page).
