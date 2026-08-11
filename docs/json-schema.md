# system.json のスキーマ

`data/generated/system.json` は、**別実装（手取りシミュレータなど）が計算に使うための制度データ**。
`data/raw` の CSV を年で引ける形へ整形したもので、`make export-json` が生成する。

整形処理をこのリポジトリ側に置いているのは、モデルや CSV の列を変えたときに利用側が黙って
壊れるのを防ぐため。`make ci` がこのファイルの再現性まで検証する。

計算そのものの仕様は [`reimplementation.md`](./reimplementation.md) と [`formulas.md`](./formulas.md)。
**このファイルは「入力データの形」だけを説明する。**

## 3 つの約束

| 約束 | 理由 |
|---|---|
| **率は文字列** | `"0.0991"` を double で読むと丸めが 1 円ずれる年がある。十進として読むこと |
| **金額は整数** | 円。小数にならない |
| **制度が存在しない年はキーごと無い** | `null` を置くと「0 なのか未収録なのか」が読み取れない |

## 全体の構造

```json
{
  "meta": { ... },
  "remuneration_grades": { "health": { "2016": [ ... ] }, "pension": { ... } },
  "years": { "1995": { ... }, ..., "2026": { ... } }
}
```

## `meta`

| キー | 内容 |
|---|---|
| `version` | データセットのバージョン（CalVer。[`versioning.md`](./versioning.md)） |
| `repository` / `spec` | 出どころと仕様書の場所 |
| `coverage.years` | 収録している年の範囲（`from` / `to`） |
| `coverage.incomes_in_burden_table` | `burden_table.csv` が持つ年収帯。**JSON 側の計算には使わない** |
| `conditions` | 固定条件。`DEFAULT_CONDITIONS` から生成しているので実装とずれない |
| `notes` | 読み違えやすい点（住民税の年の意味・率が文字列であること・基準日など） |
| `unverified` | 一次資料の裏付けがない値（テーブル名と年） |

`unverified` は `data/raw` の `source` に付いている `【一次資料未確定】` の印を拾って作る。
印を外せばここからも消えるので、申告漏れが起きない。

**出典（`source`）は JSON に含めない。**全行ぶん入れるとサイズが数倍になるため、
[`data/raw`](../data/raw) の CSV と [`data-sources.md`](./data-sources.md) を正とする。

## `remuneration_grades`

標準報酬月額表。**年ではなく `valid_from` で引く。**同じ表が何年も続くため、
年ごとに展開すると 32 回複製されてしまう。

```json
"remuneration_grades": {
  "health":  { "1995": [...], "2001": [...], "2007": [...], "2016": [...] },
  "pension": { "1995": [...], ... }
}
```

各要素:

| キー | 型 | 説明 |
|---|---|---|
| `grade` | int | 等級番号（表ごとに 1 から連番） |
| `standard_amount` | int | 標準報酬月額 |
| `lower_bound` | int / null | 報酬月額の下限。最低等級は `null`（下限なし） |
| `upper_bound` | int / null | 報酬月額の上限。最高等級は `null`（上限なし） |

区分は**下限以上・上限未満**。どの表を使うかは各年の `health_grades` / `pension_grades` が指す。

## `years`

キーは西暦の文字列。**基準日はその年の 4 月 1 日**。
住民税だけは「年 N の所得に課される額」で、制度としては年度 N+1 のもの。

### 常にあるキー

| キー | 型 | 説明 |
|---|---|---|
| `health_insurance` | 都道府県名 → `{total_rate, employee_share}` | 2009 年以前は `"全国"` の 1 件だけ |
| `pension` | `{total_rate, employee_share}` | 厚生年金 |
| `employment_insurance` | `{employee_rate, employer_rate}` | **労使で率が違う** |
| `workers_accident` | `{business_type, rate}` | 事業主が全額負担 |
| `child_care_contribution` | `{name, rate}` | 事業主が全額負担 |
| `health_grades` / `pension_grades` | str | `remuneration_grades` を引くキー |
| `salary_deduction` | `[{upper_bound, rate, addition}]` | 給与所得控除の速算表 |
| `basic_deduction` | `[{upper_bound, income_tax, resident_tax}]` | **合計所得金額**で引く |
| `income_tax_brackets` | `[{upper_bound, rate, deduction}]` | 所得税の速算表 |
| `resident_tax_brackets` | `[{upper_bound, rate, deduction, prefectural_rate, municipal_rate}]` | 住民税所得割の速算表。内訳の 2 つは下記 |
| `resident_tax_per_capita` | int | 均等割の年額 |
| `resident_tax_per_capita_breakdown` | `{prefectural, municipal, forest_environment}` | 均等割の内訳。**全年そろっている**。合計は `resident_tax_per_capita` |
| `resident_tax_exemption` | 級地（`"1"`〜`"3"`）→ `{per_capita_limit, income_levy_limit}` | 均等割は級地で変わり、所得割は変わらない |
| `resident_tax_adjustments` | `[{deduction_type, difference}]` | 調整控除の基礎。**空配列なら調整控除なし** |

速算表の配列は `upper_bound` の昇順で、**上限なし（`null`）の行が最後**に来る。
引くときは「`upper_bound` 以下の最初の行」。

`resident_tax_brackets` の `prefectural_rate` / `municipal_rate`（道府県民税 / 市町村民税ぶんの税率）は
**税源移譲以後（データ上の 2006 年〜）だけ**値を持ち、それ以前は `null`。キーは全年に置いてあるので、
`null` と「キーの読み落とし」は区別できる。`rate` 自体には全年出典があり、割れないのは内訳だけ
（[`docs/assumptions.md`](./assumptions.md) の «住民税の内訳は税率比で按分する»）。

### 年によって無いキー

| キー | ある年 |
|---|---|
| `long_term_care` | 2000 年〜（介護保険の創設） |
| `standard_bonus_limit` | 2003 年〜（総報酬制）。`{"health": {limit, limit_type}, "pension": {…}}` |
| `special_bonus_premium` | 〜2002 年（総報酬制より前）。`{"health": {employee_rate, employer_rate}, "pension": {…}}` |
| `special_income_tax` | 2013 年〜。**キーがある年は必ず配列**で、2013〜2026 年は 1 件（復興特別所得税）、2027 年〜は 2 件（復興特別所得税・防衛特別所得税） |
| `child_care_support` | 2026 年〜（子ども・子育て支援金） |
| `income_tax_reduction` / `resident_tax_reduction` | 減税措置があった年のみ |

**キーが無い = その制度が存在しない**ので 0 として扱う。

`special_income_tax` の各要素は `{name, rate}`。**率ごとには丸めず、
`基準所得税額 × 各率` を合計してから円未満を切り捨てる**（[`formulas.md`](./formulas.md) の «税額»）。

減税措置は定率と定額のどちらか一方。`rate` と `cap` が入っていれば定率
（`min(floor(税額 × rate), cap)`）、`fixed` が入っていれば定額。

`standard_bonus_limit` と `special_bonus_premium` は**排他**で、同じ年に両方が現れることはない。
2003 年 4 月の総報酬制で賞与の扱いが入れ替わったため（[`bonus-calculation.md`](./bonus-calculation.md)）。
`limit_type` は `"monthly"`（賞与を受けた月ごと）か `"annual"`（年度累計）で、**上限の当たり方が
変わる**。賞与なしで計算する限りどちらのキーも使わないので、`burden_table.csv` の再現には要らない。

## 使い方

```
1. system.json を読む
2. years[年] を引く（都道府県は health_insurance のキーで選ぶ）
3. health_grades / pension_grades で remuneration_grades を引く
4. formulas.md の «適用順序» どおりに計算する
5. burden_table.csv と突き合わせて検証する（reimplementation.md の «適合性テスト»）
```

5 は実際に本リポジトリのテストでもやっている
（[`test/unit/test_export_json.py`](../test/unit/test_export_json.py) が
**JSON だけを読んで 800 行を再現**し、`burden_table.csv` と全列一致することを確かめる）。
JSON に足りないものがあればこのテストが落ちる。
