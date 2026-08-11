"""`data/generated/system.json` の検査。

**JSON だけを読んで計算し、`burden_table.csv` と全列一致することを確かめる**のが主眼。
シミュレータ側がこの JSON だけを持って計算する以上、「計算に必要なものが全部入っているか」を
散文の約束ではなく実際に回して確認する。
"""

import csv
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from japan_takehome.calculators.takehome import calculate_burden
from japan_takehome.export_json import UNVERIFIED_MARKER, all_records, dump, read_version
from japan_takehome.loaders.raw import SystemData
from japan_takehome.models.conditions import DEFAULT_CONDITIONS, TARGET_INCOMES
from japan_takehome.models.system import (
    BasicDeductionBracket,
    ChildCareContributionRate,
    ChildCareSupportLevy,
    EmploymentInsuranceRate,
    HealthInsuranceRate,
    IncomeTaxBracket,
    LongTermCareRate,
    PensionRate,
    RemunerationGrade,
    ResidentTaxAdjustment,
    ResidentTaxBracket,
    ResidentTaxExemption,
    ResidentTaxPerCapita,
    SalaryDeductionBracket,
    SpecialBonusPremium,
    SpecialIncomeTaxRate,
    StandardBonusLimit,
    TaxReduction,
    WorkersAccidentRate,
    YearSystem,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE = "JSON から復元（出典は data/raw にある）"
"""JSON は出典を持たないため、モデルの必須項目を埋めるためのプレースホルダ。"""


@pytest.fixture(scope="module")
def exported() -> dict[str, Any]:
    """コミット済みの `system.json`。`make export-json` の結果と同じであることは別に検査する。"""
    with (REPO_ROOT / "data" / "generated" / "system.json").open(encoding="utf-8") as handle:
        loaded: dict[str, Any] = json.load(handle)
    return loaded


def _grades(table: list[dict[str, Any]]) -> tuple[RemunerationGrade, ...]:
    return tuple(RemunerationGrade(**grade) for grade in table)


def _year_system(exported: dict[str, Any], year: int, prefecture: str, area_grade: int = 1) -> YearSystem:
    """JSON の 1 年分から `YearSystem` を組み立てる（シミュレータがやることの再現）。"""
    entry = exported["years"][str(year)]
    health = entry["health_insurance"].get(prefecture) or entry["health_insurance"]["全国"]
    optional: dict[str, Any] = {}
    if "long_term_care" in entry:
        optional["long_term_care"] = LongTermCareRate(year=year, source=SOURCE, **entry["long_term_care"])
    if "child_care_support" in entry:
        optional["child_care_support"] = ChildCareSupportLevy(year=year, source=SOURCE, **entry["child_care_support"])
    if "special_income_tax" in entry:
        optional["special_income_tax"] = tuple(
            SpecialIncomeTaxRate(year=year, source=SOURCE, **rate) for rate in entry["special_income_tax"]
        )
    for key in ("income_tax_reduction", "resident_tax_reduction"):
        if key in entry:
            optional[key] = TaxReduction(year=year, source=SOURCE, **entry[key])
    # 賞与は 2003 年の総報酬制を境にどちらか一方のキーだけが現れる（`docs/json-schema.md`）。
    for scheme in ("health", "pension"):
        if "standard_bonus_limit" in entry:
            optional[f"{scheme}_bonus_limit"] = StandardBonusLimit(
                year=year, source=SOURCE, scheme=scheme, **entry["standard_bonus_limit"][scheme]
            )
        if "special_bonus_premium" in entry:
            optional[f"{scheme}_special_premium"] = SpecialBonusPremium(
                year=year, source=SOURCE, scheme=scheme, **entry["special_bonus_premium"][scheme]
            )

    return YearSystem(
        year=year,
        health_insurance=HealthInsuranceRate(year=year, prefecture=prefecture, source=SOURCE, **health),
        pension=PensionRate(year=year, source=SOURCE, **entry["pension"]),
        employment_insurance=EmploymentInsuranceRate(year=year, source=SOURCE, **entry["employment_insurance"]),
        workers_accident=WorkersAccidentRate(year=year, source=SOURCE, **entry["workers_accident"]),
        child_care_contribution=ChildCareContributionRate(year=year, source=SOURCE, **entry["child_care_contribution"]),
        health_grades=_grades(exported["remuneration_grades"]["health"][entry["health_grades"]]),
        pension_grades=_grades(exported["remuneration_grades"]["pension"][entry["pension_grades"]]),
        salary_deduction=tuple(
            SalaryDeductionBracket(year=year, source=SOURCE, **b) for b in entry["salary_deduction"]
        ),
        basic_deduction=tuple(BasicDeductionBracket(year=year, source=SOURCE, **b) for b in entry["basic_deduction"]),
        income_tax_brackets=tuple(
            IncomeTaxBracket(year=year, source=SOURCE, **b) for b in entry["income_tax_brackets"]
        ),
        resident_tax_brackets=tuple(
            ResidentTaxBracket(year=year, source=SOURCE, **b) for b in entry["resident_tax_brackets"]
        ),
        resident_tax_per_capita=ResidentTaxPerCapita(
            year=year,
            source=SOURCE,
            per_capita=entry["resident_tax_per_capita"],
            **entry["resident_tax_per_capita_breakdown"],
        ),
        resident_tax_exemption=ResidentTaxExemption(
            year=year,
            source=SOURCE,
            area_grade=area_grade,
            **entry["resident_tax_exemption"][str(area_grade)],
        ),
        resident_tax_adjustments=tuple(
            ResidentTaxAdjustment(year=year, source=SOURCE, **a) for a in entry["resident_tax_adjustments"]
        ),
        **optional,
    )


class TestRoundTrip:
    """JSON だけで `burden_table.csv` を再現できるか。"""

    def test_JSONから計算した結果が生成データセットと全列一致する(self, exported: dict[str, Any]) -> None:
        expected = pd.read_csv(REPO_ROOT / "data" / "generated" / "burden_table.csv")
        rows = [
            calculate_burden(_year_system(exported, year, DEFAULT_CONDITIONS.prefecture), income).model_dump()
            for year in sorted(int(y) for y in exported["years"])
            for income in TARGET_INCOMES
        ]
        actual = pd.DataFrame(rows, columns=list(expected.columns)).sort_values(
            ["year", "annual_income"], ignore_index=True
        )

        pd.testing.assert_frame_equal(actual, expected, check_dtype=False)

    @pytest.mark.parametrize("year", [2001, 2006, 2007, 2026])
    def test_JSONだけで賞与ありの計算も再現できる(
        self, exported: dict[str, Any], system_data: SystemData, year: int
    ) -> None:
        # 賞与ありは `burden_table.csv` に現れず全列一致の照合では守れないため、ここで押さえる。
        # 総報酬制の前後・健保の上限が月ごと／年度累計の両方を通す（`docs/bonus-calculation.md`）。
        bonuses = (2_500_000, 2_500_000)
        from_json = _year_system(exported, year, DEFAULT_CONDITIONS.prefecture)

        assert calculate_burden(from_json, 12_000_000, bonuses=bonuses) == calculate_burden(
            system_data.for_year(year), 12_000_000, bonuses=bonuses
        )

    def test_都道府県別の料率も引ける(self, exported: dict[str, Any]) -> None:
        saga = _year_system(exported, 2026, "佐賀県")
        niigata = _year_system(exported, 2026, "新潟県")

        assert saga.health_insurance.total_rate == Decimal("0.1055")
        assert niigata.health_insurance.total_rate == Decimal("0.0921")

    def test_全国一律だった年は全国の行へ落ちる(self, exported: dict[str, Any]) -> None:
        # 2009 年以前は都道府県別の行が無い。JSON 側にも「全国」しか入っていない。
        assert set(exported["years"]["2005"]["health_insurance"]) == {"全国"}
        assert _year_system(exported, 2005, "佐賀県").health_insurance.total_rate == Decimal("0.082")


class TestFormat:
    """再実装側がつまずかないための形の約束。"""

    def test_率が文字列で入っている(self, exported: dict[str, Any]) -> None:
        # double で読むと丸めが 1 円ずれる年が出るため、率は必ず文字列。
        entry = exported["years"]["2025"]
        rates = [
            entry["pension"]["total_rate"],
            entry["employment_insurance"]["employee_rate"],
            entry["workers_accident"]["rate"],
            entry["income_tax_brackets"][0]["rate"],
            *(rate["total_rate"] for rate in entry["health_insurance"].values()),
        ]

        assert all(isinstance(rate, str) for rate in rates), rates

    def test_金額は整数で入っている(self, exported: dict[str, Any]) -> None:
        entry = exported["years"]["2025"]

        assert isinstance(entry["resident_tax_per_capita"], int)
        assert all(isinstance(v, int) for limits in entry["resident_tax_exemption"].values() for v in limits.values())
        assert all(isinstance(b["income_tax"], int) for b in entry["basic_deduction"])

    def test_制度が存在しない年はキーごと無い(self, exported: dict[str, Any]) -> None:
        # null を置くと「0 なのか未収録なのか」が読み取れない。
        assert "long_term_care" not in exported["years"]["1999"]
        assert "long_term_care" in exported["years"]["2000"]
        assert "special_income_tax" not in exported["years"]["2012"]
        assert "special_income_tax" in exported["years"]["2013"]
        assert "child_care_support" not in exported["years"]["2025"]
        assert "child_care_support" in exported["years"]["2026"]

    def test_収録年がすべて入っている(self, exported: dict[str, Any], system_data: SystemData) -> None:
        assert sorted(int(year) for year in exported["years"]) == system_data.available_years


class TestAllRecords:
    """`all_records` が `data/raw` の全 CSV と 1 対 1 であること。

    ここが漏れると `unverified` の申告も漏れる。テーブルを足したときに気づけるようにする。
    """

    def test_全CSVを網羅している(self, system_data: SystemData) -> None:
        files = {path.stem for path in REPO_ROOT.joinpath("data", "raw").glob("*.csv")}

        assert set(all_records(system_data)) == files

    def test_行数がCSVと一致する(self, system_data: SystemData) -> None:
        counts = {}
        for name, records in all_records(system_data).items():
            with REPO_ROOT.joinpath("data", "raw", f"{name}.csv").open(encoding="utf-8") as handle:
                counts[name] = (len(records), len(list(csv.DictReader(handle))))

        assert not [name for name, (loaded, rows) in counts.items() if loaded != rows], counts


class TestMeta:
    def test_バージョンがpyprojectと一致する(self, exported: dict[str, Any]) -> None:
        assert exported["meta"]["version"] == read_version(REPO_ROOT)

    def test_固定条件がDEFAULT_CONDITIONSと一致する(self, exported: dict[str, Any]) -> None:
        assert exported["meta"]["conditions"] == DEFAULT_CONDITIONS.model_dump()

    def test_一次資料の裏付けがない値が申告されている(self, exported: dict[str, Any]) -> None:
        """`data/raw` を直接走査して照合する。

        `export_json` が見ているテーブルの一覧をここへ書き写すと、**片方だけ増やしたときに
        気づけない**。CSV を正として突き合わせれば、印を付けたテーブルが申告から漏れれば落ちる。
        """
        expected: dict[str, list[int]] = {}
        for path in sorted(REPO_ROOT.joinpath("data", "raw").glob("*.csv")):
            with path.open(encoding="utf-8") as handle:
                marked = [row for row in csv.DictReader(handle) if UNVERIFIED_MARKER in row["source"]]
            if marked:
                expected[path.stem] = sorted({int(row["year"]) for row in marked if row.get("year")})
        declared = {item["table"]: item["years"] for item in exported["meta"]["unverified"]}

        assert declared == expected


def test_コミット済みのJSONが再生成した結果と一致する(system_data: SystemData) -> None:
    """`make export-json` を忘れた状態を弾く（`verify-generated` と同じことを手元でも見る）。"""
    regenerated = dump(system_data, read_version(REPO_ROOT))

    assert (REPO_ROOT / "data" / "generated" / "system.json").read_text(encoding="utf-8") == regenerated
