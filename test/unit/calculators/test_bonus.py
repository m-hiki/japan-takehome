"""賞与に係る保険料の組み立て（`calculators/bonus.py`）のユニットテスト。

`calculate_burden` 経由の検証は `test_takehome.py` にある。ここは **どの制度がその年の賞与に
乗るか** の判定と、労使への割り振りを内訳のまま確かめる（`docs/bonus-calculation.md`）。
"""

import pytest

from japan_takehome.calculators.bonus import BonusPremiums, calculate_bonus_premiums
from japan_takehome.calculators.social_insurance import calculate_bonus_premium, standard_bonus_amounts
from japan_takehome.loaders.raw import SystemData
from japan_takehome.models.conditions import DEFAULT_CONDITIONS

OVER_40 = DEFAULT_CONDITIONS.model_copy(update={"has_long_term_care_insurance": True})
"""介護保険の第 2 号被保険者（40〜64 歳）。既定の比較条件は 40 歳未満のため上書きする。"""

BONUSES = (1_000_000,)
"""100 万円を 1 回。上限（健保 573 万円 / 厚年 150 万円）に届かないので率だけが効く。"""


class TestNoBonus:
    def test_賞与がなければ全項目が0になる(self, system_data: SystemData) -> None:
        # `calculate_burden` の既定が空タプルなので、この経路が「賞与を入れる前」と同じ値を守る。
        assert calculate_bonus_premiums(system_data.for_year(2025), OVER_40, ()) == BonusPremiums()


class TestTotalRemuneration:
    """総報酬制（2003 年〜）。月額と同じ料率が標準賞与額に掛かる。"""

    def test_介護保険料は40歳以上のときだけ賞与に乗る(self, system_data: SystemData) -> None:
        system = system_data.for_year(2025, OVER_40)

        # 100 万 × 1.59% ÷ 2。健康保険の標準賞与額に相乗りする（Issue #65）。
        assert calculate_bonus_premiums(system, OVER_40, BONUSES).long_term_care == 7_950
        assert calculate_bonus_premiums(system, OVER_40, BONUSES).employer_long_term_care == 7_950
        assert calculate_bonus_premiums(system, DEFAULT_CONDITIONS, BONUSES).long_term_care == 0
        assert calculate_bonus_premiums(system, DEFAULT_CONDITIONS, BONUSES).employer_long_term_care == 0

    def test_子ども子育て支援金は制度開始後だけ賞与に乗る(self, system_data: SystemData) -> None:
        # 2026 年 4 月開始。それ以前の年は `child_care_support` の行そのものが無い。
        in_2026 = calculate_bonus_premiums(system_data.for_year(2026), DEFAULT_CONDITIONS, BONUSES)
        in_2025 = calculate_bonus_premiums(system_data.for_year(2025), DEFAULT_CONDITIONS, BONUSES)

        assert in_2026.child_care_support == 1_150  # 100 万 × 0.23% ÷ 2
        assert in_2026.employer_child_care_support == 1_150
        assert in_2025.child_care_support == 0
        assert in_2025.employer_child_care_support == 0

    def test_拠出金は厚生年金の標準賞与額に掛かる(self, system_data: SystemData) -> None:
        premiums = calculate_bonus_premiums(system_data.for_year(2025), DEFAULT_CONDITIONS, BONUSES)

        # 100 万 × 0.36%。事業主が全額を負担するため本人側に対応する項目はない。
        assert premiums.employer_child_care_contribution == 3_600

    def test_雇用保険は労使とも賞与額そのものに掛かる(self, system_data: SystemData) -> None:
        premiums = calculate_bonus_premiums(system_data.for_year(2025), DEFAULT_CONDITIONS, BONUSES)

        # 賦課標準が賃金総額なので標準賞与額の切り捨ても上限も通らない。
        assert premiums.employment == 5_500  # 100 万 × 0.55%
        assert premiums.employer_employment == 9_000  # 100 万 × 0.9%

    @pytest.mark.parametrize("bonuses", [(1_000_000,), (2_250_000, 2_250_000), (6_000_000,)])
    def test_本人と事業主の合計が労使合計率の保険料と一致する(
        self, system_data: SystemData, bonuses: tuple[int, ...]
    ) -> None:
        # 事業主負担を労使合計から引く理由がこれ。率から独立に計算すると支給ごとの丸めで
        # 両者の和が労使合計と 1 円ずれうる（`docs/assumptions.md`）。
        for year in (year for year in system_data.available_years if year >= 2003):
            system = system_data.for_year(year, OVER_40)
            premiums = calculate_bonus_premiums(system, OVER_40, bonuses)
            assert system.health_bonus_limit is not None
            assert system.pension_bonus_limit is not None
            health_base = standard_bonus_amounts(bonuses, system.health_bonus_limit)
            pension_base = standard_bonus_amounts(bonuses, system.pension_bonus_limit)

            assert premiums.health + premiums.employer_health == calculate_bonus_premium(
                health_base, system.health_insurance.total_rate
            ), f"{year} 年の健康保険でずれる"
            assert premiums.pension + premiums.employer_pension == calculate_bonus_premium(
                pension_base, system.pension.total_rate
            ), f"{year} 年の厚生年金でずれる"
            assert system.long_term_care is not None
            assert premiums.long_term_care + premiums.employer_long_term_care == calculate_bonus_premium(
                health_base, system.long_term_care.total_rate
            ), f"{year} 年の介護保険でずれる"


class TestSpecialPremium:
    """特別保険料（〜2002 年）。健康保険・厚生年金だけに千分の十が掛かる。"""

    def test_健康保険は労使の率が非対称になる(self, system_data: SystemData) -> None:
        premiums = calculate_bonus_premiums(system_data.for_year(2001), OVER_40, BONUSES)

        # 本人分の 5 分の 2 が免除され国庫が補助するため、本人 千分の三・事業主 千分の五。
        # 「事業主 = 労使合計 − 本人」では求まらないので差し引きにしていない。
        assert premiums.health == 3_000
        assert premiums.employer_health == 5_000
        assert premiums.health + premiums.employer_health != 10_000  # 千分の十にはならない

    def test_厚生年金は労使折半になる(self, system_data: SystemData) -> None:
        premiums = calculate_bonus_premiums(system_data.for_year(2001), OVER_40, BONUSES)

        assert premiums.pension == 5_000  # 千分の五
        assert premiums.employer_pension == 5_000

    def test_介護保険料と拠出金と支援金は賞与に乗らない(self, system_data: SystemData) -> None:
        # 賦課標準が標準報酬月額のみで、賞与には及ばない（Issue #65）。40 歳以上でも 0。
        premiums = calculate_bonus_premiums(system_data.for_year(2001, OVER_40), OVER_40, BONUSES)

        assert premiums.long_term_care == 0
        assert premiums.employer_long_term_care == 0
        assert premiums.employer_child_care_contribution == 0
        assert premiums.child_care_support == 0

    def test_雇用保険だけは総報酬制の前後で扱いが変わらない(self, system_data: SystemData) -> None:
        premiums = calculate_bonus_premiums(system_data.for_year(2001), DEFAULT_CONDITIONS, BONUSES)

        assert premiums.employment == 6_000  # 100 万 × 0.6%
        assert premiums.employer_employment == 9_500  # 100 万 × 0.95%
