# セットアップ指示書（japan-takehome）

> **このドキュメントの目的**
> 次の Claude Code セッションが、テンプレート由来の初期状態を japan-takehome の
> **データ分析プロジェクト構成**へ変換するための手順書。
> ビジネス要件は [Issue #1](https://github.com/m-hiki/japan-takehome/issues/1) を正とする。
> **セットアップ完了後、このファイル（`SETUP.md`）は削除してよい。**

このリポジトリは
[dev-ai-platform テンプレート](https://github.com/m-hiki/template) から作成された。
テンプレートは「AWS ECS 上で動くサービス（Python バッチ/API + React）」向けで、
本プロジェクト（**デプロイ対象のないデータパイプライン / 公開データセット**）には
不要な要素が多く含まれる。まず削り、次にデータ分析用の構成を足す。

---

## ゴール（要件の要約）

- 単なる税額計算ツールではなく、**各年の制度を再現し同一条件で比較できるオープンデータセット**を作る。
- **再現性**が最重要。データ（生データ）とロジック（計算）を分離し、成果物はすべて自動生成する。
- 対象期間: **1995〜2025 年**。対象年収: **200/300/400/500/600/700/800/900/1000/1200/1500/2000 万円**。
- 比較条件は全年度固定: 東京都・協会けんぽ・40歳未満（介護保険なし）・正社員・扶養なし・配偶者なし・給与所得のみ・賞与なし。
- 生成データセットの列: 対象年 / 年収 / 月収 / 健康保険料 / 厚生年金 / 雇用保険 / 所得税 / 住民税 /
  社会保険合計 / 税金合計 / 総負担額 / 手取り額 / 実効負担率 / 手取り率（将来列を追加できる構造に）。

---

## Step 0: 作業ブランチを切る

```bash
git switch -c chore/bootstrap-data-project
```

---

## Step 1: テンプレートの不要物を削除する

本プロジェクトはサービスをデプロイしないため、以下をディレクトリごと削除する。

```bash
# マルチコンポーネント構成・フロントエンド・インフラ
rm -rf frontend batch backend infra
# サービス用の Docker / デプロイ関連
rm -f Dockerfile
rm -f .github/workflows/cd-*.yaml
# テンプレのサンプル testdata（data/ に置き換える）
rm -rf testdata
```

残すもの: `.github/workflows/ci.yml`・`.github/pull_request_template.md`・`Makefile`・
`pyproject.toml`・`uv.lock`・`.python-version`・`.gitignore`・`docs/`・`README.md`・`src/`・`test/`。

---

## Step 2: 単一 Python プロジェクトへ再構成する

### 2-1. `Makefile`

- 冒頭を **シングル構成**に固定する。

  ```make
  PY_COMPONENTS := .
  FRONTEND      :=
  ```
- **Docker / ECR セクション**（`ecr-login` / `image-*` / `deploy-*` / `PROJECT` / `AWS_*` 等）を削除する。
- `ci.yml` が bun を使わなくなるので `frontend-*` ターゲットはそのままでも無害だが、
  使わないなら削除してよい。
- 生成・作図用のターゲットを追加する（実装後に有効化）。

  ```make
  .PHONY: generate
  generate:  ## data/raw から data/generated を再生成
  	@uv run japan-takehome generate

  .PHONY: plot
  plot:  ## data/generated から graphs を再生成
  	@uv run japan-takehome plot
  ```

### 2-2. `pyproject.toml`

- `name` / `[tool.uv.build-backend].module-name` / `[project.scripts]` を
  `japan_takehome`（配布名は `japan-takehome`）へリネーム。
- 依存を追加する。

  ```toml
  dependencies = [
      "pydantic>=2.12",          # 制度データ・計算結果のモデル化とバリデーション
      "typer>=0.20",             # 生成/作図の CLI
      "pandas>=2.2",             # データフレーム・CSV 出力
      "pyarrow>=17",             # parquet 出力
      "matplotlib>=3.9",         # グラフ生成（PNG を graphs/ にコミット）
  ]
  ```
  - `pydantic-settings` は基本不要（必要になれば設定用に足す）。`pydantic-ai` は不要。
  - `[project.scripts]` は `japan-takehome = "japan_takehome.main:app"`。
- `mypy` は pandas 用に `[[tool.mypy.overrides]]` で `pandas.*` の `ignore_missing_imports`
  を検討（`pandas-stubs` を dev に入れる手もある）。
- 変更後 `uv sync` で `uv.lock` を更新する。

### 2-3. `src/` のリネームと再構成

テンプレの `src/app/` を `src/japan_takehome/` にリネームし、
サービス向けレイヤ（`gateway` 等）を**データパイプライン向け**に組み替える。

```
src/japan_takehome/
├── __init__.py
├── main.py          # typer CLI（generate / plot サブコマンド）
├── models/          # pydantic モデル（制度パラメータ・1行分の計算結果 など）
├── loaders/         # data/raw の読み込み（出典・スキーマを型で固定）
├── calculators/     # 税・社会保険・手取りの計算（年度非依存の純粋関数群）
├── pipeline.py      # 全年 × 全年収帯を計算し data/generated へ出力
└── graphs.py        # data/generated → graphs/ を生成
```

- `calculators/` は「入力（年・年収・制度パラメータ）→ 出力（各額）」の**純粋関数**にし、
  ユニットテストで既知の年の手計算値と照合する（再現性の担保）。
- `configs/config.py`（テンプレ由来）はパス設定など最小限に整理、`log.py` は流用可。

---

## Step 3: データ・成果物用ディレクトリを追加する

```bash
mkdir -p data/raw data/generated graphs
touch data/raw/.gitkeep data/generated/.gitkeep graphs/.gitkeep
```

- `data/raw/`: **人が編集する唯一の場所**。制度データ（保険料率・厚生年金料率・雇用保険料率・
  標準報酬月額テーブル・給与所得控除・基礎控除・所得税率と控除額・住民税率 など）を
  年度ごとに保持する。出典を必ず記録する。
- `data/generated/`: **Python が自動生成**（`burden_table.csv` / `burden_table.parquet` 等）。
- `graphs/`: 実効負担率推移・手取り率推移・年収帯比較などの PNG。

### `.gitignore` の注意（重要）

`data/generated/` の CSV/parquet と `graphs/` の PNG は**本プロジェクトの成果物なのでコミットする**。
一般的な「生成物は ignore」の慣習と逆になる。テンプレの `.gitignore` がこれらを巻き込まないことを
確認し、必要なら明示的に除外解除する。

```gitignore
# 生成データセット・グラフは成果物としてコミットする（ignore しない）
!data/generated/
!graphs/
```

---

## Step 4: ドキュメントを整える

- Issue #1 の全文を `docs/business-requirements.md` として保存（要件の凍結）。
- `docs/` に以下を Markdown で用意する（要件の「docs」節に対応）。
  - `assumptions.md` … 前提条件（固定条件の一覧）
  - `formulas.md` … 計算式（所得税・住民税・各社会保険の算式と適用順序）
  - `data-sources.md` … データ出典（国税庁 / 厚労省 / 日本年金機構 / 協会けんぽ / 東京都 等）と取得日・URL・利用条件
  - `changelog-system.md` … 制度変更履歴（料率改定・控除見直し等）
- `README.md` をプロジェクト内容へ全面的に書き換える（概要・再現手順 `make sync && make generate && make plot`・
  ディレクトリ構成・出典・ライセンス）。テンプレ由来の「両構成の選び方」等の記述は削除する。

---

## Step 5: LICENSE を追加する

- 公開データセットのため **`LICENSE`（テンプレートには無い）を追加**する。
  - コード: MIT など。
  - **データ**: 元データの出典・利用条件を `docs/data-sources.md` に明記する
    （公的データは利用規約・出典表示要件があるため、コードのライセンスとは分けて扱う）。
- ライセンス種別に迷う点があればユーザーに確認する（勝手に確定しない）。

---

## Step 6: 再現性を CI で保証する（推奨）

要件「計算結果はすべて自動生成」を CI で守る。`ci.yml` に、
**再生成してコミット済み成果物と差分が出たら fail** するステップを追加する。

```yaml
      - name: Verify generated dataset is reproducible
        run: |
          make generate
          git diff --exit-code -- data/generated graphs
```

- あわせて `ci.yml` の bun セットアップ step は不要なら削除する（frontend を消したため）。

---

## Step 7: 検証してコミット

```bash
make sync
make check      # ruff / mypy
make test       # pytest（calculators の既知値テストを含める）
make generate   # data/generated を生成
make plot       # graphs を生成
```

- `make pipeline` が通ること、`git diff` で生成物が意図どおり更新されることを確認する。
- 適切な粒度でコミットし、PR を作成する（`.github/pull_request_template.md` に従う）。
- 最後に **この `SETUP.md` を削除**する。

---

## 完了条件チェックリスト

- [ ] `frontend/` `batch/` `backend/` `infra/` `Dockerfile` `cd-*.yaml` `testdata/` を削除した
- [ ] `Makefile` をシングル構成に整え、Docker/ECR セクションを削除、`generate`/`plot` を追加した
- [ ] `src/japan_takehome/` に再構成し、`calculators` を純粋関数＋テストで担保した
- [ ] `data/raw` `data/generated` `graphs` を追加し、成果物が ignore されないことを確認した
- [ ] 依存（pandas / pyarrow / matplotlib / typer / pydantic）を追加し `uv.lock` を更新した
- [ ] `docs/`（要件・前提・計算式・出典・制度変更履歴）と `README.md` を整えた
- [ ] `LICENSE` を追加した
- [ ] CI に再現性チェックを追加した
- [ ] `make pipeline` / `make generate` / `make plot` が通る
- [ ] `SETUP.md` を削除した

---

## 設計上の注意（要件の Design Principles より）

- 再現可能であること / データとロジックを分離すること / 生データは直接編集 / 計算結果は自動生成 /
  毎年の制度変更へ追従しやすい構造 / GitHub 公開品質。
- **将来拡張**（介護保険・扶養・配偶者・賞与・他都道府県・CPI 実質分析・国際比較・Web/API 化）を
  見据え、`calculators` の入力に条件を渡せる形にしておくと後で拡げやすい。ただし今回は固定条件のみ実装する。
