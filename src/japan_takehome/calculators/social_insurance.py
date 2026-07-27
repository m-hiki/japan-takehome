"""社会保険料の計算（年度非依存の純粋関数）。

健康保険・厚生年金は「標準報酬月額 × 保険料率 × 被保険者負担割合」、雇用保険は「賃金 × 労働者負担率」。
制度パラメータはすべて引数で受け取り、`data/raw` の存在を知らない。
"""

from collections.abc import Sequence
from decimal import Decimal

from japan_takehome.calculators.rounding import yen_half_up
from japan_takehome.models.system import (
    EmploymentInsuranceRate,
    HealthInsuranceRate,
    PensionRate,
    RemunerationGrade,
)

MONTHS_PER_YEAR = 12


def find_standard_remuneration(grades: Sequence[RemunerationGrade], monthly_income: int) -> int:
    """報酬月額から標準報酬月額を引く。

    等級表は下限・上限で区切られており、上下限が `None` の等級が下端・上端を受け持つ。
    """
    if not grades:
        raise ValueError("標準報酬月額表が空である")
    for grade in sorted(grades, key=lambda g: g.grade):
        lower_ok = grade.lower_bound is None or monthly_income >= grade.lower_bound
        upper_ok = grade.upper_bound is None or monthly_income < grade.upper_bound
        if lower_ok and upper_ok:
            return grade.standard_amount
    raise ValueError(f"報酬月額 {monthly_income:,} 円に対応する等級が見つからない")


def calculate_health_insurance(rate: HealthInsuranceRate, standard_remuneration: int) -> int:
    """健康保険料（被保険者負担・年額）。"""
    monthly = yen_half_up(Decimal(standard_remuneration) * rate.total_rate * rate.employee_share)
    return monthly * MONTHS_PER_YEAR


def calculate_pension_insurance(rate: PensionRate, standard_remuneration: int) -> int:
    """厚生年金保険料（被保険者負担・年額）。"""
    monthly = yen_half_up(Decimal(standard_remuneration) * rate.total_rate * rate.employee_share)
    return monthly * MONTHS_PER_YEAR


def calculate_employment_insurance(rate: EmploymentInsuranceRate, monthly_income: int) -> int:
    """雇用保険料（労働者負担・年額）。

    標準報酬月額ではなく実際の賃金に料率を掛ける点が健康保険・厚生年金と異なる。
    """
    monthly = yen_half_up(Decimal(monthly_income) * rate.employee_rate)
    return monthly * MONTHS_PER_YEAR
