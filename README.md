# プロジェクトテンプレート

Python（バッチ / API）と React フロントエンドを、AWS ECS 上で運用する前提の
プロジェクトテンプレート。**シングルコンポーネント構成**と
**マルチコンポーネント構成**のどちらにも対応する。

> このテンプレートを使ったら、この見出しと概要を各プロジェクトの内容に書き換える。

## AI エージェント設定について

AI エージェント（Claude Code / Codex 等）の設定は
[dev-ai-platform](https://github.com/m-hiki/dev-ai-platform) で一元管理する。
このテンプレートには AI 固有の設定（`.claude/` 配下の共有設定・skills 等）は含めない。
各プロジェクトの `AGENTS.md` は dev-ai-platform の `templates/AGENTS.project.md` を雛形とする。

## ディレクトリ構成

### 共通（両構成で使う）

```
.github/            # GitHub Actions（ci.yml / cd-*.yaml）と PR テンプレート
docs/               # 設計ドキュメント
testdata/           # テスト用の固定データ
infra/aws/          # Terraform（ECR / ECS / OIDC）
.gitignore
.python-version
Makefile            # 開発コマンドは全て make 経由
README.md
```

### シングルコンポーネント構成

ルート直下に 1 つの Python アプリを置く。

```
Dockerfile
pyproject.toml
src/app/            # configs / domain / usecase / gateway / repository / main.py
test/
```

### マルチコンポーネント構成

コンポーネントごとにディレクトリを分ける。

```
batch/              # typer バッチ（src/ test/ Dockerfile pyproject.toml）
backend/            # FastAPI API（src/ test/ Dockerfile pyproject.toml）
frontend/           # Vite + React + TypeScript（bun 管理）
```

## 構成の選び方

このテンプレートは両構成のファイルを同梱している。**利用開始時に不要な方を削除する。**

- **シングルにする場合**: `batch/` `backend/` `frontend/` を削除し、ルートの
  `Dockerfile` `pyproject.toml` `src/` `test/` を使う。
- **マルチにする場合**: ルートの `Dockerfile` `pyproject.toml` `src/` `test/` を削除し、
  必要なコンポーネントディレクトリを残す（不要なコンポーネントは削除）。

削除後、`Makefile` 冒頭の変数を構成に合わせて編集する（下記）。

## セットアップ

前提: [uv](https://docs.astral.sh/uv/)、[bun](https://bun.sh/)（frontend を使う場合）、
Docker、Terraform（インフラ操作時）。

```bash
make sync   # 各 Python コンポーネントの uv sync と frontend の bun install
```

環境変数は各コンポーネント直下の `.env`（`direnv` でメモリ展開）で管理し、コミットしない。
共有するのはキー一覧のみとする。テンプレートで必要な変数は最小構成では `ENV` と `LOG_LEVEL`。

## 開発コマンド（Makefile 経由）

`Makefile` 冒頭で対象を指定する。

```make
# シングル構成
PY_COMPONENTS := .
FRONTEND      :=
# マルチ構成（例）
PY_COMPONENTS := batch backend
FRONTEND      := frontend
```

| コマンド | 内容 |
| --- | --- |
| `make sync` | 依存関係の同期（uv sync / bun install） |
| `make lint` | ruff による lint |
| `make format` / `make format-check` | ruff フォーマット（適用 / チェック） |
| `make type-check` | mypy 型チェック |
| `make test` | pytest（+ frontend の vitest） |
| `make check` | lint + format-check + type-check（+ frontend lint/typecheck） |
| `make fix` | lint --fix + format の自動修正 |
| `make pipeline` | `check` + `test`。**CI が呼ぶターゲット** |

## CI / CD（GitHub Actions）

- `.github/workflows/ci.yml`（**必須**）: push / PR で `make pipeline` を実行する。
  各チェックの起動は Makefile 経由に統一している。
- `.github/workflows/cd-{batch,frontend,backend}-{dev,prod}.yaml`: デプロイ用テンプレート。
  GitHub OIDC で AWS ロールを assume した後、**build / push のロジックは Makefile
  （`make image-release`）に委譲する**。これにより GitHub Actions が使えないときも
  同じ処理をローカルから実行できる。
  - `dev`: `main` への push（対象パス変更時）＋手動実行。
  - `prod`: 手動実行のみ（事故防止）。
  - 事前に GitHub Environment（`dev` / `prod`）へ変数 `AWS_ROLE_ARN` を設定する。
  - 各ファイル冒頭の `ECR_REPO`（`CHANGE_ME-*`）と `BUILD_CONTEXT` を実際の構成に合わせる。
  - 使わないコンポーネントの cd ファイルは削除する。

### Docker ビルド / ECR push（Makefile 経由）

CI・ローカルのどちらからも同じ Makefile ターゲットで実行する。

| コマンド | 用途 |
| --- | --- |
| `make image-release ECR_REPO=... COMPONENT=... REGISTRY=... TAG=...` | build + push（認証済み前提。**CI が呼ぶ**） |
| `make image-deploy ...` | login + build + push（ローカル用の汎用ターゲット） |
| `make deploy-batch` / `deploy-backend` / `deploy-frontend` / `deploy-single` | コンポーネント別のローカル実行ショートカット |

ローカル実行時は AWS 認証情報（`AWS_PROFILE`）と、レジストリ算出用の `AWS_ACCOUNT` を渡す。

```bash
# 例: batch を手元から dev アカウントへ push（GitHub Actions が落ちたときの代替）
make deploy-batch PROJECT=myapp AWS_ACCOUNT=123456789012 AWS_PROFILE=myapp-dev
```

`PROJECT` は ECR リポジトリ名のプレフィックスで、`infra/aws` の `project` 変数および
cd ワークフローの `ECR_REPO` と一致させる。`TAG` の既定値は git の短縮 SHA。

## インフラ（Terraform）

`infra/aws/` に ECR / ECS / GitHub OIDC の Terraform を置く。詳細は
[`infra/aws/README.md`](infra/aws/README.md)。`project` と `github_repo` を設定し、
ECR リポジトリ名を cd ワークフローの `ECR_REPO` と一致させる。

## アーキテクチャ

Python コンポーネントはレイヤードアーキテクチャを採用する。詳細は
[`docs/architecture.md`](docs/architecture.md)。
