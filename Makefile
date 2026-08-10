# =============================================================================
# japan-takehome Makefile
#   - 開発コマンドは全て make 経由で実行する（CI も `make ci` を呼ぶ）。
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
#   - 成果物は再生成可能であることを検証する（`make verify-generated`）。
# =============================================================================

.PHONY: generate
generate:  ## data/raw から data/generated を再生成
	@echo "📊 generate dataset"
	@$(UV) run japan-takehome generate

.PHONY: plot
plot:  ## data/generated から graphs を再生成
	@echo "📈 generate graphs"
	@$(UV) run japan-takehome plot

.PHONY: docs
docs:  ## data/raw から docs/verification.md（検算ベクトル）を再生成
	@echo "📝 generate verification vectors"
	@$(UV) run japan-takehome docs

.PHONY: export-json
export-json:  ## data/raw から data/generated/system.json を再生成
	@echo "🧾 export system.json"
	@$(UV) run japan-takehome export-json

.PHONY: build-all
build-all: generate export-json docs plot  ## データセット・JSON・検算ベクトル・グラフをまとめて再生成
	@echo "✅ dataset and graphs regenerated"

# 「計算結果はすべて自動生成する」を守るため、生データから作り直して**リポジトリに記録済みの
# 成果物**と一致することを確かめる。data/raw を触って make generate を忘れた状態を弾く。
#
# 比較対象は index（作業ツリー vs index）。HEAD と比べると「編集 → generate → ci → commit」の
# 順で作業したときにコミットするまで必ず fail するため、手元で使えなくなる。CI では
# index == HEAD == 作業ツリーなので違いは出ない。
#
# 差分の検出だけでは、パイプラインが新しいファイルを吐き始めたときに取りこぼす（未追跡ファイルは
# git diff に出ない）。そのため未追跡ファイルも別に見る。
#
# グラフの PNG は matplotlib / freetype のビルド差で 1 バイト単位の差が出うるため対象外。
# 代わりに verify-graphs が「どのデータセットから描いたか」を PNG のメタデータで照合する。
#
# docs は人が書くものが大半なので、生成物のファイルだけを名指しで対象にする
# （docs 全体を見ると、書きかけのドキュメントがあるだけで CI が落ちてしまう）。
GENERATED_DOCS := docs/verification.md
.PHONY: verify-generated
verify-generated: generate export-json docs  ## 生成物が data/raw から再現できることを検証
	@git diff --exit-code -- data/generated $(GENERATED_DOCS) \
		|| { echo "❌ 生成物が古い。make build-all の結果をコミットする"; exit 1; }
	@untracked=$$(git ls-files --others --exclude-standard -- data/generated); \
		[ -z "$$untracked" ] \
		|| { echo "❌ data/generated に未追跡の成果物がある:"; echo "$$untracked" | sed 's/^/   /'; exit 1; }
	@echo "✅ data/generated is reproducible"

# PNG はバイト再現しないので git diff では古さを判定できない。描いたときのデータセットの
# ハッシュを PNG に埋めてあるので、それを照合する（描き直さないため速い・Issue #77）。
#
# 照合相手は data/generated の CSV なので、先に generate を走らせる。これが無いと
# 「data/raw を編集 → generate を忘れる」状態で古い CSV と照合してしまい、誤って通る。
.PHONY: verify-graphs
verify-graphs: generate  ## graphs が現在の data/generated から描かれているか検証
	@echo "🖼  verify graphs"
	@$(UV) run japan-takehome verify-graphs \
		|| { echo "❌ グラフが古い。make plot の結果をコミットする"; exit 1; }

# =============================================================================
# リリース
# =============================================================================

# `version = "..."` の閉じ引用符までしか拾わないので、行末にコメントが付いても壊れない。
# release.yml のタグ照合もこのターゲットを使う（抽出ロジックを 1 箇所に置く）。
.PHONY: version
version:  ## pyproject.toml のバージョンを出力する
	@sed -n 's/^version = "\([^"]*\)".*/\1/p' pyproject.toml | head -1

# =============================================================================
# 集約ターゲット
# =============================================================================

.PHONY: check
check: lint format-check type-check
	@echo "✅ All static checks passed"

.PHONY: fix
fix: lint-fix format
	@echo "✅ All auto-fixes applied"

# CI が fail 条件として見るものと同じ範囲。手元で `make ci` が通れば CI も通る。
.PHONY: ci
ci: check test verify-generated verify-graphs  ## CI と同じ検証を手元で実行
	@echo "🏗️  CI checks completed successfully"
