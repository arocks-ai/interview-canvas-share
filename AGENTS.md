# Agent Guidelines

These instructions apply to all code changes in this repository.

## 1. General Engineering Rules

- Follow the existing project architecture and coding conventions.
- Keep frontend and backend implementations consistent with `openapi.yaml`.
- Avoid unnecessary dependencies and unrelated code changes.
- Do not introduce breaking API changes without updating all affected components.
- Keep implementation changes focused on the requested task.

## 2. Backend Development

- Use `uv` for Python dependency management and command execution.
- Do not use `pip` directly to manage project dependencies.
- Run backend commands from the repository root using `uv --directory backend`.

Examples:

```bash
uv --directory backend sync
uv --directory backend add <package>
uv --directory backend run python <script>
uv --directory backend run pytest -v
```

### Architecture and Code Organization

- Keep code organized by responsibility.
- Use the existing module structure:
  - `app/routers` — API endpoints (REST and WebSocket).
  - `app/models` — Pydantic domain models and request/response schemas.
  - `app/store` — SQLAlchemy ORM models (`database.py`), data access, persistence, and room management.
  - `app/auth` — Authentication and authorization.
  - `app/config.py` — Application configuration.
- Keep SQLAlchemy models and queries database-agnostic.
- Support SQLite as the default database and PostgreSQL through `DATABASE_URL`.

### Configuration and Environment

- Environment files are located under `backend/`.
- Support `.env` as the default environment file.
- Support environment overrides through `ENV_FILE` or `--env-file`.
- Raise an explicit error when a required environment file is missing.
- Do not hardcode secrets or environment-specific configuration.

## 3. Frontend Development

- Use `npm` for frontend dependency management and execution.
- Use the existing React 18 and TypeScript conventions.
- Route all API and real-time communication through `IBackendService`.
- Use `HttpBackendService` as the default backend implementation.
- Avoid direct API or WebSocket calls from UI components.

## 4. API and Integration

- Treat `openapi.yaml` as the shared API contract.
- Keep the following components synchronized:
  - OpenAPI specification.
  - Backend REST and WebSocket implementations.
  - Frontend API client.
- Update API contracts and affected implementations together.
- Maintain backward compatibility where possible.

## 5. Testing and Verification

Before completing a code change:

1. Run relevant backend tests.
2. Run relevant frontend tests.
3. Run `make test`.
4. Run `make build`.
5. Resolve failures introduced by the changes.
6. Report any remaining failures or verification limitations.

Do not report a successful test or build unless it was actually executed successfully.

## 6. Completion Requirements

When finishing a task:

- Summarize the changes.
- Identify important files modified.
- Report tests and build commands executed.
- Report any known limitations or outstanding issues.
