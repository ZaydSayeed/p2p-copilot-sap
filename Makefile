.PHONY: install test lint fmt run up down pull-model migrate seed match eval

LLM_MODEL ?= granite3.3:8b

install:            ## Install backend dependencies
	cd backend && uv sync

test:               ## Run the backend test suite
	cd backend && uv run pytest -q

lint:               ## Lint and format-check the backend
	cd backend && uv run ruff check . && uv run ruff format --check .

fmt:                ## Auto-format the backend
	cd backend && uv run ruff check --fix . && uv run ruff format .

run:                ## Run the API locally with reload
	cd backend && uv run uvicorn app.main:app --reload

up:                 ## Start the local stack (Postgres + pgvector, Ollama, API)
	docker compose up -d --build

down:               ## Stop the local stack
	docker compose down

pull-model:         ## Download the Granite model into the local Ollama container
	docker compose exec ollama ollama pull $(LLM_MODEL)

migrate:            ## Apply database migrations
	cd backend && uv run alembic upgrade head

seed:               ## Load 500 synthetic SAP P2P invoices (clears business data first)
	cd backend && uv run python -m app.db.seed --invoices 500 --reset

match:              ## Run the matching engine over the database
	cd backend && uv run python -m app.matching

eval:               ## Score the matching engine vs ground truth and vs standard SAP
	cd backend && uv run python -m app.evaluation.matching --invoices 2000 --baseline
