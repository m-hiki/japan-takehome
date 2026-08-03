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
from japan_takehome.calculators.brackets import find_by_upper_bound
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
    bracket = find_by_upper_bound(brackets, taxable_income, "住民税の速算表")
    return yen_floor(Decimal(taxable_income) * bracket.rate - bracket.deduction)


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
    """全額非課税の判定。合計所得金額が**均等割の**限度額以下なら均等割も所得割も課さない。

    均等割の限度額は所得割の限度額以下（級地の率が掛かるのは均等割だけ）なので、
    ここを通れば所得割も必ず非課税になる。
    """
    return total_income <= exemption.per_capita_limit


def is_income_levy_exempt(exemption: ResidentTaxExemption, total_income: int) -> bool:
    """所得割だけが非課税になるかの判定。

    **2・3 級地では均等割の限度額のほうが低い**ため、「均等割は課されるが所得割は非課税」
    という帯ができる（1 級地では両者が同額なのでこの帯は存在しない）。
    """
    return total_income <= exemption.income_levy_limit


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

    判定は 3 段階。

    1. 合計所得金額が**均等割の**限度額以下 → 全額非課税
    2. 均等割の限度額は超えたが**所得割の**限度額以下 → 均等割のみ（2・3 級地でのみ起きる）
    3. どちらも超えている → 所得割を計算して均等割を足す

    3 に入っても**所得割が 0 で均等割だけ残る**ことがある（所得控除で課税所得が 0 になる場合）。
    1 級地ではこちらが「均等割のみ課税」の帯で、給与収入 110 万円前後から始まる（令和 8 年度分）。
    """
    if is_exempt(exemption, total_income):
        return 0
    if is_income_levy_exempt(exemption, total_income):
        # 均等割の限度額は超えたが所得割の限度額は超えていない帯（2・3 級地のみ）。
        return per_capita.per_capita
    levy = calculate_income_levy(brackets, taxable_income)
    levy = max(levy - calculate_adjustment_deduction(adjustments, taxable_income), 0)
    # 減税措置は所得割からのみ控除する（均等割は対象外）。
    levy = reduction_module.apply(levy, reduction)
    return floor_to(levy, RESIDENT_TAX_UNIT) + per_capita.per_capita
