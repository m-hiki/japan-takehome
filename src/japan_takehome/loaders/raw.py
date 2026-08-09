"""`data/raw` の制度データ読み込み。

CSV を pydantic モデルへ写して型とスキーマを固定する。数値は `Decimal` の厳密さを壊さないよう
pandas を通さず `csv` モジュールで文字列のまま読み、モデル側で検証する。
"""

import csv
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from japan_takehome.models.conditions import DEFAULT_CONDITIONS, Conditions
from japan_takehome.models.system import (
    BasicDeductionBracket,
    ChildCareContributionRate,
    ChildCareSupportLevy,
    EmploymentInsuranceRate,
    HealthInsuranceRate,
    IncomeTaxBracket,
    LongTermCareRate,
    PensionRate,
    RemunerationBoundary,
    RemunerationGrade,
    RemunerationTable,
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
    YearRecord,
    YearSystem,
)

HEALTH_INSURANCE_FILE = "health_insurance_rate.csv"

NATIONWIDE = "全国"
"""都道府県単位保険料率が始まる前（〜2009 年）の `prefecture` の値。"""
PENSION_FILE = "pension_rate.csv"
EMPLOYMENT_INSURANCE_FILE = "employment_insurance_rate.csv"
WORKERS_ACCIDENT_FILE = "workers_accident_rate.csv"
CHILD_CARE_CONTRIBUTION_FILE = "child_care_contribution_rate.csv"
CHILD_CARE_SUPPORT_FILE = "child_care_support_levy.csv"
LONG_TERM_CARE_FILE = "long_term_care_rate.csv"
REMUNERATION_GRADE_FILE = "remuneration_grades.csv"
REMUNERATION_TABLE_FILES = {"health": "remuneration_tables_health.csv", "pension": "remuneration_tables_pension.csv"}
SALARY_DEDUCTION_FILE = "salary_income_deduction.csv"
BASIC_DEDUCTION_FILE = "basic_deduction.csv"
INCOME_TAX_FILE = "income_tax_brackets.csv"
RESIDENT_TAX_BRACKET_FILE = "resident_tax_brackets.csv"
RESIDENT_TAX_PER_CAPITA_FILE = "resident_tax_per_capita.csv"
RESIDENT_TAX_EXEMPTION_FILE = "resident_tax_exemption.csv"
RESIDENT_TAX_ADJUSTMENT_FILE = "resident_tax_adjustment.csv"
STANDARD_BONUS_LIMIT_FILE = "standard_bonus_limit.csv"
SPECIAL_BONUS_PREMIUM_FILE = "special_bonus_premium.csv"
SPECIAL_INCOME_TAX_FILE = "special_income_tax.csv"
INCOME_TAX_REDUCTION_FILE = "income_tax_reduction.csv"
RESIDENT_TAX_REDUCTION_FILE = "resident_tax_reduction.csv"


_EXTRA_KEY = "__extra__"


def _read_rows(path: Path) -> Iterator[dict[str, Any]]:
    """CSV を 1 行ずつ読む。空文字は `None`（値なし）として扱う。

    列数がヘッダーと合わない行はエラーにする。`source` に桁区切りのカンマを含めたまま
    引用符で囲み忘れると出典が途中で切れるが、pydantic は余った列を無視するため
    静かに壊れる。列数の検査で気付けるようにしておく。
    """
    if not path.is_file():
        raise FileNotFoundError(f"制度データが見つからない: {path}")
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, restkey=_EXTRA_KEY)
        for line_no, row in enumerate(reader, start=2):
            if _EXTRA_KEY in row:
                raise ValueError(
                    f"{path.name}:{line_no} の列数がヘッダーより多い（余り: {row[_EXTRA_KEY]}）。"
                    "カンマを含む値は二重引用符で囲む必要がある"
                )
            # 列が足りない行では DictReader が値に None を入れる（空セルは "" になる）。
            short = [key for key, value in row.items() if value is None]
            if short:
                raise ValueError(f"{path.name}:{line_no} の列が不足している（{', '.join(short)}）")
            yield {key: (value if value != "" else None) for key, value in row.items()} | {"__line__": line_no}


def _load[ModelT: BaseModel](path: Path, model: type[ModelT]) -> list[ModelT]:
    """CSV 全行を pydantic モデルへ変換する。検証エラーには行番号を添える。"""
    records: list[ModelT] = []
    for row in _read_rows(path):
        line_no = row.pop("__line__")
        try:
            records.append(model.model_validate(row))
        except ValidationError as error:
            raise ValueError(f"{path.name}:{line_no} の制度データが不正である\n{error}") from error
    return records


def _by_year[ModelT: YearRecord](records: list[ModelT]) -> dict[int, ModelT]:
    """1 年 1 レコードの表を年で引けるようにする。重複はエラーにする。"""
    indexed: dict[int, ModelT] = {}
    for record in records:
        if record.year in indexed:
            raise ValueError(f"{type(record).__name__} に {record.year} 年のレコードが重複している")
        indexed[record.year] = record
    return indexed


def _by_year_and_prefecture(records: list[HealthInsuranceRate]) -> dict[tuple[int, str], HealthInsuranceRate]:
    """健康保険料率を `(年, 都道府県)` で引けるようにする。重複はエラーにする。

    2010 年以降は 1 年に 47 行あるため `_by_year` が使えない。dict 内包表記で組むと重複行を
    後勝ちで黙って落としてしまうので、他テーブルと同じく明示的に弾く。
    """
    indexed: dict[tuple[int, str], HealthInsuranceRate] = {}
    for record in records:
        key = (record.year, record.prefecture)
        if key in indexed:
            raise ValueError(f"HealthInsuranceRate に {record.year} 年・{record.prefecture} のレコードが重複している")
        indexed[key] = record
    return indexed


def _by_year_and_area_grade(records: list[ResidentTaxExemption]) -> dict[tuple[int, int], ResidentTaxExemption]:
    """住民税の非課税限度額を `(年, 級地区分)` で引けるようにする。重複はエラーにする。"""
    indexed: dict[tuple[int, int], ResidentTaxExemption] = {}
    for record in records:
        key = (record.year, record.area_grade)
        if key in indexed:
            raise ValueError(
                f"ResidentTaxExemption に {record.year} 年・{record.area_grade} 級地のレコードが重複している"
            )
        indexed[key] = record
    return indexed


def _by_year_and_scheme[ModelT: StandardBonusLimit | SpecialBonusPremium](
    records: list[ModelT],
) -> dict[tuple[int, str], ModelT]:
    """賞与の制度データを `(年, 制度)` で引けるようにする。重複はエラーにする。

    健康保険と厚生年金で上限も率も違うため、1 年に 2 行ある。
    """
    indexed: dict[tuple[int, str], ModelT] = {}
    for record in records:
        key = (record.year, record.scheme)
        if key in indexed:
            raise ValueError(f"{type(record).__name__} に {record.year} 年・{record.scheme} のレコードが重複している")
        indexed[key] = record
    return indexed


def _grouped_by_year[ModelT: YearRecord](records: list[ModelT]) -> dict[int, list[ModelT]]:
    """1 年に複数行を持つ表（速算表など）を年でまとめる。"""
    grouped: dict[int, list[ModelT]] = defaultdict(list)
    for record in records:
        grouped[record.year].append(record)
    return dict(grouped)


class SystemData(BaseModel):
    """`data/raw` 全体。年を指定して `YearSystem` を切り出す。"""

    health_insurance: dict[tuple[int, str], HealthInsuranceRate]
    pension: dict[int, PensionRate]
    employment_insurance: dict[int, EmploymentInsuranceRate]
    workers_accident: dict[int, WorkersAccidentRate]
    child_care_contribution: dict[int, ChildCareContributionRate]
    child_care_support: dict[int, ChildCareSupportLevy]
    long_term_care: dict[int, LongTermCareRate]
    standard_bonus_limit: dict[tuple[int, str], StandardBonusLimit]
    special_bonus_premium: dict[tuple[int, str], SpecialBonusPremium]
    remuneration_boundaries: list[RemunerationBoundary]
    remuneration_tables: dict[str, list[RemunerationTable]]
    salary_deduction: dict[int, list[SalaryDeductionBracket]]
    basic_deduction: dict[int, list[BasicDeductionBracket]]
    income_tax_brackets: dict[int, list[IncomeTaxBracket]]
    resident_tax_brackets: dict[int, list[ResidentTaxBracket]]
    resident_tax_per_capita: dict[int, ResidentTaxPerCapita]
    resident_tax_exemption: dict[tuple[int, int], ResidentTaxExemption]
    resident_tax_adjustments: dict[int, list[ResidentTaxAdjustment]]
    special_income_tax: dict[int, list[SpecialIncomeTaxRate]]
    income_tax_reduction: dict[int, TaxReduction]
    resident_tax_reduction: dict[int, TaxReduction]

    @property
    def available_years(self) -> list[int]:
        """すべての必須テーブルが揃っている年（昇順）。"""
        required: tuple[set[int], ...] = (
            {year for year, _ in self.health_insurance},
            set(self.pension),
            set(self.employment_insurance),
            set(self.workers_accident),
            set(self.child_care_contribution),
            set(self.salary_deduction),
            set(self.basic_deduction),
            set(self.income_tax_brackets),
            set(self.resident_tax_brackets),
            set(self.resident_tax_per_capita),
        )
        # 標準報酬月額表は年ではなく valid_from で持つため、年の集合には現れない。
        # 適用できる表がない年を除いておかないと for_year() で落ちる。
        return sorted(year for year in set.intersection(*required) if self._has_all_grade_tables(year))

    def _has_all_grade_tables(self, year: int) -> bool:
        """対象年に適用できる標準報酬月額表が、読み込んだ全制度分そろっているか。

        現在の制度は健康保険と厚生年金の 2 つだが、`remuneration_tables` に載っているもの
        すべてを対象にするため、制度が増えれば自動的に検査対象に入る。
        """
        return all(any(table.valid_from <= year for table in tables) for tables in self.remuneration_tables.values())

    def expand(self, table: RemunerationTable) -> tuple[RemunerationGrade, ...]:
        """表定義と区切りマスタから等級を組み立てる。

        下限は 1 つ前の等級の上限から導く。最低等級に下限はなく、最高等級に上限はない。
        """
        boundaries = sorted(self.remuneration_boundaries, key=lambda b: b.standard_amount)
        selected = [
            b
            for b in boundaries
            if table.min_amount <= b.standard_amount <= table.max_amount
            # 択一の等級（92,000 円）は、その表の最低等級であるときだけ使う。
            and (not b.only_as_minimum or b.standard_amount == table.min_amount)
        ]
        if not selected or selected[0].standard_amount != table.min_amount:
            raise ValueError(f"標準報酬月額 {table.min_amount:,} 円が区切りマスタにない")
        if selected[-1].standard_amount != table.max_amount:
            raise ValueError(f"標準報酬月額 {table.max_amount:,} 円が区切りマスタにない")

        grades: list[RemunerationGrade] = []
        for index, boundary in enumerate(selected):
            is_last = index == len(selected) - 1
            if not is_last and boundary.upper_bound is None:
                raise ValueError(f"標準報酬月額 {boundary.standard_amount:,} 円に上限が登録されていない")
            grades.append(
                RemunerationGrade(
                    grade=index + 1,
                    standard_amount=boundary.standard_amount,
                    lower_bound=None if index == 0 else selected[index - 1].upper_bound,
                    upper_bound=None if is_last else boundary.upper_bound,
                )
            )
        return tuple(grades)

    def table_for(self, scheme: str, year: int) -> RemunerationTable:
        """対象年に適用される表定義（`valid_from` が年以下で最大のもの）を返す。"""
        tables = self.remuneration_tables.get(scheme)
        if tables is None:
            known = ", ".join(sorted(self.remuneration_tables))
            raise ValueError(f"標準報酬月額表の制度名が不正: {scheme}（有効な値: {known}）")
        candidates = [t for t in tables if t.valid_from <= year]
        if not candidates:
            raise ValueError(f"{year} 年に適用できる標準報酬月額表（{scheme}）がない")
        return max(candidates, key=lambda t: t.valid_from)

    def _grades(self, scheme: str, year: int) -> tuple[RemunerationGrade, ...]:
        """対象年に適用される標準報酬月額表を等級の並びとして返す。"""
        return self.expand(self.table_for(scheme, year))

    def health_insurance_for(self, year: int, prefecture: str) -> HealthInsuranceRate:
        """健康保険料率を引く。都道府県別の行が無ければ全国一律の行へ落とす。

        都道府県単位保険料率は平成 21 年 9 月分からで、それ以前は「全国」の行しかない。
        """
        rate = self.health_insurance.get((year, prefecture)) or self.health_insurance.get((year, NATIONWIDE))
        if rate is None:
            raise ValueError(f"{year} 年・{prefecture} の健康保険料率が未収録")
        return rate

    def exemption_for(self, year: int, area_grade: int) -> ResidentTaxExemption:
        """住民税の非課税限度額を引く。級地区分は 1〜3。"""
        exemption = self.resident_tax_exemption.get((year, area_grade))
        if exemption is None:
            raise ValueError(f"{year} 年・{area_grade} 級地の住民税の非課税限度額が未収録")
        return exemption

    def for_year(self, year: int, conditions: Conditions = DEFAULT_CONDITIONS) -> YearSystem:
        """1 年分の制度パラメータを組み立てる。

        地域によって変わる制度だけが `conditions` を見る。現在は都道府県（健康保険料率）と
        級地区分（住民税の均等割の非課税限度額）の 2 つ。既定は Issue #1 の固定条件。

        **条件の軸が増えても引数を増やさない**ため、個々の値ではなく `Conditions` を受け取る。
        """
        if not any(y == year for y, _ in self.health_insurance):
            raise ValueError(f"{year} 年の制度データが未収録: health_insurance_rate")
        if not any(y == year for y, _ in self.resident_tax_exemption):
            raise ValueError(f"{year} 年の制度データが未収録: resident_tax_exemption")
        missing = [
            name
            for name, table in (
                ("pension_rate", self.pension),
                ("employment_insurance_rate", self.employment_insurance),
                ("workers_accident_rate", self.workers_accident),
                ("child_care_contribution_rate", self.child_care_contribution),
                ("salary_income_deduction", self.salary_deduction),
                ("basic_deduction", self.basic_deduction),
                ("income_tax_brackets", self.income_tax_brackets),
                ("resident_tax_brackets", self.resident_tax_brackets),
                ("resident_tax_per_capita", self.resident_tax_per_capita),
            )
            if year not in table
        ]
        if missing:
            raise ValueError(f"{year} 年の制度データが未収録: {', '.join(missing)}")

        return YearSystem(
            year=year,
            health_insurance=self.health_insurance_for(year, conditions.prefecture),
            pension=self.pension[year],
            employment_insurance=self.employment_insurance[year],
            workers_accident=self.workers_accident[year],
            child_care_contribution=self.child_care_contribution[year],
            child_care_support=self.child_care_support.get(year),
            long_term_care=self.long_term_care.get(year),
            health_bonus_limit=self.standard_bonus_limit.get((year, "health")),
            pension_bonus_limit=self.standard_bonus_limit.get((year, "pension")),
            health_special_premium=self.special_bonus_premium.get((year, "health")),
            pension_special_premium=self.special_bonus_premium.get((year, "pension")),
            health_grades=self._grades("health", year),
            pension_grades=self._grades("pension", year),
            salary_deduction=tuple(self.salary_deduction[year]),
            basic_deduction=tuple(self.basic_deduction[year]),
            income_tax_brackets=tuple(self.income_tax_brackets[year]),
            resident_tax_brackets=tuple(self.resident_tax_brackets[year]),
            resident_tax_per_capita=self.resident_tax_per_capita[year],
            resident_tax_exemption=self.exemption_for(year, conditions.area_grade),
            resident_tax_adjustments=tuple(self.resident_tax_adjustments.get(year, ())),
            special_income_tax=tuple(self.special_income_tax.get(year, ())),
            income_tax_reduction=self.income_tax_reduction.get(year),
            resident_tax_reduction=self.resident_tax_reduction.get(year),
        )


def load_system_data(raw_dir: Path) -> SystemData:
    """`data/raw` 配下の CSV をまとめて読み込む。"""
    return SystemData(
        health_insurance=_by_year_and_prefecture(_load(raw_dir / HEALTH_INSURANCE_FILE, HealthInsuranceRate)),
        pension=_by_year(_load(raw_dir / PENSION_FILE, PensionRate)),
        employment_insurance=_by_year(_load(raw_dir / EMPLOYMENT_INSURANCE_FILE, EmploymentInsuranceRate)),
        workers_accident=_by_year(_load(raw_dir / WORKERS_ACCIDENT_FILE, WorkersAccidentRate)),
        child_care_contribution=_by_year(_load(raw_dir / CHILD_CARE_CONTRIBUTION_FILE, ChildCareContributionRate)),
        child_care_support=_by_year(_load(raw_dir / CHILD_CARE_SUPPORT_FILE, ChildCareSupportLevy)),
        long_term_care=_by_year(_load(raw_dir / LONG_TERM_CARE_FILE, LongTermCareRate)),
        standard_bonus_limit=_by_year_and_scheme(_load(raw_dir / STANDARD_BONUS_LIMIT_FILE, StandardBonusLimit)),
        special_bonus_premium=_by_year_and_scheme(_load(raw_dir / SPECIAL_BONUS_PREMIUM_FILE, SpecialBonusPremium)),
        remuneration_boundaries=_load(raw_dir / REMUNERATION_GRADE_FILE, RemunerationBoundary),
        remuneration_tables={
            scheme: _load(raw_dir / filename, RemunerationTable)
            for scheme, filename in REMUNERATION_TABLE_FILES.items()
        },
        salary_deduction=_grouped_by_year(_load(raw_dir / SALARY_DEDUCTION_FILE, SalaryDeductionBracket)),
        basic_deduction=_grouped_by_year(_load(raw_dir / BASIC_DEDUCTION_FILE, BasicDeductionBracket)),
        income_tax_brackets=_grouped_by_year(_load(raw_dir / INCOME_TAX_FILE, IncomeTaxBracket)),
        resident_tax_brackets=_grouped_by_year(_load(raw_dir / RESIDENT_TAX_BRACKET_FILE, ResidentTaxBracket)),
        resident_tax_per_capita=_by_year(_load(raw_dir / RESIDENT_TAX_PER_CAPITA_FILE, ResidentTaxPerCapita)),
        resident_tax_exemption=_by_year_and_area_grade(
            _load(raw_dir / RESIDENT_TAX_EXEMPTION_FILE, ResidentTaxExemption)
        ),
        resident_tax_adjustments=_grouped_by_year(_load(raw_dir / RESIDENT_TAX_ADJUSTMENT_FILE, ResidentTaxAdjustment)),
        special_income_tax=_grouped_by_year(_load(raw_dir / SPECIAL_INCOME_TAX_FILE, SpecialIncomeTaxRate)),
        income_tax_reduction=_by_year(_load(raw_dir / INCOME_TAX_REDUCTION_FILE, TaxReduction)),
        resident_tax_reduction=_by_year(_load(raw_dir / RESIDENT_TAX_REDUCTION_FILE, TaxReduction)),
    )
