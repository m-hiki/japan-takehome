# データセットの列定義

`data/generated` の成果物のうち、**表形式の 2 つ**の列を定義する。主となるのは `burden_table` で、
`remuneration_grades_expanded.csv` は正規化して持っている標準報酬月額表を展開した参考用の一覧。
`system.json`（別実装が計算に使う制度データ）は [`json-schema.md`](./json-schema.md) を参照。

`data/generated/burden_table.csv` と `burden_table.parquet` の列。
列名は機械可読性を優先して英語の snake_case にしてある。列の定義そのものは
[`src/japan_takehome/models/result.py`](../src/japan_takehome/models/result.py) の `BurdenRow` が唯一の正で、
CSV / parquet の列順もそこでのフィールド定義順に一致する。

金額はすべて**円**、率は小数（0.2171 = 21.71%）。

## Issue #1 で要求された 14 列

| 列名 | 和名 | 説明 |
|---|---|---|
| `year` | 対象年 | 制度の基準年（基準日はその年の 4 月 1 日） |
| `annual_income` | 年収 | 給与収入（額面） |
| `monthly_income` | 月収 | 年収 ÷ 12（円未満切捨て） |
| `health_insurance` | 健康保険料 | 被保険者負担の年額 |
| `pension_insurance` | 厚生年金 | 被保険者負担の年額 |
| `employment_insurance` | 雇用保険 | 労働者負担の年額 |
| `long_term_care_insurance` | 介護保険料（被保険者負担） | 健康保険の標準報酬月額 × 介護保険料率 ÷ 2。**固定条件が 40 歳未満のため常に 0** |
| `child_care_support` | 子ども・子育て支援金（被保険者負担） | 健康保険の標準報酬月額 × 支援金率 ÷ 2（2026 年〜） |
| `income_tax` | 所得税 | 復興特別所得税を含む年額 |
| `resident_tax` | 住民税 | 所得割 + 均等割の年額 |
| `resident_tax_prefectural` | うち道府県民税 | 東京都特別区では都民税。**内訳を持たない年（1995〜2005）は空** |
| `resident_tax_municipal` | うち市町村民税 | 東京都特別区では特別区民税。同上 |
| `resident_tax_forest_environment` | うち森林環境税 | **国税**。2024 年度分から 1,000 円。同上 |
| `social_insurance_total` | 社会保険合計 | 健康保険 + 厚生年金 + 雇用保険 + 介護保険 + 子ども・子育て支援金 |
| `tax_total` | 税金合計 | 所得税 + 住民税 |
| `total_burden` | 総負担額 | 社会保険合計 + 税金合計 |
| `take_home` | 手取り額 | 年収 − 総負担額 |
| `effective_burden_rate` | 実効負担率 | 総負担額 ÷ 年収 |
| `take_home_rate` | 手取り率 | 手取り額 ÷ 年収 |
| `employer_health_insurance` | 健康保険料（事業主負担） | 労使合計 − 被保険者負担 |
| `employer_pension_insurance` | 厚生年金保険料（事業主負担） | 同上 |
| `employer_employment_insurance` | 雇用保険料（事業主負担） | 月収 × 事業主負担率（折半ではない） |
| `employer_workers_accident` | 労災保険料 | 年収 × 労災保険率（事業主が全額負担） |
| `employer_child_care_contribution` | 児童手当拠出金／子ども・子育て拠出金 | 厚生年金の標準報酬月額 × 拠出金率（事業主が全額負担） |
| `employer_long_term_care` | 介護保険料（事業主負担） | 労使合計 − 被保険者負担。**固定条件が 40 歳未満のため常に 0** |
| `employer_child_care_support` | 子ども・子育て支援金（事業主負担） | 労使合計 − 被保険者負担（2026 年〜） |
| `employer_total` | 事業主負担の合計 | 上記 `employer_` 列の合計（健康保険 + 厚生年金 + 雇用保険 + 労災保険 + 拠出金 + 支援金 + 介護保険） |
| `total_labor_cost` | 総人件費 | 年収 + 事業主負担合計（会社が支払う総額） |
| `take_home_rate_of_labor_cost` | 総人件費に対する手取り率 | 手取り額 ÷ 総人件費 |

## 検算用の中間値

計算過程を追えるようにするための列。Issue #1 の要求には含まれないが、
「再現可能であること」を第三者が検証できるように出力している。

| 列名 | 和名 | 説明 |
|---|---|---|
| `standard_remuneration_health` | 標準報酬月額（健康保険） | 月収から健康保険の等級表を引いた額 |
| `standard_remuneration_pension` | 標準報酬月額（厚生年金） | 月収から厚生年金の等級表を引いた額 |
| `salary_income_deduction` | 給与所得控除 | 速算表による控除額 |
| `taxable_income_for_income_tax` | 課税所得（所得税） | 1,000 円未満切捨て後 |
| `taxable_income_for_resident_tax` | 課税所得（住民税） | 1,000 円未満切捨て後 |
| `basic_deduction_income_tax` | 基礎控除（所得税） | 合計所得金額で決まる |
| `basic_deduction_resident_tax` | 基礎控除（住民税） | 所得税とは額が違う |

「控除の総額」は所得税なら
`salary_income_deduction + social_insurance_total + basic_deduction_income_tax`、
住民税なら末項を `basic_deduction_resident_tax` に替えて求める。
**逆算（年収 − 課税所得）では出せない**。課税所得は 1,000 円未満を切り捨てており、
さらに控除が年収を上回る低い年収帯では 0 で下げ止まるため、差は 1,000 円に収まらない（Issue #67）。

## 列を追加するとき

1. `BurdenRow` にフィールドを足す（末尾に足せば既存の列順は変わらない）。
2. `calculators/takehome.py` で値を埋める。
3. `make generate` で再生成し、差分を確認してコミットする。

前年比のような「行をまたぐ」列は、`pipeline.to_dataframe` の後段で
データフレーム操作として足すのが適している。

なお `data/raw/employment_insurance_rate.csv` は事業主負担の料率（`employer_rate`）も
保持しているが、現時点で出力列には含めていない。雇用主負担分の可視化は別途対応する。

## remuneration_grades_expanded.csv

`data/raw` の区切りマスタと表定義から展開した標準報酬月額表。公式の等級表と見比べるための参考資料で、
計算には使われない（計算は `data/raw` から直接展開する）。

| 列名 | 説明 |
|---|---|
| `scheme` | `health`（健康保険）または `pension`（厚生年金） |
| `valid_from` | その年の 4 月 1 日時点でこの表が適用される最初の年 |
| `grade` | 等級番号（表ごとに 1 から連番） |
| `standard_amount` | 標準報酬月額 |
| `lower_bound` | 報酬月額の下限（最低等級は空） |
| `upper_bound` | 報酬月額の上限（最高等級は空） |

## グラフの英語ラベル対応

`graphs/` の PNG は日本語フォントへの依存を避けるため英語で描画している。

| グラフ上の表記 | 和名 |
|---|---|
| Effective burden rate | 実効負担率 |
| Take-home rate | 手取り率 |
| Health insurance | 健康保険料 |
| Employees' pension | 厚生年金 |
| Employment insurance | 雇用保険 |
| Income tax | 所得税 |
| Resident tax | 住民税 |
| Annual income / ¥5M | 年収 / 500 万円 |
| Where total labor cost goes | 総人件費の行き先 |
| Take-home / Employee burden / Employer burden | 手取り / 本人負担 / 事業主負担 |
