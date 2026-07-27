"""住民税計算のユニットテスト。"""

from decimal import Decimal

from japan_takehome.calculators.resident_tax import (
    calculate_adjustment_deduction,
    calculate_income_levy,
    calculate_resident_tax,
)
from japan_takehome.models.system import ResidentTaxBracket, ResidentTaxParams

SOURCE = "テスト用"


def _brackets() -> list[ResidentTaxBracket]:
    """税源移譲後（一律 10%）。"""
    return [ResidentTaxBracket(year=2025, upper_bound=None, rate=Decimal("0.10"), deduction=0, source=SOURCE)]


def _params(per_capita: int = 5_000, *, adjustment: bool = True) -> ResidentTaxParams:
    return ResidentTaxParams(
        year=2025,
        per_capita=per_capita,
        has_adjustment_deduction=adjustment,
        adjustment_deduction_basis=50_000,
        source=SOURCE,
    )


class TestIncomeLevy:
    def test_一律10パーセントを適用する(self) -> None:
        assert calculate_income_levy(_brackets(), 2_408_000) == 240_800

    def test_累進だった税源移譲前の速算表も扱える(self) -> None:
        # 200 万円以下 5% / 700 万円以下 10%（控除 10 万円）/ 700 万円超 13%（控除 31 万円）
        old = [
            ResidentTaxBracket(year=2000, upper_bound=2_000_000, rate=Decimal("0.05"), deduction=0, source=SOURCE),
            ResidentTaxBracket(
                year=2000, upper_bound=7_000_000, rate=Decimal("0.10"), deduction=100_000, source=SOURCE
            ),
            ResidentTaxBracket(year=2000, upper_bound=None, rate=Decimal("0.13"), deduction=310_000, source=SOURCE),
        ]
        assert calculate_income_levy(old, 2_000_000) == 100_000
        assert calculate_income_levy(old, 7_000_000) == 600_000  # 区分の境目で連続する
        assert calculate_income_levy(old, 10_000_000) == 990_000


class TestAdjustmentDeduction:
    def test_課税所得200万円以下は人的控除差の5パーセント(self) -> None:
        assert calculate_adjustment_deduction(_params(), 2_000_000) == 2_500

    def test_課税所得200万円超は最低額の2500円まで逓減する(self) -> None:
        # {50,000 - (2,408,000 - 2,000,000)} × 5% は負になるため最低額
        assert calculate_adjustment_deduction(_params(), 2_408_000) == 2_500

    def test_課税所得が人的控除差より小さければそちらが上限(self) -> None:
        assert calculate_adjustment_deduction(_params(), 30_000) == 1_500

    def test_税源移譲前は調整控除がない(self) -> None:
        assert calculate_adjustment_deduction(_params(adjustment=False), 2_408_000) == 0


class TestResidentTax:
    def test_令和7年東京の手計算値と一致する(self) -> None:
        # 240,800 - 2,500 = 238,300（100 円未満切捨て）+ 均等割 5,000 = 243,300
        assert calculate_resident_tax(_brackets(), _params(), 2_408_000) == 243_300

    def test_平成19年は均等割が4000円(self) -> None:
        # 253,800 - 2,500 = 251,300 + 4,000 = 255,300
        assert calculate_resident_tax(_brackets(), _params(per_capita=4_000), 2_538_000) == 255_300

    def test_所得割が0なら均等割も課さない(self) -> None:
        # 非課税限度額を実装しないための簡略化（docs/assumptions.md）。均等割 5,000 円は加算されない。
        assert calculate_resident_tax(_brackets(), _params(per_capita=5_000), 0) == 0
