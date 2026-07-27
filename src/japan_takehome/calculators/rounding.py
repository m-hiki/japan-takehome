"""端数処理。

税・社会保険は「どこで何円未満をどう丸めるか」が結果に効くため、丸めはこのモジュールに集約して
計算式側に散らばらせない。適用箇所は `docs/formulas.md` に記載する。
"""

from decimal import ROUND_HALF_UP, Decimal


def yen_half_up(amount: Decimal) -> int:
    """円未満を四捨五入する。

    社会保険料の被保険者負担額に用いる（実務では 50 銭以下切捨て・50 銭超切上げだが、
    本データセットでは四捨五入で近似する。`docs/assumptions.md` に明記）。
    """
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def floor_to(amount: int, unit: int) -> int:
    """`unit` 未満を切り捨てる（課税所得の 1,000 円未満、税額の 100 円未満など）。"""
    if unit <= 0:
        raise ValueError(f"unit は正の整数でなければならない: {unit}")
    if amount <= 0:
        return 0
    return amount - amount % unit


def yen_floor(amount: Decimal) -> int:
    """円未満を切り捨てる（税額の算出に用いる）。"""
    if amount <= 0:
        return 0
    return int(amount)
