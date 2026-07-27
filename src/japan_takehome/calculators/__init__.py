"""税・社会保険・手取りの計算（年度非依存の純粋関数群）。

各関数は制度パラメータと年収だけを引数に取り、ファイル I/O やグローバル状態を持たない。
既知年の手計算値との照合テストは `test/unit/calculators/` にある。
"""

from japan_takehome.calculators.income_tax import (
    calculate_income_tax,
    calculate_salary_income_deduction,
    calculate_taxable_income,
)
from japan_takehome.calculators.resident_tax import calculate_resident_tax
from japan_takehome.calculators.social_insurance import (
    calculate_employment_insurance,
    calculate_health_insurance,
    calculate_pension_insurance,
    find_standard_remuneration,
)
from japan_takehome.calculators.takehome import calculate_burden

__all__ = [
    "calculate_burden",
    "calculate_employment_insurance",
    "calculate_health_insurance",
    "calculate_income_tax",
    "calculate_pension_insurance",
    "calculate_resident_tax",
    "calculate_salary_income_deduction",
    "calculate_taxable_income",
    "find_standard_remuneration",
]
