FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/
ENV UV_PYTHON=3.12 UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages packages
COPY services services
COPY evals evals
RUN uv sync --locked --no-dev --package voice-gateway --no-editable
COPY client client
RUN useradd --no-create-home app
USER app
CMD ["sh", "-c", "exec .venv/bin/uvicorn voice_gateway.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips '*'"]