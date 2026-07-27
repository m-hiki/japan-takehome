"""生成データセット 1 行分のモデル。

Issue #1 の「Generated Dataset」で要求された 14 列に加え、検算に必要な中間値を末尾に持つ。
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
    income_tax: int = Field(description="所得税（復興特別所得税を含む・年額）")
    resident_tax: int = Field(description="住民税（所得割 + 均等割・年額）")
    social_insurance_total: int = Field(description="社会保険合計")
    tax_total: int = Field(description="税金合計")
    total_burden: int = Field(description="総負担額")
    take_home: int = Field(description="手取り額")
    effective_burden_rate: float = Field(description="実効負担率（総負担額 / 年収）")
    take_home_rate: float = Field(description="手取り率（手取り額 / 年収）")

    # --- 検算用の中間値 ---
    standard_remuneration_health: int = Field(description="健康保険の標準報酬月額")
    standard_remuneration_pension: int = Field(description="厚生年金の標準報酬月額")
    salary_income_deduction: int = Field(description="給与所得控除額")
    taxable_income_for_income_tax: int = Field(description="所得税の課税所得金額（1,000 円未満切捨て後）")
    taxable_income_for_resident_tax: int = Field(description="住民税の課税所得金額（1,000 円未満切捨て後）")
