# batch コンポーネント（uv マルチステージ）。ECS/EventBridge から起動する想定。
FROM python:3.13-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --python /usr/local/bin/python

FROM python:3.13-slim-bookworm

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY src /app/src
COPY README.md ./

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONPATH="/app/src"

RUN groupadd -r app && useradd -r -g app app
USER app

# ECS 側（command override）で `hello --name ...` 等を渡す。
ENTRYPOINT ["batch"]
CMD ["--help"]
