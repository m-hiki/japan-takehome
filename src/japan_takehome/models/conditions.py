"""比較条件。

Issue #1 の「Calculation Conditions」に対応する。全年度で固定し、年による差は制度データ側だけに現れる
ようにする（データとロジックの分離）。将来の拡張（介護保険・扶養・配偶者・賞与・他都道府県）は
`Conditions` にフィールドを足して計算関数へ渡す形で吸収する。
"""

from typing import Final

from pydantic import BaseModel, ConfigDict, Field


class Conditions(BaseModel):
    """1 人分の比較条件。"""

    model_config = ConfigDict(frozen=True)

    prefecture: str = Field(default="東京都", description="健康保険料率の基準となる都道府県")
    area_grade: int = Field(
        default=1, ge=1, le=3, description="生活保護基準の級地区分（1〜3）。住民税の均等割の非課税限度額に効く"
    )
    health_insurance_provider: str = Field(default="協会けんぽ", description="健康保険の保険者")
    has_long_term_care_insurance: bool = Field(default=False, description="介護保険第 2 号被保険者か（40 歳以上）")
    employment_type: str = Field(default="正社員", description="雇用形態")
    business_type: str = Field(
        default="その他の各種事業",
        description="労災保険料率の決定に使う事業の種類（労災保険率表の区分名）",
    )
    dependents: int = Field(default=0, ge=0, description="扶養親族の数")
    has_spouse: bool = Field(default=False, description="控除対象配偶者の有無")


DEFAULT_CONDITIONS: Final = Conditions()
"""Issue #1 で固定された比較条件。

東京都特別区（1 級地）・協会けんぽ・40 歳未満・正社員・扶養なし・配偶者なし。

**賞与は `Conditions` ではなく `calculate_burden` の引数**（`bonuses`）で受ける。年収と対でしか
意味を持たず、ここに絶対額を置くと年収より賞与が大きい条件が作れてしまうため
（`docs/bonus-calculation.md`）。生成データセットは賞与なし（`bonuses=()`）で作る。

`business_type` は Issue #1 の条件表にはないが、労災保険料率が業種別のため事業主負担の計算に必要
（Issue #12）。事務職を含む「その他の各種事業」を採る理由は `docs/assumptions.md` に記す。
"""

TARGET_YEARS: Final[tuple[int, ...]] = tuple(range(1995, 2027))
"""対象期間（1995〜2026 年）。制度データが未収録の年は生成時にスキップされる。"""

TARGET_INCOMES: Final[tuple[int, ...]] = (
    1_000_000,
    1_200_000,
    1_500_000,
    1_800_000,
    2_000_000,
    3_000_000,
    4_000_000,
    5_000_000,
    6_000_000,
    7_000_000,
    8_000_000,
    9_000_000,
    10_000_000,
    12_000_000,
    15_000_000,
    20_000_000,
    25_000_000,
    30_000_000,
    40_000_000,
    50_000_000,
    60_000_000,
    70_000_000,
    80_000_000,
    90_000_000,
    100_000_000,
)
"""対象年収（円）。

100〜180 万円は「年収の壁」をまたぐ帯として #11 で追加した。課税最低限（103 万 → 160 万
→ 178 万円）と住民税の非課税限度額がこの範囲で効く。なお**正社員は年収に関係なく社会保険が
適用される**（4 分の 3 基準）ため、106 万円の壁はこの条件では発動しない。

2,500 万円から上は #75 で追加した高額帯。**2,000 万円までは所得税が 33% 止まり**で、
40% / 45% の区分にも基礎控除の逓減・消失にも一度も届いていなかった。年収から給与所得控除
195 万円と社会保険料が引かれるぶん、**年収ベースの境界は課税所得の壁より 400 万円ほど上に
ずれる**（45% は課税所得 4,000 万円超だが年収では 4,380 万円から）。

2,500 万円だけ 1,000 万刻みから外れているのは、「40% 区分に入った直後で基礎控除がまだ満額」
という他のどの帯も通らない組み合わせのため。これが無いと 40% 区分と基礎控除の消失が
3,000 万円で同時に起きて切り分けられない。5,000 万円から上は制度の分岐が同じだが、
手取り率が下がり続けるためグラフと参照値として意味がある。
"""
