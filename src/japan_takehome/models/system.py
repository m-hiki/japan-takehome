"""制度パラメータのモデル。

`data/raw` の各 CSV が 1 対 1 で対応する。料率は誤差の混入を避けるため `Decimal` で保持する。
各レコードは `source`（出典）を必須とし、生データだけを見ても根拠を追えるようにする。
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Scheme = Literal["health", "pension"]


class _Record(BaseModel):
    """制度データ共通の基底（不変・出典必須）。"""

    model_config = ConfigDict(frozen=True)

    source: str = Field(min_length=1, description="出典（機関名と資料名）")


class YearRecord(_Record):
    """対象年で引く制度データの基底（ローダが年で索引するための共通の型）。"""

    year: int


class HealthInsuranceRate(YearRecord):
    """健康保険料率（協会けんぽ 東京都、介護保険第 2 号被保険者に該当しない場合）。"""

    total_rate: Decimal = Field(gt=0, description="労使合計の保険料率")
    employee_share: Decimal = Field(gt=0, le=1, description="被保険者の負担割合（労使折半なら 0.5）")


class PensionRate(YearRecord):
    """厚生年金保険料率（一般の被保険者）。"""

    total_rate: Decimal = Field(gt=0, description="労使合計の保険料率")
    employee_share: Decimal = Field(gt=0, le=1, description="被保険者の負担割合（労使折半なら 0.5）")


class EmploymentInsuranceRate(YearRecord):
    """雇用保険料率（一般の事業）。

    健康保険・厚生年金と違い**労使で料率が異なる**（雇用保険二事業の分は事業主のみが負担する）ため、
    負担割合ではなく双方の料率をそのまま持つ。
    """

    employee_rate: Decimal = Field(gt=0, description="労働者負担の保険料率（失業等給付・育児休業給付分）")
    employer_rate: Decimal = Field(gt=0, description="事業主負担の保険料率（失業等給付分 + 雇用保険二事業分）")


class RemunerationGrade(_Record):
    """標準報酬月額表の 1 等級。

    ある年に適用される表は「`valid_from` が対象年以下で最大のもの」を選ぶ。
    """

    scheme: Scheme = Field(description="health（健康保険）または pension（厚生年金）")
    valid_from: int = Field(description="その年の基準日（4 月 1 日）時点でこの表が適用される最初の年")
    grade: int = Field(gt=0)
    lower_bound: int | None = Field(default=None, description="報酬月額の下限（None は下限なし）")
    upper_bound: int | None = Field(default=None, description="報酬月額の上限（None は上限なし）")
    standard_amount: int = Field(gt=0, description="標準報酬月額")


class SalaryDeductionBracket(YearRecord):
    """給与所得控除の速算表 1 行。控除額 = 給与収入 × `rate` + `addition`。"""

    upper_bound: int | None = Field(default=None, description="給与収入の上限（None は上限なし）")
    rate: Decimal = Field(ge=0)
    addition: int = Field(description="加算額（定額のみの区分は rate=0 でこの額だけを使う）")


class BasicDeductionBracket(YearRecord):
    """基礎控除（所得税・住民税）。

    2020 年以降は合計所得金額に応じて逓減し、2025 年分では上乗せ特例により段階が増える。
    そのため単一の額ではなく合計所得金額で区切る表として持つ。
    """

    upper_bound: int | None = Field(default=None, description="合計所得金額の上限（None は上限なし）")
    income_tax: int = Field(ge=0, description="所得税の基礎控除額")
    resident_tax: int = Field(ge=0, description="住民税の基礎控除額")


class IncomeTaxBracket(YearRecord):
    """所得税の速算表 1 行。税額 = 課税所得 × `rate` - `deduction`。"""

    upper_bound: int | None = Field(default=None, description="課税所得金額の上限（None は上限なし）")
    rate: Decimal = Field(ge=0)
    deduction: int = Field(ge=0, description="速算表の控除額")


class ResidentTaxBracket(YearRecord):
    """住民税所得割の速算表 1 行（2007 年の税源移譲前は累進、以後は一律 10%）。"""

    upper_bound: int | None = Field(default=None, description="課税所得金額の上限（None は上限なし）")
    rate: Decimal = Field(ge=0)
    deduction: int = Field(ge=0, description="速算表の控除額")


class ResidentTaxParams(YearRecord):
    """住民税のうち速算表以外のパラメータ（東京都特別区）。"""

    per_capita: int = Field(ge=0, description="均等割の年額（森林環境税・復興財源の上乗せを含む）")
    has_adjustment_deduction: bool = Field(description="調整控除の適用有無（2007 年の税源移譲以後は True）")
    adjustment_deduction_basis: int = Field(
        default=0, ge=0, description="調整控除の基礎となる人的控除額の差（本条件では基礎控除の差のみ）"
    )


class SpecialIncomeTaxRate(YearRecord):
    """復興特別所得税。税額 = 基準所得税額 × `rate`（2013〜2037 年）。"""

    rate: Decimal = Field(ge=0)


class TaxReduction(YearRecord):
    """定率減税・特別減税。税額 × `rate`（上限 `cap`）を税額から差し引く。"""

    name: str = Field(min_length=1)
    income_tax_rate: Decimal = Field(ge=0)
    income_tax_cap: int = Field(ge=0)
    resident_tax_rate: Decimal = Field(ge=0)
    resident_tax_cap: int = Field(ge=0)


class YearSystem(BaseModel):
    """ある 1 年に適用される制度パラメータ一式。

    計算関数はこのオブジェクトだけを受け取り、`data/raw` の存在を知らない（ロジックとデータの分離）。
    """

    model_config = ConfigDict(frozen=True)

    year: int
    health_insurance: HealthInsuranceRate
    pension: PensionRate
    employment_insurance: EmploymentInsuranceRate
    health_grades: tuple[RemunerationGrade, ...]
    pension_grades: tuple[RemunerationGrade, ...]
    salary_deduction: tuple[SalaryDeductionBracket, ...]
    basic_deduction: tuple[BasicDeductionBracket, ...]
    income_tax_brackets: tuple[IncomeTaxBracket, ...]
    resident_tax_brackets: tuple[ResidentTaxBracket, ...]
    resident_tax: ResidentTaxParams
    special_income_tax: SpecialIncomeTaxRate | None = None
    tax_reduction: TaxReduction | None = None

    @model_validator(mode="after")
    def _validate_tables_present(self) -> "YearSystem":
        empty = [
            name
            for name, table in (
                ("health_grades", self.health_grades),
                ("pension_grades", self.pension_grades),
                ("salary_deduction", self.salary_deduction),
                ("basic_deduction", self.basic_deduction),
                ("income_tax_brackets", self.income_tax_brackets),
                ("resident_tax_brackets", self.resident_tax_brackets),
            )
            if not table
        ]
        if empty:
            raise ValueError(f"{self.year} 年の制度データが不足している: {', '.join(empty)}")
        return self
