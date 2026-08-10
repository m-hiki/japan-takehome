# japan-takehome

日本の給与所得者の**税・社会保険負担の推移**を、同一条件で比較できるオープンデータセット。

単なる税額計算ツールではなく、各年の制度を再現して手取り額・負担率を比べられるようにすることを
目的にしている。生データ（制度）と計算ロジックを分離し、データセットとグラフはすべて自動生成する。

要件は [Issue #1](https://github.com/m-hiki/japan-takehome/issues/1)（凍結コピー:
[`docs/business-requirements.md`](docs/business-requirements.md)）を正とする。

## 収録状況

| 項目 | 内容 |
|---|---|
| バージョン | CalVer `YYYY.MM.MICRO`（[`docs/versioning.md`](docs/versioning.md)）。`YYYY.MM` は**リリース時点**であって収録範囲ではない |
| 対象期間 | 1995〜**2026** 年（**全 32 年を収録済み**） |
| 対象年収 | **100 / 120 / 150 / 180** / 200 / 300 / 400 / 500 / 600 / 700 / 800 / 900 / 1,000 / 1,200 / 1,500 / 2,000 / 2,500 / 3,000 / 4,000 / 5,000 / 6,000 / 7,000 / 8,000 / 9,000 / 10,000 万円 |
| 比較条件 | 東京都・協会けんぽ・40 歳未満（介護保険なし）・正社員・扶養なし・配偶者なし・給与所得のみ・賞与なし |

出典は [`docs/data-sources.md`](docs/data-sources.md) にまとめてある。計算ロジックは年による
分岐を持たないため、対象期間を延ばす場合も `data/raw` への行追加で完結する。
手順は [`docs/adding-a-year.md`](docs/adding-a-year.md) を参照。

## 成果物

- データセット: [`data/generated/burden_table.csv`](data/generated/burden_table.csv) /
  [`burden_table.parquet`](data/generated/burden_table.parquet)（列の定義は
  [`docs/dataset-columns.md`](docs/dataset-columns.md)）
- 制度データ（JSON）: [`data/generated/system.json`](data/generated/system.json)（別実装が計算に使う形。
  スキーマは [`docs/json-schema.md`](docs/json-schema.md)）
- 標準報酬月額表（参考）: [`data/generated/remuneration_grades_expanded.csv`](data/generated/remuneration_grades_expanded.csv)
- グラフ: [`graphs/`](graphs/)
  - `effective_burden_rate_trend.png` … 年収帯別の実効負担率の推移
  - `take_home_rate_trend.png` … 年収帯別の手取り率の推移
  - `burden_breakdown_by_income.png` … 最新年の年収帯別の負担内訳
  - `labor_cost_breakdown.png` … 最新年の総人件費の行き先（手取り / 本人負担 / 事業主負担）

![実効負担率の推移](graphs/effective_burden_rate_trend.png)

額面年収は会社が支払う総額の一部でしかない。事業主が負担する社会保険料（健康保険・厚生年金・
雇用保険・労災保険・拠出金）まで含めると、2026 年・年収 500 万円で総人件費は 577 万円になり、
**手取りはその 68.3%** になる。

![総人件費の行き先](graphs/labor_cost_breakdown.png)

## 再現手順

[uv](https://docs.astral.sh/uv/) と Python 3.13 が必要。

```bash
make sync       # 依存を同期
make generate     # data/raw → data/generated を再生成
make export-json  # data/raw → data/generated/system.json を再生成
make docs         # data/raw → docs/verification.md（検算ベクトル）を再生成
make plot         # data/generated → graphs を再生成
```

`make build-all` で上記の生成をまとめて実行できる。
同じ `data/raw` からは常に同じ成果物が出る（CI が再生成して差分の有無を検証している）。

## 開発

```bash
make check      # ruff（lint / format）+ mypy
make fix        # 自動修正
make test       # pytest
make ci         # check + test + 生成物の再現性（CI が fail 条件として見る範囲）
```

## ディレクトリ構成

```
japan-takehome/
├── data/
│   ├── raw/            # 制度データ。人が編集する唯一の場所（各行に出典を持つ）
│   └── generated/      # 自動生成されるデータセット（コミットする）
├── docs/               # 要件・前提・計算式・出典・制度変更履歴
├── graphs/             # 自動生成されるグラフ（コミットする）
├── src/japan_takehome/
│   ├── __main__.py     # python -m japan_takehome の入口
│   ├── cli.py          # typer CLI（generate / export-json / docs / plot）
│   ├── models/         # 制度パラメータ・計算結果の pydantic モデル
│   ├── loaders/        # data/raw の読み込み
│   ├── calculators/    # 税・社会保険・手取りの計算（純粋関数）
│   ├── pipeline.py     # 全年 × 全年収帯 → data/generated
│   ├── export_json.py  # data/raw → data/generated/system.json
│   ├── verification.py # data/raw → docs/verification.md（検算ベクトル）
│   └── graphs.py       # data/generated → graphs
└── test/
```

`data/generated/` と `graphs/` は成果物としてコミットする（生成物を ignore する一般的な慣習とは逆）。

## ドキュメント

| ファイル | 内容 |
|---|---|
| [`docs/business-requirements.md`](docs/business-requirements.md) | Issue #1 のビジネス要件（凍結コピー） |
| [`docs/assumptions.md`](docs/assumptions.md) | 固定した比較条件と計算上の前提 |
| [`docs/formulas.md`](docs/formulas.md) | 計算式・適用順序・端数処理・エッジケース |
| [`docs/reimplementation.md`](docs/reimplementation.md) | 他言語で計算ロジックを再実装するときの入口 |
| [`docs/raw-schema.md`](docs/raw-schema.md) | `data/raw` の各 CSV の列定義 |
| [`docs/verification.md`](docs/verification.md) | 検算ベクトル（**自動生成**・`make docs`） |
| [`docs/json-schema.md`](docs/json-schema.md) | `data/generated/system.json` のスキーマ |
| [`docs/data-sources.md`](docs/data-sources.md) | データ出典・取得日・利用条件 |
| [`docs/changelog-system.md`](docs/changelog-system.md) | 制度変更履歴 |
| [`docs/dataset-columns.md`](docs/dataset-columns.md) | 生成データセットの列定義 |
| [`docs/architecture.md`](docs/architecture.md) | 構成と設計上の約束 |
| [`docs/adding-a-year.md`](docs/adding-a-year.md) | 対象年を追加するときの手順とチェックリスト |

## 注意

生成値は本リポジトリの前提（[`docs/assumptions.md`](docs/assumptions.md)）に基づく試算であり、
**公的機関が算出した公式値ではない**。実際の税額・保険料額は所轄の税務署・年金事務所・自治体に確認すること。

## ライセンス

コードと生成物は [MIT License](LICENSE)。`data/raw` の元となった公的機関の資料には
各機関の利用条件があり、MIT License とは別に扱う。詳細は
[`docs/data-sources.md`](docs/data-sources.md) を参照。
