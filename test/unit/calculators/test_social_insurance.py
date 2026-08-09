"""社会保険料計算のユニットテスト。"""

from decimal import Decimal
from typing import Literal

import pytest

from japan_takehome.calculators.social_insurance import (
    MONTHS_PER_YEAR,
    calculate_bonus_premium,
    calculate_child_care_contribution,
    calculate_child_care_support,
    calculate_child_care_support_employer,
    calculate_child_care_support_total,
    calculate_employment_insurance,
    calculate_employment_insurance_employer,
    calculate_health_insurance,
    calculate_health_insurance_employer,
    calculate_health_insurance_total,
    calculate_long_term_care,
    calculate_long_term_care_employer,
    calculate_long_term_care_total,
    calculate_pension_insurance,
    calculate_pension_insurance_employer,
    calculate_pension_insurance_total,
    calculate_workers_accident_insurance,
    find_standard_remuneration,
    special_bonus_amounts,
    standard_bonus_amounts,
)
from japan_takehome.loaders.raw import SystemData
from japan_takehome.models.conditions import TARGET_INCOMES
from japan_takehome.models.system import (
    ChildCareContributionRate,
    ChildCareSupportLevy,
    EmploymentInsuranceRate,
    HealthInsuranceRate,
    LongTermCareRate,
    PensionRate,
    RemunerationGrade,
    StandardBonusLimit,
    WorkersAccidentRate,
)

SOURCE = "テスト用"


def _grades() -> list[RemunerationGrade]:
    """最低等級に下限がなく最高等級に上限がない、3 等級の縮小版。"""
    return [
        RemunerationGrade(grade=1, standard_amount=88_000, lower_bound=None, upper_bound=93_000),
        RemunerationGrade(grade=2, standard_amount=98_000, lower_bound=93_000, upper_bound=101_000),
        RemunerationGrade(grade=3, standard_amount=104_000, lower_bound=101_000, upper_bound=None),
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
            year=2025, prefecture="東京都", total_rate=Decimal("0.0991"), employee_share=Decimal("0.5"), source=SOURCE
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

    def test_本人負担の計算には事業主負担率を使わない(self) -> None:
        # 本人負担は employee_rate だけで決まる。employer_rate を変えても動かないこと。
        base = EmploymentInsuranceRate(
            year=2025, employee_rate=Decimal("0.0055"), employer_rate=Decimal("0.009"), source=SOURCE
        )
        doubled = base.model_copy(update={"employer_rate": Decimal("0.018")})

        assert calculate_employment_insurance(base, 416_666) == calculate_employment_insurance(doubled, 416_666)


class TestEmployerPremiums:
    """労使で分担する 3 制度の事業主負担（Issue #12）。

    事業主が全額を負担する労災保険と拠出金は別クラスで扱う。
    """

    def _health(self) -> HealthInsuranceRate:
        return HealthInsuranceRate(
            year=2025, prefecture="東京都", total_rate=Decimal("0.0991"), employee_share=Decimal("0.5"), source=SOURCE
        )

    def _pension(self) -> PensionRate:
        return PensionRate(year=2025, total_rate=Decimal("0.183"), employee_share=Decimal("0.5"), source=SOURCE)

    def _employment(self) -> EmploymentInsuranceRate:
        return EmploymentInsuranceRate(
            year=2025, employee_rate=Decimal("0.0055"), employer_rate=Decimal("0.009"), source=SOURCE
        )

    def test_健康保険の労使合計は折半額の2倍になるとは限らない(self) -> None:
        # 410,000 × 9.91% = 40,631 円/月 → 487,572 円/年（労使合計）
        # 折半額は 20,315.5 → 四捨五入で 20,316 円/月 = 243,792 円/年（本人）
        # 事業主は 487,572 - 243,792 = 243,780 円/年 で、本人より 12 円（1 円 × 12 か月）少ない。
        rate = self._health()

        assert calculate_health_insurance_total(rate, 410_000) == 487_572
        assert calculate_health_insurance(rate, 410_000) == 243_792
        assert calculate_health_insurance_employer(rate, 410_000) == 243_780

    def test_健康保険は本人と事業主の合計が労使合計と一致する(self) -> None:
        # 差し引きで求める理由がこれ。割合から独立に計算すると丸めでずれる。
        rate = self._health()
        for standard in (58_000, 220_000, 410_000, 650_000, 1_390_000):
            total = calculate_health_insurance_total(rate, standard)
            employee = calculate_health_insurance(rate, standard)
            employer = calculate_health_insurance_employer(rate, standard)

            assert employee + employer == total, f"標準報酬月額 {standard:,} 円でずれる"

    def test_厚生年金は本人と事業主の合計が労使合計と一致する(self) -> None:
        rate = self._pension()
        for standard in (88_000, 240_000, 410_000, 650_000):
            total = calculate_pension_insurance_total(rate, standard)
            employee = calculate_pension_insurance(rate, standard)
            employer = calculate_pension_insurance_employer(rate, standard)

            assert employee + employer == total, f"標準報酬月額 {standard:,} 円でずれる"

    def test_厚生年金の事業主負担は令和7年の手計算値と一致する(self) -> None:
        # 410,000 × 18.3% = 75,030 円/月（労使合計）→ 折半 37,515 円/月
        # 労使合計 900,360 - 本人 450,180 = 450,180 円/年
        rate = self._pension()

        assert calculate_pension_insurance_total(rate, 410_000) == 900_360
        assert calculate_pension_insurance_employer(rate, 410_000) == 450_180

    def test_雇用保険の事業主負担は労働者負担より大きい(self) -> None:
        # 416,666 × 0.9% = 3,749.994 → 3,750 円/月 → 45,000 円/年
        rate = self._employment()

        assert calculate_employment_insurance_employer(rate, 416_666) == 45_000
        assert calculate_employment_insurance_employer(rate, 416_666) > calculate_employment_insurance(rate, 416_666)

    def test_雇用保険は折半ではないので差し引きでは求められない(self) -> None:
        # 労使合計 = 5.5/1000 + 9/1000 = 14.5/1000。事業主負担は合計の半分ではない。
        rate = self._employment()
        employee = calculate_employment_insurance(rate, 416_666)
        employer = calculate_employment_insurance_employer(rate, 416_666)

        assert employer != employee
        # 雇用保険二事業の分（事業主のみ負担）が差になる。2025 年度は 3.5/1000。
        assert employer - employee == calculate_employment_insurance(
            rate.model_copy(update={"employee_rate": Decimal("0.0035")}), 416_666
        )


class TestEmployerPremiumsAgainstRealData:
    """実データ（1995〜2025 年 × 12 年収帯）で事業主負担の不変条件を確かめる。

    料率は年で変わり `employee_share` が 0.5 でない年がありうるため、
    作り物の料率だけでなく収録済みの全年で成り立つことを見る。
    """

    def test_全年全年収で本人と事業主の合計が労使合計と一致する(self, system_data: SystemData) -> None:
        for year in system_data.available_years:
            system = system_data.for_year(year)
            for income in TARGET_INCOMES:
                monthly = income // MONTHS_PER_YEAR
                health_standard = find_standard_remuneration(system.health_grades, monthly)
                pension_standard = find_standard_remuneration(system.pension_grades, monthly)

                assert calculate_health_insurance(system.health_insurance, health_standard) + (
                    calculate_health_insurance_employer(system.health_insurance, health_standard)
                ) == calculate_health_insurance_total(system.health_insurance, health_standard), (
                    f"{year} 年・年収 {income:,} 円の健康保険でずれる"
                )
                assert calculate_pension_insurance(system.pension, pension_standard) + (
                    calculate_pension_insurance_employer(system.pension, pension_standard)
                ) == calculate_pension_insurance_total(system.pension, pension_standard), (
                    f"{year} 年・年収 {income:,} 円の厚生年金でずれる"
                )

    def test_全年で雇用保険の事業主負担が労働者負担を上回る(self, system_data: SystemData) -> None:
        # 雇用保険二事業の分は常に事業主のみが負担するため、逆転する年はない。
        for year in system_data.available_years:
            system = system_data.for_year(year)
            monthly = 5_000_000 // MONTHS_PER_YEAR

            assert calculate_employment_insurance_employer(
                system.employment_insurance, monthly
            ) > calculate_employment_insurance(system.employment_insurance, monthly), f"{year} 年で逆転している"


class TestWorkersAccidentPremium:
    """労災保険料（事業主が全額負担）。"""

    def _rate(self, rate: str = "0.003") -> WorkersAccidentRate:
        return WorkersAccidentRate(year=2025, business_type="その他の各種事業", rate=Decimal(rate), source=SOURCE)

    def test_年収に料率を掛ける(self) -> None:
        # 5,000,000 × 3/1000 = 15,000 円/年
        assert calculate_workers_accident_insurance(self._rate(), 5_000_000) == 15_000

    def test_標準報酬月額ではなく賃金総額に掛かる(self) -> None:
        # 標準報酬月額なら上限（1,390,000 円）で頭打ちになるが、労災は年収がそのまま基礎になる。
        assert calculate_workers_accident_insurance(self._rate(), 20_000_000) == 60_000

    def test_月額ではなく年額で丸める(self) -> None:
        # 他の 3 制度は月額で丸めて 12 倍するが、労災は年度単位で納めるため年額で丸める。
        # 年額: 3,333,333 × 5.5/1000 = 18,333.33 → 18,333 円
        # 月額で丸めていたら: round(277,777 × 5.5/1000) = round(1,527.77) = 1,528 → 18,336 円
        assert calculate_workers_accident_insurance(self._rate("0.0055"), 3_333_333) == 18_333

    def test_1995年の料率は2025年の2倍になる(self, system_data: SystemData) -> None:
        # 6/1000（平成元年〜）→ 3/1000（平成21年〜）。事業主負担は半減している。
        income = 5_000_000
        old = calculate_workers_accident_insurance(system_data.for_year(1995).workers_accident, income)
        new = calculate_workers_accident_insurance(system_data.for_year(2025).workers_accident, income)

        assert (old, new) == (30_000, 15_000)


class TestChildCareContribution:
    """児童手当拠出金／子ども・子育て拠出金（事業主が全額負担）。"""

    def test_厚生年金の標準報酬月額に料率を掛ける(self) -> None:
        # 410,000 × 3.6/1000 = 1,476 円/月 → 17,712 円/年
        rate = ChildCareContributionRate(year=2025, name="子ども・子育て拠出金", rate=Decimal("0.0036"), source=SOURCE)
        assert calculate_child_care_contribution(rate, 410_000) == 17_712

    def test_名称は2015年に変わるが計算は変わらない(self, system_data: SystemData) -> None:
        old = system_data.for_year(2014).child_care_contribution
        new = system_data.for_year(2015).child_care_contribution

        assert (old.name, new.name) == ("児童手当拠出金", "子ども・子育て拠出金")
        assert old.rate == new.rate == Decimal("0.0015")
        assert calculate_child_care_contribution(old, 410_000) == calculate_child_care_contribution(new, 410_000)

    def test_2003年の総報酬制導入で率が下がる(self, system_data: SystemData) -> None:
        # 賦課対象に賞与が加わったぶん率を下げた（健康保険・厚生年金と同じ 2003 年の動き）。
        assert system_data.for_year(2002).child_care_contribution.rate == Decimal("0.0011")
        assert system_data.for_year(2003).child_care_contribution.rate == Decimal("0.0009")


class TestChildCareSupportLevy:
    """子ども・子育て支援金（2026 年〜・労使折半）。

    賦課標準は**健康保険**の標準報酬月額。事業主が全額を負担する拠出金とは別制度。
    """

    def _rate(self, total: str = "0.0023", share: str = "0.5") -> ChildCareSupportLevy:
        return ChildCareSupportLevy(year=2026, total_rate=Decimal(total), employee_share=Decimal(share), source=SOURCE)

    def test_令和8年度の手計算値と一致する(self) -> None:
        # 410,000 × 0.23% ÷ 2 = 471.5 → 472 円/月 → 5,664 円/年
        rate = self._rate()

        assert calculate_child_care_support_total(rate, 410_000) == 11_316  # 943 円/月
        assert calculate_child_care_support(rate, 410_000) == 5_664
        assert calculate_child_care_support_employer(rate, 410_000) == 5_652

    def test_端数が出る標準報酬月額でも本人と事業主の合計が労使合計と一致する(self) -> None:
        # 折半額に 50 銭が出る等級（例: 410,000 × 0.23% = 943 円 → 折半 471.5）を含めて確かめる。
        rate = self._rate()
        for standard in (58_000, 88_000, 220_000, 410_000, 650_000, 1_390_000):
            total = calculate_child_care_support_total(rate, standard)
            employee = calculate_child_care_support(rate, standard)
            employer = calculate_child_care_support_employer(rate, standard)

            assert employee + employer == total, f"標準報酬月額 {standard:,} 円でずれる"

    def test_月額で丸めてから12倍する(self) -> None:
        # 年額で丸めると 58,000 × 0.23% × 12 = 1,600.8 → 1,601 円だが、
        # 月額 133.4 → 133 円を 12 倍して 1,596 円になる。
        assert calculate_child_care_support_total(self._rate(), 58_000) == 1_596

    def test_健康保険の標準報酬月額に掛かる(self, system_data: SystemData) -> None:
        # 厚生年金の下限は 88,000 円だが、支援金は健康保険と同じ 58,000 円の等級から掛かる。
        system = system_data.for_year(2026)
        assert system.child_care_support is not None
        health_standard = find_standard_remuneration(system.health_grades, 60_000)
        pension_standard = find_standard_remuneration(system.pension_grades, 60_000)

        assert health_standard == 58_000
        assert pension_standard == 88_000
        # 58,000 × 0.23% ÷ 2 = 66.7 → 67 円/月 → 804 円/年（保険料額表の折半額 66.7 円に対応）
        assert calculate_child_care_support(system.child_care_support, health_standard) == 804

    def test_全年全年収で合計一致が成り立つ(self, system_data: SystemData) -> None:
        for year in system_data.available_years:
            system = system_data.for_year(year)
            if system.child_care_support is None:
                continue
            for income in TARGET_INCOMES:
                standard = find_standard_remuneration(system.health_grades, income // MONTHS_PER_YEAR)
                total = calculate_child_care_support_total(system.child_care_support, standard)
                employee = calculate_child_care_support(system.child_care_support, standard)
                employer = calculate_child_care_support_employer(system.child_care_support, standard)

                assert employee + employer == total, f"{year} 年・年収 {income:,} 円でずれる"


class TestLongTermCare:
    """介護保険料（40〜64 歳・労使折半）。賦課標準は健康保険の標準報酬月額。"""

    def _rate(self, total: str = "0.0159") -> LongTermCareRate:
        return LongTermCareRate(year=2025, total_rate=Decimal(total), employee_share=Decimal("0.5"), source=SOURCE)

    def test_令和7年度の手計算値と一致する(self) -> None:
        # 410,000 × 1.59% ÷ 2 = 3,259.5 → 3,260 円/月 → 39,120 円/年
        rate = self._rate()

        assert calculate_long_term_care_total(rate, 410_000) == 78_228  # 6,519 円/月
        assert calculate_long_term_care(rate, 410_000) == 39_120
        assert calculate_long_term_care_employer(rate, 410_000) == 39_108

    def test_本人と事業主の合計が労使合計と一致する(self) -> None:
        rate = self._rate()
        for standard in (58_000, 88_000, 220_000, 410_000, 650_000, 1_390_000):
            total = calculate_long_term_care_total(rate, standard)
            employee = calculate_long_term_care(rate, standard)
            employer = calculate_long_term_care_employer(rate, standard)

            assert employee + employer == total, f"標準報酬月額 {standard:,} 円でずれる"

    def test_健康保険の標準報酬月額に掛かる(self, system_data: SystemData) -> None:
        # 厚生年金の下限は 88,000 円だが、介護は健康保険と同じ 58,000 円の等級から掛かる。
        system = system_data.for_year(2025)
        assert system.long_term_care is not None

        assert find_standard_remuneration(system.health_grades, 60_000) == 58_000
        assert calculate_long_term_care(system.long_term_care, 58_000) == 5_532  # 461円/月 × 12

    def test_全年全年収で合計一致が成り立つ(self, system_data: SystemData) -> None:
        for year in system_data.available_years:
            system = system_data.for_year(year)
            if system.long_term_care is None:
                continue
            for income in TARGET_INCOMES:
                standard = find_standard_remuneration(system.health_grades, income // MONTHS_PER_YEAR)
                total = calculate_long_term_care_total(system.long_term_care, standard)
                employee = calculate_long_term_care(system.long_term_care, standard)
                employer = calculate_long_term_care_employer(system.long_term_care, standard)

                assert employee + employer == total, f"{year} 年・年収 {income:,} 円でずれる"


def _limit(limit_type: Literal["monthly", "annual"], limit: int = 1_500_000) -> StandardBonusLimit:
    """標準賞与額の上限。`annual` は健康保険、`monthly` は厚生年金にしか実在しない組み合わせ。"""
    scheme: Literal["health", "pension"] = "health" if limit_type == "annual" else "pension"
    return StandardBonusLimit(year=2019, scheme=scheme, limit=limit, limit_type=limit_type, source=SOURCE)


class TestBonusBase:
    """賞与の賦課標準（標準賞与額・特別保険料）。"""

    def test_標準賞与額は1000円未満を切り捨てる(self) -> None:
        assert standard_bonus_amounts([1_000_999], _limit("annual", 10_000_000)) == (1_000_000,)

    def test_月ごとの上限は支給ごとに頭打ちになる(self) -> None:
        # 450 万円を 1 回で受けると 150 万円までだが、2 回に分ければ各回が上限まで使える。
        assert standard_bonus_amounts([4_500_000], _limit("monthly")) == (1_500_000,)
        assert standard_bonus_amounts([2_250_000, 2_250_000], _limit("monthly")) == (1_500_000, 1_500_000)

    def test_年度累計の上限は支給順に使い切る(self) -> None:
        # 1 回目で 400 万円使うと、2 回目に残るのは 140 万円だけ。
        assert standard_bonus_amounts([4_000_000, 3_000_000], _limit("annual", 5_400_000)) == (4_000_000, 1_400_000)

    def test_年度累計の上限を使い切ると以降は0になる(self) -> None:
        assert standard_bonus_amounts([5_400_000, 1_000_000], _limit("annual", 5_400_000)) == (5_400_000, 0)

    def test_年度累計は払い方によらず合計が変わらない(self) -> None:
        limit = _limit("annual", 5_400_000)
        assert sum(standard_bonus_amounts([6_000_000], limit)) == 5_400_000
        assert sum(standard_bonus_amounts([3_000_000, 3_000_000], limit)) == 5_400_000

    def test_特別保険料の賦課標準は100円未満を切り捨てる(self) -> None:
        # 標準賞与額（1,000 円未満切り捨て）とは単位が違う。
        assert special_bonus_amounts([1_000_999]) == (1_000_900,)

    def test_特別保険料に上限はない(self) -> None:
        assert special_bonus_amounts([10_000_000]) == (10_000_000,)

    def test_切り捨ての単位に満たない賞与は賦課標準が0になる(self) -> None:
        # 賞与そのものは正でも賦課標準は 0 になりうる（`calculate_burden` の検証は通る額）。
        assert standard_bonus_amounts([999], _limit("annual")) == (0,)
        assert special_bonus_amounts([99]) == (0,)

    def test_年度累計の上限は切り捨て後の額で消費する(self) -> None:
        # 切り捨てより先に上限を当てると 1 回目が 1,000,999 円を消費して 2 回目の残りが 999 円ずれる。
        assert standard_bonus_amounts([1_000_999, 1_000_000], _limit("annual", 2_000_000)) == (1_000_000, 1_000_000)


class TestBonusPremium:
    def test_支給ごとに丸めてから合算する(self) -> None:
        # 1,001,000 × 4.95% = 49,549.5 → 支給ごとに丸めると 49,550 円が 2 回で 99,100 円。
        # 合算してから丸めると 2,002,000 × 4.95% = 99,099 円になり 1 円ずれる。
        assert calculate_bonus_premium([1_001_000, 1_001_000], Decimal("0.0495")) == 99_100

    def test_賞与がなければ0になる(self) -> None:
        assert calculate_bonus_premium([], Decimal("0.0495")) == 0
