# syntax=docker/dockerfile:1

# --- ビルドステージ ---
# bun を使って依存関係のインストールと本番ビルドを行う
FROM oven/bun:1 AS build
WORKDIR /app

# ロックファイルを含めて依存定義を先にコピーし、キャッシュを効かせる
COPY package.json bun.lock ./
RUN bun install --frozen-lockfile

# ソースをコピーしてビルド
COPY . .
RUN bun run build

# --- ランタイムステージ ---
# 静的ファイルを nginx で配信する
FROM nginx:alpine AS runtime
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
