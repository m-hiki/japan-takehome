"""所得税の計算（年度非依存の純粋関数）。

適用順序:
  給与収入 → 給与所得控除 → 給与所得 → 所得控除（社会保険料控除・基礎控除）→ 課税所得
  → 速算表 → 算出税額 → 定率減税 → 基準所得税額 → 復興特別所得税 → 年税額
"""

from collections.abc import Sequence
from decimal import Decimal

from japan_takehome.calculators import reduction as reduction_module
from japan_takehome.calculators.brackets import find_by_upper_bound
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
    bracket = find_by_upper_bound(brackets, annual_income, "給与所得控除の速算表")
    deduction = yen_floor(Decimal(annual_income) * bracket.rate + bracket.addition)
    return min(deduction, annual_income)


def find_basic_deduction(brackets: Sequence[BasicDeductionBracket], total_income: int) -> BasicDeductionBracket:
    """合計所得金額に対応する基礎控除の区分を返す。

    2020 年以降は合計所得金額で逓減し、2025 年分は上乗せ特例で段階が増えるため区分の選択が必要。
    """
    return find_by_upper_bound(brackets, total_income, "基礎控除の表")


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
    bracket = find_by_upper_bound(brackets, taxable_income, "所得税の速算表")
    return yen_floor(Decimal(taxable_income) * bracket.rate - bracket.deduction)


def calculate_surtax(surtaxes: Sequence[SpecialIncomeTaxRate], base_tax: int) -> int:
    """付加税の合計（円未満切捨て）。

    **率ごとに丸めず、合計してから丸める。**防衛財源確保法 5 条の 22 第 2 項が端数計算を
    「これらの確定金額の合計額によって行い」と定めているため。付加税が 1 種類しかない年
    （2013〜2026）は結果が変わらない。
    """
    return yen_floor(sum((Decimal(base_tax) * surtax.rate for surtax in surtaxes), Decimal(0)))


def calculate_income_tax(
    brackets: Sequence[IncomeTaxBracket],
    taxable_income: int,
    surtaxes: Sequence[SpecialIncomeTaxRate] = (),
    reduction: TaxReduction | None = None,
) -> int:
    """所得税の年税額（付加税を含む・100 円未満切捨て）。

    減税措置は算出税額から差し引き、その結果が基準所得税額になる。付加税（復興特別所得税・
    防衛特別所得税）はいずれも基準所得税額に課されるため、減税は付加税にも波及する。
    """
    base_tax = reduction_module.apply(apply_brackets(brackets, taxable_income), reduction)
    return floor_to(base_tax + calculate_surtax(surtaxes, base_tax), INCOME_TAX_UNIT)
