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
| `graphs.py` | 生成データセットから PNG を描く | 生成 CSV のみ |
| `main.py` | typer CLI（`generate` / `plot`） | 上記すべて |
| `configs/` | 入出力パス、ロガー | なし |

## 設計上の約束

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

### 成果物はコミットする

`data/generated/` と `graphs/` は本プロジェクトの成果物なのでコミットする
（一般的な「生成物は ignore」の慣習とは逆）。CI で再生成して差分が出たら fail させることで、
コミットされた成果物が生データから再現できることを保証する。

ただし**厳密なバイト一致を要求するのは `data/generated/` だけ**。グラフの PNG は
matplotlib / freetype のビルドが OS ごとに異なるためアンチエイリアスの結果に差が出て、
macOS で生成した PNG と Linux（CI）で生成した PNG はバイト単位では一致しない
（数値・レイアウトは同一）。CI のグラフ検証ステップは `continue-on-error` にしてある。

グラフまでバイト一致させたい場合は、生成をコンテナ内に固定するのが確実な方法になる。

## 拡張するとき

Issue #1 の «Future Scope»（介護保険・扶養・配偶者・賞与・他都道府県など）は
`models/conditions.py` の `Conditions` にフィールドを足し、`calculators/` の関数の引数として
受け渡す形で吸収する。現時点では固定条件のみを実装している。
