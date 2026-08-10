# アーキテクチャ

デプロイ対象を持たない単一の Python プロジェクト。データの流れは一方向で、
**人が編集するのは `data/raw` だけ**、それ以外の成果物はすべて自動生成される。

```
data/raw/*.csv          # 制度データ（人が編集する唯一の場所・出典付き）
   │  loaders/          # CSV → pydantic モデル（スキーマと型の固定）
   ▼
models/                 # 制度パラメータ（YearSystem）・計算結果（BurdenRow）
   │  calculators/      # 純粋関数（年による分岐を持たない）
   ▼
pipeline.py             # 全年 × 全年収帯 → data/generated/burden_table.{csv,parquet}
   │  graphs.py
   ▼
graphs/*.png
```

## レイヤの責務

| レイヤ | 責務 | 依存してよいもの |
|---|---|---|
| `models/` | 制度パラメータと計算結果の型。バリデーション | なし（pydantic のみ） |
| `loaders/` | `data/raw` の CSV を `models` へ写す。出典・スキーマの固定 | `models` |
| `calculators/` | 税・社会保険・手取りの計算。**純粋関数のみ** | `models` |
| `pipeline.py` | 全年 × 全年収帯を回して表を作り書き出す | `loaders` `calculators` `models` |
| `export_json.py` | 制度データを JSON へ整形して書き出す | `loaders` `models` |
| `verification.py` | 検算ベクトル（Markdown）を計算関数から組み立てて書き出す | `loaders` `calculators` |
| `graphs.py` | 生成データセットから PNG を描く | 生成 CSV のみ |
| `cli.py` | typer CLI。**パスを渡して呼びログを出すだけ** | 上記すべて |
| `__main__.py` | `python -m japan_takehome` の入口。`cli.app` を呼ぶ 3 行 | `cli` |
| `configs/` | 入出力パス、ロガー | なし |

## 設計上の約束

### CLI は薄く保つ

コマンドの中身は各モジュールが持ち、`cli.py` は**パスを渡してユースケースを呼び、
結果をログに出すだけ**にする。ファイル I/O が CLI へ漏れると、テストから書き出しを
確かめるのに CLI を経由するはめになる。
[`test/unit/test_cli.py`](../test/unit/test_cli.py) がモジュール単体で書き出せることを固定する。

### 生データは正規化して持つ

同じ内容を繰り返し書かせない。標準報酬月額表は「区切りマスタ（両制度・全期間で共通）」と
「表の定義（1 版 1 行）」に分けてあり、`loaders` が等級の並びへ展開する。

版ごとに全等級を並べる形だと 322 行になり、1 版増やすたびに 30〜50 行の転記が要る。
実際に版間で変わるのは 2〜4 等級だけなので、大半は同じ行のコピーだった。
正規化後は 59 行で、版を増やす作業は 1 行の追加で済む。

展開後の等級表は成果物として `data/generated/remuneration_grades_expanded.csv` に出力し、
公式の等級表と突き合わせられるようにしている。

### 年による分岐を計算ロジックに書かない

「2013 年以降なら復興特別所得税を足す」のような条件分岐は `calculators/` に置かない。
制度の違いは `data/raw` の行の有無・値として表し、計算関数は渡されたパラメータを適用するだけにする。
これにより年を追加する作業が **CSV への行追加だけ**で完結する。

### 計算関数は純粋関数にする

`calculators/` の関数はファイル I/O・グローバル状態・現在時刻に触れない。
入力は制度パラメータと年収のみ、出力は金額のみ。既知年の手計算値との照合テストで再現性を担保する。

### 端数処理は 1 箇所に集める

丸めの差は金額の差に直結するため、`calculators/rounding.py` にまとめて、
どこでどう丸めているかを [`docs/formulas.md`](./formulas.md) から追えるようにする。

### 仕様書の数値は実装から生成する

検算例を手で書くと、実装を直したときに数値だけが古いまま残る。
[`docs/verification.md`](./verification.md) は `make docs` が計算関数を呼んで組み立て、
`make verify-generated` が乖離を差分として検出する。`docs/` の中で生成物はこれ 1 つだけ。

同じ理由で、[`docs/raw-schema.md`](./raw-schema.md) の列名が実際の CSV と一致することと、
[`docs/formulas.md`](./formulas.md) の端数処理の一覧が `rounding.py` の関数名と対応していることを
[`test/unit/test_docs.py`](../test/unit/test_docs.py) が検査する。

### 成果物はコミットする

`data/generated/` と `graphs/` は本プロジェクトの成果物なのでコミットする
（一般的な「生成物は ignore」の慣習とは逆）。CI で再生成して差分が出たら fail させることで、
コミットされた成果物が生データから再現できることを保証する。

ただし**厳密なバイト一致を要求するのは `data/generated/` だけ**。グラフの PNG は
matplotlib / freetype のビルドが OS ごとに異なるためアンチエイリアスの結果に差が出て、
macOS で生成した PNG と Linux（CI）で生成した PNG はバイト単位では一致しない
（数値・レイアウトは同一）。

**そのかわりグラフには「どのデータセットから描いたか」を持たせて検証する。**`make plot` は
`burden_table.csv` の SHA-256 を PNG のメタデータ（`DatasetSHA256`）に埋め、`make verify-graphs`
がそれを現在の CSV と照合する。バイト一致は要求せず由来だけを見るので OS 差では落ちず、
描き直さずに検証できるので速い。逆に**見ているのはデータの由来だけ**なので、`graphs.py` の
描画コードだけを変えて描き直しを忘れた場合は検出できない（ハッシュは CSV のもので、変わらない）。

これは**生成値が動いたのにグラフを描き直し忘れる事故が実際に起きた**ため入れた（Issue #77）。
2026 年分の基礎控除を訂正した際（#56）にグラフが取り残され、README に貼られた手取り率が
6 日間古いままだった。`git diff` では PNG の差分が常に出るため、この種の陳腐化は
差分の有無では判定できない。

> **グラフはデータと同じコミットで更新する。**`data/generated` を動かす変更では
> `make build-all`（`plot` を含む）を回し、`graphs/` も一緒にコミットする。
> `make ci` が `verify-graphs` を含むので、忘れると落ちる。

グラフまでバイト一致させたい場合は、生成をコンテナ内に固定するのが確実な方法になる。

## 拡張するとき

Issue #1 の «Future Scope»（介護保険・扶養・配偶者・賞与・他都道府県など）は
`models/conditions.py` の `Conditions` にフィールドを足し、`calculators/` の関数の引数として
受け渡す形で吸収する。現時点では固定条件のみを実装している。
