"""制度パラメータのモデル。

`data/raw` の各 CSV が 1 対 1 で対応する。料率は誤差の混入を避けるため `Decimal` で保持する。
各レコードは `source`（出典）を必須とし、生データだけを見ても根拠を追えるようにする。
"""

from decimal import Decimal
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    """制度データ共通の基底（不変・出典必須）。

    `data/raw` の全レコードがこれを継承する。年を持つものは `YearRecord`。
    """

    model_config = ConfigDict(frozen=True)

    source: str = Field(min_length=1, description="出典（機関名と資料名）")


class YearRecord(Record):
    """対象年で引く制度データの基底（ローダが年で索引するための共通の型）。"""

    year: int


class HealthInsuranceRate(YearRecord):
    """健康保険料率（協会けんぽ）。

    **都道府県単位保険料率は平成 21 年 9 月分から。**それ以前は政府管掌健康保険で全国一律
    だったため、1995〜2009 年は `prefecture` が `"全国"` の行が 1 つだけある。2010 年以降は
    47 都道府県の行がある（基準日が 4 月 1 日なので、2009 年は 9 月改定の前にあたり全国一律）。

    引くときは `(年, 都道府県)` を探し、無ければ `(年, "全国")` にフォールバックする
    （`SystemData.health_insurance_for`）。
    """

    prefecture: str = Field(min_length=1, description="都道府県名。全国一律の期間は「全国」")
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


class LongTermCareRate(YearRecord):
    """介護保険料率（第 2 号被保険者・40〜64 歳）。全国一律で都道府県による差はない。

    **健康保険料に上乗せ**して徴収される。賦課標準は健康保険の標準報酬月額で、**労使折半**。

    介護保険制度の創設は平成 12 年（2000 年）4 月なので、**1995〜1999 年には行がない**。
    行がない年は 40 歳以上でも介護保険料が発生しない。2000 年以降のすべての収録年に行が
    あることは `test_loaders.py` で検査している（年を足したときの入れ忘れを防ぐ）。
    """

    total_rate: Decimal = Field(gt=0, description="労使合計の介護保険料率")
    employee_share: Decimal = Field(gt=0, le=1, description="被保険者の負担割合（労使折半なら 0.5）")


class ChildCareSupportLevy(YearRecord):
    """子ども・子育て支援金の率（2026 年 4 月〜）。

    少子化対策の財源として**医療保険料に上乗せ**して徴収される。**労使折半**なので
    本人負担が発生し、手取りが減る。賦課標準は**健康保険の標準報酬月額**
    （協会けんぽの保険料額表で健康保険と同じ 58,000 円の等級から掲載されている）。

    名前の似た `ChildCareContributionRate`（児童手当拠出金／子ども・子育て拠出金）とは別制度で、
    あちらは事業主が全額を負担し、厚生年金の標準報酬月額に掛かる。混同しないよう表を分ける。

    2026 年度 0.23% から段階的に引き上げられる予定（Issue #26）。
    """

    total_rate: Decimal = Field(gt=0, description="労使合計の支援金率")
    employee_share: Decimal = Field(gt=0, le=1, description="被保険者の負担割合（労使折半なら 0.5）")


class WorkersAccidentRate(YearRecord):
    """労災保険料率。**事業主が全額を負担する**ため被保険者負担割合を持たない。

    料率は業種別で、令和 6 年 4 月施行の表では 2.5/1000 から 88/1000 まで 35 倍の幅がある。
    本データセットは固定条件として事務職を含む「その他の各種事業」だけを収録するため、
    **年で一意に引ける**（`business_type` はどの業種の料率かを記録するだけで、引くのに使わない）。
    固定条件そのものは `Conditions.business_type` が宣言しており、両者が一致することは
    `test_loaders.py` で検査している。業種を増やすなら年だけでは引けなくなるので、
    そのときはローダの持ち方から変える（`docs/assumptions.md`）。

    標準報酬月額ではなく**賃金総額**（本データセットでは年収）に掛ける点が健康保険・厚生年金と異なる。
    """

    business_type: str = Field(min_length=1, description="労災保険率表の事業の種類")
    rate: Decimal = Field(gt=0, description="労災保険率（事業主が全額負担）")


class ChildCareContributionRate(YearRecord):
    """児童手当拠出金（〜2014 年）／子ども・子育て拠出金（2015 年〜）の料率。

    **事業主が全額を負担する**ため被保険者負担割合を持たない。厚生年金保険料と併せて徴収されるが
    年金ではなく、児童手当・保育などの財源になる。子どもがいない被用者の分も事業主が納める。

    2015 年 4 月に根拠法が児童手当法から子ども・子育て支援法へ移り名称が変わった。制度としては
    連続しているため 1 つの表で持ち、どちらの名称かは `name` に記録する。

    賦課標準は標準報酬月額（と標準賞与額。本データセットは賞与なしのため月額のみ）。
    """

    name: str = Field(min_length=1, description="制度の名称（児童手当拠出金 / 子ども・子育て拠出金）")
    rate: Decimal = Field(gt=0, description="拠出金率（事業主が全額負担）")


class StandardBonusLimit(YearRecord):
    """標準賞与額の上限（総報酬制の 2003 年 4 月〜）。

    賞与に月額と同じ料率が掛かるようになったのは 2003 年 4 月の総報酬制からで、**1995〜2002 年には
    行がない**。その期間は賞与に `SpecialBonusPremium`（特別保険料）が掛かる。

    **上限の効き方が健康保険と厚生年金で違う。**厚生年金は一貫して「その月に受けた賞与額」を単位に
    決定するのに対し、健康保険は 2003〜2006 年が同じ月単位で、2007 年に年度累計へ移った。
    条文は回数を数えておらず月を単位にしているため、同じ月に 2 回支給されれば合算される。

    賦課標準を共有する制度もこの上限に従う。介護保険料と子ども・子育て支援金は健康保険の
    標準賞与額に、子ども・子育て拠出金は厚生年金の標準賞与額に掛かる（Issue #65）。
    """

    scheme: Literal["health", "pension"] = Field(description="制度（health = 健康保険 / pension = 厚生年金）")
    limit: int = Field(gt=0, description="標準賞与額の上限（円）")
    limit_type: Literal["monthly", "annual"] = Field(
        description="上限の単位（monthly = 賞与を受けた月ごと / annual = 年度累計）"
    )


class SpecialBonusPremium(YearRecord):
    """特別保険料の率（総報酬制より前の 1995〜2002 年）。

    総報酬制の前も**賞与に負担がなかったわけではなく**、月額とは別枠の低率（千分の十）が
    掛かっていた。年金給付や傷病手当金には反映されず、標準賞与額という概念も上限もない。
    2003 年 4 月の総報酬制で廃止されたため、**2003 年以降には行がない**（Issue #64）。

    **健康保険は労使の率が非対称になる。**161 条 1 項本文の準用で折半したうえで被保険者負担分の
    5 分の 2 が免除され、免除分を国庫が補助するため、本人 千分の三・事業主 千分の五・国庫
    千分の二になる。「事業主負担 = 労使合計 − 本人負担」では求められないので、雇用保険と同じく
    双方の率をそのまま持つ。厚生年金には免除の但書がなく素直に折半（各 千分の五）。

    健康保険の特別保険料は 1978 年から、厚生年金は 1995 年 4 月からで**創設が 17 年ずれている**が、
    本データセットの対象期間（1995 年〜）では両方とも全年にある。
    """

    scheme: Literal["health", "pension"] = Field(description="制度（health = 健康保険 / pension = 厚生年金）")
    employee_rate: Decimal = Field(gt=0, description="被保険者負担の特別保険料率")
    employer_rate: Decimal = Field(gt=0, description="事業主負担の特別保険料率")


class RemunerationBoundary(Record):
    """標準報酬月額 1 つ分の区切り（`remuneration_grades.csv` の 1 行）。

    報酬月額から標準報酬月額への対応は**健康保険と厚生年金で共通**であり、期間によっても
    変わらない。変わるのは「どの等級が存在するか」だけなので、区切りは 1 つのマスタで持つ。

    保持するのは上限のみ。下限は表の中で 1 つ前の等級の上限から導く。こうすると
    88,000 円と 92,000 円のように択一で使われる等級があっても矛盾が起きない
    （98,000 円の下限は前の等級に応じて 93,000 円にも 95,000 円にもなる）。
    """

    standard_amount: int = Field(gt=0, description="標準報酬月額")
    upper_bound: int | None = Field(
        default=None, description="報酬月額の上限。最高等級としてしか使われない額は空でよい"
    )
    only_as_minimum: bool = Field(
        default=False,
        description=(
            "最低等級としてのみ現れる額か。92,000 円は 88,000 円と択一で、"
            "88,000 円始まりの表には現れないため True にする"
        ),
    )


class RemunerationTable(Record):
    """ある期間に適用される標準報酬月額表の定義（`remuneration_tables_*.csv` の 1 行）。

    等級を並べるのではなく、マスタのどこからどこまでを使うかだけを持つ。
    ある年に適用される表は「`valid_from` が対象年以下で最大のもの」を選ぶ。
    """

    valid_from: int = Field(description="その年の基準日（4 月 1 日）時点でこの表が適用される最初の年")
    min_amount: int = Field(gt=0, description="最低等級の標準報酬月額")
    max_amount: int = Field(gt=0, description="最高等級の標準報酬月額")

    @model_validator(mode="after")
    def _validate_range(self) -> "RemunerationTable":
        if self.min_amount >= self.max_amount:
            raise ValueError(f"{self.valid_from} 年の表の範囲が不正: {self.min_amount} 〜 {self.max_amount}")
        return self


class RemunerationGrade(BaseModel):
    """マスタと表定義から組み立てた 1 等級。CSV には現れない（計算に渡すための形）。"""

    model_config = ConfigDict(frozen=True)

    grade: int = Field(gt=0)
    standard_amount: int = Field(gt=0)
    lower_bound: int | None = Field(default=None, description="報酬月額の下限（None は下限なし）")
    upper_bound: int | None = Field(default=None, description="報酬月額の上限（None は上限なし）")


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
    """住民税所得割の速算表 1 行（2007 年の税源移譲前は累進、以後は一律 10%）。

    **内訳は税源移譲以後（データ上の 2006 年〜）だけ持つ。**それ以前の 3 段階を道府県民税と
    市町村民税へどう割るかは一次資料に到達できていないため空にしてある。
    `source` に印は付けない（印は行単位なので、出典のある `rate` まで未確定に見えてしまう）。
    """

    upper_bound: int | None = Field(default=None, description="課税所得金額の上限（None は上限なし）")
    rate: Decimal = Field(ge=0)
    deduction: int = Field(ge=0, description="速算表の控除額")
    prefectural_rate: Decimal | None = Field(default=None, ge=0, description="道府県民税ぶんの税率")
    municipal_rate: Decimal | None = Field(default=None, ge=0, description="市町村民税ぶんの税率")

    @model_validator(mode="after")
    def _breakdown_matches_rate(self) -> "ResidentTaxBracket":
        """内訳を持つなら合計が `rate` と一致すること。

        **片方だけ持つことは許さない。**按分の計算が黙って偏る。
        """
        parts = (self.prefectural_rate, self.municipal_rate)
        if all(part is None for part in parts):
            return self
        if any(part is None for part in parts):
            raise ValueError(f"{self.year} 年: 所得割の内訳は道府県民税と市町村民税を揃えて持つ")
        total = cast(Decimal, self.prefectural_rate) + cast(Decimal, self.municipal_rate)
        if total != self.rate:
            raise ValueError(f"{self.year} 年: 所得割の内訳の合計 {total} が税率 {self.rate} と一致しない")
        return self


class ResidentTaxPerCapita(YearRecord):
    """住民税の均等割（東京都特別区）。

    **森林環境税は国税**で、住民税ではない。均等割と併せて徴収されているだけなので、
    内訳では区別する（`docs/assumptions.md` の «森林環境税は住民税に含めて扱う»）。
    """

    per_capita: int = Field(ge=0, description="均等割の年額（森林環境税・復興財源の上乗せを含む）")
    prefectural: int = Field(ge=0, description="道府県民税ぶんの均等割（復興財源の上乗せを含む）")
    municipal: int = Field(ge=0, description="市町村民税ぶんの均等割（復興財源の上乗せを含む）")
    forest_environment: int = Field(ge=0, description="森林環境税（国税。2024 年度分から 1,000 円）")

    @model_validator(mode="after")
    def _breakdown_matches_total(self) -> "ResidentTaxPerCapita":
        """内訳の合計が `per_capita` と一致すること。**ここが崩れると既存の値が動く。**"""
        total = self.prefectural + self.municipal + self.forest_environment
        if total != self.per_capita:
            raise ValueError(f"{self.year} 年: 均等割の内訳の合計 {total} が {self.per_capita} と一致しない")
        return self


class ResidentTaxExemption(YearRecord):
    """住民税の非課税限度額。**均等割と所得割で別の額**を持つ。

    合計所得金額が限度額**以下**なら課さない。判定は 2 段階で、均等割の限度額のほうが
    低いか等しいため「均等割のみ課税」の帯ができる。

    **均等割は級地区分で変わり、所得割は変わらない。**
    均等割は地方税法第 295 条第 3 項を受けた条例で定め、政令・総務省令が
    「基本額 35 万円 × 級地区分の率 + 10 万円」を参酌基準としている
    （率は 1 級地 1.0 / 2 級地 0.9 / 3 級地 0.8。**10 万円には率を掛けない**）。
    所得割は地方税法附則第 3 条の 3 が 35 万円と直接定めており、級地も条例も入らない。

    本来はどちらも「基本額 × 世帯人員数 + 10 万円 + 加算額」で、加算額は均等割 21 万円・
    所得割 32 万円と異なる。ただし**加算額は扶養親族等がいる場合にのみ付く**ため、
    固定条件（扶養なし・配偶者なし）では基本額 + 10 万円だけになる。

    限度額は**合計所得金額**で判定するので、給与所得控除が動くと給与収入ベースの
    非課税ラインも動く（1 級地の令和 8 年度分は給与収入 110 万円、令和 9 年度分は 119 万円）。
    """

    area_grade: int = Field(ge=1, le=3, description="生活保護基準の級地区分（1〜3）。東京都特別区は 1")
    per_capita_limit: int = Field(gt=0, description="均等割の非課税限度額（合計所得金額）")
    income_levy_limit: int = Field(gt=0, description="所得割の非課税限度額（合計所得金額。級地による差はない）")


class ResidentTaxAdjustment(YearRecord):
    """調整控除の基礎となる人的控除 1 つ分の差額（所得税の控除額 − 住民税の控除額）。

    調整控除は人的控除の差の**合計**を基礎に計算する。控除の種類ごとに差額が法令で定められて
    おり（基礎控除 5 万円、一般の扶養控除 5 万円、特定扶養控除 18 万円 など）、合計は納税者の
    条件によって変わる。そのため合計値ではなく種類ごとの行として持ち、計算側で合計する。

    現在は固定条件（扶養なし・配偶者なし）のため、誰にでも適用される基礎控除の行だけがある。
    扶養・配偶者を扱えるようにする際は、種類を足すのと同時に `Conditions` に応じて
    行を選ぶロジックが必要になる。

    ある年に行が 1 つもなければ調整控除は適用されない（2007 年の税源移譲より前）。
    """

    deduction_type: str = Field(min_length=1, description="人的控除の種類（`basic` は基礎控除）")
    difference: int = Field(gt=0, description="所得税の控除額と住民税の控除額の差")


class SpecialIncomeTaxRate(YearRecord):
    """所得税の付加税 1 種類。税額 = 基準所得税額 × `rate`。

    **1 年に複数行ありうる。**2027 年（令和 9 年分）から防衛特別所得税 1% が加わり、
    同時に復興特別所得税が 2.1% → 1.1% へ引き下げられて課税期間が令和 29 年分まで延びる。
    どちらも課税標準は基準所得税額で、控除の規定はない。

    合計額の端数計算は所得税と合わせて 100 円未満切捨て
    （防衛財源確保法 5 条の 22 第 2 項が「これらの確定金額の合計額によって行い」と定める）。
    """

    name: str = Field(min_length=1, description="付加税の名称（復興特別所得税 / 防衛特別所得税）")
    rate: Decimal = Field(ge=0)


class TaxReduction(YearRecord):
    """一時的な減税措置（`income_tax_reduction.csv` / `resident_tax_reduction.csv` の 1 行）。

    定率と定額の 2 方式がある。定率は税額 × `rate`（上限 `cap`）、定額は `fixed` を税額から差し引く。
    どちらの方式も税額が控除額に足りなければ税額が限度で、翌年に繰り越さない。

    **所得税と住民税でファイルを分ける。**所得税は「平成 N 年**分**」、住民税は
    「平成 N 年**度**分」で指定されるため、同じ措置でも対象となる所得の年が 1 年ずれる。
    たとえば平成 10 年の特別減税は所得税が 1998 年の所得、住民税が 1997 年の所得にかかる。
    1 行に両方を持つと、片方だけが該当する年に空欄の並ぶ行ができてしまう。
    """

    name: str = Field(min_length=1, description="措置の名称（特別減税・定率減税・定額減税）")
    rate: Decimal = Field(ge=0, description="定率方式の率。定額方式なら 0")
    cap: int = Field(ge=0, description="定率方式の控除額の上限。定額方式なら 0")
    fixed: int = Field(ge=0, description="定額方式の控除額。定率方式なら 0")

    @model_validator(mode="after")
    def _validate_single_method(self) -> "TaxReduction":
        if self.fixed and (self.rate or self.cap):
            raise ValueError(f"{self.year} 年の {self.name} が定率と定額の両方を指定している")
        if not self.fixed and not (self.rate and self.cap):
            raise ValueError(f"{self.year} 年の {self.name} は定率なら率と上限の両方が必要（定額なら fixed）")
        return self


class YearSystem(BaseModel):
    """ある 1 年に適用される制度パラメータ一式。

    計算関数はこのオブジェクトだけを受け取り、`data/raw` の存在を知らない（ロジックとデータの分離）。
    """

    model_config = ConfigDict(frozen=True)

    year: int
    health_insurance: HealthInsuranceRate
    pension: PensionRate
    employment_insurance: EmploymentInsuranceRate
    workers_accident: WorkersAccidentRate
    child_care_contribution: ChildCareContributionRate
    child_care_support: ChildCareSupportLevy | None = None
    long_term_care: LongTermCareRate | None = None
    # 賞与の扱いは 2003 年 4 月の総報酬制で切り替わる。どの年も上限側か特別保険料側の
    # どちらか一方だけが埋まる（両方が None なら賞与を計算できない年）。
    health_bonus_limit: StandardBonusLimit | None = None
    pension_bonus_limit: StandardBonusLimit | None = None
    health_special_premium: SpecialBonusPremium | None = None
    pension_special_premium: SpecialBonusPremium | None = None
    health_grades: tuple[RemunerationGrade, ...]
    pension_grades: tuple[RemunerationGrade, ...]
    salary_deduction: tuple[SalaryDeductionBracket, ...]
    basic_deduction: tuple[BasicDeductionBracket, ...]
    income_tax_brackets: tuple[IncomeTaxBracket, ...]
    resident_tax_brackets: tuple[ResidentTaxBracket, ...]
    resident_tax_per_capita: ResidentTaxPerCapita
    resident_tax_exemption: ResidentTaxExemption
    resident_tax_adjustments: tuple[ResidentTaxAdjustment, ...] = ()
    special_income_tax: tuple[SpecialIncomeTaxRate, ...] = ()
    income_tax_reduction: TaxReduction | None = None
    resident_tax_reduction: TaxReduction | None = None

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

    @model_validator(mode="after")
    def _validate_bonus_exclusive(self) -> "YearSystem":
        """賞与の制度が制度ごとにちょうど 1 つ埋まっていることを検査する。

        総報酬制（上限あり）と特別保険料は排他で、境目は 2003 年 4 月。両方が埋まっている年は
        どちらの料率で計算すべきか決まらないため、データの入れ間違いとして弾く。
        片方だけが欠けている場合も、健康保険と厚生年金で扱いが食い違うことになるので弾く。

        **どちらも無い年も弾く。**賞与なしで計算する限り気付けず、行の入れ忘れが
        `calculate_burden(bonuses=...)` を呼んだときまで表面化しないため。
        """
        for scheme, limit, special in (
            ("health", self.health_bonus_limit, self.health_special_premium),
            ("pension", self.pension_bonus_limit, self.pension_special_premium),
        ):
            if limit is not None and special is not None:
                raise ValueError(f"{self.year} 年の {scheme} に標準賞与額の上限と特別保険料の両方がある")
            if limit is None and special is None:
                raise ValueError(f"{self.year} 年の {scheme} に標準賞与額の上限も特別保険料もない")
        # ここまでで各制度は「上限か特別保険料のどちらか一方」に絞られているので、
        # 片方を見れば健康保険と厚生年金の食い違いが検出できる（特別保険料側は裏返しになる）。
        if (self.health_bonus_limit is None) != (self.pension_bonus_limit is None):
            raise ValueError(f"{self.year} 年の標準賞与額の上限が健康保険と厚生年金の片方にしかない")
        return self
