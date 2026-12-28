.PHONY: help install install-backend install-frontend backend frontend dev test test-backend test-frontend build

BACKEND_PORT ?= 8000
ENV_FILE ?= .env

help: ## Show available make targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

install: install-backend install-frontend ## Install backend and frontend dependencies

install-backend: ## Sync backend Python dependencies with uv
	uv --directory backend sync

install-frontend: ## Install frontend Node dependencies
	npm --prefix frontend install

backend: ## Start FastAPI backend dev server (override ENV_FILE=.env.prod, BACKEND_PORT=8000)
	@test -f backend/$(ENV_FILE) || { echo "Error: env file 'backend/$(ENV_FILE)' not found." >&2; exit 1; }
	uv --directory backend run uvicorn main:app --reload --host 0.0.0.0 --port $(BACKEND_PORT) --env-file $(ENV_FILE)

frontend: ## Start Vite frontend dev server (port 5173)
	npm --prefix frontend run dev

dev: ## Run backend and frontend dev servers together (override ENV_FILE=.env.prod)
	@trap 'kill 0' EXIT INT TERM; \
	$(MAKE) backend ENV_FILE=$(ENV_FILE) BACKEND_PORT=$(BACKEND_PORT) & \
	$(MAKE) frontend & \
	wait

test: test-backend test-frontend ## Run all backend and frontend tests

test-backend: ## Run backend pytest suite
	uv --directory backend run pytest -v

test-frontend: ## Run frontend Vitest suite
	npm --prefix frontend test

build: ## Type-check and build frontend production bundle
	npm --prefix frontend run build
