"""全年 × 全年収帯を計算し `data/generated` へ出力する。

出力は毎回 `data/raw` から決定的に再生成される。CI は再生成後に `git diff --exit-code` を掛けて
「コミット済みの成果物が生データから再現できること」を検証する。
"""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from japan_takehome.calculators.takehome import calculate_burden
from japan_takehome.configs.log import logger
from japan_takehome.loaders.raw import SystemData, load_system_data
from japan_takehome.models.conditions import DEFAULT_CONDITIONS, TARGET_INCOMES, TARGET_YEARS, Conditions
from japan_takehome.models.result import BurdenRow

COLUMNS: tuple[str, ...] = tuple(BurdenRow.model_fields)
"""CSV / parquet の列順。`BurdenRow` の定義順をそのまま使う。"""

NULLABLE_INT_COLUMNS: tuple[str, ...] = tuple(
    name for name, field in BurdenRow.model_fields.items() if field.annotation == int | None
)
"""値を持たない年がある整数列（住民税の内訳など）。

`None` が混ざると pandas が float64 に落とし、CSV へ `3120.0`、parquet へ double と書いてしまう。
他の金額列と揃えるため nullable な `Int64` へ寄せる（欠測は CSV で空欄になる）。
"""


def format_year_ranges(years: Sequence[int]) -> str:
    """連続する年をまとめて `1995-2006, 2008-2012, 2024` の形に畳む。

    未収録年は 20 件を超えうるため、そのまま列挙するとログが読めなくなる。
    """
    ordered = sorted(set(years))
    if not ordered:
        return ""

    ranges: list[tuple[int, int]] = []
    start = previous = ordered[0]
    for year in ordered[1:]:
        if year == previous + 1:
            previous = year
            continue
        ranges.append((start, previous))
        start = previous = year
    ranges.append((start, previous))

    return ", ".join(str(first) if first == last else f"{first}-{last}" for first, last in ranges)


def resolve_target_years(system_data: SystemData) -> list[int]:
    """データセットに現れる年（昇順）。

    `TARGET_YEARS` と制度データが揃っている年の積。`available_years` をそのまま使うと
    `TARGET_YEARS` の外にある年まで数えてしまうため、行数を語る側（`verification.py` の
    「全 N 行」）もここを経由する。
    """
    return [year for year in TARGET_YEARS if year in system_data.available_years]


def build_rows(system_data: SystemData, conditions: Conditions = DEFAULT_CONDITIONS) -> list[BurdenRow]:
    """制度データが揃っている年について、全年収帯の計算結果を返す。

    `conditions` は既定で Issue #1 の固定条件。都道府県は健康保険料率の選択に、
    年齢は介護保険料の有無に効く。
    """
    years = resolve_target_years(system_data)
    if not years:
        raise ValueError("計算可能な年の制度データがない")

    missing = [year for year in TARGET_YEARS if year not in years]
    if missing:
        logger.warning("制度データが未収録のためスキップした年: %d 件（%s）", len(missing), format_year_ranges(missing))

    rows: list[BurdenRow] = []
    for year in years:
        system = system_data.for_year(year, conditions)
        rows.extend(calculate_burden(system, income, conditions) for income in TARGET_INCOMES)
    return rows


def to_dataframe(rows: list[BurdenRow]) -> pd.DataFrame:
    """`BurdenRow` の並びをデータフレームへ変換する（列順は `COLUMNS` に固定）。"""
    frame = pd.DataFrame([row.model_dump() for row in rows], columns=list(COLUMNS))
    frame = frame.astype({name: "Int64" for name in NULLABLE_INT_COLUMNS})
    return frame.sort_values(["year", "annual_income"], ignore_index=True)


def build_remuneration_grades(system_data: SystemData) -> pd.DataFrame:
    """標準報酬月額表を展開した一覧を作る。

    `data/raw` では区切りマスタと表定義に正規化して持っているため、そのままでは
    公式の等級表と見比べにくい。展開した形を成果物として出しておく。
    """
    records = [
        {
            "scheme": scheme,
            "valid_from": table.valid_from,
            "grade": grade.grade,
            "standard_amount": grade.standard_amount,
            "lower_bound": grade.lower_bound,
            "upper_bound": grade.upper_bound,
        }
        for scheme, tables in sorted(system_data.remuneration_tables.items())
        for table in sorted(tables, key=lambda t: t.valid_from)
        for grade in system_data.expand(table)
    ]
    return pd.DataFrame.from_records(records).astype({"lower_bound": "Int64", "upper_bound": "Int64"})


def generate(raw_dir: Path, output_dir: Path) -> pd.DataFrame:
    """データセットを生成し CSV と parquet を書き出す。"""
    # 読み込みは 1 回だけにする（build_rows と build_remuneration_grades で使い回す）。
    system_data = load_system_data(raw_dir)
    frame = to_dataframe(build_rows(system_data))
    output_dir.mkdir(parents=True, exist_ok=True)

    csv_path = output_dir / "burden_table.csv"
    parquet_path = output_dir / "burden_table.parquet"
    frame.to_csv(csv_path, index=False, lineterminator="\n")
    frame.to_parquet(parquet_path, index=False)

    grades = build_remuneration_grades(system_data)
    grades_path = output_dir / "remuneration_grades_expanded.csv"
    grades.to_csv(grades_path, index=False, lineterminator="\n")

    logger.info("生成: %s（%d 行）", csv_path, len(frame))
    logger.info("生成: %s", parquet_path)
    logger.info("生成: %s（%d 行）", grades_path, len(grades))
    return frame
