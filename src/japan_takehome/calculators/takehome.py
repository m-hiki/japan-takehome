"""1 人分の負担額を組み立てる（社会保険 → 所得税 → 住民税 → 手取り）。

`YearSystem` と年収だけを入力に取り、`BurdenRow` を返す純粋関数。年による分岐を持たず、
年ごとの差はすべて `YearSystem`（= `data/raw`）側にある。
"""

from japan_takehome.calculators.income_tax import (
    calculate_income_tax,
    calculate_salary_income_deduction,
    calculate_taxable_income,
    find_basic_deduction,
)
from japan_takehome.calculators.resident_tax import calculate_resident_tax
from japan_takehome.calculators.social_insurance import (
    MONTHS_PER_YEAR,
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
)
from japan_takehome.models.conditions import DEFAULT_CONDITIONS, Conditions
from japan_takehome.models.result import BurdenRow
from japan_takehome.models.system import YearSystem

_RATE_DIGITS = 6
"""率の出力桁数。丸めておかないと環境差が CSV の差分として現れうる。"""


def calculate_burden(system: YearSystem, annual_income: int, conditions: Conditions = DEFAULT_CONDITIONS) -> BurdenRow:
    """ある年・ある年収の負担内訳を計算する。

    `conditions` は既定で `DEFAULT_CONDITIONS`（Issue #1 の固定条件）。生成データセットは
    この既定値で作るため、**介護保険料の列は常に 0 になる**。40 歳以上を計算したい場合は
    `has_long_term_care_insurance=True` の `Conditions` を渡す（`docs/assumptions.md`）。
    """
    if annual_income <= 0:
        raise ValueError(f"年収は正の値でなければならない: {annual_income}")

    monthly_income = annual_income // MONTHS_PER_YEAR

    standard_health = find_standard_remuneration(system.health_grades, monthly_income)
    standard_pension = find_standard_remuneration(system.pension_grades, monthly_income)

    health = calculate_health_insurance(system.health_insurance, standard_health)
    pension = calculate_pension_insurance(system.pension, standard_pension)
    employment = calculate_employment_insurance(system.employment_insurance, monthly_income)
    # 介護保険（第 2 号被保険者・40〜64 歳）も健康保険料への上乗せ。
    # 2000 年 4 月の制度創設より前は行がないので、条件が真でも 0 になる。
    care = (
        calculate_long_term_care(system.long_term_care, standard_health)
        if conditions.has_long_term_care_insurance and system.long_term_care
        else 0
    )
    # 子ども・子育て支援金は医療保険料への上乗せなので健康保険の標準報酬月額に掛かる。
    # 2026 年 4 月開始で、それ以前の年は行がない。
    support = (
        calculate_child_care_support(system.child_care_support, standard_health) if system.child_care_support else 0
    )
    social_insurance_total = health + pension + employment + care + support

    # 事業主負担。本人の手取りには影響しないが「会社が支払う総額」を出すために計算する。
    # 労災保険と拠出金は事業主が全額を負担するため、本人負担側に対応する項目がない。
    employer_health = calculate_health_insurance_employer(system.health_insurance, standard_health)
    employer_pension = calculate_pension_insurance_employer(system.pension, standard_pension)
    employer_employment = calculate_employment_insurance_employer(system.employment_insurance, monthly_income)
    employer_accident = calculate_workers_accident_insurance(system.workers_accident, annual_income)
    employer_child_care = calculate_child_care_contribution(system.child_care_contribution, standard_pension)
    employer_care = (
        calculate_long_term_care_employer(system.long_term_care, standard_health)
        if conditions.has_long_term_care_insurance and system.long_term_care
        else 0
    )
    employer_support = (
        calculate_child_care_support_employer(system.child_care_support, standard_health)
        if system.child_care_support
        else 0
    )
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
        special_tax=system.special_income_tax,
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
