# =============================================================================
# japan-takehome Makefile
#   - 開発コマンドは全て make 経由で実行する（CI も `make pipeline` を呼ぶ）。
#   - シングルコンポーネント構成（ルート直下の Python プロジェクト 1 つ）。
#   - デプロイ対象を持たないデータパイプラインのため Docker / ECR 関連は持たない。
# =============================================================================

PY_COMPONENTS := .
FRONTEND      :=

UV ?= uv

# =============================================================================
# SETUP
# =============================================================================

.PHONY: sync
sync:  ## 依存を同期する
	@for c in $(PY_COMPONENTS); do echo "📦 uv sync ($$c)"; $(UV) sync --directory $$c; done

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

# =============================================================================
# データセット生成
#   - data/raw（人が編集する唯一の場所）→ data/generated → graphs の一方向。
#   - 成果物は再生成可能であることを CI で検証する（.github/workflows/ci.yml）。
# =============================================================================

.PHONY: generate
generate:  ## data/raw から data/generated を再生成
	@echo "📊 generate dataset"
	@$(UV) run japan-takehome generate

.PHONY: plot
plot:  ## data/generated から graphs を再生成
	@echo "📈 generate graphs"
	@$(UV) run japan-takehome plot

.PHONY: build-all
build-all: generate plot  ## データセットとグラフをまとめて再生成
	@echo "✅ dataset and graphs regenerated"

# =============================================================================
# 集約ターゲット
# =============================================================================

.PHONY: check
check: lint format-check type-check
	@echo "✅ All static checks passed"

.PHONY: fix
fix: lint-fix format
	@echo "✅ All auto-fixes applied"

.PHONY: pipeline
pipeline: check test
	@echo "🏗️  CI pipeline completed successfully"
