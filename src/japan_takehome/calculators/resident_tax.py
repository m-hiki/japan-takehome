"""住民税の計算（年度非依存の純粋関数）。

適用順序:
  給与所得 → 所得控除（社会保険料控除・住民税の基礎控除）→ 課税所得 → 速算表 → 所得割
  → 調整控除 → 定率減税 → 100 円未満切捨て → 均等割を加算

住民税は本来「前年の所得」に対して翌年度課税されるが、本データセットは同一年の所得と負担を
比較する目的のため、その年の所得にその年の制度を適用する（`docs/assumptions.md` 参照）。
"""

from collections.abc import Sequence
from decimal import Decimal

from japan_takehome.calculators.rounding import floor_to, yen_floor
from japan_takehome.models.system import ResidentTaxBracket, ResidentTaxParams, TaxReduction

RESIDENT_TAX_UNIT = 100
"""所得割額は 100 円未満を切り捨てる。"""

ADJUSTMENT_THRESHOLD = 2_000_000
"""調整控除の計算が切り替わる合計課税所得金額。"""

ADJUSTMENT_RATE = Decimal("0.05")
"""調整控除の率（都民税 2% + 特別区民税 3%）。"""

ADJUSTMENT_MINIMUM = 2_500
"""合計課税所得金額が 200 万円を超える場合の調整控除の最低額。"""


def calculate_income_levy(brackets: Sequence[ResidentTaxBracket], taxable_income: int) -> int:
    """所得割の税額（調整控除・定率減税の適用前）。"""
    if not brackets:
        raise ValueError("住民税の速算表が空である")
    if taxable_income <= 0:
        return 0
    for bracket in sorted(brackets, key=lambda b: (b.upper_bound is None, b.upper_bound or 0)):
        if bracket.upper_bound is None or taxable_income <= bracket.upper_bound:
            return yen_floor(Decimal(taxable_income) * bracket.rate - bracket.deduction)
    raise ValueError(f"課税所得 {taxable_income:,} 円に対応する区分が見つからない")


def calculate_adjustment_deduction(params: ResidentTaxParams, taxable_income: int) -> int:
    """調整控除（2007 年の税源移譲に伴う人的控除差の調整）。"""
    if not params.has_adjustment_deduction or taxable_income <= 0:
        return 0
    basis = params.adjustment_deduction_basis
    if taxable_income <= ADJUSTMENT_THRESHOLD:
        return yen_floor(Decimal(min(basis, taxable_income)) * ADJUSTMENT_RATE)
    remainder = basis - (taxable_income - ADJUSTMENT_THRESHOLD)
    return max(yen_floor(Decimal(remainder) * ADJUSTMENT_RATE), ADJUSTMENT_MINIMUM)


def apply_tax_reduction(levy: int, reduction: TaxReduction | None) -> int:
    """定率減税・特別減税を所得割額から差し引く（均等割には適用しない）。"""
    if reduction is None or levy <= 0:
        return levy
    credit = min(yen_floor(Decimal(levy) * reduction.resident_tax_rate), reduction.resident_tax_cap)
    return max(levy - credit, 0)


def calculate_resident_tax(
    brackets: Sequence[ResidentTaxBracket],
    params: ResidentTaxParams,
    taxable_income: int,
    reduction: TaxReduction | None = None,
) -> int:
    """住民税の年税額（所得割 + 均等割）。"""
    levy = calculate_income_levy(brackets, taxable_income)
    levy = max(levy - calculate_adjustment_deduction(params, taxable_income), 0)
    levy = apply_tax_reduction(levy, reduction)
    if levy <= 0:
        return 0
    return floor_to(levy, RESIDENT_TAX_UNIT) + params.per_capita
