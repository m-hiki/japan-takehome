"""住民税の計算（年度非依存の純粋関数）。

適用順序:
  給与所得 → 非課税限度額の判定 → 所得控除（社会保険料控除・住民税の基礎控除）→ 課税所得
  → 速算表 → 所得割 → 調整控除 → 定率減税 → 100 円未満切捨て → 均等割を加算

住民税は「前年の所得」に対して翌年度課税される。本データセットは年 N の行に
**年 N の所得に課される住民税**を入れるため、渡される制度パラメータは年度 N+1 のものになる
（例: 2013 年の行には平成 26 年度分の均等割 5,000 円が入る）。この関数自身は年を意識せず、
`data/raw` の側で対応付けを済ませてある（`docs/assumptions.md` の «住民税は「その年の所得に
課される額」で持つ» を参照）。
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import NamedTuple

from japan_takehome.calculators import reduction as reduction_module
from japan_takehome.calculators.brackets import find_by_upper_bound
from japan_takehome.calculators.rounding import floor_to, yen_floor
from japan_takehome.models.system import (
    ResidentTaxAdjustment,
    ResidentTaxBracket,
    ResidentTaxExemption,
    ResidentTaxPerCapita,
    TaxReduction,
)

RESIDENT_TAX_UNIT = 100
"""所得割額は 100 円未満を切り捨てる。"""

ADJUSTMENT_THRESHOLD = 2_000_000
"""調整控除の計算が切り替わる合計課税所得金額。"""

ADJUSTMENT_RATE = Decimal("0.05")
"""調整控除の率（都民税 2% + 特別区民税 3%）。"""

ADJUSTMENT_MINIMUM = 2_500
"""合計課税所得金額が 200 万円を超える場合の調整控除の最低額。"""


class ResidentTaxBreakdown(NamedTuple):
    """住民税の内訳。**3 つの合計が `resident_tax` と一致する。**

    `forest_environment` は**国税**で住民税ではない。均等割と併せて徴収されているだけなので
    分けて出す（`docs/assumptions.md` の «森林環境税は住民税に含めて扱う»）。
    """

    prefectural: int
    """道府県民税（所得割 + 均等割）。東京都特別区では都民税。"""
    municipal: int
    """市町村民税（所得割 + 均等割）。東京都特別区では特別区民税。"""
    forest_environment: int
    """森林環境税（国税）。2024 年度分から 1,000 円。"""


def calculate_income_levy(brackets: Sequence[ResidentTaxBracket], taxable_income: int) -> int:
    """所得割の税額（調整控除・定率減税の適用前）。"""
    if not brackets:
        raise ValueError("住民税の速算表が空である")
    if taxable_income <= 0:
        return 0
    bracket = find_by_upper_bound(brackets, taxable_income, "住民税の速算表")
    return yen_floor(Decimal(taxable_income) * bracket.rate - bracket.deduction)


def calculate_adjustment_deduction(adjustments: Sequence[ResidentTaxAdjustment], taxable_income: int) -> int:
    """調整控除（2007 年の税源移譲に伴う人的控除差の調整）。

    基礎となるのは適用される人的控除の差の**合計**。行が 1 つもない年は税源移譲より前なので
    調整控除自体が存在しない。
    """
    if not adjustments or taxable_income <= 0:
        return 0
    basis = sum(adjustment.difference for adjustment in adjustments)
    if taxable_income <= ADJUSTMENT_THRESHOLD:
        return yen_floor(Decimal(min(basis, taxable_income)) * ADJUSTMENT_RATE)
    remainder = basis - (taxable_income - ADJUSTMENT_THRESHOLD)
    return max(yen_floor(Decimal(remainder) * ADJUSTMENT_RATE), ADJUSTMENT_MINIMUM)


def is_exempt(exemption: ResidentTaxExemption, total_income: int) -> bool:
    """全額非課税の判定。合計所得金額が**均等割の**限度額以下なら均等割も所得割も課さない。

    均等割の限度額は所得割の限度額以下（級地の率が掛かるのは均等割だけ）なので、
    ここを通れば所得割も必ず非課税になる。
    """
    return total_income <= exemption.per_capita_limit


def is_income_levy_exempt(exemption: ResidentTaxExemption, total_income: int) -> bool:
    """所得割だけが非課税になるかの判定。

    **2・3 級地では均等割の限度額のほうが低い**ため、「均等割は課されるが所得割は非課税」
    という帯ができる（1 級地では両者が同額なのでこの帯は存在しない）。
    """
    return total_income <= exemption.income_levy_limit


def calculate_resident_tax(
    brackets: Sequence[ResidentTaxBracket],
    per_capita: ResidentTaxPerCapita,
    adjustments: Sequence[ResidentTaxAdjustment],
    exemption: ResidentTaxExemption,
    total_income: int,
    taxable_income: int,
    reduction: TaxReduction | None = None,
) -> int:
    """住民税の年税額（所得割 + 均等割）。

    判定は 3 段階。

    1. 合計所得金額が**均等割の**限度額以下 → 全額非課税
    2. 均等割の限度額は超えたが**所得割の**限度額以下 → 均等割のみ（2・3 級地でのみ起きる）
    3. どちらも超えている → 所得割を計算して均等割を足す

    3 に入っても**所得割が 0 で均等割だけ残る**ことがある（所得控除で課税所得が 0 になる場合）。
    1 級地ではこちらが「均等割のみ課税」の帯で、給与収入 110 万円前後から始まる（令和 8 年度分）。
    """
    return sum(
        _levy_and_per_capita(brackets, per_capita, adjustments, exemption, total_income, taxable_income, reduction)
    )


def _levy_and_per_capita(
    brackets: Sequence[ResidentTaxBracket],
    per_capita: ResidentTaxPerCapita,
    adjustments: Sequence[ResidentTaxAdjustment],
    exemption: ResidentTaxExemption,
    total_income: int,
    taxable_income: int,
    reduction: TaxReduction | None = None,
) -> tuple[int, int]:
    """（所得割, 均等割）。**非課税の 3 段階判定はここだけに置く。**

    合計（[calculate_resident_tax]）と内訳（[calculate_breakdown]）が別々に判定を持つと、
    片方だけ直す事故が起きる。**実際に起きた**（内訳の側だけ非課税の早期 return が先にあり、
    内訳を持たない年の非課税行に 0 が出ていた）。
    """
    if is_exempt(exemption, total_income):
        return 0, 0
    if is_income_levy_exempt(exemption, total_income):
        # 均等割の限度額は超えたが所得割の限度額は超えていない帯（2・3 級地のみ）。
        return 0, per_capita.per_capita
    return calculate_final_income_levy(brackets, adjustments, taxable_income, reduction), per_capita.per_capita


def calculate_final_income_levy(
    brackets: Sequence[ResidentTaxBracket],
    adjustments: Sequence[ResidentTaxAdjustment],
    taxable_income: int,
    reduction: TaxReduction | None = None,
) -> int:
    """調整控除・減税措置・100 円未満切捨てまで済ませた所得割。

    非課税の判定は含まない（呼び出し側が済ませていること）。
    """
    levy = calculate_income_levy(brackets, taxable_income)
    levy = max(levy - calculate_adjustment_deduction(adjustments, taxable_income), 0)
    # 減税措置は所得割からのみ控除する（均等割は対象外）。
    levy = reduction_module.apply(levy, reduction)
    return floor_to(levy, RESIDENT_TAX_UNIT)


def find_breakdown_rates(brackets: Sequence[ResidentTaxBracket]) -> tuple[Decimal, Decimal] | None:
    """所得割の内訳の税率（道府県民税, 市町村民税）。内訳を持たない年（1995〜2005）は `None`。

    **所得の多寡には依らず、年（＝速算表）だけで決まる。**非課税の帯でも同じ答えを返すので、
    「内訳を出す年か」の判定にそのまま使える。
    """
    if not brackets:
        raise ValueError("住民税の速算表が空である")
    # 税率は年内で一定ではない（税源移譲前は 3 段階）が、内訳を持つのは一律 10% の年だけ。
    # 段階ごとに違う内訳を持つようになったら、按分の基準を選び直す必要がある。
    rates = {(bracket.prefectural_rate, bracket.municipal_rate) for bracket in brackets}
    if len(rates) > 1:
        raise ValueError("所得割の内訳が段階ごとに違う。按分の基準を決め直すこと")
    prefectural_rate, municipal_rate = rates.pop()
    if prefectural_rate is None or municipal_rate is None:
        return None
    return prefectural_rate, municipal_rate


def split_income_levy(brackets: Sequence[ResidentTaxBracket], levy: int) -> tuple[int, int] | None:
    """所得割を（道府県民税, 市町村民税）に割る。内訳を持たない年は `None`。

    **税率比で按分する。実務どおりには計算しない。**実務では道府県民税と市町村民税を
    それぞれ計算し、**それぞれ 100 円未満を切り捨てる**。分けて計算すると切捨てが 2 回になり、
    合計が最大 100 円変わってしまう。既存の `resident_tax` を 1 円も動かさないため、
    合計は据え置いて内訳だけを按分で出す（`docs/assumptions.md`）。

    端数は市町村民税に寄せる。**合計の一致を必ず保つ**のが第一で、どちらに寄せるかは
    税率の大きい側（税源移譲後は 6% : 4%）にしておく。
    """
    rates = find_breakdown_rates(brackets)
    if rates is None:
        return None
    prefectural_rate, municipal_rate = rates
    total_rate = prefectural_rate + municipal_rate
    if total_rate == 0:
        # 税率が 0 なら所得割も 0 だが、按分できない額を落とさないよう残りは市町村民税へ寄せる。
        return 0, levy
    prefectural = yen_floor(Decimal(levy) * prefectural_rate / total_rate)
    return prefectural, levy - prefectural


def calculate_breakdown(
    brackets: Sequence[ResidentTaxBracket],
    per_capita: ResidentTaxPerCapita,
    adjustments: Sequence[ResidentTaxAdjustment],
    exemption: ResidentTaxExemption,
    total_income: int,
    taxable_income: int,
    reduction: TaxReduction | None = None,
) -> ResidentTaxBreakdown | None:
    """住民税の内訳。所得割の内訳を持たない年（1995〜2005）は `None`。

    引数は [calculate_resident_tax] と同じ。**合計は必ず [calculate_resident_tax] と一致する**
    （非課税の判定を [_levy_and_per_capita] で共有しているため、片方だけずれることがない）。

    均等割の内訳は全年そろっているが、所得割を割れない年は**内訳を出さない**。
    均等割だけ出すと 3 つの合計が `resident_tax` と一致せず、読む側が混乱する。
    """
    if find_breakdown_rates(brackets) is None:
        # 内訳を持たない年（1995〜2005）は**年ごと丸ごと空にする**。非課税の帯だけ 0 を返すと、
        # 同じ年の中で「空」と「0」が混ざり、0 が «内訳が 0 円» なのか «未収録» なのか読めない。
        return None
    levy, per_capita_amount = _levy_and_per_capita(
        brackets, per_capita, adjustments, exemption, total_income, taxable_income, reduction
    )
    split = split_income_levy(brackets, levy)
    if split is None:  # 上で内訳の有無を確かめてあるので到達しない（mypy の絞り込み用）。
        return None
    levy_prefectural, levy_municipal = split
    # 全額非課税なら均等割も課されない。内訳もそこに合わせて落とす。
    charged = per_capita_amount > 0
    return ResidentTaxBreakdown(
        prefectural=levy_prefectural + (per_capita.prefectural if charged else 0),
        municipal=levy_municipal + (per_capita.municipal if charged else 0),
        forest_environment=per_capita.forest_environment if charged else 0,
    )
