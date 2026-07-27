"""手取り計算の統合的なユニットテスト。

`data/raw` の実データを使い、既知年の手計算値と突き合わせる（再現性の担保）。
手計算の内訳は `docs/formulas.md` の検算例に対応する。
"""

import pytest

from japan_takehome.calculators.takehome import calculate_burden
from japan_takehome.loaders.raw import SystemData
from japan_takehome.models.conditions import TARGET_INCOMES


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

    def test_収録年すべてで年収が高いほど実効負担率が上がる(self, system_data: SystemData) -> None:
        for year in system_data.available_years:
            system = system_data.for_year(year)
            rates = [calculate_burden(system, income).effective_burden_rate for income in TARGET_INCOMES]
            assert rates == sorted(rates), f"{year} 年で実効負担率が単調増加していない"

    def test_年収が0以下ならエラー(self, system_data: SystemData) -> None:
        with pytest.raises(ValueError, match="年収は正の値"):
            calculate_burden(system_data.for_year(2025), 0)
