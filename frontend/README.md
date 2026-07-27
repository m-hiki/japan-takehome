# frontend

Vite + React + TypeScript による SPA のテンプレート。パッケージマネージャ / ランタイムには
[bun](https://bun.sh/) を使用する。

## セットアップ

```bash
bun install
```

## 開発

開発サーバを起動する（デフォルト http://localhost:5173 ）。

```bash
bun run dev
```

## ビルド

型チェック（`tsc -b`）の後に本番用バンドルを `dist/` へ出力する。

```bash
bun run build
```

ビルド結果のプレビュー:

```bash
bun run preview
```

## テスト・検証

```bash
bun run lint       # ESLint
bun run typecheck  # tsc --noEmit による型チェック
bun run test       # Vitest（jsdom + Testing Library）
```

## Docker

マルチステージビルドで本番用イメージを作成し、nginx で静的配信する。

```bash
docker build -t frontend .
docker run --rm -p 8080:80 frontend
```
