"""住民税の計算（年度非依存の純粋関数）。

適用順序:
  給与所得 → 非課税限度額の判定 → 所得控除（社会保険料控除・住民税の基礎控除）→ 課税所得
  → 速算表 → 所得割 → 調整控除 → 定率減税 → 100 円未満切捨て → 均等割を加算

住民税は「前年の所得」に対して翌年度課税される。本データセットは年 N の行に
**年 N の所得に課される住民税**を入れるため、渡される制度パラメータは年度 N+1 のものになる
（例: 2013 年の行には平成 26 年度分の均等割 5,000 円が入る）。この関数自身は年を意識せず、
`data/raw` の側で対応付けを済ませてある（`docs/assumptions.md` の «住民税は「その年の所得に
課される額」で持つ» を参照）。
"""

from collections.abc import Sequence
from decimal import Decimal

from japan_takehome.calculators import reduction as reduction_module
from japan_takehome.calculators.rounding import floor_to, yen_floor
from japan_takehome.models.system import (
    ResidentTaxAdjustment,
    ResidentTaxBracket,
    ResidentTaxExemption,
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


def is_exempt(exemption: ResidentTaxExemption, total_income: int) -> bool:
    """非課税限度額の判定。合計所得金額が限度額**以下**なら均等割も所得割も課さない。"""
    return total_income <= exemption.total_income_limit


def calculate_resident_tax(
    brackets: Sequence[ResidentTaxBracket],
    per_capita: ResidentTaxPerCapita,
    adjustments: Sequence[ResidentTaxAdjustment],
    exemption: ResidentTaxExemption,
    total_income: int,
    taxable_income: int,
    reduction: TaxReduction | None = None,
) -> int:
    """住民税の年税額（所得割 + 均等割）。

    判定は 2 段階。まず**合計所得金額**が非課税限度額以下なら全額非課税。超えていれば
    所得割を計算し、**所得割が 0 でも均等割は課される**（「均等割のみ課税」の帯）。

    この帯は給与収入 110 万円前後から始まる（令和 8 年度分の場合）。所得控除で課税所得が
    0 になっても、合計所得金額が限度額を超えていれば均等割 5,000 円が残る。
    """
    if is_exempt(exemption, total_income):
        return 0
    levy = calculate_income_levy(brackets, taxable_income)
    levy = max(levy - calculate_adjustment_deduction(adjustments, taxable_income), 0)
    # 減税措置は所得割からのみ控除する（均等割は対象外）。
    levy = reduction_module.apply(levy, reduction)
    return floor_to(levy, RESIDENT_TAX_UNIT) + per_capita.per_capita
