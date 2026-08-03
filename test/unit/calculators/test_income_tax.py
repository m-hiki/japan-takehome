"""所得税計算のユニットテスト。"""

from decimal import Decimal

import pytest

from japan_takehome.calculators.income_tax import (
    apply_brackets,
    calculate_income_tax,
    calculate_salary_income_deduction,
    calculate_surtax,
    calculate_taxable_income,
    find_basic_deduction,
)
from japan_takehome.models.system import (
    BasicDeductionBracket,
    IncomeTaxBracket,
    SalaryDeductionBracket,
    SpecialIncomeTaxRate,
    TaxReduction,
)

SOURCE = "テスト用"


def _salary_deduction_2025() -> list[SalaryDeductionBracket]:
    """令和7年分の給与所得控除。"""
    return [
        SalaryDeductionBracket(year=2025, upper_bound=1_900_000, rate=Decimal("0"), addition=650_000, source=SOURCE),
        SalaryDeductionBracket(year=2025, upper_bound=3_600_000, rate=Decimal("0.3"), addition=80_000, source=SOURCE),
        SalaryDeductionBracket(year=2025, upper_bound=6_600_000, rate=Decimal("0.2"), addition=440_000, source=SOURCE),
        SalaryDeductionBracket(
            year=2025, upper_bound=8_500_000, rate=Decimal("0.1"), addition=1_100_000, source=SOURCE
        ),
        SalaryDeductionBracket(year=2025, upper_bound=None, rate=Decimal("0"), addition=1_950_000, source=SOURCE),
    ]


def _brackets_2025() -> list[IncomeTaxBracket]:
    """平成27年分以降の所得税速算表（7 段階）。"""
    rows = [
        (1_950_000, "0.05", 0),
        (3_300_000, "0.10", 97_500),
        (6_950_000, "0.20", 427_500),
        (9_000_000, "0.23", 636_000),
        (18_000_000, "0.33", 1_536_000),
        (40_000_000, "0.40", 2_796_000),
        (None, "0.45", 4_796_000),
    ]
    return [
        IncomeTaxBracket(year=2025, upper_bound=upper, rate=Decimal(rate), deduction=deduction, source=SOURCE)
        for upper, rate, deduction in rows
    ]


class TestSalaryIncomeDeduction:
    @pytest.mark.parametrize(
        ("annual_income", "expected"),
        [
            (1_900_000, 650_000),  # 最低保障額（令和7年改正で 55 万→65 万）
            (1_900_001, 650_000),  # 30% + 8 万の区分は 190 万円で連続する
            (5_000_000, 1_440_000),
            (6_600_000, 1_760_000),
            (8_500_000, 1_950_000),
            (20_000_000, 1_950_000),  # 上限 195 万円で頭打ち
        ],
    )
    def test_速算表どおりに控除額を求める(self, annual_income: int, expected: int) -> None:
        assert calculate_salary_income_deduction(_salary_deduction_2025(), annual_income) == expected

    def test_控除額は給与収入を超えない(self) -> None:
        assert calculate_salary_income_deduction(_salary_deduction_2025(), 300_000) == 300_000


class TestBasicDeduction:
    def test_合計所得金額に応じた区分を選ぶ(self) -> None:
        brackets = [
            BasicDeductionBracket(
                year=2025, upper_bound=1_320_000, income_tax=950_000, resident_tax=430_000, source=SOURCE
            ),
            BasicDeductionBracket(
                year=2025, upper_bound=3_360_000, income_tax=880_000, resident_tax=430_000, source=SOURCE
            ),
            BasicDeductionBracket(year=2025, upper_bound=None, income_tax=580_000, resident_tax=430_000, source=SOURCE),
        ]
        assert find_basic_deduction(brackets, 1_320_000).income_tax == 950_000
        assert find_basic_deduction(brackets, 1_320_001).income_tax == 880_000
        assert find_basic_deduction(brackets, 10_000_000).income_tax == 580_000


class TestTaxableIncome:
    def test_課税所得は1000円未満を切り捨てる(self) -> None:
        # 5,000,000 - 1,440,000 - 721,476 - 680,000 = 2,158,524 → 2,158,000
        assert calculate_taxable_income(5_000_000, 1_440_000, 721_476, 680_000) == 2_158_000

    def test_控除が収入を上回る場合は0になる(self) -> None:
        assert calculate_taxable_income(1_000_000, 650_000, 200_000, 580_000) == 0


class TestIncomeTax:
    def test_速算表を適用する(self) -> None:
        # 2,158,000 × 10% - 97,500 = 118,300
        assert apply_brackets(_brackets_2025(), 2_158_000) == 118_300

    def test_課税所得が0以下なら税額も0(self) -> None:
        assert apply_brackets(_brackets_2025(), 0) == 0

    def test_復興特別所得税を加えて100円未満を切り捨てる(self) -> None:
        # 118,300 + floor(118,300 × 2.1%) = 118,300 + 2,484 = 120,784 → 120,700
        special = SpecialIncomeTaxRate(year=2025, name="復興特別所得税", rate=Decimal("0.021"), source=SOURCE)
        assert calculate_income_tax(_brackets_2025(), 2_158_000, surtaxes=[special]) == 120_700

    def test_復興特別所得税がない年は速算表の結果だけを丸める(self) -> None:
        assert calculate_income_tax(_brackets_2025(), 2_158_000) == 118_300


class TestIncomeTaxWithReduction:
    """減税措置は算出税額から差し引き、その後の基準所得税額に復興特別所得税が課される。"""

    def test_定率減税は復興特別所得税にも波及する(self) -> None:
        # 速算表 118,371 円 →（減税なし）118,300 円。20% 減税で 94,697 円 → 復興 1,988 円 → 96,600 円。
        reduction = TaxReduction(year=2000, name="定率減税", rate=Decimal("0.2"), cap=250_000, fixed=0, source=SOURCE)
        special = SpecialIncomeTaxRate(year=2000, name="復興特別所得税", rate=Decimal("0.021"), source=SOURCE)

        assert calculate_income_tax(_brackets_2025(), 2_158_000, surtaxes=[special], reduction=reduction) == 96_600

    def test_定額減税は税額を超えて控除しない(self) -> None:
        # 平成10年分の特別減税は本人 38,000 円だが、税額がそれ未満なら 0 円まで。
        reduction = TaxReduction(year=1998, name="特別減税", rate=Decimal("0"), cap=0, fixed=38_000, source=SOURCE)

        assert calculate_income_tax(_brackets_2025(), 2_158_000, reduction=reduction) == 80_300  # 118,371 - 38,000
        assert calculate_income_tax(_brackets_2025(), 200_000, reduction=reduction) == 0  # 税額 10,000 円 < 38,000 円

    def test_減税がなければ税額はそのまま(self) -> None:
        assert calculate_income_tax(_brackets_2025(), 2_158_000) == 118_300


class TestMultipleSurtaxes:
    """付加税が 2 種類になる年（2027 年〜・#41）。"""

    @staticmethod
    def _surtaxes() -> list[SpecialIncomeTaxRate]:
        """令和 9 年分。復興特別所得税 1.1% + 防衛特別所得税 1%。"""
        return [
            SpecialIncomeTaxRate(year=2027, name="復興特別所得税", rate=Decimal("0.011"), source=SOURCE),
            SpecialIncomeTaxRate(year=2027, name="防衛特別所得税", rate=Decimal("0.01"), source=SOURCE),
        ]

    def test_合計してから丸める(self) -> None:
        # 防衛財源確保法 5 条の 22 第 2 項「これらの確定金額の合計額によって行い」。
        # 率ごとに丸めると 0 + 0 = 0 になるが、合計してから丸めると 1 円になる。
        assert calculate_surtax(self._surtaxes(), 48) == 1

    def test_付加税の合計は2026年までと同じ2_1パーセント(self) -> None:
        # 防衛特別所得税の創設と復興特別所得税の引下げが同額なので単年の負担は変わらない。
        only_fukko = [SpecialIncomeTaxRate(year=2026, name="復興特別所得税", rate=Decimal("0.021"), source=SOURCE)]

        assert calculate_surtax(self._surtaxes(), 118_300) == calculate_surtax(only_fukko, 118_300)

    def test_年税額は100円未満切捨てのまま(self) -> None:
        assert calculate_income_tax(_brackets_2025(), 2_158_000, surtaxes=self._surtaxes()) == 120_700

    def test_付加税が無い年は0になる(self) -> None:
        assert calculate_surtax([], 118_300) == 0
