"""グラフの軸目盛りのユニットテスト。

PNG 自体は環境によってバイト単位で一致しないため比較しない（CI も continue-on-error）。
代わりに、描画前に決まる目盛りの選び方だけを検査する。
"""

from japan_takehome.graphs import ORDINAL_BLUE, TREND_INCOMES, _income_label, _year_ticks
from japan_takehome.models.conditions import TARGET_INCOMES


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
