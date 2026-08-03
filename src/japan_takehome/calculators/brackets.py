"""速算表の行選択。

給与所得控除・基礎控除・所得税・住民税の速算表はいずれも「`upper_bound` 以下の最初の行」で
引く。同じ走査を各所に書くと、片方だけ直したときに静かにずれるため 1 箇所へ集約する。

`docs/verification.md` の生成でも「どの行が選ばれたか」を表示するためにこの関数を使う。
仕様書と実装が同じ行選択を見ていることを保証するのが目的。
"""

from collections.abc import Sequence
from typing import Protocol


class UpperBounded(Protocol):
    """`upper_bound` で区切られた速算表の 1 行。`None` は「上限なし」。

    速算表のモデルは frozen なので、読み取り専用のプロパティとして宣言する
    （`upper_bound: int | None` と書くと「書き換えられること」まで要求してしまい適合しない）。
    """

    @property
    def upper_bound(self) -> int | None: ...


def find_by_upper_bound[BracketT: UpperBounded](brackets: Sequence[BracketT], value: int, label: str) -> BracketT:
    """`value` に対応する行を返す。区分は「上限以下」で、上限なしの行が最後に来る。

    `label` はエラーメッセージ用の表の名前（「所得税の速算表」など）。
    """
    if not brackets:
        raise ValueError(f"{label}が空である")
    for bracket in sorted(brackets, key=lambda b: (b.upper_bound is None, b.upper_bound or 0)):
        if bracket.upper_bound is None or value <= bracket.upper_bound:
            return bracket
    raise ValueError(f"{value:,} 円に対応する{label}の区分が見つからない")
