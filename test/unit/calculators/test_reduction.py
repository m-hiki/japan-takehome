"""減税措置の適用のユニットテスト。"""

from decimal import Decimal

from japan_takehome.calculators import reduction as reduction_module
from japan_takehome.models.system import TaxReduction

SOURCE = "テスト用"


def _rate(rate: str, cap: int) -> TaxReduction:
    return TaxReduction(year=1999, name="定率減税", rate=Decimal(rate), cap=cap, fixed=0, source=SOURCE)


def _fixed(amount: int) -> TaxReduction:
    return TaxReduction(year=1998, name="特別減税", rate=Decimal("0"), cap=0, fixed=amount, source=SOURCE)


class TestRateMethod:
    def test_上限内なら率どおりに引く(self) -> None:
        assert reduction_module.apply(1_000_000, _rate("0.2", 250_000)) == 800_000

    def test_上限で頭打ちになる(self) -> None:
        # 20% は 40 万円だが上限 25 万円まで。
        assert reduction_module.apply(2_000_000, _rate("0.2", 250_000)) == 1_750_000

    def test_円未満は切り捨てる(self) -> None:
        # 100,001 × 15% = 15,000.15 円 → 15,000 円
        assert reduction_module.apply(100_001, _rate("0.15", 40_000)) == 85_001

    def test_住民税の半減後は7_5パーセント上限2万円(self) -> None:
        assert reduction_module.apply(200_000, _rate("0.075", 20_000)) == 185_000
        assert reduction_module.apply(400_000, _rate("0.075", 20_000)) == 380_000  # 30,000 円 → 上限 20,000 円


class TestFixedMethod:
    def test_定額をそのまま引く(self) -> None:
        assert reduction_module.apply(100_000, _fixed(38_000)) == 62_000

    def test_税額を超えて控除しない(self) -> None:
        # 「ただし、平成10年度分の所得割額を限度とする」（総務省「17 地方税の税率等の推移」）。
        # 控除しきれない分は翌年に繰り越さない。
        assert reduction_module.apply(10_000, _fixed(38_000)) == 0

    def test_2024年の定額減税は3万円(self) -> None:
        assert reduction_module.apply(140_600, _fixed(30_000)) == 110_600


class TestNoReduction:
    def test_該当年でなければ税額はそのまま(self) -> None:
        assert reduction_module.apply(118_300, None) == 118_300

    def test_税額が0以下なら控除しない(self) -> None:
        assert reduction_module.apply(0, _rate("0.2", 250_000)) == 0
        assert reduction_module.apply(0, _fixed(38_000)) == 0
