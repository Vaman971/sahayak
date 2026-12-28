.PHONY: install fmt lint typecheck test check run client infra-up infra-down eval-vad

SRC := packages/core/src services/voice-gateway/src evals/src

install:
	uv sync --all-packages
	uv run pre-commit install

fmt:
	uv run ruff format .
	uv run ruff check --fix .

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy $(SRC)

test:
	uv run pytest

eval-vad:
	uv run python -m sahayak_evals.vad data/vad $(ARGS)

eval-gate:
	uv run python -m sahayak_evals.vad data/vad --classifier silero --min-f1 0.92 --max-false-starts 0 --name gate

eval-trips:
	uv run python -m sahayak_evals.trips $(ARGS)

check: lint typecheck test

run:
	uv run uvicorn voice_gateway.main:create_app --factory --reload --port 8000

client:
	uv run python -m http.server 5173 --directory client --bind 127.0.0.1

infra-up:
	docker compose up -d --wait

infra-down:
	docker compose down