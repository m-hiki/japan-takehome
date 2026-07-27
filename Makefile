# =============================================================================
# テンプレート共通 Makefile
#   - 開発コマンドは全て make 経由で実行する（CI も `make pipeline` を呼ぶ）。
#   - レイアウトに合わせて下記の変数を編集し、不要な構成は削除する。
#
#   シングルコンポーネント構成:
#       PY_COMPONENTS := .
#       FRONTEND      :=
#   マルチコンポーネント構成:
#       PY_COMPONENTS := batch backend
#       FRONTEND      := frontend
# =============================================================================

PY_COMPONENTS ?= .
FRONTEND      ?=

# ECR リポジトリ名のプレフィックス。infra/aws の project 変数と揃える。
PROJECT ?= CHANGE_ME

# uv / bun は各コンポーネントのディレクトリ内で実行する。
UV  ?= uv
BUN ?= bun

# =============================================================================
# SETUP
# =============================================================================

.PHONY: sync
sync:
	@for c in $(PY_COMPONENTS); do echo "📦 uv sync ($$c)"; $(UV) sync --directory $$c; done
ifneq ($(strip $(FRONTEND)),)
	@echo "📦 bun install ($(FRONTEND))"; cd $(FRONTEND) && $(BUN) install
endif

# =============================================================================
# CODE QUALITY（Python）
# =============================================================================

.PHONY: lint
lint:
	@for c in $(PY_COMPONENTS); do echo "🔍 ruff check ($$c)"; $(UV) run --directory $$c ruff check .; done

.PHONY: lint-fix
lint-fix:
	@for c in $(PY_COMPONENTS); do echo "🔧 ruff check --fix ($$c)"; $(UV) run --directory $$c ruff check --fix .; done

.PHONY: format
format:
	@for c in $(PY_COMPONENTS); do echo "✨ ruff format ($$c)"; $(UV) run --directory $$c ruff format .; done

.PHONY: format-check
format-check:
	@for c in $(PY_COMPONENTS); do echo "✨ ruff format --check ($$c)"; $(UV) run --directory $$c ruff format --check .; done

.PHONY: type-check
type-check:
	@for c in $(PY_COMPONENTS); do echo "🔍 mypy ($$c)"; $(UV) run --directory $$c mypy src; done

# =============================================================================
# TESTING（Python）
# =============================================================================

.PHONY: test
test:
	@for c in $(PY_COMPONENTS); do echo "🧪 pytest ($$c)"; $(UV) run --directory $$c pytest; done
	@$(MAKE) frontend-test

# =============================================================================
# FRONTEND（bun）— FRONTEND 未設定時は no-op
# =============================================================================

.PHONY: frontend-check
frontend-check:
ifneq ($(strip $(FRONTEND)),)
	@echo "🔍 frontend lint / typecheck ($(FRONTEND))"
	@cd $(FRONTEND) && $(BUN) run lint && $(BUN) run typecheck
endif

.PHONY: frontend-test
frontend-test:
ifneq ($(strip $(FRONTEND)),)
	@echo "🧪 frontend test ($(FRONTEND))"
	@cd $(FRONTEND) && $(BUN) run test
endif

.PHONY: frontend-build
frontend-build:
ifneq ($(strip $(FRONTEND)),)
	@echo "🏗️  frontend build ($(FRONTEND))"
	@cd $(FRONTEND) && $(BUN) run build
endif

# =============================================================================
# 集約ターゲット
# =============================================================================

.PHONY: check
check: lint format-check type-check frontend-check
	@echo "✅ All static checks passed"

.PHONY: fix
fix: lint-fix format
	@echo "✅ All auto-fixes applied"

.PHONY: pipeline
pipeline: check test
	@echo "🏗️  CI pipeline completed successfully"

# =============================================================================
# Docker / ECR デプロイ
#   - build / push のロジックは Makefile に集約する。
#   - CI(GitHub Actions)は認証(OIDC + ecr-login)後に `make image-release` を呼ぶ。
#   - ローカルからは `make deploy-<component>`（login → build → push）で同じ処理を実行できる。
#
#   主要変数（コマンドラインで上書き可能）:
#     PROJECT     ECR リポジトリ名のプレフィックス（例: myapp）
#     ECR_REPO    リポジトリ名（既定: $(PROJECT)-$(COMPONENT_NAME)）
#     COMPONENT   docker build のコンテキスト（batch / backend / frontend / .）
#     AWS_REGION  リージョン（既定: ap-northeast-1）
#     AWS_ACCOUNT 12桁アカウントID（REGISTRY 未指定時に registry を組み立てる）
#     AWS_PROFILE ローカル実行時の AWS プロファイル（CI では空でよい）
#     REGISTRY    レジストリ host。CI は ecr-login の出力を渡す。空なら AWS_ACCOUNT から算出
#     TAG         イメージタグ（既定: git の短縮 SHA）
# =============================================================================

AWS_REGION  ?= ap-northeast-1
AWS_PROFILE ?=
AWS_ACCOUNT ?=
REGISTRY    ?=
COMPONENT   ?= .
ECR_REPO    ?= $(PROJECT)
TAG         ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo latest)

# REGISTRY が未指定なら AWS_ACCOUNT + region から組み立てる。
_REGISTRY = $(if $(strip $(REGISTRY)),$(REGISTRY),$(AWS_ACCOUNT).dkr.ecr.$(AWS_REGION).amazonaws.com)
_IMAGE    = $(_REGISTRY)/$(ECR_REPO)

.PHONY: ecr-login
ecr-login:
	@echo "🔑 ECR login ($(_REGISTRY))"
	@aws ecr get-login-password --region $(AWS_REGION) $(if $(strip $(AWS_PROFILE)),--profile $(AWS_PROFILE),) \
	  | docker login --username AWS --password-stdin $(_REGISTRY)

.PHONY: image-build
image-build:
	@echo "🐳 build $(_IMAGE):$(TAG)"
	docker build --platform linux/amd64 -t $(_IMAGE):$(TAG) -t $(_IMAGE):latest $(COMPONENT)

.PHONY: image-push
image-push:
	docker push $(_IMAGE):$(TAG)
	docker push $(_IMAGE):latest
	@echo "✅ pushed $(_IMAGE):$(TAG) / :latest"

# CI 用: 認証は呼び出し側(ecr-login アクション)で済ませてから build + push。
.PHONY: image-release
image-release: image-build image-push

# ローカル用: login も含めて一括実行。
.PHONY: image-deploy
image-deploy: ecr-login image-build image-push

# コンポーネント別ショートカット（ローカル実行想定）。
.PHONY: deploy-single deploy-batch deploy-backend deploy-frontend
deploy-single:
	@$(MAKE) image-deploy COMPONENT=. ECR_REPO=$(PROJECT)
deploy-batch:
	@$(MAKE) image-deploy COMPONENT=batch ECR_REPO=$(PROJECT)-batch
deploy-backend:
	@$(MAKE) image-deploy COMPONENT=backend ECR_REPO=$(PROJECT)-backend
deploy-frontend:
	@$(MAKE) image-deploy COMPONENT=frontend ECR_REPO=$(PROJECT)-frontend
