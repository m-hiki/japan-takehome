"""グラフのユニットテスト。

PNG 自体は環境によってバイト単位で一致しないため比較しない。代わりに、描画前に決まる
目盛りの選び方と、**どのデータセットから描いたか**の印（Issue #77）を検査する。
"""

from pathlib import Path

import pytest
from PIL import Image

from japan_takehome import graphs
from japan_takehome.graphs import ORDINAL_BLUE, TREND_INCOMES, _income_label, _year_ticks
from japan_takehome.models.conditions import TARGET_INCOMES

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def dataset_csv(tmp_path: Path) -> Path:
    """コミット済みの生成データセットを一時ディレクトリへ写したもの。

    元ファイルを書き換えるテストがあるため、実物は触らない。
    """
    target = tmp_path / "burden_table.csv"
    target.write_bytes((REPO_ROOT / "data" / "generated" / "burden_table.csv").read_bytes())
    return target


class TestYearTicks:
    def test_5年おきに打ち最終年を含める(self) -> None:
        # 収録期間 1995〜2025 年。31 年すべてにラベルを打つと重なって読めない。
        assert _year_ticks(range(1995, 2026)) == [1995, 2000, 2005, 2010, 2015, 2020, 2025]

    def test_最終年が刻みに乗らなければ末尾に足す(self) -> None:
        assert _year_ticks(range(1995, 2028)) == [1995, 2000, 2005, 2010, 2015, 2020, 2025, 2027]

    def test_最終年が刻みの直後なら手前の刻みを落とす(self) -> None:
        # 2025 と 2026 のラベルが重なるため 2025 を落とす。
        assert _year_ticks(range(1995, 2027)) == [1995, 2000, 2005, 2010, 2015, 2020, 2026]

    def test_収録が数年しかなくても先頭と末尾は残る(self) -> None:
        assert _year_ticks([2007, 2013, 2020, 2025]) == [2007, 2012, 2017, 2022, 2025]
        assert _year_ticks([2024, 2025]) == [2024, 2025]

    def test_1年だけなら目盛りも1つ(self) -> None:
        assert _year_ticks([2025]) == [2025]


class TestIncomeLabel:
    def test_100万円単位の帯は整数で表す(self) -> None:
        assert _income_label(3_000_000) == "¥3M"
        assert _income_label(20_000_000) == "¥20M"

    def test_端数のある帯は小数第1位まで出す(self) -> None:
        # 整数除算だけだと 100 / 120 / 150 / 180 万円がすべて «¥1M» になる。
        labels = [_income_label(i) for i in (1_000_000, 1_200_000, 1_500_000, 1_800_000)]

        assert labels == ["¥1M", "¥1.2M", "¥1.5M", "¥1.8M"]
        assert len(set(labels)) == 4

    def test_対象年収帯のラベルが重複しない(self) -> None:
        labels = [_income_label(i) for i in TARGET_INCOMES]

        assert len(set(labels)) == len(TARGET_INCOMES)


class TestTrendIncomes:
    """推移グラフで描く代表帯（`TARGET_INCOMES` の部分集合）。"""

    def test_収録帯のみを描く(self) -> None:
        # `_plot_rate_trend` は `annual_income == income` で行を絞る。収録していない額が
        # 混じっても例外にはならず、その線だけが黙って消える（凡例には残る）。
        missing = [income for income in TREND_INCOMES if income not in TARGET_INCOMES]

        assert not missing, f"TARGET_INCOMES にない年収帯を描こうとしている: {missing}"

    def test_色の数と一致する(self) -> None:
        # `zip(..., strict=True)` が投げる側の対。帯を足して色を足し忘れると生成が落ちる。
        assert len(TREND_INCOMES) == len(ORDINAL_BLUE)


class TestFreshness:
    """グラフが現在の生成データセットから描かれているかの検証（Issue #77）。

    PNG はバイト再現しないため `git diff` では古さを判定できない。描いたときの
    データセットのハッシュを PNG に埋め、それを照合する方式を採っている。
    """

    def test_描いた直後は最新と判定される(self, tmp_path: Path, dataset_csv: Path) -> None:
        graphs.plot(dataset_csv, tmp_path)

        assert graphs.verify_freshness(dataset_csv, tmp_path) == []

    def test_データだけ変えると全枚数が古いと判定される(self, tmp_path: Path, dataset_csv: Path) -> None:
        graphs.plot(dataset_csv, tmp_path)
        # 中身が 1 バイトでも変われば別のデータセットとして扱う。
        dataset_csv.write_bytes(dataset_csv.read_bytes() + b"\n")

        assert graphs.verify_freshness(dataset_csv, tmp_path) == graphs.expected_outputs(tmp_path)

    def test_ファイルが無ければ古いと判定される(self, tmp_path: Path, dataset_csv: Path) -> None:
        graphs.plot(dataset_csv, tmp_path)
        missing = graphs.expected_outputs(tmp_path)[0]
        missing.unlink()

        assert missing in graphs.verify_freshness(dataset_csv, tmp_path)

    def test_印のないPNGは古いと判定される(self, tmp_path: Path, dataset_csv: Path) -> None:
        # Issue #77 より前に描かれた PNG には印が無い。それを「最新」と誤判定しないこと。
        graphs.plot(dataset_csv, tmp_path)
        target = graphs.expected_outputs(tmp_path)[0]
        with Image.open(target) as image:
            image.save(target, "PNG")  # メタデータを落として保存し直す

        assert graphs.read_source_digest(target) is None
        assert target in graphs.verify_freshness(dataset_csv, tmp_path)

    @pytest.mark.parametrize(
        ("label", "content"),
        [("0 バイト", b""), ("PNG ではない中身", b"not a png at all")],
    )
    def test_PNGとして開けないファイルは古いと判定される(
        self, tmp_path: Path, dataset_csv: Path, label: str, content: bytes
    ) -> None:
        # 描画が中断すると 0 バイトのファイルが残りうる。例外を投げて CI を止めるのではなく、
        # 「印が読めない＝古い」と答える（`make plot` をやり直せば直る状態のため）。
        graphs.plot(dataset_csv, tmp_path)
        target = graphs.expected_outputs(tmp_path)[0]
        target.write_bytes(content)

        assert graphs.read_source_digest(target) is None, label
        assert target in graphs.verify_freshness(dataset_csv, tmp_path), label

    def test_4枚すべてに同じ印が入る(self, tmp_path: Path, dataset_csv: Path) -> None:
        graphs.plot(dataset_csv, tmp_path)
        digests = {graphs.read_source_digest(path) for path in graphs.expected_outputs(tmp_path)}

        assert digests == {graphs.dataset_digest(dataset_csv)}

    def test_描いたパスは持つべきパスと一致する(self, tmp_path: Path, dataset_csv: Path) -> None:
        # `plot` の戻り値と `expected_outputs` がずれると、描いた枚数と検証する枚数が食い違う。
        assert graphs.plot(dataset_csv, tmp_path) == graphs.expected_outputs(tmp_path)
