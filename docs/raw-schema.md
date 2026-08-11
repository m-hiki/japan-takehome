# 制度データのスキーマ

`data/raw` の各 CSV の列定義。**再実装するときに読む側の仕様**であり、
年を足すときの手順は [`adding-a-year.md`](./adding-a-year.md)、値の根拠は
[`data-sources.md`](./data-sources.md) にある。

型の唯一の正は [`src/japan_takehome/models/system.py`](../src/japan_takehome/models/system.py)。
このファイルの列名が実際の CSV と一致することは
[`test/unit/test_docs.py`](../test/unit/test_docs.py) が機械的に検査する。

## 共通の約束

| 事項 | 内容 |
|---|---|
| 文字コード | UTF-8（BOM なし）。改行は LF |
| `source` 列 | **全ファイル・全行で必須**。空文字は読み込み時に弾かれる |
| `year` 列 | 対象年（西暦）。**基準日はその年の 4 月 1 日**。住民税だけは年 N の行が「年 N の所得に課される額」 |
| 金額 | 円（整数） |
| 率 | 小数（`0.0991` = 9.91%）。浮動小数点ではなく十進で扱う |
| 空欄 | 「上限なし」「該当なし」を表す。`0` とは異なる |
| 行の順序 | 意味を持たない。読み込み側が上限で並べ替える |

**上限で区切る表はすべて「上限以下」で引く。**上限が空の行が最後に来る（上限なし）。
この走査は [`calculators/brackets.py`](../src/japan_takehome/calculators/brackets.py) に集約してある。

## 社会保険

### `health_insurance_rate.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `prefecture` | str | ✅ | 都道府県名。全国一律の期間（〜2009 年）は `全国` |
| `total_rate` | decimal | ✅ | 労使合計の保険料率 |
| `employee_share` | decimal | ✅ | 被保険者の負担割合（労使折半なら `0.5`） |

`(年, 都道府県)` で引き、無ければ `(年, 全国)` へ落とす。2010 年以降は 47 都道府県の行がある。

### `pension_rate.csv` / `long_term_care_rate.csv` / `child_care_support_levy.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `total_rate` | decimal | ✅ | 労使合計の料率 |
| `employee_share` | decimal | ✅ | 被保険者の負担割合 |

`long_term_care_rate.csv` は 2000 年以降、`child_care_support_levy.csv` は 2026 年以降にしか行がない。
**行が無い年はその制度が存在しない**（0 として扱う）。

### `employment_insurance_rate.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `employee_rate` | decimal | ✅ | 労働者負担の料率 |
| `employer_rate` | decimal | ✅ | 事業主負担の料率（雇用保険二事業の分を含むため労働者より高い） |

労使で料率が違うので負担割合ではなく双方の率を持つ。

### `workers_accident_rate.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `business_type` | str | ✅ | 労災保険率表の事業の種類。**引くのには使わない**（記録用） |
| `rate` | decimal | ✅ | 労災保険率（事業主が全額負担） |

固定条件の「その他の各種事業」だけを収録しているため年で一意に引ける。

### `child_care_contribution_rate.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `name` | str | ✅ | 児童手当拠出金（〜2014 年）／子ども・子育て拠出金（2015 年〜） |
| `rate` | decimal | ✅ | 拠出金率（事業主が全額負担） |

### `standard_bonus_limit.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `scheme` | str | ✅ | `health`（健康保険）／`pension`（厚生年金） |
| `limit` | int | ✅ | 標準賞与額の上限（円） |
| `limit_type` | str | ✅ | `monthly`（賞与を受けた月ごと）／`annual`（年度累計） |

賞与に月額と同じ料率が掛かるのは**総報酬制の 2003 年 4 月から**なので、2003 年以降にしか行がない。
1 年に健康保険・厚生年金の 2 行がある。**上限の単位が制度で違う**（厚生年金は一貫して月ごと、
健康保険は 2007 年に月ごとから年度累計へ移った）。

### `special_bonus_premium.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `scheme` | str | ✅ | `health`（健康保険）／`pension`（厚生年金） |
| `employee_rate` | decimal | ✅ | 被保険者負担の特別保険料率 |
| `employer_rate` | decimal | ✅ | 事業主負担の特別保険料率 |

総報酬制より前（**1995〜2002 年**）の賞与に掛かる特別保険料。2003 年以降には行がない。
`standard_bonus_limit.csv` と**排他**で、両方に行がある年はローダが弾く。

労使の率を別々に持つのは健康保険が折半にならないため。折半したうえで被保険者負担分の 5 分の 2 が
免除され（免除分は国庫が補助）、本人 千分の三・事業主 千分の五になる。厚生年金は免除がなく
各 千分の五。上限はない。

### `remuneration_grades.csv`

標準報酬月額の区切りマスタ。**年を持たない**（報酬月額から標準報酬月額への対応は全期間で共通）。

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `standard_amount` | int | ✅ | 標準報酬月額 |
| `upper_bound` | int | | 報酬月額の上限。最高等級としてしか使われない額は空 |
| `only_as_minimum` | bool | | `true` なら最低等級としてのみ現れる（92,000 円は 88,000 円と択一） |

下限は持たない。表の中で 1 つ前の等級の上限から導く。

### `remuneration_tables_health.csv` / `remuneration_tables_pension.csv`

どの期間にマスタのどこからどこまでを使うかの定義。

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `valid_from` | int | ✅ | この表が適用される最初の年（基準日は 4 月 1 日） |
| `min_amount` | int | ✅ | 最低等級の標準報酬月額 |
| `max_amount` | int | ✅ | 最高等級の標準報酬月額 |

**ある年に適用される表は「`valid_from` が対象年以下で最大のもの」**。`year` ではないので注意。

## 所得税

### `salary_income_deduction.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `upper_bound` | int | | 給与収入の上限。空は上限なし |
| `rate` | decimal | ✅ | 給与収入に掛ける率。定額の区分は `0` |
| `addition` | int | ✅ | 加算額 |

控除額 = `min(floor(給与収入 × rate + addition), 給与収入)`。

### `basic_deduction.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `upper_bound` | int | | **合計所得金額**の上限。空は上限なし |
| `income_tax` | int | ✅ | 所得税の基礎控除額 |
| `resident_tax` | int | ✅ | 住民税の基礎控除額 |

引くのは給与収入ではなく**合計所得金額**（給与収入 − 給与所得控除）。

### `income_tax_brackets.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `upper_bound` | int | | 課税所得金額の上限。空は上限なし |
| `rate` | decimal | ✅ | 税率 |
| `deduction` | int | ✅ | 速算表の控除額 |

### `special_income_tax.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `name` | str | ✅ | 付加税の名称（復興特別所得税 / 防衛特別所得税） |
| `rate` | decimal | ✅ | 率（基準所得税額に掛ける） |

2013 年以降にしか行がない。**行が無い年は課されない**。
**2027 年からは 1 年に 2 行**（復興特別所得税 1.1% + 防衛特別所得税 1%）。

## 住民税

住民税の行は「年 N の所得に課される額」。制度としては**年度 N+1** のものが入っている。

### `resident_tax_brackets.csv`

`income_tax_brackets.csv` と同じ列（`year` / `upper_bound` / `rate` / `deduction`）に内訳の 2 列を足す。
2007 年の税源移譲より前は 3 段階の累進、以後は一律 10% の 1 行だけ。

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `prefectural_rate` | Decimal | | 道府県民税ぶんの税率（東京都特別区では都民税 4%） |
| `municipal_rate` | Decimal | | 市町村民税ぶんの税率（東京都特別区では特別区民税 6%） |

**内訳は税源移譲以後（データ上の 2006 年〜）だけ。**それ以前の 3 段階を道府県民税と市町村民税へ
どう割るかは一次資料に到達できていないため空にしてある。合計が `rate` と一致することと、
**片方だけ持たない**ことをモデルが検証する。

### `resident_tax_per_capita.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `per_capita` | int | ✅ | 均等割の年額（復興財源・森林環境税の上乗せを含む） |
| `prefectural` | int | ✅ | 道府県民税ぶん（東京都特別区では都民税） |
| `municipal` | int | ✅ | 市町村民税ぶん（東京都特別区では特別区民税） |
| `forest_environment` | int | ✅ | 森林環境税（**国税**。2024 年度分から 1,000 円） |

内訳の合計が `per_capita` と一致することをモデルが検証する。**ここが崩れると既存の値が動く。**

### `resident_tax_exemption.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `area_grade` | int | ✅ | 生活保護基準の級地区分（1〜3）。東京都特別区は 1 |
| `per_capita_limit` | int | ✅ | 均等割の非課税限度額（合計所得金額）。**級地で変わる** |
| `income_levy_limit` | int | ✅ | 所得割の非課税限度額（合計所得金額）。**級地で変わらない** |

1 年に 3 行（級地 1〜3）ある。均等割は「基本額 35 万円 × 級地区分の率 + 10 万円」で、
**率は基本額にだけ掛かり 10 万円には掛からない**（率は 1 級地 1.0 / 2 級地 0.9 / 3 級地 0.8）。
所得割は地方税法附則第 3 条の 3 が 35 万円と直接定めているため級地の差がない。

### `resident_tax_adjustment.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `deduction_type` | str | ✅ | 人的控除の種類（`basic` は基礎控除） |
| `difference` | int | ✅ | 所得税の控除額と住民税の控除額の差 |

**1 年に複数行あり、計算側で合計する。**行が 1 つも無い年は調整控除が存在しない（税源移譲前）。

## 減税措置

### `income_tax_reduction.csv` / `resident_tax_reduction.csv`

| 列 | 型 | 必須 | 説明 |
|---|---|---|---|
| `year` | int | ✅ | 対象年 |
| `name` | str | ✅ | 措置の名称（特別減税・定率減税・定額減税） |
| `rate` | decimal | ✅ | 定率方式の率。定額方式なら `0` |
| `cap` | int | ✅ | 定率方式の上限額。定額方式なら `0` |
| `fixed` | int | ✅ | 定額方式の控除額。定率方式なら `0` |

**定率と定額はどちらか一方だけ**（両方に値が入っている行は読み込み時に弾かれる）。
所得税と住民税でファイルを分けているのは、「平成 N 年**分**」と「平成 N 年**度**分」で
対象となる所得の年が 1 年ずれるため。
