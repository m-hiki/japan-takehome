"""生成データセット 1 行分のモデル。

Issue #1 の「Generated Dataset」で要求された 14 列に、事業主負担（Issue #12）と
検算に必要な中間値を足している。
列を追加するときはこのモデルにフィールドを足すだけでよい（CSV / parquet の列順はここが唯一の定義）。
和名との対応は `docs/dataset-columns.md` を参照。
"""

from pydantic import BaseModel, ConfigDict, Field


class BurdenRow(BaseModel):
    """ある年・ある年収における負担の内訳。金額はすべて円、率は小数。"""

    model_config = ConfigDict(frozen=True)

    # --- 要求された 14 列 ---
    year: int = Field(description="対象年")
    annual_income: int = Field(description="年収")
    monthly_income: int = Field(description="月収（年収 / 12）")
    health_insurance: int = Field(description="健康保険料（被保険者負担・年額）")
    pension_insurance: int = Field(description="厚生年金保険料（被保険者負担・年額）")
    employment_insurance: int = Field(description="雇用保険料（労働者負担・年額）")
    long_term_care_insurance: int = Field(
        default=0, description="介護保険料（被保険者負担・年額。40 歳以上の条件でのみ発生）"
    )
    child_care_support: int = Field(default=0, description="子ども・子育て支援金（被保険者負担・年額。2026 年〜）")
    income_tax: int = Field(description="所得税（復興特別所得税を含む・年額）")
    resident_tax: int = Field(description="住民税（所得割 + 均等割・年額）")
    resident_tax_prefectural: int | None = Field(
        default=None, description="うち道府県民税（東京都特別区では都民税）。内訳を持たない年は None"
    )
    resident_tax_municipal: int | None = Field(
        default=None, description="うち市町村民税（東京都特別区では特別区民税）。内訳を持たない年は None"
    )
    resident_tax_forest_environment: int | None = Field(
        default=None, description="うち森林環境税（**国税**。2024 年度分から 1,000 円）。内訳を持たない年は None"
    )
    social_insurance_total: int = Field(description="社会保険合計")
    tax_total: int = Field(description="税金合計")
    total_burden: int = Field(description="総負担額")
    take_home: int = Field(description="手取り額")
    effective_burden_rate: float = Field(description="実効負担率（総負担額 / 年収）")
    take_home_rate: float = Field(description="手取り率（手取り額 / 年収）")

    # --- 事業主負担と総人件費（Issue #12）---
    employer_health_insurance: int = Field(description="健康保険料（事業主負担・年額）")
    employer_pension_insurance: int = Field(description="厚生年金保険料（事業主負担・年額）")
    employer_employment_insurance: int = Field(description="雇用保険料（事業主負担・年額）")
    employer_workers_accident: int = Field(description="労災保険料（事業主が全額負担・年額）")
    employer_child_care_contribution: int = Field(
        description="児童手当拠出金／子ども・子育て拠出金（事業主が全額負担・年額）"
    )
    employer_long_term_care: int = Field(
        default=0, description="介護保険料（事業主負担・年額。40 歳以上の条件でのみ発生）"
    )
    employer_child_care_support: int = Field(
        default=0, description="子ども・子育て支援金（事業主負担・年額。2026 年〜）"
    )
    employer_total: int = Field(description="事業主負担の合計")
    total_labor_cost: int = Field(description="総人件費（年収 + 事業主負担合計 = 会社が支払う総額）")
    take_home_rate_of_labor_cost: float = Field(description="総人件費に対する手取りの比率")

    # --- 検算用の中間値 ---
    standard_remuneration_health: int = Field(description="健康保険の標準報酬月額")
    standard_remuneration_pension: int = Field(description="厚生年金の標準報酬月額")
    salary_income_deduction: int = Field(description="給与所得控除額")
    taxable_income_for_income_tax: int = Field(description="所得税の課税所得金額（1,000 円未満切捨て後）")
    taxable_income_for_resident_tax: int = Field(description="住民税の課税所得金額（1,000 円未満切捨て後）")
    # 「控除の総額」を利用側で出すために要る。逆算（年収 − 課税所得）では課税所得の 1,000 円未満
    # 切捨てぶんがずれ、控除が年収を上回る低い年収帯では課税所得が 0 で下げ止まってさらに開くため、
    # 額そのものを出力に載せる（Issue #67）。
    basic_deduction_income_tax: int = Field(description="基礎控除（所得税）。合計所得金額で決まる")
    basic_deduction_resident_tax: int = Field(description="基礎控除（住民税）。所得税とは額が違う")
