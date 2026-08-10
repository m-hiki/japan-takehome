"""グラフのユニットテスト。

PNG 自体は環境によってバイト単位で一致しないため比較しない。代わりに、描画前に決まる
目盛りの選び方と、**どのデータセットから描いたか**の印（Issue #77）を検査する。
"""

from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
from PIL import Image

from japan_takehome import graphs
from japan_takehome.graphs import ORDINAL_BLUE, TREND_INCOMES, _income_label, _year_ticks
from japan_takehome.models.conditions import TARGET_INCOMES

REPO_ROOT = Path(__file__).resolve().parents[2]


DATASET_NAME = "burden_table.csv"


def _dataset_bytes() -> bytes:
    return (REPO_ROOT / "data" / "generated" / DATASET_NAME).read_bytes()


@pytest.fixture
def dataset_csv(tmp_path: Path) -> Path:
    """コミット済みの生成データセットを一時ディレクトリへ写したもの。

    元ファイルを書き換えるテストがあるため、実物は触らない。
    """
    target = tmp_path / DATASET_NAME
    target.write_bytes(_dataset_bytes())
    return target


class Workspace(NamedTuple):
    """描画済みのグラフ一式を持つ作業ディレクトリ。テストごとに独立している。"""

    dataset: Path
    output_dir: Path

    @property
    def outputs(self) -> list[Path]:
        return graphs.expected_outputs(self.output_dir)


@pytest.fixture(scope="module")
def _plot_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """`graphs.plot` を 1 度だけ走らせた結果。

    描画は 1 回あたり 0.7 秒ほどかかる。検証の**入力**が欲しいだけのテストが毎回描き直すと、
    ケースを足すたびにその分だけ実行時間が伸びる。描いた結果は使い回し、
    書き換えるテストにはコピーを渡す（`plotted`）。
    """
    base = tmp_path_factory.mktemp("plot-template")
    dataset = base / DATASET_NAME
    dataset.write_bytes(_dataset_bytes())
    graphs.plot(dataset, base)
    return base


@pytest.fixture
def plotted(_plot_template: Path, tmp_path: Path) -> Workspace:
    """描画済みのグラフ一式と、その元になった CSV のコピー。

    テストが中身を壊すため、テンプレートそのものではなくコピーを渡す。
    """
    for source in _plot_template.iterdir():
        (tmp_path / source.name).write_bytes(source.read_bytes())
    return Workspace(tmp_path / DATASET_NAME, tmp_path)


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

    def test_描いた直後は最新と判定される(self, plotted: Workspace) -> None:
        assert graphs.verify_freshness(plotted.dataset, plotted.output_dir) == []

    def test_データだけ変えると全枚数が古いと判定される(self, plotted: Workspace) -> None:
        # 中身が 1 バイトでも変われば別のデータセットとして扱う。
        plotted.dataset.write_bytes(plotted.dataset.read_bytes() + b"\n")

        assert graphs.verify_freshness(plotted.dataset, plotted.output_dir) == plotted.outputs

    def test_ファイルが無ければ古いと判定される(self, plotted: Workspace) -> None:
        missing = plotted.outputs[0]
        missing.unlink()

        # 欠けた 1 枚だけを返すこと。残り 3 枚まで巻き込むと「何を描き直せばよいか」が伝わらない。
        assert graphs.verify_freshness(plotted.dataset, plotted.output_dir) == [missing]

    def test_印のないPNGは古いと判定される(self, plotted: Workspace) -> None:
        # Issue #77 より前に描かれた PNG には印が無い。それを「最新」と誤判定しないこと。
        target = plotted.outputs[0]
        # `Image.open` は遅延読み込みなので、開いたまま同じパスへ保存すると読み出し中の
        # 元データを踏む。`copy()` でピクセルを読み切り、閉じてから書き直す。
        with Image.open(target) as image:
            stripped = image.copy()  # メタデータは引き継がれない
        stripped.save(target, "PNG")

        assert graphs.read_source_digest(target) is None
        assert graphs.verify_freshness(plotted.dataset, plotted.output_dir) == [target]

    @pytest.mark.parametrize(
        ("label", "corrupt"),
        [
            ("0 バイト", lambda original: b""),
            ("PNG ではない中身", lambda original: b"not a png at all"),
            # Pillow はここで `UnidentifiedImageError` ではなく素の `OSError` を投げる。
            # 型で絞ると取りこぼすため `except OSError` で受けている。
            ("ヘッダの途中で切れた PNG", lambda original: original[:20]),
            # 描画が中断したときに一番起きやすい形。ヘッダと印は無傷なので `Image.open` は
            # 成功し、`image.verify()` が CRC を歩いて初めて壊れていると分かる。
            ("本体の途中で切れた PNG", lambda original: original[: len(original) // 2]),
            ("IEND だけ欠けた PNG", lambda original: original[:-12]),
        ],
    )
    def test_PNGとして開けないファイルは古いと判定される(
        self, plotted: Workspace, label: str, corrupt: Callable[[bytes], bytes]
    ) -> None:
        # 描画が中断すると 0 バイトや書きかけのファイルが残りうる。例外を投げて CI を止めるのではなく、
        # 「印が読めない＝古い」と答える（`make plot` をやり直せば直る状態のため）。
        target = plotted.outputs[0]
        target.write_bytes(corrupt(target.read_bytes()))

        assert graphs.read_source_digest(target) is None, label
        assert graphs.verify_freshness(plotted.dataset, plotted.output_dir) == [target], label

    def test_存在しないパスは古い判定ではなく例外になる(self, tmp_path: Path) -> None:
        # `FileNotFoundError` も `OSError` の派生なので、握り潰すとパスを取り違えた検証が
        # 黙って「全部古い」と答えてしまう。呼び出し側のバグは表に出す。
        with pytest.raises(FileNotFoundError):
            graphs.read_source_digest(tmp_path / "存在しない.png")

        with pytest.raises(IsADirectoryError):
            graphs.read_source_digest(tmp_path)

    def test_権限がなければ古い判定ではなく例外になる(self, plotted: Workspace) -> None:
        # 環境の問題を「グラフが古い」と報告すると、make plot をやり直しても直らない原因を探すことになる。
        target = plotted.outputs[0]
        target.chmod(0o000)
        try:
            with pytest.raises(PermissionError):
                graphs.read_source_digest(target)
        finally:
            target.chmod(0o644)

    def test_出力先が空なら全枚数が古いと判定される(self, tmp_path: Path, dataset_csv: Path) -> None:
        # `make plot` を一度も走らせていない状態。描かずに検証できることの裏返しでもある。
        assert graphs.verify_freshness(dataset_csv, tmp_path) == graphs.expected_outputs(tmp_path)

    def test_データセットが無ければ例外になる(self, plotted: Workspace) -> None:
        # 照合相手が無いのに「最新」と答えてしまうと検証が素通りする。
        # `make verify-graphs` は generate に依存させてあるので、通常この経路には入らない。
        plotted.dataset.unlink()

        with pytest.raises(FileNotFoundError):
            graphs.verify_freshness(plotted.dataset, plotted.output_dir)

    def test_4枚すべてに同じ印が入る(self, plotted: Workspace) -> None:
        digests = {graphs.read_source_digest(path) for path in plotted.outputs}

        assert digests == {graphs.dataset_digest(plotted.dataset)}

    def test_描いたパスは持つべきパスと一致する(self, tmp_path: Path, dataset_csv: Path) -> None:
        # `plot` の戻り値と `expected_outputs` がずれると、描いた枚数と検証する枚数が食い違う。
        # **ここだけは実際に描く。**テンプレートのコピーで済ませると戻り値を確かめられない。
        assert graphs.plot(dataset_csv, tmp_path) == graphs.expected_outputs(tmp_path)


class TestOutputNames:
    """`graphs/` に置くファイル名。`plot` と検証と README が同じ並びに依存している。"""

    def test_並びを固定する(self) -> None:
        # `plot` は `expected_outputs` の戻り値を «推移 2 枚 → 内訳 2 枚» の順で位置分解している。
        # 並べ替えると例外にはならず、中身だけが別のファイル名で静かに入れ替わる。
        assert graphs.OUTPUT_NAMES == (
            "effective_burden_rate_trend.png",
            "take_home_rate_trend.png",
            "burden_breakdown_by_income.png",
            "labor_cost_breakdown.png",
        )

    def test_READMEが4枚すべてを参照している(self) -> None:
        # リネームすると README の説明と貼り付けた画像が黙って壊れる（PNG は生成物なので
        # 古いファイルが残らず、リンク切れに気づきにくい）。
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        unreferenced = [name for name in graphs.OUTPUT_NAMES if name not in readme]

        assert not unreferenced, f"README.md が参照していないグラフがある: {unreferenced}"

    def test_出力先ディレクトリの下に並べる(self, tmp_path: Path) -> None:
        assert graphs.expected_outputs(tmp_path) == [tmp_path / name for name in graphs.OUTPUT_NAMES]
