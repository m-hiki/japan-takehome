"""所得税の計算（年度非依存の純粋関数）。

適用順序:
  給与収入 → 給与所得控除 → 給与所得 → 所得控除（社会保険料控除・基礎控除）→ 課税所得
  → 速算表 → 算出税額 → 定率減税 → 基準所得税額 → 復興特別所得税 → 年税額
"""

from collections.abc import Sequence
from decimal import Decimal

from japan_takehome.calculators.rounding import floor_to, yen_floor
from japan_takehome.models.system import (
    BasicDeductionBracket,
    IncomeTaxBracket,
    SalaryDeductionBracket,
    SpecialIncomeTaxRate,
    TaxReduction,
)

TAXABLE_INCOME_UNIT = 1_000
"""課税所得金額は 1,000 円未満を切り捨てる。"""

INCOME_TAX_UNIT = 100
"""年税額は 100 円未満を切り捨てる。"""


def calculate_salary_income_deduction(brackets: Sequence[SalaryDeductionBracket], annual_income: int) -> int:
    """給与所得控除額を求める。控除額が給与収入を超えないようクランプする。"""
    if not brackets:
        raise ValueError("給与所得控除の速算表が空である")
    for bracket in sorted(brackets, key=lambda b: (b.upper_bound is None, b.upper_bound or 0)):
        if bracket.upper_bound is None or annual_income <= bracket.upper_bound:
            deduction = yen_floor(Decimal(annual_income) * bracket.rate + bracket.addition)
            return min(deduction, annual_income)
    raise ValueError(f"給与収入 {annual_income:,} 円に対応する区分が見つからない")


def find_basic_deduction(brackets: Sequence[BasicDeductionBracket], total_income: int) -> BasicDeductionBracket:
    """合計所得金額に対応する基礎控除の区分を返す。

    2020 年以降は合計所得金額で逓減し、2025 年分は上乗せ特例で段階が増えるため区分の選択が必要。
    """
    if not brackets:
        raise ValueError("基礎控除の表が空である")
    for bracket in sorted(brackets, key=lambda b: (b.upper_bound is None, b.upper_bound or 0)):
        if bracket.upper_bound is None or total_income <= bracket.upper_bound:
            return bracket
    raise ValueError(f"合計所得金額 {total_income:,} 円に対応する基礎控除の区分が見つからない")


def calculate_taxable_income(
    annual_income: int,
    salary_income_deduction: int,
    social_insurance_deduction: int,
    basic_deduction: int,
) -> int:
    """課税所得金額（1,000 円未満切捨て）。本条件では所得控除は社会保険料控除と基礎控除のみ。"""
    taxable = annual_income - salary_income_deduction - social_insurance_deduction - basic_deduction
    return floor_to(taxable, TAXABLE_INCOME_UNIT)


def apply_brackets(brackets: Sequence[IncomeTaxBracket], taxable_income: int) -> int:
    """速算表を適用して税額を求める（税額 = 課税所得 × 税率 - 控除額）。"""
    if not brackets:
        raise ValueError("所得税の速算表が空である")
    if taxable_income <= 0:
        return 0
    for bracket in sorted(brackets, key=lambda b: (b.upper_bound is None, b.upper_bound or 0)):
        if bracket.upper_bound is None or taxable_income <= bracket.upper_bound:
            return yen_floor(Decimal(taxable_income) * bracket.rate - bracket.deduction)
    raise ValueError(f"課税所得 {taxable_income:,} 円に対応する区分が見つからない")


def apply_tax_reduction(tax: int, reduction: TaxReduction | None) -> int:
    """定率減税・特別減税を所得税額から差し引く。"""
    if reduction is None or tax <= 0:
        return tax
    credit = min(yen_floor(Decimal(tax) * reduction.income_tax_rate), reduction.income_tax_cap)
    return max(tax - credit, 0)


def calculate_income_tax(
    brackets: Sequence[IncomeTaxBracket],
    taxable_income: int,
    special_tax: SpecialIncomeTaxRate | None = None,
    reduction: TaxReduction | None = None,
) -> int:
    """所得税の年税額（復興特別所得税を含む・100 円未満切捨て）。"""
    base_tax = apply_tax_reduction(apply_brackets(brackets, taxable_income), reduction)
    surtax = yen_floor(Decimal(base_tax) * special_tax.rate) if special_tax is not None else 0
    return floor_to(base_tax + surtax, INCOME_TAX_UNIT)
