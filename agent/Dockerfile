
FROM node:26-slim AS page
WORKDIR /page
COPY agent/frontend/package.json agent/frontend/package-lock.json ./
RUN npm ci
COPY agent/frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY dagster_project/pyproject.toml dagster_project/pyproject.toml
RUN uv sync --locked --only-group agent

COPY agent/*.py agent/instructions.md agent/
COPY agent/data/ agent/data/
COPY agent/answers/ agent/answers/
COPY agent/web/ agent/web/
COPY --from=page /page/dist agent/frontend/dist

RUN useradd --system agent && mkdir /data && chown agent /data
USER agent

EXPOSE 8000
CMD ["uvicorn", "agent.web.server:app", "--host", "0.0.0.0", "--port", "8000"]
