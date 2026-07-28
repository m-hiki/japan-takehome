"""社会保険料計算のユニットテスト。"""

from decimal import Decimal

import pytest

from japan_takehome.calculators.social_insurance import (
    calculate_employment_insurance,
    calculate_health_insurance,
    calculate_pension_insurance,
    find_standard_remuneration,
)
from japan_takehome.models.system import (
    EmploymentInsuranceRate,
    HealthInsuranceRate,
    PensionRate,
    RemunerationGrade,
)

SOURCE = "テスト用"


def _grades() -> list[RemunerationGrade]:
    """最低等級に下限がなく最高等級に上限がない、3 等級の縮小版。"""
    return [
        RemunerationGrade(
            scheme="pension",
            valid_from=2021,
            grade=1,
            lower_bound=None,
            upper_bound=93_000,
            standard_amount=88_000,
            source=SOURCE,
        ),
        RemunerationGrade(
            scheme="pension",
            valid_from=2021,
            grade=2,
            lower_bound=93_000,
            upper_bound=101_000,
            standard_amount=98_000,
            source=SOURCE,
        ),
        RemunerationGrade(
            scheme="pension",
            valid_from=2021,
            grade=3,
            lower_bound=101_000,
            upper_bound=None,
            standard_amount=104_000,
            source=SOURCE,
        ),
    ]


class TestFindStandardRemuneration:
    @pytest.mark.parametrize(
        ("monthly_income", "expected"),
        [
            (0, 88_000),  # 下限側は青天井に最低等級へ落ちる
            (92_999, 88_000),
            (93_000, 98_000),  # 区分は「以上・未満」
            (100_999, 98_000),
            (101_000, 104_000),
            (10_000_000, 104_000),  # 上限側は最高等級で頭打ち
        ],
    )
    def test_境界値で正しい等級を引く(self, monthly_income: int, expected: int) -> None:
        assert find_standard_remuneration(_grades(), monthly_income) == expected

    def test_等級表が空ならエラー(self) -> None:
        with pytest.raises(ValueError, match="標準報酬月額表が空"):
            find_standard_remuneration([], 300_000)


class TestPremiums:
    def test_健康保険料は令和7年東京の手計算値と一致する(self) -> None:
        # 410,000 × 9.91% ÷ 2 = 20,315.5 → 20,316 円/月 → 243,792 円/年
        rate = HealthInsuranceRate(
            year=2025, total_rate=Decimal("0.0991"), employee_share=Decimal("0.5"), source=SOURCE
        )
        assert calculate_health_insurance(rate, 410_000) == 243_792

    def test_厚生年金保険料は平成19年の手計算値と一致する(self) -> None:
        # 410,000 × 14.642% ÷ 2 = 30,016.1 → 30,016 円/月 → 360,192 円/年
        rate = PensionRate(year=2007, total_rate=Decimal("0.14642"), employee_share=Decimal("0.5"), source=SOURCE)
        assert calculate_pension_insurance(rate, 410_000) == 360_192

    def test_雇用保険料は標準報酬月額ではなく実際の月収に掛かる(self) -> None:
        # 416,666 × 0.55% = 2,291.663 → 2,292 円/月 → 27,504 円/年
        rate = EmploymentInsuranceRate(
            year=2025, employee_rate=Decimal("0.0055"), employer_rate=Decimal("0.009"), source=SOURCE
        )
        assert calculate_employment_insurance(rate, 416_666) == 27_504

    def test_雇用保険料の計算には事業主負担率を使わない(self) -> None:
        # employer_rate は #12（雇用主負担分の可視化）のために保持しているだけで、
        # 本人負担の計算結果には影響しない。
        base = EmploymentInsuranceRate(
            year=2025, employee_rate=Decimal("0.0055"), employer_rate=Decimal("0.009"), source=SOURCE
        )
        doubled = base.model_copy(update={"employer_rate": Decimal("0.018")})

        assert calculate_employment_insurance(base, 416_666) == calculate_employment_insurance(doubled, 416_666)
