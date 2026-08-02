"""手取り計算の統合的なユニットテスト。

`data/raw` の実データを使い、既知年の手計算値と突き合わせる（再現性の担保）。
手計算の内訳は `docs/formulas.md` の検算例に対応する。
"""

import pytest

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
