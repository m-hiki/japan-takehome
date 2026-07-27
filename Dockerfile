# =============================================================================
# シングルコンポーネント構成用 Dockerfile（uv マルチステージ）
#   - マルチコンポーネント構成にする場合はこのファイルを削除し、
#     各コンポーネント配下の Dockerfile を使う。
# =============================================================================

# ---- Stage 1: builder ----
FROM python:3.13-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

# 依存メタデータとソースをコピーして .venv を作成（--frozen で uv.lock 準拠）。
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --python /usr/local/bin/python

# ---- Stage 2: runtime ----
# builder と同一の Debian ベース（bookworm）に固定し glibc 不一致を避ける。
FROM python:3.13-slim-bookworm

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY src /app/src
COPY README.md ./

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONPATH="/app/src"

# 非 root 実行。
RUN groupadd -r app && useradd -r -g app app
USER app

ENTRYPOINT ["app"]
