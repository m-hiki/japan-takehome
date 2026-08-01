"""住民税計算のユニットテスト。"""

from decimal import Decimal

from japan_takehome.calculators.resident_tax import (
    calculate_adjustment_deduction,
    calculate_income_levy,
    calculate_resident_tax,
    is_exempt,
)
from japan_takehome.models.system import (
    ResidentTaxAdjustment,
    ResidentTaxBracket,
    ResidentTaxExemption,
    ResidentTaxPerCapita,
)

SOURCE = "テスト用"


def _brackets() -> list[ResidentTaxBracket]:
    """税源移譲後（一律 10%）。"""
    return [ResidentTaxBracket(year=2025, upper_bound=None, rate=Decimal("0.10"), deduction=0, source=SOURCE)]


def _per_capita(amount: int = 5_000) -> ResidentTaxPerCapita:
    return ResidentTaxPerCapita(year=2025, per_capita=amount, source=SOURCE)


def _exemption(limit: int = 450_000) -> ResidentTaxExemption:
    """非課税限度額（1 級地・単身は 45 万円）。"""
    return ResidentTaxExemption(year=2025, total_income_limit=limit, source=SOURCE)


def _adjustments(*differences: int) -> list[ResidentTaxAdjustment]:
    """人的控除の差を並べる。引数なしなら税源移譲前（調整控除なし）。"""
    return [
        ResidentTaxAdjustment(year=2025, deduction_type=f"type{i}", difference=d, source=SOURCE)
        for i, d in enumerate(differences, start=1)
    ]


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
        assert calculate_adjustment_deduction(_adjustments(50_000), 2_000_000) == 2_500

    def test_課税所得200万円超は最低額の2500円まで逓減する(self) -> None:
        # {50,000 - (2,408,000 - 2,000,000)} × 5% は負になるため最低額
        assert calculate_adjustment_deduction(_adjustments(50_000), 2_408_000) == 2_500

    def test_課税所得が人的控除差より小さければそちらが上限(self) -> None:
        assert calculate_adjustment_deduction(_adjustments(50_000), 30_000) == 1_500

    def test_複数の人的控除の差を合計して基礎にする(self) -> None:
        # 分割の目的。扶養や配偶者を扱えるようにしたとき、基礎控除 5 万円に
        # 特定扶養控除 18 万円が加わって基礎が 23 万円になる、という形に拡張できること。
        # 課税所得 200 万円以下なので min(基礎, 課税所得) × 5% がそのまま出る。
        assert calculate_adjustment_deduction(_adjustments(50_000), 2_000_000) == 2_500
        assert calculate_adjustment_deduction(_adjustments(50_000, 180_000), 2_000_000) == 11_500

    def test_合計が増えると200万円超でも控除が残る(self) -> None:
        # 基礎 5 万円だけなら最低額の 2,500 円に落ちる課税所得でも、
        # 合計が大きければ {合計 −（課税所得 − 200 万円）} × 5% が生きる。
        assert calculate_adjustment_deduction(_adjustments(50_000), 2_100_000) == 2_500
        assert calculate_adjustment_deduction(_adjustments(50_000, 180_000), 2_100_000) == 6_500

    def test_人的控除の差がなければ調整控除もない(self) -> None:
        assert calculate_adjustment_deduction(_adjustments(), 2_408_000) == 0


class TestExemption:
    """非課税限度額（合計所得金額で判定する）。"""

    def test_限度額以下なら非課税(self) -> None:
        assert is_exempt(_exemption(), 450_000) is True
        assert is_exempt(_exemption(), 449_999) is True

    def test_限度額を超えたら課税(self) -> None:
        # 「以下」なので 1 円超えた時点で課税に変わる。
        assert is_exempt(_exemption(), 450_001) is False


class TestResidentTax:
    def test_令和7年東京の手計算値と一致する(self) -> None:
        # 240,800 - 2,500 = 238,300（100 円未満切捨て）+ 均等割 5,000 = 243,300
        assert (
            calculate_resident_tax(_brackets(), _per_capita(), _adjustments(50_000), _exemption(), 3_560_000, 2_408_000)
            == 243_300
        )

    def test_平成19年は均等割が4000円(self) -> None:
        # 253,800 - 2,500 = 251,300 + 4,000 = 255,300
        assert (
            calculate_resident_tax(
                _brackets(), _per_capita(4_000), _adjustments(50_000), _exemption(350_000), 3_700_000, 2_538_000
            )
            == 255_300
        )

    def test_合計所得が限度額以下なら全額非課税(self) -> None:
        # 課税所得が正でも、合計所得金額が限度額以下なら均等割も所得割も課さない。
        assert (
            calculate_resident_tax(_brackets(), _per_capita(), _adjustments(50_000), _exemption(), 450_000, 2_408_000)
            == 0
        )

    def test_所得割が0でも均等割は課される(self) -> None:
        # 「均等割のみ課税」の帯。合計所得が限度額を超えていれば、所得控除で課税所得が
        # 0 になっても均等割 5,000 円が残る。給与収入 110 万円あたりから始まる。
        assert (
            calculate_resident_tax(_brackets(), _per_capita(5_000), _adjustments(50_000), _exemption(), 550_000, 0)
            == 5_000
        )
