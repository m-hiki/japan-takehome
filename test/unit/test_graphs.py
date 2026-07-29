"""グラフの軸目盛りのユニットテスト。

PNG 自体は環境によってバイト単位で一致しないため比較しない（CI も continue-on-error）。
代わりに、描画前に決まる目盛りの選び方だけを検査する。
"""

from japan_takehome.graphs import _year_ticks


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
