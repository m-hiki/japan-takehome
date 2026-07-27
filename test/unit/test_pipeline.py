"""データセット生成のユニットテスト。"""

from pathlib import Path

import pytest

from japan_takehome import pipeline
from japan_takehome.models.conditions import TARGET_INCOMES


class TestFormatYearRanges:
    @pytest.mark.parametrize(
        ("years", "expected"),
        [
            ([], ""),
            ([2024], "2024"),
            ([1995, 1996, 1997], "1995-1997"),
            ([1995, 1997], "1995, 1997"),
            ([2008, 2010, 2011, 2012, 2024], "2008, 2010-2012, 2024"),
            ([2012, 2010, 2011], "2010-2012"),  # 順不同でも畳める
        ],
    )
    def test_連続する年をまとめる(self, years: list[int], expected: str) -> None:
        assert pipeline.format_year_ranges(years) == expected

    def test_未収録年をそのまま列挙するより短くなる(self) -> None:
        missing = [*range(1995, 2007), *range(2008, 2013), *range(2014, 2020), *range(2021, 2025)]

        formatted = pipeline.format_year_ranges(missing)

        assert formatted == "1995-2006, 2008-2012, 2014-2019, 2021-2024"
        assert len(formatted) < len(", ".join(map(str, missing)))


class TestGenerate:
    def test_収録年すべてを全年収帯で出力する(self, raw_dir: Path, tmp_path: Path) -> None:
        frame = pipeline.generate(raw_dir, tmp_path)

        years = sorted(frame["year"].unique())
        assert len(frame) == len(years) * len(TARGET_INCOMES)
        assert sorted(frame["annual_income"].unique()) == list(TARGET_INCOMES)

    def test_列順はBurdenRowの定義どおり(self, raw_dir: Path, tmp_path: Path) -> None:
        frame = pipeline.generate(raw_dir, tmp_path)

        assert list(frame.columns) == list(pipeline.COLUMNS)
        assert frame.columns[:3].tolist() == ["year", "annual_income", "monthly_income"]

    def test_CSVとparquetの両方を書き出す(self, raw_dir: Path, tmp_path: Path) -> None:
        pipeline.generate(raw_dir, tmp_path)

        assert (tmp_path / "burden_table.csv").is_file()
        assert (tmp_path / "burden_table.parquet").is_file()

    def test_同じ生データからは同じ結果になる(self, raw_dir: Path, tmp_path: Path) -> None:
        first = pipeline.generate(raw_dir, tmp_path / "a")
        second = pipeline.generate(raw_dir, tmp_path / "b")

        assert (tmp_path / "a" / "burden_table.csv").read_bytes() == (tmp_path / "b" / "burden_table.csv").read_bytes()
        assert first.equals(second)
