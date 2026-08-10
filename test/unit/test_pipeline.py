"""データセット生成のユニットテスト。"""

from pathlib import Path

import pandas as pd
import pytest
from pytest_mock import MockerFixture

from japan_takehome import pipeline
from japan_takehome.loaders.raw import SystemData
from japan_takehome.models.conditions import TARGET_INCOMES, TARGET_YEARS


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


class TestResolveTargetYears:
    """データセットに現れる年（`TARGET_YEARS` と制度データが揃っている年の積）。"""

    def test_収録年を昇順で返す(self, system_data: SystemData) -> None:
        years = pipeline.resolve_target_years(system_data)

        assert years == sorted(years)
        assert years == [year for year in TARGET_YEARS if year in system_data.available_years]

    def test_TARGET_YEARSの外の年は数えない(self, system_data: SystemData, mocker: MockerFixture) -> None:
        # 翌年度の制度データを先に入れると `available_years` だけが伸びる。そのまま数えると
        # 「全 N 行」（verification.py）が実際の生成行数とずれるため、対象期間で切る。
        mocker.patch.object(
            SystemData,
            "available_years",
            new_callable=mocker.PropertyMock,
            return_value=[*TARGET_YEARS, max(TARGET_YEARS) + 1],
        )

        assert pipeline.resolve_target_years(system_data) == list(TARGET_YEARS)

    def test_制度データが未収録の年は数えない(self, system_data: SystemData, mocker: MockerFixture) -> None:
        recorded = [year for year in TARGET_YEARS if year != max(TARGET_YEARS)]
        mocker.patch.object(SystemData, "available_years", new_callable=mocker.PropertyMock, return_value=recorded)

        assert pipeline.resolve_target_years(system_data) == recorded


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


class TestRemunerationGradesExpanded:
    """正規化した生データを展開した一覧（公式の等級表と見比べるための成果物）。"""

    def test_全ての表を展開して出力する(self, raw_dir: Path, system_data: SystemData, tmp_path: Path) -> None:
        pipeline.generate(raw_dir, tmp_path)
        frame = pipeline.build_remuneration_grades(system_data)

        assert (tmp_path / "remuneration_grades_expanded.csv").is_file()
        assert list(frame.columns) == [
            "scheme",
            "valid_from",
            "grade",
            "standard_amount",
            "lower_bound",
            "upper_bound",
        ]

    def test_各表で等級番号が1から連番になる(self, system_data: SystemData) -> None:
        frame = pipeline.build_remuneration_grades(system_data)

        for (scheme, valid_from), group in frame.groupby(["scheme", "valid_from"]):
            grades = group["grade"].tolist()
            assert grades == list(range(1, len(grades) + 1)), f"{scheme} {valid_from} の等級番号が飛んでいる"

    def test_各表で区間が隙間なく連続する(self, system_data: SystemData) -> None:
        # 最低等級は下限なし、最高等級は上限なし、その間は前の等級の上限が次の等級の下限。
        frame = pipeline.build_remuneration_grades(system_data)

        for (scheme, valid_from), group in frame.groupby(["scheme", "valid_from"]):
            rows = group.sort_values("grade")
            assert pd.isna(rows.iloc[0]["lower_bound"])
            assert pd.isna(rows.iloc[-1]["upper_bound"])
            uppers = rows["upper_bound"].tolist()[:-1]
            lowers = rows["lower_bound"].tolist()[1:]
            assert uppers == lowers, f"{scheme} {valid_from} の区間が連続していない"
