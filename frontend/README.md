# SysDesignLive — Frontend

Browser-based collaborative workspace for live system-design interviews, built with React 18, TypeScript, Vite, and Vitest.

## Quick Start

```bash
npm install
npm run dev      # Start Vite dev server (proxies /api -> http://localhost:8000)
npm test         # Run Vitest test suite
npm run build    # Type-check and build production bundle
```

Set `VITE_API_BASE_URL` if your backend is hosted on a different origin (defaults to same-origin `/api/v1`, proxied to `http://localhost:8000` in development).

## Backend Service Architecture

All backend calls are centralized behind `IBackendService` in `src/services/backend.ts`.
By default, `getBackendService()` uses `HttpBackendService` (`src/services/httpBackend.ts`), which connects to the FastAPI backend over REST + WebSocket (`v1`).
To switch to the in-memory mock service for offline testing, call `setBackendService(new MockBackendService())` in `src/main.tsx`.
