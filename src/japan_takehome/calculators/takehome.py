"""1 人分の負担額を組み立てる（社会保険 → 所得税 → 住民税 → 手取り）。

`YearSystem`・年収・条件・賞与額の並びを入力に取り、`BurdenRow` を返す純粋関数。年による分岐を
持たず、年ごとの差はすべて `YearSystem`（= `data/raw`）側にある。賞与に係る保険料の組み立ては
`bonus.py` に分けてある。
"""

from collections.abc import Sequence

from japan_takehome.calculators.bonus import calculate_bonus_premiums
from japan_takehome.calculators.income_tax import (
    calculate_income_tax,
    calculate_salary_income_deduction,
    calculate_taxable_income,
    find_basic_deduction,
)
from japan_takehome.calculators.resident_tax import calculate_breakdown as calculate_resident_tax_breakdown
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

    # ジェネレータを渡されると検証で使い切ってしまい、以降が「賞与なし」として静かに通る。
    # 2 回以上走査するので先にタプルへ寄せる。
    bonuses = tuple(bonuses)
    for index, bonus in enumerate(bonuses):
        # float を通すと Decimal の厳密さが崩れるため、型もここで弾く（`docs/reimplementation.md`）。
        # bool は int の派生なので先に除かないと True が「1 円の賞与」として通ってしまう。
        if isinstance(bonus, bool) or not isinstance(bonus, int) or bonus <= 0:
            raise ValueError(f"賞与額は正の整数でなければならない: {index + 1} 件目が {bonus!r}")

    bonus_total = sum(bonuses)
    if bonus_total >= annual_income:
        raise ValueError(f"賞与の合計 {bonus_total:,} 円が年収 {annual_income:,} 円以上である")

    monthly_income = (annual_income - bonus_total) // MONTHS_PER_YEAR
    if monthly_income <= 0:
        # 標準報酬月額が最低等級に張り付き、実態と無関係な月額保険料が 12 か月分乗ってしまう。
        raise ValueError(f"賞与を除いた年収 {annual_income - bonus_total:,} 円では月給が 1 円未満になる")

    bonus_premiums = calculate_bonus_premiums(system, conditions, bonuses)

    standard_health = find_standard_remuneration(system.health_grades, monthly_income)
    standard_pension = find_standard_remuneration(system.pension_grades, monthly_income)

    health = calculate_health_insurance(system.health_insurance, standard_health) + bonus_premiums.health
    pension = calculate_pension_insurance(system.pension, standard_pension) + bonus_premiums.pension
    employment = calculate_employment_insurance(system.employment_insurance, monthly_income) + bonus_premiums.employment
    # 介護保険（第 2 号被保険者・40〜64 歳）も健康保険料への上乗せ。
    # 2000 年 4 月の制度創設より前は行がないので、条件が真でも 0 になる。
    care = (
        calculate_long_term_care(system.long_term_care, standard_health)
        if conditions.has_long_term_care_insurance and system.long_term_care
        else 0
    ) + bonus_premiums.long_term_care
    # 子ども・子育て支援金は医療保険料への上乗せなので健康保険の標準報酬月額に掛かる。
    # 2026 年 4 月開始で、それ以前の年は行がない。
    support = (
        calculate_child_care_support(system.child_care_support, standard_health) if system.child_care_support else 0
    ) + bonus_premiums.child_care_support
    social_insurance_total = health + pension + employment + care + support

    # 事業主負担。本人の手取りには影響しないが「会社が支払う総額」を出すために計算する。
    # 労災保険と拠出金は事業主が全額を負担するため、本人負担側に対応する項目がない。
    employer_health = (
        calculate_health_insurance_employer(system.health_insurance, standard_health) + bonus_premiums.employer_health
    )
    employer_pension = (
        calculate_pension_insurance_employer(system.pension, standard_pension) + bonus_premiums.employer_pension
    )
    employer_employment = (
        calculate_employment_insurance_employer(system.employment_insurance, monthly_income)
        + bonus_premiums.employer_employment
    )
    # 労災保険は賃金総額に掛かるため、賞与は年収に含まれた形ですでに算入されている。
    employer_accident = calculate_workers_accident_insurance(system.workers_accident, annual_income)
    employer_child_care = (
        calculate_child_care_contribution(system.child_care_contribution, standard_pension)
        + bonus_premiums.employer_child_care_contribution
    )
    employer_care = (
        calculate_long_term_care_employer(system.long_term_care, standard_health)
        if conditions.has_long_term_care_insurance and system.long_term_care
        else 0
    ) + bonus_premiums.employer_long_term_care
    employer_support = (
        calculate_child_care_support_employer(system.child_care_support, standard_health)
        if system.child_care_support
        else 0
    ) + bonus_premiums.employer_child_care_support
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

    # 内訳は表示のためだけに出す。**合計は上の `resident_tax` のまま**で、ここでは足さない。
    resident_breakdown = calculate_resident_tax_breakdown(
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
        resident_tax_prefectural=None if resident_breakdown is None else resident_breakdown.prefectural,
        resident_tax_municipal=None if resident_breakdown is None else resident_breakdown.municipal,
        resident_tax_forest_environment=(None if resident_breakdown is None else resident_breakdown.forest_environment),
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
        basic_deduction_income_tax=basic_deduction.income_tax,
        basic_deduction_resident_tax=basic_deduction.resident_tax,
    )
