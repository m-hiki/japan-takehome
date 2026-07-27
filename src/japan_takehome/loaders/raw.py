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

from japan_takehome.models.system import (
    BasicDeductionBracket,
    EmploymentInsuranceRate,
    HealthInsuranceRate,
    IncomeTaxBracket,
    PensionRate,
    RemunerationGrade,
    ResidentTaxBracket,
    ResidentTaxParams,
    SalaryDeductionBracket,
    SpecialIncomeTaxRate,
    TaxReduction,
    YearRecord,
    YearSystem,
)

HEALTH_INSURANCE_FILE = "health_insurance_rate.csv"
PENSION_FILE = "pension_rate.csv"
EMPLOYMENT_INSURANCE_FILE = "employment_insurance_rate.csv"
REMUNERATION_FILE = "standard_remuneration.csv"
SALARY_DEDUCTION_FILE = "salary_income_deduction.csv"
BASIC_DEDUCTION_FILE = "basic_deduction.csv"
INCOME_TAX_FILE = "income_tax_brackets.csv"
RESIDENT_TAX_BRACKET_FILE = "resident_tax_brackets.csv"
RESIDENT_TAX_PARAMS_FILE = "resident_tax_params.csv"
SPECIAL_INCOME_TAX_FILE = "special_income_tax.csv"
TAX_REDUCTION_FILE = "tax_reduction.csv"


def _read_rows(path: Path) -> Iterator[dict[str, Any]]:
    """CSV を 1 行ずつ読む。空文字は `None`（値なし）として扱う。"""
    if not path.is_file():
        raise FileNotFoundError(f"制度データが見つからない: {path}")
    with path.open(encoding="utf-8", newline="") as handle:
        for line_no, row in enumerate(csv.DictReader(handle), start=2):
            yield {key: (value if value not in ("", None) else None) for key, value in row.items()} | {
                "__line__": line_no
            }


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


def _grouped_by_year[ModelT: YearRecord](records: list[ModelT]) -> dict[int, list[ModelT]]:
    """1 年に複数行を持つ表（速算表など）を年でまとめる。"""
    grouped: dict[int, list[ModelT]] = defaultdict(list)
    for record in records:
        grouped[record.year].append(record)
    return dict(grouped)


class SystemData(BaseModel):
    """`data/raw` 全体。年を指定して `YearSystem` を切り出す。"""

    health_insurance: dict[int, HealthInsuranceRate]
    pension: dict[int, PensionRate]
    employment_insurance: dict[int, EmploymentInsuranceRate]
    remuneration: list[RemunerationGrade]
    salary_deduction: dict[int, list[SalaryDeductionBracket]]
    basic_deduction: dict[int, list[BasicDeductionBracket]]
    income_tax_brackets: dict[int, list[IncomeTaxBracket]]
    resident_tax_brackets: dict[int, list[ResidentTaxBracket]]
    resident_tax_params: dict[int, ResidentTaxParams]
    special_income_tax: dict[int, SpecialIncomeTaxRate]
    tax_reduction: dict[int, TaxReduction]

    @property
    def available_years(self) -> list[int]:
        """すべての必須テーブルが揃っている年（昇順）。"""
        required: tuple[set[int], ...] = (
            set(self.health_insurance),
            set(self.pension),
            set(self.employment_insurance),
            set(self.salary_deduction),
            set(self.basic_deduction),
            set(self.income_tax_brackets),
            set(self.resident_tax_brackets),
            set(self.resident_tax_params),
        )
        return sorted(set.intersection(*required))

    def _grades(self, scheme: str, year: int) -> tuple[RemunerationGrade, ...]:
        """対象年に適用される標準報酬月額表（`valid_from` が年以下で最大のもの）を返す。"""
        candidates = [g for g in self.remuneration if g.scheme == scheme and g.valid_from <= year]
        if not candidates:
            raise ValueError(f"{year} 年に適用できる標準報酬月額表（{scheme}）がない")
        valid_from = max(g.valid_from for g in candidates)
        return tuple(sorted((g for g in candidates if g.valid_from == valid_from), key=lambda g: g.grade))

    def for_year(self, year: int) -> YearSystem:
        """1 年分の制度パラメータを組み立てる。"""
        missing = [
            name
            for name, table in (
                ("health_insurance_rate", self.health_insurance),
                ("pension_rate", self.pension),
                ("employment_insurance_rate", self.employment_insurance),
                ("salary_income_deduction", self.salary_deduction),
                ("basic_deduction", self.basic_deduction),
                ("income_tax_brackets", self.income_tax_brackets),
                ("resident_tax_brackets", self.resident_tax_brackets),
                ("resident_tax_params", self.resident_tax_params),
            )
            if year not in table
        ]
        if missing:
            raise ValueError(f"{year} 年の制度データが未収録: {', '.join(missing)}")

        return YearSystem(
            year=year,
            health_insurance=self.health_insurance[year],
            pension=self.pension[year],
            employment_insurance=self.employment_insurance[year],
            health_grades=self._grades("health", year),
            pension_grades=self._grades("pension", year),
            salary_deduction=tuple(self.salary_deduction[year]),
            basic_deduction=tuple(self.basic_deduction[year]),
            income_tax_brackets=tuple(self.income_tax_brackets[year]),
            resident_tax_brackets=tuple(self.resident_tax_brackets[year]),
            resident_tax=self.resident_tax_params[year],
            special_income_tax=self.special_income_tax.get(year),
            tax_reduction=self.tax_reduction.get(year),
        )


def load_system_data(raw_dir: Path) -> SystemData:
    """`data/raw` 配下の CSV をまとめて読み込む。"""
    return SystemData(
        health_insurance=_by_year(_load(raw_dir / HEALTH_INSURANCE_FILE, HealthInsuranceRate)),
        pension=_by_year(_load(raw_dir / PENSION_FILE, PensionRate)),
        employment_insurance=_by_year(_load(raw_dir / EMPLOYMENT_INSURANCE_FILE, EmploymentInsuranceRate)),
        remuneration=_load(raw_dir / REMUNERATION_FILE, RemunerationGrade),
        salary_deduction=_grouped_by_year(_load(raw_dir / SALARY_DEDUCTION_FILE, SalaryDeductionBracket)),
        basic_deduction=_grouped_by_year(_load(raw_dir / BASIC_DEDUCTION_FILE, BasicDeductionBracket)),
        income_tax_brackets=_grouped_by_year(_load(raw_dir / INCOME_TAX_FILE, IncomeTaxBracket)),
        resident_tax_brackets=_grouped_by_year(_load(raw_dir / RESIDENT_TAX_BRACKET_FILE, ResidentTaxBracket)),
        resident_tax_params=_by_year(_load(raw_dir / RESIDENT_TAX_PARAMS_FILE, ResidentTaxParams)),
        special_income_tax=_by_year(_load(raw_dir / SPECIAL_INCOME_TAX_FILE, SpecialIncomeTaxRate)),
        tax_reduction=_by_year(_load(raw_dir / TAX_REDUCTION_FILE, TaxReduction)),
    )
