# アーキテクチャ

> このファイルはテンプレートのプレースホルダ。プロジェクト固有の設計に置き換える。

## レイヤ構成（Python コンポーネント）

`aistrologer` 準拠のレイヤードアーキテクチャを採用する。依存の向きは上から下への一方向。

```
main.py / cli.py        # エントリポイント（typer CLI / FastAPI app）
  └─ usecase/           # ユースケース（アプリケーションロジックの調停）
       └─ domain/       # ドメインモデル・列挙・ビジネスルール（外部依存なし）
       └─ gateway/      # 外部サービス（LLM / 外部 API）との境界
       └─ repository/   # 永続化（DB / オブジェクトストレージ）との境界
  └─ configs/           # 設定（pydantic-settings）・ロガー
```

- `domain/` は他レイヤに依存しない。
- `gateway/` `repository/` は `domain/` のモデルを入出力に用いる。
- 環境変数は `configs/config.py` の `Settings`（pydantic-settings）経由でのみ参照する。

## コンポーネント構成

- シングルコンポーネント: ルートに 1 つの Python アプリ（`src/` / `test/`）。
- マルチコンポーネント: `batch/`（typer バッチ）・`backend/`（FastAPI API）・`frontend/`（React SPA）。

## デプロイ

- 各コンポーネントを Docker イメージとしてビルドし、AWS ECR に push。
- ECS Fargate 上で実行（バッチは EventBridge Scheduler、API/フロントは常駐サービス）。
- インフラは `infra/aws`（Terraform）で管理。詳細は [`../infra/aws/README.md`](../infra/aws/README.md)。
