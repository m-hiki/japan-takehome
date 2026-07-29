"""一時的な減税措置の適用（所得税・住民税で共通）。

定率（税額 × 率、上限あり）と定額（一定金額）の 2 方式がある。1990 年代の特別減税は
定率で始まり平成 10 年分だけ定額、令和 6 年の定額減税も定額である。どちらも税額を超えて
控除することはなく、控除しきれない分は翌年に繰り越さない（`docs/assumptions.md`）。

住民税では均等割は減税の対象外で、所得割からのみ控除する。呼び出し側でそれを守る。
"""

from decimal import Decimal

from japan_takehome.calculators.rounding import yen_floor
from japan_takehome.models.system import TaxReduction


def calculate_credit(tax: int, reduction: TaxReduction | None) -> int:
    """税額から差し引く控除額。税額が控除額に足りなければ税額が限度。"""
    if reduction is None or tax <= 0:
        return 0
    if reduction.fixed:
        return min(reduction.fixed, tax)
    return min(yen_floor(Decimal(tax) * reduction.rate), reduction.cap, tax)


def apply(tax: int, reduction: TaxReduction | None) -> int:
    """減税後の税額。"""
    return tax - calculate_credit(tax, reduction)
