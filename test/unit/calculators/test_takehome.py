"""手取り計算の統合的なユニットテスト。

`data/raw` の実データを使い、既知年の手計算値と突き合わせる（再現性の担保）。
手計算の内訳は `docs/formulas.md` の検算例に対応する。
"""

from decimal import Decimal

import pytest

from japan_takehome.calculators.brackets import find_by_upper_bound
from japan_takehome.calculators.income_tax import find_basic_deduction
from japan_takehome.calculators.takehome import calculate_burden
from japan_takehome.loaders.raw import SystemData
from japan_takehome.models.conditions import DEFAULT_CONDITIONS, TARGET_INCOMES


class TestKnownValues:
    def test_平成19年_年収500万円(self, system_data: SystemData) -> None:
        row = calculate_burden(system_data.for_year(2007), 5_000_000)

        assert row.monthly_income == 416_666
        assert row.standard_remuneration_health == 410_000
        assert row.standard_remuneration_pension == 410_000
        assert row.health_insurance == 201_720  # 410,000 × 8.2% ÷ 2 × 12
        assert row.pension_insurance == 360_192  # 410,000 × 14.642% ÷ 2 × 12
        assert row.employment_insurance == 30_000  # 416,666 × 0.6% × 12
        assert row.salary_income_deduction == 1_540_000  # 500 万 × 20% + 54 万
        assert row.taxable_income_for_income_tax == 2_488_000
        assert row.income_tax == 151_300  # 復興特別所得税なし
        assert row.taxable_income_for_resident_tax == 2_538_000
        assert row.resident_tax == 255_300  # 所得割 251,300 + 均等割 4,000
        assert row.total_burden == 998_512
        assert row.take_home == 4_001_488

    def test_令和7年_年収500万円(self, system_data: SystemData) -> None:
        row = calculate_burden(system_data.for_year(2025), 5_000_000)

        assert row.health_insurance == 243_792  # 410,000 × 9.91% ÷ 2 × 12
        assert row.pension_insurance == 450_180  # 410,000 × 18.3% ÷ 2 × 12
        assert row.employment_insurance == 27_504  # 416,666 × 0.55% × 12
        assert row.salary_income_deduction == 1_440_000  # 500 万 × 20% + 44 万
        assert row.income_tax == 120_700  # 復興特別所得税を含む
        assert row.resident_tax == 243_300
        assert row.take_home == 3_914_524

    def test_令和7年_年収2000万円は標準報酬月額の上限で頭打ちになる(self, system_data: SystemData) -> None:
        row = calculate_burden(system_data.for_year(2025), 20_000_000)

        assert row.standard_remuneration_health == 1_390_000  # 健康保険の 50 等級
        assert row.standard_remuneration_pension == 650_000  # 厚生年金の 32 等級
        assert row.salary_income_deduction == 1_950_000  # 上限 195 万円


class TestInvariants:
    @pytest.mark.parametrize("income", TARGET_INCOMES)
    def test_内訳の合計が総負担額と一致する(self, system_data: SystemData, income: int) -> None:
        row = calculate_burden(system_data.for_year(2025), income)

        assert row.social_insurance_total == row.health_insurance + row.pension_insurance + row.employment_insurance
        assert row.tax_total == row.income_tax + row.resident_tax
        assert row.total_burden == row.social_insurance_total + row.tax_total
        assert row.take_home == row.annual_income - row.total_burden

    @pytest.mark.parametrize("income", TARGET_INCOMES)
    def test_負担率と手取り率の合計が1になる(self, system_data: SystemData, income: int) -> None:
        row = calculate_burden(system_data.for_year(2025), income)

        assert row.effective_burden_rate + row.take_home_rate == pytest.approx(1.0)
        assert 0 < row.effective_burden_rate < 1

    def test_年収200万円以上では年収が高いほど実効負担率が上がる(self, system_data: SystemData) -> None:
        # 200 万円未満は標準報酬月額の刻みで単調にならない（下のテストを参照）。
        for year in system_data.available_years:
            system = system_data.for_year(year)
            rates = [
                calculate_burden(system, income).effective_burden_rate
                for income in TARGET_INCOMES
                if income >= 2_000_000
            ]
            assert rates == sorted(rates), f"{year} 年で実効負担率が単調増加していない"

    def test_低所得帯は標準報酬月額の刻みで負担率が逆転する(self, system_data: SystemData) -> None:
        # 年収 100 万円は月収 83,333 円だが標準報酬月額は 88,000 円に切り上がるため、
        # 実収入より高い基準で保険料がかかる。年収 120 万円（月収 100,000 円 → 標準報酬
        # 98,000 円）は逆に低い基準になるので、負担率が下がる。
        # 制度の刻みから生じる実在の現象であり、計算の誤りではない。
        for year in system_data.available_years:
            system = system_data.for_year(year)
            low = calculate_burden(system, 1_000_000)
            higher = calculate_burden(system, 1_200_000)

            assert low.standard_remuneration_health > low.monthly_income
            assert higher.standard_remuneration_health < higher.monthly_income
            assert higher.effective_burden_rate < low.effective_burden_rate, f"{year} 年で逆転していない"

    def test_年収が0以下ならエラー(self, system_data: SystemData) -> None:
        with pytest.raises(ValueError, match="年収は正の値"):
            calculate_burden(system_data.for_year(2025), 0)


class TestReductionEffect:
    """減税措置が手取りに現れることを、実データを通して確認する。

    所得税と住民税で適用年が 1 年ずれるため、片方だけが減税される年がある。
    ずれを取り違えるとここが壊れる。
    """

    INCOME = 5_000_000

    def _tax(self, system_data: SystemData, year: int) -> tuple[int, int]:
        row = calculate_burden(system_data.for_year(year), self.INCOME)
        return row.income_tax, row.resident_tax

    def test_1996年は住民税だけ特別減税がなくなる(self, system_data: SystemData) -> None:
        # 所得税は平成8年分も特別減税を継続。住民税は平成9年度分が対象外になるため
        # 上限 2 万円ぶんそのまま増える（速算表も均等割も 1995 年と同じ）。
        income_1995, resident_1995 = self._tax(system_data, 1995)
        income_1996, resident_1996 = self._tax(system_data, 1996)

        assert income_1996 == income_1995
        assert resident_1996 - resident_1995 == 20_000

    def test_1997年は所得税だけ特別減税がなくなる(self, system_data: SystemData) -> None:
        # 所得税は平成9年分で打切り。住民税は平成10年度分の定額 17,000 円が効く。
        income_1996, resident_1996 = self._tax(system_data, 1996)
        income_1997, resident_1997 = self._tax(system_data, 1997)

        assert income_1997 > income_1996
        assert resident_1996 - resident_1997 == 19_100  # 17,000 円 + 社会保険料控除の増分

    def test_2024年の定額減税は復興特別所得税にも波及する(self, system_data: SystemData) -> None:
        # 3 万円を算出税額から引くため、復興特別所得税もその 2.1% ぶん減る。
        #   減税なし: 137,900 + 2,895 = 140,795 → 140,700（100 円未満切捨て）
        #   減税あり: 107,900 + 2,265 = 110,165 → 110,100
        # 復興特別所得税の減少は 630 円だが、切捨てで端数（95 円と 65 円）の差 30 円が吸われるため
        # 年税額の差は 30,000 + 630 - 30 = 30,600 円になる。
        row = calculate_burden(system_data.for_year(2024), self.INCOME)
        no_reduction = system_data.for_year(2024).model_copy(update={"income_tax_reduction": None})

        assert calculate_burden(no_reduction, self.INCOME).income_tax == 140_700
        assert row.income_tax == 110_100
        assert calculate_burden(no_reduction, self.INCOME).income_tax - row.income_tax == 30_600

    def test_2023年は住民税だけ定額減税が効く(self, system_data: SystemData) -> None:
        # 令和6年度分個人住民税は令和5年（2023 年）の所得にかかる。
        system = system_data.for_year(2023)

        assert system.resident_tax_reduction is not None
        assert system.income_tax_reduction is None

    def test_減税がない年は制度データにも行がない(self, system_data: SystemData) -> None:
        for year in (2007, 2013, 2020, 2025):
            system = system_data.for_year(year)
            assert system.income_tax_reduction is None
            assert system.resident_tax_reduction is None


class TestEmployerBurden:
    """事業主負担と総人件費（Issue #12）。

    本人の手取りには影響しないため、既存の列が動かないことも確かめる。
    """

    def test_令和7年_年収500万円の内訳(self, system_data: SystemData) -> None:
        row = calculate_burden(system_data.for_year(2025), 5_000_000)

        assert row.employer_health_insurance == 243_780  # 労使合計 487,572 - 本人 243,792
        assert row.employer_pension_insurance == 450_180
        assert row.employer_employment_insurance == 45_000  # 416,666 × 9/1000 × 12
        assert row.employer_workers_accident == 15_000  # 5,000,000 × 3/1000
        assert row.employer_child_care_contribution == 17_712  # 410,000 × 3.6/1000 × 12
        assert row.employer_total == 771_672
        assert row.total_labor_cost == 5_771_672

    def test_総人件費は年収と事業主負担の合計(self, system_data: SystemData) -> None:
        for year in system_data.available_years:
            system = system_data.for_year(year)
            for income in (2_000_000, 5_000_000, 20_000_000):
                row = calculate_burden(system, income)
                parts = (
                    row.employer_health_insurance
                    + row.employer_pension_insurance
                    + row.employer_employment_insurance
                    + row.employer_workers_accident
                    + row.employer_child_care_contribution
                    + row.employer_child_care_support
                )

                assert parts == row.employer_total, f"{year} 年・年収 {income:,} 円の内訳が合計と合わない"
                assert row.total_labor_cost == income + row.employer_total

    def test_社会保険合計は内訳の和と一致する(self, system_data: SystemData) -> None:
        # 子ども・子育て支援金（2026 年〜）を足し忘れると総負担額がずれる。
        for year in system_data.available_years:
            system = system_data.for_year(year)
            for income in (2_000_000, 5_000_000, 20_000_000):
                row = calculate_burden(system, income)
                parts = row.health_insurance + row.pension_insurance + row.employment_insurance + row.child_care_support

                assert parts == row.social_insurance_total, f"{year} 年・年収 {income:,} 円の内訳が合計と合わない"

    def test_総人件費に対する手取り率は年収に対する手取り率より低い(self, system_data: SystemData) -> None:
        # 分母が大きくなるぶん必ず下がる。事業主負担が 0 の年はないので等号にはならない。
        for year in system_data.available_years:
            row = calculate_burden(system_data.for_year(year), 5_000_000)

            assert row.take_home_rate_of_labor_cost < row.take_home_rate, f"{year} 年で逆転している"

    def test_事業主負担は本人の手取りに影響しない(self, system_data: SystemData) -> None:
        # 労災保険料率を 10 倍にしても手取りは変わらないこと（社会保険料控除にも入らない）。
        system = system_data.for_year(2025)
        inflated = system.model_copy(
            update={
                "workers_accident": system.workers_accident.model_copy(
                    update={"rate": system.workers_accident.rate * 10}
                )
            }
        )

        assert calculate_burden(inflated, 5_000_000).take_home == calculate_burden(system, 5_000_000).take_home


class TestConditions:
    """`Conditions` を計算へ接続した最初のケース（#29）。

    生成データセットは `DEFAULT_CONDITIONS`（40 歳未満）で作るため介護保険料は常に 0。
    ライブラリとして条件を渡すと値が入る。
    """

    OVER_40 = DEFAULT_CONDITIONS.model_copy(update={"has_long_term_care_insurance": True})

    def test_既定は40歳未満なので介護保険料が0(self, system_data: SystemData) -> None:
        row = calculate_burden(system_data.for_year(2025), 5_000_000)

        assert row.long_term_care_insurance == 0
        assert row.employer_long_term_care == 0

    def test_40歳以上なら介護保険料が発生し手取りが減る(self, system_data: SystemData) -> None:
        system = system_data.for_year(2025)
        under, over = calculate_burden(system, 5_000_000), calculate_burden(system, 5_000_000, self.OVER_40)

        assert over.long_term_care_insurance == 39_120
        assert over.social_insurance_total - under.social_insurance_total == 39_120
        assert over.take_home < under.take_home

    def test_介護保険料は社会保険料控除に入るので税も減る(self, system_data: SystemData) -> None:
        # 手取りの差は介護保険料そのものより小さくなる（所得税・住民税が減るため）。
        system = system_data.for_year(2025)
        under, over = calculate_burden(system, 5_000_000), calculate_burden(system, 5_000_000, self.OVER_40)

        assert over.income_tax < under.income_tax
        assert over.resident_tax < under.resident_tax
        assert under.take_home - over.take_home < over.long_term_care_insurance

    def test_制度創設前は40歳以上でも0(self, system_data: SystemData) -> None:
        # 介護保険制度は 2000 年 4 月創設。1999 年以前は条件が真でも発生しない。
        for year in (1995, 1999):
            row = calculate_burden(system_data.for_year(year), 5_000_000, self.OVER_40)

            assert row.long_term_care_insurance == 0, f"{year} 年に介護保険料が出ている"
        assert calculate_burden(system_data.for_year(2000), 5_000_000, self.OVER_40).long_term_care_insurance > 0

    def test_条件を変えても内訳の和は合計と一致する(self, system_data: SystemData) -> None:
        for year in system_data.available_years:
            system = system_data.for_year(year)
            row = calculate_burden(system, 5_000_000, self.OVER_40)
            parts = (
                row.health_insurance
                + row.pension_insurance
                + row.employment_insurance
                + row.long_term_care_insurance
                + row.child_care_support
            )

            assert parts == row.social_insurance_total, f"{year} 年の内訳が合計と合わない"


class TestBonus:
    """賞与を渡したときの社会保険料（`docs/bonus-calculation.md`）。

    月給が同じになる年収の組で賞与あり・なしを比べ、差が賞与分になることを見る。
    """

    def test_賞与を渡さなければ既定と完全に一致する(self, system_data: SystemData) -> None:
        system = system_data.for_year(2025)

        assert calculate_burden(system, 5_000_000, bonuses=()) == calculate_burden(system, 5_000_000)

    def test_月給は年収から賞与を除いて求める(self, system_data: SystemData) -> None:
        system = system_data.for_year(2025)
        row = calculate_burden(system, 6_000_000, bonuses=(1_000_000,))

        assert row.monthly_income == 416_666  # (600 万 − 100 万) ÷ 12
        assert row.monthly_income == calculate_burden(system, 5_000_000).monthly_income

    def test_厚生年金の上限は支給月ごとに効く(self, system_data: SystemData) -> None:
        # 賞与 450 万円。1 回で受けると標準賞与額は 150 万円で頭打ちだが、
        # 225 万円ずつ 2 回なら各回が 150 万円まで使えて合計 300 万円になる。
        system = system_data.for_year(2019)
        once = calculate_burden(system, 12_264_000, bonuses=(4_500_000,))
        twice = calculate_burden(system, 12_264_000, bonuses=(2_250_000, 2_250_000))

        assert twice.pension_insurance - once.pension_insurance == 137_250  # 150 万 × 18.3% ÷ 2
        # 健康保険は年度累計 573 万円なのでどちらも上限に届かず、払い方で変わらない。
        assert twice.health_insurance == once.health_insurance

    def test_健康保険の上限は2007年に月ごとから年度累計へ変わる(self, system_data: SystemData) -> None:
        # 賞与 300 万円を 1 回。2006 年は月ごと 200 万円で切られ、2007 年は年度累計 540 万円に収まる。
        in_2006 = calculate_burden(system_data.for_year(2006), 8_000_000, bonuses=(3_000_000,))
        in_2007 = calculate_burden(system_data.for_year(2007), 8_000_000, bonuses=(3_000_000,))
        base_2006 = calculate_burden(system_data.for_year(2006), 5_000_000)
        base_2007 = calculate_burden(system_data.for_year(2007), 5_000_000)

        # 健康保険料率は両年とも 8.2% で同じなので、差は上限の効き方だけによる。
        assert in_2006.health_insurance - base_2006.health_insurance == 82_000  # 200 万 × 8.2% ÷ 2
        assert in_2007.health_insurance - base_2007.health_insurance == 123_000  # 300 万 × 8.2% ÷ 2

    def test_総報酬制より前は特別保険料になる(self, system_data: SystemData) -> None:
        system = system_data.for_year(2001)
        base = calculate_burden(system, 5_000_000)
        row = calculate_burden(system, 6_000_000, bonuses=(1_000_000,))

        # 千分の十。健康保険は本人分の 5 分の 2 が免除されるため本人 3 / 事業主 5 になる。
        assert row.health_insurance - base.health_insurance == 3_000
        assert row.employer_health_insurance - base.employer_health_insurance == 5_000
        # 厚生年金は免除がなく労使折半（各 千分の五）。
        assert row.pension_insurance - base.pension_insurance == 5_000
        assert row.employer_pension_insurance - base.employer_pension_insurance == 5_000
        # 雇用保険は賃金総額なので期間によらず賞与額そのものに掛かる。
        assert row.employment_insurance - base.employment_insurance == 6_000  # 100 万 × 0.6%

    def test_総報酬制より前は介護保険料と拠出金が賞与に乗らない(self, system_data: SystemData) -> None:
        conditions = DEFAULT_CONDITIONS.model_copy(update={"has_long_term_care_insurance": True})
        system = system_data.for_year(2001, conditions)
        base = calculate_burden(system, 5_000_000, conditions)
        row = calculate_burden(system, 6_000_000, conditions, bonuses=(1_000_000,))

        assert system.long_term_care is not None  # 2001 年に介護保険はある（賦課標準が月額だけ）
        assert row.long_term_care_insurance == base.long_term_care_insurance
        assert row.employer_child_care_contribution == base.employer_child_care_contribution

    def test_2003年から本則の料率が賞与に掛かる(self, system_data: SystemData) -> None:
        # 2002 年は特別保険料 千分の十、2003 年は月額と同じ健康保険料率（8.2%）。
        in_2002 = calculate_burden(system_data.for_year(2002), 6_000_000, bonuses=(1_000_000,))
        base_2002 = calculate_burden(system_data.for_year(2002), 5_000_000)
        in_2003 = calculate_burden(system_data.for_year(2003), 6_000_000, bonuses=(1_000_000,))
        base_2003 = calculate_burden(system_data.for_year(2003), 5_000_000)

        assert in_2002.health_insurance - base_2002.health_insurance == 3_000  # 100 万 × 千分の三
        assert in_2003.health_insurance - base_2003.health_insurance == 41_000  # 100 万 × 8.2% ÷ 2

    def test_全収録年で賞与を計算できる(self, system_data: SystemData) -> None:
        # 上限側か特別保険料側のどちらかが必ずあること（データの入れ忘れ検出）。
        for year in system_data.available_years:
            row = calculate_burden(system_data.for_year(year), 6_000_000, bonuses=(1_000_000,))

            assert row.health_insurance > 0, f"{year} 年で健康保険料が 0 になる"

    @pytest.mark.parametrize("bonuses", [(0,), (-1,), (500_000, 0)])
    def test_賞与額が正でなければエラー(self, system_data: SystemData, bonuses: tuple[int, ...]) -> None:
        with pytest.raises(ValueError, match="賞与額は正の整数"):
            calculate_burden(system_data.for_year(2025), 5_000_000, bonuses=bonuses)

    @pytest.mark.parametrize("bonus", [500_000.5, Decimal("500000"), True])
    def test_賞与額が整数でなければエラー(self, system_data: SystemData, bonus: object) -> None:
        # float を通すと Decimal の厳密さが崩れ、保険料が黙って別の値になる。
        with pytest.raises(ValueError, match="賞与額は正の整数"):
            calculate_burden(system_data.for_year(2025), 5_000_000, bonuses=(bonus,))  # type: ignore[arg-type]

    def test_エラーは何件目の賞与かを示す(self, system_data: SystemData) -> None:
        with pytest.raises(ValueError, match="2 件目が 0"):
            calculate_burden(system_data.for_year(2025), 5_000_000, bonuses=(500_000, 0, 400_000))

    def test_ジェネレータを渡しても賞与として扱われる(self, system_data: SystemData) -> None:
        # 検証で一度走査するので、タプルに寄せておかないと「賞与なし」として静かに通ってしまう。
        system = system_data.for_year(2025)
        streamed = calculate_burden(system, 6_000_000, bonuses=(x for x in (500_000, 500_000)))

        assert streamed == calculate_burden(system, 6_000_000, bonuses=(500_000, 500_000))

    def test_賞与が年収以上ならエラー(self, system_data: SystemData) -> None:
        with pytest.raises(ValueError, match="年収"):
            calculate_burden(system_data.for_year(2025), 5_000_000, bonuses=(5_000_000,))

    def test_賞与を除くと月給が0になるならエラー(self, system_data: SystemData) -> None:
        # 通ってしまうと最低等級に張り付いた月額保険料が 12 か月分乗る。
        with pytest.raises(ValueError, match="月給が 1 円未満"):
            calculate_burden(system_data.for_year(2025), 5_000_000, bonuses=(4_999_999,))

    @pytest.mark.parametrize(("year", "bonus"), [(2025, 999), (2001, 99)])
    def test_切り捨ての単位に満たない賞与でも雇用保険だけは掛かる(
        self, system_data: SystemData, year: int, bonus: int
    ) -> None:
        # 賦課標準が 0 になっても、雇用保険は賃金総額なので切り捨てを通らない。
        # 月給が変わらない年収の組で比べる（5,000,999 − 999 = 500 万）。
        system = system_data.for_year(year)
        base = calculate_burden(system, 5_000_000)
        row = calculate_burden(system, 5_000_000 + bonus, bonuses=(bonus,))

        assert row.monthly_income == base.monthly_income
        assert row.health_insurance == base.health_insurance
        assert row.pension_insurance == base.pension_insurance
        assert row.employment_insurance > base.employment_insurance

    def test_賞与ありでも内訳の和が合計と一致する(self, system_data: SystemData) -> None:
        # 賞与分を本人側だけに足して事業主側を足し忘れる、といった取りこぼしを全年で弾く。
        over_40 = DEFAULT_CONDITIONS.model_copy(update={"has_long_term_care_insurance": True})
        for year in system_data.available_years:
            row = calculate_burden(system_data.for_year(year, over_40), 8_000_000, over_40, (1_000_000, 500_000))
            employee = (
                row.health_insurance
                + row.pension_insurance
                + row.employment_insurance
                + row.long_term_care_insurance
                + row.child_care_support
            )
            employer = (
                row.employer_health_insurance
                + row.employer_pension_insurance
                + row.employer_employment_insurance
                + row.employer_workers_accident
                + row.employer_child_care_contribution
                + row.employer_long_term_care
                + row.employer_child_care_support
            )

            assert employee == row.social_insurance_total, f"{year} 年の本人負担の内訳が合計と合わない"
            assert employer == row.employer_total, f"{year} 年の事業主負担の内訳が合計と合わない"
            assert row.total_labor_cost == row.annual_income + row.employer_total, f"{year} 年の総人件費が合わない"
            assert row.take_home == row.annual_income - row.total_burden, f"{year} 年の手取りが合わない"

    def test_月給が同じなら賞与の分だけ手取りが減る(self, system_data: SystemData) -> None:
        # 年収を固定して比べると標準報酬月額の等級が下がるため負担は増えるとは限らない。
        # 賞与の効果だけを見るには、月給が同じになる年収の組（500 万 / 500 万 + 賞与）で比べる。
        system = system_data.for_year(2025)
        without = calculate_burden(system, 5_000_000)
        with_bonus = calculate_burden(system, 6_000_000, bonuses=(1_000_000,))

        assert with_bonus.monthly_income == without.monthly_income
        assert with_bonus.social_insurance_total > without.social_insurance_total
        assert with_bonus.take_home - without.take_home < 1_000_000  # 賞与の全額は手取りにならない


class TestBasicDeductionColumns:
    """基礎控除の出力列（Issue #67）。"""

    def test_出力の基礎控除は課税所得の計算に使った額と一致する(self, system_data: SystemData) -> None:
        # 「控除の総額」を利用側で組み立てるための列なので、内部で引いた区分と同じでなければ意味がない。
        for year in system_data.available_years:
            system = system_data.for_year(year)
            for income in TARGET_INCOMES:
                row = calculate_burden(system, income)
                total_income = row.annual_income - row.salary_income_deduction
                expected = find_basic_deduction(system.basic_deduction, total_income)

                assert row.basic_deduction_income_tax == expected.income_tax, f"{year} 年・{income:,} 円"
                assert row.basic_deduction_resident_tax == expected.resident_tax, f"{year} 年・{income:,} 円"

    @pytest.mark.parametrize("scheme", ["income_tax", "resident_tax"])
    def test_控除の総額から課税所得を復元できる(self, system_data: SystemData, scheme: str) -> None:
        # 逆算（年収 − 課税所得）では 1,000 円未満切捨てぶんがずれるため、この向きでしか一致しない。
        # 所得税と住民税で基礎控除の額が違うので、片方だけ通っても両方が正しいとは言えない。
        for year in system_data.available_years:
            system = system_data.for_year(year)
            for income in TARGET_INCOMES:
                row = calculate_burden(system, income)
                basic_deduction = getattr(row, f"basic_deduction_{scheme}")
                deductions = row.salary_income_deduction + row.social_insurance_total + basic_deduction
                remainder = max(row.annual_income - deductions, 0)

                assert getattr(row, f"taxable_income_for_{scheme}") == remainder // 1_000 * 1_000, (
                    f"{year} 年・{income:,} 円"
                )

    def test_控除が年収を上回る帯では課税所得が0で下げ止まる(self, system_data: SystemData) -> None:
        # 復元の式が `max(..., 0)` を必要とする理由。負の課税所得を出さないことを直接押さえる。
        # 所得税の基礎控除のほうが大きいため、住民税だけ課税所得が残る年収帯がある。
        row = calculate_burden(system_data.for_year(2025), 1_500_000)

        assert row.salary_income_deduction + row.social_insurance_total + row.basic_deduction_income_tax > 1_500_000
        assert row.taxable_income_for_income_tax == 0
        assert row.income_tax == 0
        assert row.taxable_income_for_resident_tax > 0

    def test_課税所得が負になる行が1つもない(self, system_data: SystemData) -> None:
        for year in system_data.available_years:
            for income in TARGET_INCOMES:
                row = calculate_burden(system_data.for_year(year), income)

                assert row.taxable_income_for_income_tax >= 0, f"{year} 年・{income:,} 円（所得税）"
                assert row.taxable_income_for_resident_tax >= 0, f"{year} 年・{income:,} 円（住民税）"

    def test_住民税の基礎控除は所得税と額が違う年がある(self, system_data: SystemData) -> None:
        # 2 つの列を持つ理由そのもの。同じ値なら 1 列で足りてしまう。
        row = calculate_burden(system_data.for_year(2025), 5_000_000)

        assert row.basic_deduction_income_tax != row.basic_deduction_resident_tax

    @pytest.mark.parametrize(
        ("year", "income_tax", "resident_tax"),
        [
            (2007, 380_000, 330_000),  # 1995〜2019 年分は所得制限なしの定額
            (2020, 480_000, 430_000),  # 令和2年分の引上げ（住民税は令和3年度分）
            (2025, 680_000, 430_000),  # 合計所得 356 万円 → 336 万超 489 万以下の上乗せ区分
            (2026, 1_040_000, 430_000),  # 令和8年分 本則 62 万 + 特例加算 42 万
        ],
    )
    def test_年ごとの基礎控除の実額(
        self, system_data: SystemData, year: int, income_tax: int, resident_tax: int
    ) -> None:
        # 他のテストは «実装が引いた区分と一致する» という自己整合しか見ないため、
        # 区分の選び方が 1 段ずれても通ってしまう。年収 500 万円（合計所得金額は
        # 給与所得控除の改正で年により変わる）の実額をここで固定する。
        row = calculate_burden(system_data.for_year(year), 5_000_000)

        assert row.basic_deduction_income_tax == income_tax
        assert row.basic_deduction_resident_tax == resident_tax


class TestHighIncomeBrackets:
    """高額帯の分岐（Issue #75）。

    2,000 万円までは所得税が 33% 止まりで、40% / 45% の区分にも基礎控除の逓減にも
    届いていなかった。年収ベースの境界は課税所得の壁より 400 万円ほど上にずれる。
    """

    @pytest.mark.parametrize(
        ("year", "income", "income_tax", "resident_tax"),
        [
            (2026, 25_000_000, 620_000, 430_000),  # 40% 区分だが基礎控除はまだ満額
            (2026, 25_500_000, 480_000, 430_000),  # 所得税だけ逓減が始まる（住民税はまだ満額）
            (2026, 26_200_000, 320_000, 290_000),
            (2026, 26_500_000, 160_000, 150_000),
            (2026, 27_000_000, 0, 0),  # 合計所得 2,500 万円超で消失
        ],
    )
    def test_基礎控除の逓減区分を通る(
        self, system_data: SystemData, year: int, income: int, income_tax: int, resident_tax: int
    ) -> None:
        # 各区分の幅は年収にして 50 万円しかないため TARGET_INCOMES では通らない。
        # 所得税と住民税で逓減の始まる合計所得が違うため、片方だけ固定しても区分の
        # 選び方がずれたことに気づけない（`TestBasicDeductionColumns` は自己整合しか見ない）。
        row = calculate_burden(system_data.for_year(year), income)

        assert row.basic_deduction_income_tax == income_tax
        assert row.basic_deduction_resident_tax == resident_tax

    @pytest.mark.parametrize(
        ("year", "income", "expected_rate"),
        [
            (2026, 20_000_000, "0.33"),  # 収録範囲の従来の上限はここ止まりだった
            (2026, 25_000_000, "0.40"),
            (2026, 50_000_000, "0.45"),
            (1995, 40_000_000, "0.50"),  # 1995 年の最高税率は 50%
        ],
    )
    def test_最高税率の区分に届く(self, system_data: SystemData, year: int, income: int, expected_rate: str) -> None:
        system = system_data.for_year(year)
        row = calculate_burden(system, income)
        # 行選択は本番と同じ `find_by_upper_bound` を使う。テスト側に走査を書き写すと、
        # 実装だけ直したときに静かにずれる（`calculators/brackets.py`）。
        applied = find_by_upper_bound(system.income_tax_brackets, row.taxable_income_for_income_tax, "所得税の速算表")

        assert applied.rate == Decimal(expected_rate)

    def test_収録帯だけで最高税率区分と基礎控除の消失に届く(self, system_data: SystemData) -> None:
        # 年収帯を広げた目的そのもの。`TARGET_INCOMES` の値をそのまま assert しても
        # 定数を書き換えれば一緒に通ってしまうため、計算結果の側から確かめる。
        system = system_data.for_year(2026)
        rows = [calculate_burden(system, income) for income in TARGET_INCOMES]
        applied_rates = {
            find_by_upper_bound(system.income_tax_brackets, row.taxable_income_for_income_tax, "所得税の速算表").rate
            for row in rows
        }

        assert max(applied_rates) == Decimal("0.45"), "収録帯が最高税率の区分に届いていない"
        assert any(row.basic_deduction_income_tax == 0 for row in rows), "基礎控除が消失する帯が収録されていない"
