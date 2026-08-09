"""社会保険料の計算（年度非依存の純粋関数）。

健康保険・厚生年金は「標準報酬月額 × 保険料率 × 負担割合」、雇用保険は「賃金 × 料率」。
制度パラメータはすべて引数で受け取り、`data/raw` の存在を知らない。

## 被保険者負担と事業主負担

健康保険・厚生年金は**労使合計の料率**と被保険者の負担割合を持つ。事業主負担は
「労使合計 − 被保険者負担」で求める。負担割合から独立に計算すると、月ごとの丸めで
両者の合計が労使合計と 1 円ずれうるため（`docs/assumptions.md`）。

雇用保険は**労使で料率そのものが違う**（雇用保険二事業の分は事業主のみが負担する）ので、
それぞれの料率をそのまま使う。差し引きでは求められない。

労災保険と拠出金（児童手当拠出金／子ども・子育て拠出金）は事業主が全額を負担する。
介護保険（40〜64 歳）と子ども・子育て支援金は労使折半で、本人負担が発生する。
"""

from collections.abc import Sequence
from decimal import Decimal

from japan_takehome.calculators.rounding import floor_to, yen_half_up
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

MONTHS_PER_YEAR = 12

STANDARD_BONUS_UNIT = 1_000
"""標準賞与額の端数処理（健保法 45 条・厚年法 24 条の 4）。1,000 円未満を切り捨てる。"""

SPECIAL_BONUS_UNIT = 100
"""特別保険料の賦課標準の端数処理（健保法旧附則 3 条 2 項・厚年法旧 89 条の 2 第 3 項）。

**2003 年を境に単位が変わる。**総報酬制より前は 100 円未満の切り捨てだった。
"""


def find_standard_remuneration(grades: Sequence[RemunerationGrade], monthly_income: int) -> int:
    """報酬月額から標準報酬月額を引く。

    等級表は下限・上限で区切られており、上下限が `None` の等級が下端・上端を受け持つ。
    """
    if not grades:
        raise ValueError("標準報酬月額表が空である")
    for grade in sorted(grades, key=lambda g: g.grade):
        lower_ok = grade.lower_bound is None or monthly_income >= grade.lower_bound
        upper_ok = grade.upper_bound is None or monthly_income < grade.upper_bound
        if lower_ok and upper_ok:
            return grade.standard_amount
    raise ValueError(f"報酬月額 {monthly_income:,} 円に対応する等級が見つからない")


def _annual_premium(base: int, rate: Decimal) -> int:
    """月額を丸めてから 12 か月分にする。年額を丸めるのではない点が結果に効く。"""
    return yen_half_up(Decimal(base) * rate) * MONTHS_PER_YEAR


def standard_bonus_amounts(bonuses: Sequence[int], limit: StandardBonusLimit) -> tuple[int, ...]:
    """賞与額の並びを標準賞与額の並びにする（2003 年〜）。

    1,000 円未満を切り捨ててから上限を当てる。上限の当たり方が 2 通りあり、
    **同じ賞与総額でも払い方で結果が変わる**。

    - `monthly`: 支給ごとに頭打ちにする。450 万円を 1 回で受けると厚生年金は 150 万円までだが、
      225 万円ずつ 2 回に分ければ合計 300 万円が賦課対象になる
    - `annual`: 支給順に累積し、年度の上限を超えた分を切り落とす。総額が同じなら払い方によらない

    引数の 1 要素は「1 回の支給」ではなく**同じ月に受けた賞与の合計**（`docs/bonus-calculation.md`）。
    各要素は正の整数であること（`calculate_burden` が検証する）。
    """
    amounts: list[int] = []
    accumulated = 0  # 年度累計の上限を使った分。`monthly` では使わない。
    for bonus in bonuses:
        amount = floor_to(bonus, STANDARD_BONUS_UNIT)
        if limit.limit_type == "monthly":
            amount = min(amount, limit.limit)
        else:
            amount = min(amount, max(limit.limit - accumulated, 0))
            accumulated += amount
        amounts.append(amount)
    return tuple(amounts)


def special_bonus_amounts(bonuses: Sequence[int]) -> tuple[int, ...]:
    """賞与額の並びを特別保険料の賦課標準にする（〜2002 年）。

    **切り捨ての単位が標準賞与額と違う**（100 円未満）。上限はない。
    """
    return tuple(floor_to(bonus, SPECIAL_BONUS_UNIT) for bonus in bonuses)


def calculate_bonus_premium(amounts: Sequence[int], rate: Decimal) -> int:
    """賞与に係る保険料（年額）。

    賦課標準の並びと率だけで決まるため、健康保険・厚生年金・介護保険・子ども・子育て支援金・
    拠出金・特別保険料のすべてがこの関数を共有する。**支給ごとに丸めてから合算する**のは、
    実務が賞与 1 回ごとに保険料を計算するため（月額分を月ごとに丸めるのと同じ考え方）。
    """
    return sum(yen_half_up(Decimal(amount) * rate) for amount in amounts)


def calculate_health_insurance(rate: HealthInsuranceRate, standard_remuneration: int) -> int:
    """健康保険料（被保険者負担・年額）。"""
    return _annual_premium(standard_remuneration, rate.total_rate * rate.employee_share)


def calculate_health_insurance_total(rate: HealthInsuranceRate, standard_remuneration: int) -> int:
    """健康保険料（労使合計・年額）。"""
    return _annual_premium(standard_remuneration, rate.total_rate)


def calculate_health_insurance_employer(rate: HealthInsuranceRate, standard_remuneration: int) -> int:
    """健康保険料（事業主負担・年額）。"""
    return calculate_health_insurance_total(rate, standard_remuneration) - calculate_health_insurance(
        rate, standard_remuneration
    )


def calculate_pension_insurance(rate: PensionRate, standard_remuneration: int) -> int:
    """厚生年金保険料（被保険者負担・年額）。"""
    return _annual_premium(standard_remuneration, rate.total_rate * rate.employee_share)


def calculate_pension_insurance_total(rate: PensionRate, standard_remuneration: int) -> int:
    """厚生年金保険料（労使合計・年額）。"""
    return _annual_premium(standard_remuneration, rate.total_rate)


def calculate_pension_insurance_employer(rate: PensionRate, standard_remuneration: int) -> int:
    """厚生年金保険料（事業主負担・年額）。"""
    return calculate_pension_insurance_total(rate, standard_remuneration) - calculate_pension_insurance(
        rate, standard_remuneration
    )


def calculate_employment_insurance(rate: EmploymentInsuranceRate, monthly_income: int) -> int:
    """雇用保険料（労働者負担・年額）。

    標準報酬月額ではなく実際の賃金に料率を掛ける点が健康保険・厚生年金と異なる。
    """
    return _annual_premium(monthly_income, rate.employee_rate)


def calculate_employment_insurance_employer(rate: EmploymentInsuranceRate, monthly_income: int) -> int:
    """雇用保険料（事業主負担・年額）。

    労働者負担との差が雇用保険二事業（雇用安定事業・能力開発事業）の分で、事業主のみが負担する。
    折半ではないため労使合計から引く形では求められない。
    """
    return _annual_premium(monthly_income, rate.employer_rate)


def calculate_workers_accident_insurance(rate: WorkersAccidentRate, annual_income: int) -> int:
    """労災保険料（事業主が全額負担・年額）。

    健康保険・厚生年金と違い**賃金総額**（本データセットでは年収）に料率を掛ける。
    月ごとの天引きがなく年度単位で納める制度なので、月額で丸めず年額で丸める。
    """
    return yen_half_up(Decimal(annual_income) * rate.rate)


def calculate_child_care_contribution(rate: ChildCareContributionRate, standard_remuneration: int) -> int:
    """児童手当拠出金／子ども・子育て拠出金（事業主が全額負担・年額）。

    厚生年金保険料と併せて徴収されるため、賦課標準は**厚生年金の標準報酬月額**。
    月額で丸めてから 12 か月分にする点も厚生年金と同じ。
    """
    return _annual_premium(standard_remuneration, rate.rate)


def calculate_child_care_support(rate: ChildCareSupportLevy, standard_remuneration: int) -> int:
    """子ども・子育て支援金（被保険者負担・年額）。

    医療保険料に上乗せして徴収されるため、賦課標準は**健康保険の標準報酬月額**
    （厚生年金ではない）。労使折半なので本人負担が発生する。
    """
    return _annual_premium(standard_remuneration, rate.total_rate * rate.employee_share)


def calculate_child_care_support_total(rate: ChildCareSupportLevy, standard_remuneration: int) -> int:
    """子ども・子育て支援金（労使合計・年額）。"""
    return _annual_premium(standard_remuneration, rate.total_rate)


def calculate_child_care_support_employer(rate: ChildCareSupportLevy, standard_remuneration: int) -> int:
    """子ども・子育て支援金（事業主負担・年額）。健康保険と同じく差し引きで求める。"""
    return calculate_child_care_support_total(rate, standard_remuneration) - calculate_child_care_support(
        rate, standard_remuneration
    )


def calculate_long_term_care(rate: LongTermCareRate, standard_remuneration: int) -> int:
    """介護保険料（被保険者負担・年額）。

    健康保険料に上乗せして徴収されるため、賦課標準は**健康保険の標準報酬月額**。
    """
    return _annual_premium(standard_remuneration, rate.total_rate * rate.employee_share)


def calculate_long_term_care_total(rate: LongTermCareRate, standard_remuneration: int) -> int:
    """介護保険料（労使合計・年額）。"""
    return _annual_premium(standard_remuneration, rate.total_rate)


def calculate_long_term_care_employer(rate: LongTermCareRate, standard_remuneration: int) -> int:
    """介護保険料（事業主負担・年額）。健康保険と同じく差し引きで求める。"""
    return calculate_long_term_care_total(rate, standard_remuneration) - calculate_long_term_care(
        rate, standard_remuneration
    )
