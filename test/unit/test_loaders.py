"""`data/raw` の読み込みのユニットテスト。"""

from decimal import Decimal
from pathlib import Path

import pytest

from japan_takehome.loaders.raw import SystemData, load_system_data

EXPECTED_YEARS = [2007, 2013, 2020, 2025]
"""現在 `data/raw` に収録済みの年。年を足したらここも更新する。"""


class TestLoadSystemData:
    def test_収録済みの年をすべて読める(self, system_data: SystemData) -> None:
        assert system_data.available_years == EXPECTED_YEARS

    def test_年ごとの制度パラメータを組み立てられる(self, system_data: SystemData) -> None:
        for year in EXPECTED_YEARS:
            system = system_data.for_year(year)
            assert system.year == year
            assert system.health_grades
            assert system.pension_grades
            assert system.income_tax_brackets

    def test_未収録の年はエラーになる(self, system_data: SystemData) -> None:
        with pytest.raises(ValueError, match="1995 年の制度データが未収録"):
            system_data.for_year(1995)

    def test_すべての制度データに出典がある(self, system_data: SystemData) -> None:
        # 任意テーブル（special_income_tax / tax_reduction）も対象に含める。
        # 行があるなら出典は必須で、「任意」なのは行の有無だけ。
        records = [
            *system_data.health_insurance.values(),
            *system_data.pension.values(),
            *system_data.employment_insurance.values(),
            *system_data.remuneration,
            *(r for rows in system_data.salary_deduction.values() for r in rows),
            *(r for rows in system_data.basic_deduction.values() for r in rows),
            *(r for rows in system_data.income_tax_brackets.values() for r in rows),
            *(r for rows in system_data.resident_tax_brackets.values() for r in rows),
            *system_data.resident_tax_params.values(),
            *system_data.special_income_tax.values(),
            *system_data.tax_reduction.values(),
        ]
        assert records
        assert all(record.source.strip() for record in records)

    def test_ファイルがなければエラーになる(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="制度データが見つからない"):
            load_system_data(tmp_path)


class TestEmploymentInsurance:
    """雇用保険は対象期間の全年を収録済み（#4）。他の制度より先行している。"""

    def test_1995年から2025年まで欠けなく収録されている(self, system_data: SystemData) -> None:
        years = sorted(system_data.employment_insurance)

        assert years == list(range(1995, 2026))

    def test_事業主負担は労働者負担に雇用保険二事業分を上乗せした率になる(self, system_data: SystemData) -> None:
        # 一般の事業の雇用保険二事業の料率（事業主のみ負担）は 3/1000 か 3.5/1000 のいずれか。
        # 転記ミスがあればこの不変条件が壊れる。
        for year, rate in sorted(system_data.employment_insurance.items()):
            business_levy = rate.employer_rate - rate.employee_rate
            assert business_levy in (Decimal("0.003"), Decimal("0.0035")), (
                f"{year} 年の雇用保険二事業の料率が {business_levy} になっている"
            )

    def test_労働者負担より事業主負担のほうが大きい(self, system_data: SystemData) -> None:
        for rate in system_data.employment_insurance.values():
            assert rate.employer_rate > rate.employee_rate


class TestRemunerationGrades:
    def test_適用開始年が対象年以下で最大の表を選ぶ(self, system_data: SystemData) -> None:
        # 厚生年金は 2000 年版・2016 年版・2020 年版がある。
        assert max(g.standard_amount for g in system_data.for_year(2013).pension_grades) == 620_000
        assert max(g.standard_amount for g in system_data.for_year(2020).pension_grades) == 620_000
        assert max(g.standard_amount for g in system_data.for_year(2025).pension_grades) == 650_000

    def test_健康保険は2016年版で上限が引き上がる(self, system_data: SystemData) -> None:
        assert max(g.standard_amount for g in system_data.for_year(2013).health_grades) == 1_210_000
        assert max(g.standard_amount for g in system_data.for_year(2025).health_grades) == 1_390_000

    def test_各表は最低等級に下限がなく最高等級に上限がない(self, system_data: SystemData) -> None:
        for year in (2007, 2013, 2020, 2025):
            system = system_data.for_year(year)
            for grades in (system.health_grades, system.pension_grades):
                assert grades[0].lower_bound is None
                assert grades[-1].upper_bound is None
