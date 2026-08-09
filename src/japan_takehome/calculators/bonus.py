"""賞与に係る保険料を制度ごとに組み立てる。

`social_insurance.py` が「賦課標準と率だけを受け取る純粋関数」なのに対し、ここは `YearSystem` を
見て**どの制度がその年の賞与に乗るか**を決める層。年額の内訳を `BonusPremiums` にまとめて返し、
月額分との合算は `takehome.py` が行う。

**2003 年 4 月の総報酬制で賦課の仕組みが入れ替わる。**どちらの期間かは `YearSystem` に標準賞与額の
上限と特別保険料のどちらが入っているかで決まる（両方入ることは `YearSystem` の検証で排除される）。
背景は `docs/bonus-calculation.md`。
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import NamedTuple

from japan_takehome.calculators.social_insurance import (
    calculate_bonus_premium,
    special_bonus_amounts,
    standard_bonus_amounts,
)
from japan_takehome.models.conditions import Conditions
from japan_takehome.models.system import (
    SpecialBonusPremium,
    StandardBonusLimit,
    YearSystem,
)


class BonusPremiums(NamedTuple):
    """賞与に係る保険料の内訳（年額）。賞与がなければ全項目が 0 になる。"""

    health: int = 0
    pension: int = 0
    employment: int = 0
    long_term_care: int = 0
    child_care_support: int = 0
    employer_health: int = 0
    employer_pension: int = 0
    employer_employment: int = 0
    employer_child_care_contribution: int = 0
    employer_long_term_care: int = 0
    employer_child_care_support: int = 0


class _Shared(NamedTuple):
    """労使で分け合う保険料の 1 制度分。"""

    employee: int = 0
    employer: int = 0


def _shared_premium(amounts: Sequence[int], total_rate: Decimal, employee_share: Decimal) -> _Shared:
    """労使で分け合う保険料の賞与分を求める。

    事業主負担を労使合計から引くのは月額分と同じ理由による。負担割合から独立に計算すると
    支給ごとの丸めで両者の合計が労使合計と 1 円ずれうる（`docs/assumptions.md`）。
    """
    employee = calculate_bonus_premium(amounts, total_rate * employee_share)
    return _Shared(employee, calculate_bonus_premium(amounts, total_rate) - employee)


def _total_remuneration_premiums(
    system: YearSystem,
    conditions: Conditions,
    bonuses: Sequence[int],
    health_limit: StandardBonusLimit,
    pension_limit: StandardBonusLimit,
) -> BonusPremiums:
    """総報酬制（2003 年〜）の賞与分。月額と同じ料率が標準賞与額に掛かる。"""
    health_base = standard_bonus_amounts(bonuses, health_limit)
    pension_base = standard_bonus_amounts(bonuses, pension_limit)

    health = _shared_premium(health_base, system.health_insurance.total_rate, system.health_insurance.employee_share)
    pension = _shared_premium(pension_base, system.pension.total_rate, system.pension.employee_share)

    # 介護保険料と子ども・子育て支援金は健康保険の、拠出金は厚生年金の標準賞与額に掛かる（Issue #65）。
    care_rate = system.long_term_care if conditions.has_long_term_care_insurance else None
    care = _shared_premium(health_base, care_rate.total_rate, care_rate.employee_share) if care_rate else _Shared()
    support_rate = system.child_care_support
    support = (
        _shared_premium(health_base, support_rate.total_rate, support_rate.employee_share)
        if support_rate
        else _Shared()
    )

    return BonusPremiums(
        health=health.employee,
        pension=pension.employee,
        long_term_care=care.employee,
        child_care_support=support.employee,
        employer_health=health.employer,
        employer_pension=pension.employer,
        employer_child_care_contribution=calculate_bonus_premium(pension_base, system.child_care_contribution.rate),
        employer_long_term_care=care.employer,
        employer_child_care_support=support.employer,
    )


def _special_premiums(
    bonuses: Sequence[int], health: SpecialBonusPremium, pension: SpecialBonusPremium
) -> BonusPremiums:
    """特別保険料（〜2002 年）の賞与分。健康保険・厚生年金だけに千分の十が掛かる。

    介護保険料と拠出金は賦課標準が標準報酬月額のみで賞与に乗らない（Issue #65）。
    健康保険は本人の率が事業主と違う（本人分の 5 分の 2 が免除され国庫が補助する）ため、
    差し引きではなくそれぞれの率で計算する。
    """
    base = special_bonus_amounts(bonuses)
    return BonusPremiums(
        health=calculate_bonus_premium(base, health.employee_rate),
        pension=calculate_bonus_premium(base, pension.employee_rate),
        employer_health=calculate_bonus_premium(base, health.employer_rate),
        employer_pension=calculate_bonus_premium(base, pension.employer_rate),
    )


def calculate_bonus_premiums(system: YearSystem, conditions: Conditions, bonuses: Sequence[int]) -> BonusPremiums:
    """賞与に係る保険料を制度ごとに求める。

    雇用保険だけは賦課標準が賃金総額なので、期間によらず賞与額そのものに料率が掛かる
    （標準賞与額ではないため切り捨ても上限もない）。労災保険は年収全体に掛かるため
    ここには現れない（賞与は年収に含まれている）。
    """
    if not bonuses:
        return BonusPremiums()

    if system.health_bonus_limit is not None and system.pension_bonus_limit is not None:
        premiums = _total_remuneration_premiums(
            system, conditions, bonuses, system.health_bonus_limit, system.pension_bonus_limit
        )
    elif system.health_special_premium is not None and system.pension_special_premium is not None:
        premiums = _special_premiums(bonuses, system.health_special_premium, system.pension_special_premium)
    else:
        # `YearSystem` の検証が同じ条件を弾くため通常は到達しない。`model_construct` で
        # 検証を迂回して組み立てた場合の保険として残す（テストでは覆えない）。
        raise ValueError(f"{system.year} 年は賞与の制度データが未収録である")

    return premiums._replace(
        employment=calculate_bonus_premium(bonuses, system.employment_insurance.employee_rate),
        employer_employment=calculate_bonus_premium(bonuses, system.employment_insurance.employer_rate),
    )
