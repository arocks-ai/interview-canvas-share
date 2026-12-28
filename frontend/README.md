# SysDesignLive — Frontend MVP v1.0

Browser-based collaborative workspace for live system-design interviews, built with React 18, TypeScript, Vite, and Vitest.

## Quick Start

```bash
npm install
npm run dev      # Start local dev server (uses MockBackendService)
npm test         # Run Vitest acceptance test suite
npm run build    # Type-check and build production bundle
```

## Swapping the Mock Backend

All backend calls are centralized behind `IBackendService` in `src/services/backend.ts`.
To connect a real backend, implement `IBackendService` and call `setBackendService(new YourBackendService())` in `src/main.tsx`.
# interview-canvas-share
