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
└── Makefile        # Development and build commands
```
# SysDesignLive

SysDesignLive is a real-time collaborative whiteboard for live system-design interviews.

It uses React, TypeScript, FastAPI, SQLAlchemy, and WebSockets.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | React 18, TypeScript, Vite |
| Backend | FastAPI, Python |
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
└── Makefile        # Development and build commands
```

## Prerequisites

- Python and uv
- Node.js and npm
- Git

## Quick Start

### 1. Install dependencies

```bash
make install
```

### 2. Configure the environment

Copy the example environment file:

```bash
cp backend/.env.example backend/.env
```

Update the environment variables as required.

### 3. Start the application

```bash
make dev
```

The application provides the following endpoints:

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| Swagger UI | http://localhost:8000/docs |

**Demo credentials**

- Email: `sarah.miller@company.com`
- Password: `demo1234!`

Use demo credentials for local development only.

## Development Commands

Run the following commands from the repository root.

| Command | Description |
|---|---|
| `make install` | Install frontend and backend dependencies |
| `make dev` | Start frontend and backend |
| `make backend` | Start the FastAPI server |
| `make backend ENV_FILE=.env.prod` | Start backend with an alternative environment file |
| `make frontend` | Start the Vite development server |
| `make test` | Run backend and frontend tests |
| `make build` | Type-check and build the frontend |

## Database Configuration

Configure the database through `DATABASE_URL` in `backend/.env`.

### SQLite (Default)

```dotenv
DATABASE_URL=sqlite:///./sysdesign_live.db
```

### PostgreSQL

Install the PostgreSQL driver:

```bash
uv --directory backend add "psycopg[binary]"
```

Configure the connection:

```dotenv
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/sysdesign_live
```

## API Documentation

The REST and WebSocket API contract is maintained in:

```text
openapi.yaml
```

The interactive REST API documentation is available at:

```text
http://localhost:8000/docs
```

## Testing

Run the complete test suite:

```bash
make test
```

Build the frontend:

```bash
make build
```
## Prerequisites

- Python 3.12+ and `uv`
- Node.js and `npm`
- `make`
- Git

## Quick Start

### 1. Install dependencies

```bash
make install
```

### 2. Configure the environment

Copy the example environment file:

```bash
cp backend/.env.example backend/.env
```

Update the environment variables as required.

### 3. Start the application

```bash
make dev
```

The application provides the following endpoints:

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| Swagger UI | http://localhost:8000/docs |

**Demo credentials**

- Email: `sarah.miller@company.com`
- Password: `demo1234!`

Use demo credentials for local development only.

## Development Commands

Run the following commands from the repository root.

| Command | Description |
|---|---|
| `make install` | Install frontend and backend dependencies |
| `make dev` | Start frontend and backend |
| `make backend` | Start the FastAPI server |
| `make backend ENV_FILE=.env.prod` | Start backend with an alternative environment file under `backend/` |
| `make frontend` | Start the Vite development server |
| `make test` | Run backend and frontend tests |
| `make build` | Type-check and build the frontend |

## Database Configuration

Configure the database through `DATABASE_URL` in `backend/.env`.

### SQLite (Default)

```dotenv
DATABASE_URL=sqlite:///./sysdesign_live.db
```

### PostgreSQL

Install the PostgreSQL driver:

```bash
uv --directory backend add "psycopg[binary]"
```

Configure the connection:

```dotenv
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/sysdesign_live
```

## API Documentation

The REST and WebSocket API contract is maintained in:

```text
openapi.yaml
```

The interactive REST API documentation is available at:

```text
http://localhost:8000/docs
```

## Testing

Run the complete test suite:

```bash
make test
```

Build the frontend:

```bash
make build
```
