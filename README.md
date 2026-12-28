# SysDesignLive

SysDesignLive is a real-time collaborative whiteboard for live system-design interviews.

It uses React, TypeScript, FastAPI, SQLAlchemy, and WebSockets.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | React 18, TypeScript, Vite |
| Backend | FastAPI, Python 3.12+ |
| Database | SQLAlchemy 2, SQLite / PostgreSQL |
| Authentication | bcrypt, JWT |
| Real-time communication | WebSockets |
| Frontend testing | Vitest |
| Backend testing | pytest |
| Python dependency management | uv |

## Repository Structure

```text
.
├── frontend/       # React application
├── backend/        # FastAPI application
├── openapi.yaml    # REST and WebSocket API contract
├── Dockerfile      # Multi-stage frontend + backend container build
└── Makefile        # Development and build commands
```

## Prerequisites

- Python 3.12+ and `uv`
- Node.js and `npm`
- `make`, Git, and Docker (optional, for containerized runs)

## Build & deploy 

### Local build & run 
```bash
make install
make dev
```

- **Frontend**: `http://localhost:5173` | **Backend API**: `http://localhost:8000` | **Swagger UI**: `http://localhost:8000/docs`
- **Demo credentials** (local dev only): `sarah.miller@company.com` / `demo1234!`

### Docker build and run

Build the image, replace any running container, and start the app (serves both frontend and API on `http://localhost:8001`):

```bash
docker build -f Dockerfile -t sysdesign-live .
docker rm -f sysdesign-live 2>/dev/null || true
docker run -d --name sysdesign-live -p 8001:8000 sysdesign-live
```

### Other build & run Commands

| Command | Description |
|---|---|
| `make install` | Install frontend and backend dependencies |
| `make dev` | Start frontend and backend together |
| `make backend` | Start FastAPI server (override with `ENV_FILE=.env.prod`) |
| `make frontend` | Start Vite dev server |
| `make test` | Run backend pytest and frontend Vitest suites |
| `make build` | Type-check and build the frontend |

### Notes

- **SQLite (default)** in `backend/.env`: `DATABASE_URL=sqlite:///./sysdesign_live.db`
- **PostgreSQL**: run `uv --directory backend add "psycopg[binary]"` and set `DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/sysdesign_live`
- **API contract**: `openapi.yaml` (interactive docs at `http://localhost:8000/docs`)
