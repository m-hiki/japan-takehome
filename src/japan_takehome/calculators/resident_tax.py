"""住民税の計算（年度非依存の純粋関数）。

適用順序:
  給与所得 → 所得控除（社会保険料控除・住民税の基礎控除）→ 課税所得 → 速算表 → 所得割
  → 調整控除 → 定率減税 → 100 円未満切捨て → 均等割を加算

住民税は「前年の所得」に対して翌年度課税される。本データセットは年 N の行に
**年 N の所得に課される住民税**を入れるため、渡される制度パラメータは年度 N+1 のものになる
（例: 2013 年の行には平成 26 年度分の均等割 5,000 円が入る）。この関数自身は年を意識せず、
`data/raw` の側で対応付けを済ませてある（`docs/assumptions.md` の «住民税は「その年の所得に
課される額」で持つ» を参照）。
"""

from collections.abc import Sequence
from decimal import Decimal

from japan_takehome.calculators.rounding import floor_to, yen_floor
from japan_takehome.models.system import (
    ResidentTaxAdjustment,
    ResidentTaxBracket,
    ResidentTaxPerCapita,
    TaxReduction,
)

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


def calculate_adjustment_deduction(adjustments: Sequence[ResidentTaxAdjustment], taxable_income: int) -> int:
    """調整控除（2007 年の税源移譲に伴う人的控除差の調整）。

    基礎となるのは適用される人的控除の差の**合計**。行が 1 つもない年は税源移譲より前なので
    調整控除自体が存在しない。
    """
    if not adjustments or taxable_income <= 0:
        return 0
    basis = sum(adjustment.difference for adjustment in adjustments)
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
    per_capita: ResidentTaxPerCapita,
    adjustments: Sequence[ResidentTaxAdjustment],
    taxable_income: int,
    reduction: TaxReduction | None = None,
) -> int:
    """住民税の年税額（所得割 + 均等割）。

    所得割が 0 以下になる場合は均等割も課さず 0 を返す。実際の制度では所得割が 0 でも
    均等割だけが課される「均等割のみ課税」がありうるが、その境目を決める非課税限度額は
    本データセットの対象外（`docs/assumptions.md`）。対象年収帯（200 万円以上）では
    所得割が必ず発生するため、この簡略化は生成値に影響しない。
    """
    levy = calculate_income_levy(brackets, taxable_income)
    levy = max(levy - calculate_adjustment_deduction(adjustments, taxable_income), 0)
    levy = apply_tax_reduction(levy, reduction)
    if levy <= 0:
        return 0
    return floor_to(levy, RESIDENT_TAX_UNIT) + per_capita.per_capita
