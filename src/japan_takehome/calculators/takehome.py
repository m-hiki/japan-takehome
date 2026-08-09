"""1 人分の負担額を組み立てる（社会保険 → 所得税 → 住民税 → 手取り）。

`YearSystem` と年収だけを入力に取り、`BurdenRow` を返す純粋関数。年による分岐を持たず、
年ごとの差はすべて `YearSystem`（= `data/raw`）側にある。
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import NamedTuple

from japan_takehome.calculators.income_tax import (
    calculate_income_tax,
    calculate_salary_income_deduction,
    calculate_taxable_income,
    find_basic_deduction,
)
from japan_takehome.calculators.resident_tax import calculate_resident_tax
from japan_takehome.calculators.social_insurance import (
    MONTHS_PER_YEAR,
    calculate_bonus_premium,
    calculate_child_care_contribution,
    calculate_child_care_support,
    calculate_child_care_support_employer,
    calculate_employment_insurance,
    calculate_employment_insurance_employer,
    calculate_health_insurance,
    calculate_health_insurance_employer,
    calculate_long_term_care,
    calculate_long_term_care_employer,
    calculate_pension_insurance,
    calculate_pension_insurance_employer,
    calculate_workers_accident_insurance,
    find_standard_remuneration,
    special_bonus_amounts,
    standard_bonus_amounts,
)
from japan_takehome.models.conditions import DEFAULT_CONDITIONS, Conditions
from japan_takehome.models.result import BurdenRow
from japan_takehome.models.system import YearSystem

_RATE_DIGITS = 6
"""率の出力桁数。丸めておかないと環境差が CSV の差分として現れうる。"""


class _BonusPremiums(NamedTuple):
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


def _shared_bonus_premium(amounts: Sequence[int], total_rate: Decimal, employee_share: Decimal) -> tuple[int, int]:
    """労使で分け合う保険料の賞与分を `(被保険者負担, 事業主負担)` で返す。

    事業主負担を労使合計から引くのは月額分と同じ理由による。負担割合から独立に計算すると
    支給ごとの丸めで両者の合計が労使合計と 1 円ずれうる（`docs/assumptions.md`）。
    """
    employee = calculate_bonus_premium(amounts, total_rate * employee_share)
    return employee, calculate_bonus_premium(amounts, total_rate) - employee


def _total_remuneration_bonus(
    system: YearSystem, conditions: Conditions, bonuses: Sequence[int], employment: int, employer_employment: int
) -> _BonusPremiums:
    """総報酬制（2003 年〜）の賞与分。月額と同じ料率が標準賞与額に掛かる。"""
    if system.health_bonus_limit is None or system.pension_bonus_limit is None:
        raise ValueError(f"{system.year} 年の標準賞与額の上限が未収録である")
    health_base = standard_bonus_amounts(bonuses, system.health_bonus_limit)
    pension_base = standard_bonus_amounts(bonuses, system.pension_bonus_limit)

    health, employer_health = _shared_bonus_premium(
        health_base, system.health_insurance.total_rate, system.health_insurance.employee_share
    )
    pension, employer_pension = _shared_bonus_premium(
        pension_base, system.pension.total_rate, system.pension.employee_share
    )

    # 介護保険料と子ども・子育て支援金は健康保険の、拠出金は厚生年金の標準賞与額に掛かる（Issue #65）。
    care = system.long_term_care if conditions.has_long_term_care_insurance else None
    care_premiums = _shared_bonus_premium(health_base, care.total_rate, care.employee_share) if care else (0, 0)
    support = system.child_care_support
    support_premiums = (
        _shared_bonus_premium(health_base, support.total_rate, support.employee_share) if support else (0, 0)
    )

    return _BonusPremiums(
        health=health,
        pension=pension,
        employment=employment,
        long_term_care=care_premiums[0],
        child_care_support=support_premiums[0],
        employer_health=employer_health,
        employer_pension=employer_pension,
        employer_employment=employer_employment,
        employer_child_care_contribution=calculate_bonus_premium(pension_base, system.child_care_contribution.rate),
        employer_long_term_care=care_premiums[1],
        employer_child_care_support=support_premiums[1],
    )


def _special_bonus(
    system: YearSystem, bonuses: Sequence[int], employment: int, employer_employment: int
) -> _BonusPremiums:
    """特別保険料（〜2002 年）の賞与分。健康保険・厚生年金だけに千分の十が掛かる。

    介護保険料と拠出金は賦課標準が標準報酬月額のみで賞与に乗らない（Issue #65）。
    健康保険は本人の率が事業主と違う（本人分の 5 分の 2 が免除され国庫が補助する）ため、
    差し引きではなくそれぞれの率で計算する。
    """
    if system.health_special_bonus is None or system.pension_special_bonus is None:
        raise ValueError(f"{system.year} 年の特別保険料が未収録である")
    base = special_bonus_amounts(bonuses)
    return _BonusPremiums(
        health=calculate_bonus_premium(base, system.health_special_bonus.employee_rate),
        pension=calculate_bonus_premium(base, system.pension_special_bonus.employee_rate),
        employment=employment,
        employer_health=calculate_bonus_premium(base, system.health_special_bonus.employer_rate),
        employer_pension=calculate_bonus_premium(base, system.pension_special_bonus.employer_rate),
        employer_employment=employer_employment,
    )


def _calculate_bonus_premiums(system: YearSystem, conditions: Conditions, bonuses: Sequence[int]) -> _BonusPremiums:
    """賞与に係る保険料を制度ごとに求める。

    **2003 年 4 月の総報酬制で賦課の仕組みが入れ替わる。**どちらの期間かは `YearSystem` に
    標準賞与額の上限と特別保険料のどちらが入っているかで決まる（両方入ることはない）。

    雇用保険だけは賦課標準が賃金総額なので、期間によらず賞与額そのものに料率が掛かる
    （標準賞与額ではないため切り捨ても上限もない）。労災保険は年収全体に掛かるため
    ここには現れない（賞与は年収に含まれている）。
    """
    if not bonuses:
        return _BonusPremiums()

    employment = calculate_bonus_premium(bonuses, system.employment_insurance.employee_rate)
    employer_employment = calculate_bonus_premium(bonuses, system.employment_insurance.employer_rate)

    if system.health_bonus_limit or system.pension_bonus_limit:
        return _total_remuneration_bonus(system, conditions, bonuses, employment, employer_employment)
    if system.health_special_bonus or system.pension_special_bonus:
        return _special_bonus(system, bonuses, employment, employer_employment)
    raise ValueError(f"{system.year} 年は賞与の制度データが未収録である")


def calculate_burden(
    system: YearSystem,
    annual_income: int,
    conditions: Conditions = DEFAULT_CONDITIONS,
    bonuses: Sequence[int] = (),
) -> BurdenRow:
    """ある年・ある年収の負担内訳を計算する。

    `conditions` は既定で `DEFAULT_CONDITIONS`（Issue #1 の固定条件）。生成データセットは
    この既定値で作るため、**介護保険料の列は常に 0 になる**。40 歳以上を計算したい場合は
    `has_long_term_care_insurance=True` の `Conditions` を渡す（`docs/assumptions.md`）。

    `bonuses` は**賞与額の並び**で、1 要素が「同じ月に受けた賞与の合計」にあたる。
    `annual_income` は賞与を含む年収なので、月給は残りを 12 で割って求める。上限が支給月ごとに
    効く制度があるため、総額ではなく並びで受け取る（`docs/bonus-calculation.md`）。
    **既定は空**で、そのとき計算経路は賞与を入れる前とまったく同じになる（生成データセットは
    賞与なしの固定条件のため `burden_table.csv` は変わらない）。
    """
    if annual_income <= 0:
        raise ValueError(f"年収は正の値でなければならない: {annual_income}")
    if any(bonus <= 0 for bonus in bonuses):
        raise ValueError(f"賞与額は正の値でなければならない: {tuple(bonuses)}")

    bonus_total = sum(bonuses)
    if bonus_total >= annual_income:
        raise ValueError(f"賞与の合計 {bonus_total:,} 円が年収 {annual_income:,} 円以上である")

    monthly_income = (annual_income - bonus_total) // MONTHS_PER_YEAR
    bonus = _calculate_bonus_premiums(system, conditions, bonuses)

    standard_health = find_standard_remuneration(system.health_grades, monthly_income)
    standard_pension = find_standard_remuneration(system.pension_grades, monthly_income)

    health = calculate_health_insurance(system.health_insurance, standard_health) + bonus.health
    pension = calculate_pension_insurance(system.pension, standard_pension) + bonus.pension
    employment = calculate_employment_insurance(system.employment_insurance, monthly_income) + bonus.employment
    # 介護保険（第 2 号被保険者・40〜64 歳）も健康保険料への上乗せ。
    # 2000 年 4 月の制度創設より前は行がないので、条件が真でも 0 になる。
    care = (
        calculate_long_term_care(system.long_term_care, standard_health)
        if conditions.has_long_term_care_insurance and system.long_term_care
        else 0
    ) + bonus.long_term_care
    # 子ども・子育て支援金は医療保険料への上乗せなので健康保険の標準報酬月額に掛かる。
    # 2026 年 4 月開始で、それ以前の年は行がない。
    support = (
        calculate_child_care_support(system.child_care_support, standard_health) if system.child_care_support else 0
    ) + bonus.child_care_support
    social_insurance_total = health + pension + employment + care + support

    # 事業主負担。本人の手取りには影響しないが「会社が支払う総額」を出すために計算する。
    # 労災保険と拠出金は事業主が全額を負担するため、本人負担側に対応する項目がない。
    employer_health = (
        calculate_health_insurance_employer(system.health_insurance, standard_health) + bonus.employer_health
    )
    employer_pension = calculate_pension_insurance_employer(system.pension, standard_pension) + bonus.employer_pension
    employer_employment = (
        calculate_employment_insurance_employer(system.employment_insurance, monthly_income) + bonus.employer_employment
    )
    # 労災保険は賃金総額に掛かるため、賞与は年収に含まれた形ですでに算入されている。
    employer_accident = calculate_workers_accident_insurance(system.workers_accident, annual_income)
    employer_child_care = (
        calculate_child_care_contribution(system.child_care_contribution, standard_pension)
        + bonus.employer_child_care_contribution
    )
    employer_care = (
        calculate_long_term_care_employer(system.long_term_care, standard_health)
        if conditions.has_long_term_care_insurance and system.long_term_care
        else 0
    ) + bonus.employer_long_term_care
    employer_support = (
        calculate_child_care_support_employer(system.child_care_support, standard_health)
        if system.child_care_support
        else 0
    ) + bonus.employer_child_care_support
    employer_total = (
        employer_health
        + employer_pension
        + employer_employment
        + employer_accident
        + employer_child_care
        + employer_care
        + employer_support
    )
    total_labor_cost = annual_income + employer_total

    salary_deduction = calculate_salary_income_deduction(system.salary_deduction, annual_income)

    # 本条件では給与所得のみのため、合計所得金額 = 給与収入 - 給与所得控除。
    total_income = annual_income - salary_deduction
    basic_deduction = find_basic_deduction(system.basic_deduction, total_income)

    taxable_for_income_tax = calculate_taxable_income(
        annual_income, salary_deduction, social_insurance_total, basic_deduction.income_tax
    )
    income_tax = calculate_income_tax(
        system.income_tax_brackets,
        taxable_for_income_tax,
        surtaxes=system.special_income_tax,
        reduction=system.income_tax_reduction,
    )

    taxable_for_resident_tax = calculate_taxable_income(
        annual_income, salary_deduction, social_insurance_total, basic_deduction.resident_tax
    )
    resident_tax = calculate_resident_tax(
        system.resident_tax_brackets,
        system.resident_tax_per_capita,
        system.resident_tax_adjustments,
        system.resident_tax_exemption,
        total_income,
        taxable_for_resident_tax,
        reduction=system.resident_tax_reduction,
    )

    tax_total = income_tax + resident_tax
    total_burden = social_insurance_total + tax_total
    take_home = annual_income - total_burden

    return BurdenRow(
        year=system.year,
        annual_income=annual_income,
        monthly_income=monthly_income,
        health_insurance=health,
        pension_insurance=pension,
        employment_insurance=employment,
        long_term_care_insurance=care,
        child_care_support=support,
        income_tax=income_tax,
        resident_tax=resident_tax,
        social_insurance_total=social_insurance_total,
        tax_total=tax_total,
        total_burden=total_burden,
        take_home=take_home,
        effective_burden_rate=round(total_burden / annual_income, _RATE_DIGITS),
        take_home_rate=round(take_home / annual_income, _RATE_DIGITS),
        employer_health_insurance=employer_health,
        employer_pension_insurance=employer_pension,
        employer_employment_insurance=employer_employment,
        employer_workers_accident=employer_accident,
        employer_child_care_contribution=employer_child_care,
        employer_long_term_care=employer_care,
        employer_child_care_support=employer_support,
        employer_total=employer_total,
        total_labor_cost=total_labor_cost,
        take_home_rate_of_labor_cost=round(take_home / total_labor_cost, _RATE_DIGITS),
        standard_remuneration_health=standard_health,
        standard_remuneration_pension=standard_pension,
        salary_income_deduction=salary_deduction,
        taxable_income_for_income_tax=taxable_for_income_tax,
        taxable_income_for_resident_tax=taxable_for_resident_tax,
    )
