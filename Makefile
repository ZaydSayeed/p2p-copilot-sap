.PHONY: install test lint fmt run web up down migrate seed match eval eval-extraction index-policy index-policy-hana eval-ai pull-models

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

up:                 ## Start the local stack (Postgres + pgvector, API, web app on :8080)
	docker compose up -d --build

down:               ## Stop the local stack
	docker compose down

pull-models:        ## Download IBM Granite (chat + embeddings) into Ollama
	ollama pull granite3.3:8b && ollama pull granite-embedding:278m

migrate:            ## Apply database migrations
	cd backend && uv run alembic upgrade head

seed:               ## Load 500 synthetic SAP P2P invoices (clears business data first)
	cd backend && uv run python -m app.db.seed --invoices 500 --reset

match:              ## Run the matching engine over the database
	cd backend && uv run python -m app.matching

eval:               ## Score the matching engine vs ground truth and vs standard SAP
	cd backend && uv run python -m app.evaluation.matching --invoices 2000 --baseline

eval-extraction:    ## Score Docling + Granite invoice extraction end to end (needs Ollama)
	cd backend && uv run --extra extraction python -m app.evaluation.extraction --invoices 120

index-policy:       ## Embed the procurement policy into pgvector (needs Ollama)
	cd backend && uv run python -m app.ai.policy

index-policy-hana:  ## Embed the policy into SAP HANA Cloud's vector engine (needs HANA_* in .env)
	cd backend && VECTOR_BACKEND=hana uv run --extra hana python -m app.ai.policy

eval-ai:            ## Score policy Q&A, NL analytics and the explainer on golden sets
	cd backend && uv run python -m app.evaluation.ai_layer

web:                ## Run the React app with hot reload on :5173 (proxies /api to :8000)
	cd frontend && npm run dev
