"""ドキュメントの構造を検査する。

年を追加するたびに `docs/` の表を手で書き換えるため、表の列数がずれたり見出しが重複したりする。
実際に PR #19 と #21 で、節を挿入する際の文字列置換を誤って表を壊した。目視では見落とすので、
機械的に検査する。
"""

import csv
import re
from collections import Counter
from pathlib import Path

import pytest

from japan_takehome.models.result import BurdenRow

REPO_ROOT = Path(__file__).resolve().parents[2]
MAX_LINE_LENGTH = 120
"""1 行の文字数の上限（`CLAUDE.md`）。表の行は折り返せないため対象外。"""


def _markdown_files() -> list[Path]:
    return sorted(REPO_ROOT.joinpath("docs").glob("*.md")) + [REPO_ROOT / "README.md"]


def _lines_outside_code_fence(path: Path) -> list[tuple[int, str]]:
    """コードブロックの外側の行だけを行番号付きで返す（``` の中の `#` は見出しではない）。"""
    lines: list[tuple[int, str]] = []
    in_fence = False
    for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), start=1):
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            lines.append((number, line))
    return lines


@pytest.fixture(params=_markdown_files(), ids=lambda p: p.name)
def markdown(request: pytest.FixtureRequest) -> Path:
    return request.param


def test_表の列数が揃っている(markdown: Path) -> None:
    columns: int | None = None
    for number, line in _lines_outside_code_fence(markdown):
        if not line.startswith("|"):
            columns = None
            continue
        count = len(line.strip().strip("|").split("|"))
        if columns is None:
            columns = count
        else:
            assert count == columns, f"{markdown.name}:{number} の列数が {count}（この表は {columns} 列）"


def test_同じ見出しが同じ階層に重複していない(markdown: Path) -> None:
    # 見出しの文言は別の節の下でなら重複してよい（«課税所得金額» が所得税と住民税の両方にあるなど）。
    # 親をたどった経路まで含めて重複しているものだけを拾う。
    paths: list[tuple[str, ...]] = []
    stack: list[str] = []
    for _number, line in _lines_outside_code_fence(markdown):
        if not line.startswith("#"):
            continue
        level = len(line) - len(line.lstrip("#"))
        del stack[level - 1 :]
        stack.append(line.strip())
        paths.append(tuple(stack))

    duplicated = [path for path, count in Counter(paths).items() if count > 1]
    assert not duplicated, f"{markdown.name} で見出しが重複している: {duplicated}"


def test_見出しのレベルが飛んでいない(markdown: Path) -> None:
    previous = 0
    for number, line in _lines_outside_code_fence(markdown):
        if not line.startswith("#"):
            continue
        level = len(line) - len(line.lstrip("#"))
        assert not previous or level <= previous + 1, (
            f"{markdown.name}:{number} で見出しレベルが {previous} から {level} へ飛んでいる: {line}"
        )
        previous = level


def test_相対リンクの参照先が存在する(markdown: Path) -> None:
    for text, target in re.findall(r"\[([^\]]+)\]\((?!https?:)([^)#]+)\)", markdown.read_text(encoding="utf-8")):
        assert (markdown.parent / target).exists(), f"{markdown.name} のリンク切れ: [{text}]({target})"


def test_1行が120文字未満(markdown: Path) -> None:
    too_long = [
        (number, len(line))
        for number, line in _lines_outside_code_fence(markdown)
        # 表の行は URL を含むと折り返せないため対象外。
        if not line.startswith("|") and len(line.rstrip()) >= MAX_LINE_LENGTH
    ]
    assert not too_long, f"{markdown.name} に {MAX_LINE_LENGTH} 文字以上の行がある: {too_long}"


class TestRawSchema:
    """`docs/raw-schema.md` が `data/raw` の実際の列と一致することを検査する。

    再実装者はこの表を読んで CSV をパースする。列を足したのに表を直し忘れると、
    仕様書だけが古いまま残って気づけない。
    """

    SCHEMA = REPO_ROOT / "docs" / "raw-schema.md"

    @staticmethod
    def _documented_columns() -> set[str]:
        """スキーマ表の 1 列目に現れる列名（バッククォート付きのもの）を集める。"""
        columns: set[str] = set()
        for _, line in _lines_outside_code_fence(TestRawSchema.SCHEMA):
            match = re.match(r"\|\s*`(\w+)`\s*\|", line)
            if match:
                columns.add(match.group(1))
        return columns

    def test_すべてのCSVがスキーマに載っている(self) -> None:
        text = self.SCHEMA.read_text(encoding="utf-8")
        missing = [
            path.name for path in sorted(REPO_ROOT.joinpath("data", "raw").glob("*.csv")) if path.name not in text
        ]

        assert not missing, f"docs/raw-schema.md に記載のない CSV: {missing}"

    def test_CSVの列がすべてスキーマに載っている(self) -> None:
        # source は「共通の約束」で一括して説明しているため個別の表には現れない。
        documented = self._documented_columns() | {"source"}
        missing: list[str] = []
        for path in sorted(REPO_ROOT.joinpath("data", "raw").glob("*.csv")):
            header = path.read_text(encoding="utf-8").split("\n", 1)[0]
            missing += [f"{path.name}:{column}" for column in header.split(",") if column not in documented]

        assert not missing, f"docs/raw-schema.md に記載のない列: {missing}"

    def test_スキーマにない列を載せていない(self) -> None:
        actual = {
            column
            for path in REPO_ROOT.joinpath("data", "raw").glob("*.csv")
            for column in path.read_text(encoding="utf-8").split("\n", 1)[0].split(",")
        }
        stale = sorted(self._documented_columns() - actual)

        assert not stale, f"docs/raw-schema.md に実在しない列がある: {stale}"


class TestDatasetColumns:
    """`docs/dataset-columns.md` が `BurdenRow` の実際のフィールドと一致することを検査する。

    `TestRawSchema` の出力側の対。データセットの利用者はこの表を読んで列を解釈するため、
    `BurdenRow` に列を足して表を直し忘れると、仕様書だけが古いまま残って気づけない
    （Issue #67 で `basic_deduction_*` を足したときの経路）。
    """

    SCHEMA = REPO_ROOT / "docs" / "dataset-columns.md"
    OTHER_FILE_HEADING = "## remuneration_grades_expanded.csv"
    """burden_table の列定義はこの見出しより前。以降は別ファイルの列やグラフのラベル対応が続く。"""

    @classmethod
    def _documented_columns(cls) -> list[str]:
        """burden_table の表の 1 列目に現れる列名を、書かれている順に集める。"""
        columns: list[str] = []
        for _, line in _lines_outside_code_fence(cls.SCHEMA):
            if line.startswith(cls.OTHER_FILE_HEADING):
                break
            match = re.match(r"\|\s*`(\w+)`\s*\|", line)
            if match:
                columns.append(match.group(1))
        return columns

    def test_BurdenRowの全フィールドが表に載っている(self) -> None:
        missing = [field for field in BurdenRow.model_fields if field not in set(self._documented_columns())]

        assert not missing, f"docs/dataset-columns.md に記載のない列: {missing}"

    def test_表に実在しない列を載せていない(self) -> None:
        stale = [column for column in self._documented_columns() if column not in BurdenRow.model_fields]

        assert not stale, f"docs/dataset-columns.md に実在しない列がある: {stale}"

    def test_表の並びがBurdenRowの定義順と一致する(self) -> None:
        # CSV / parquet の列順は `BurdenRow` の定義順そのものだと表の前文が約束している。
        # 末尾に足す限り並びは変わらないため、ずれたら表への追記位置が間違っている。
        assert self._documented_columns() == list(BurdenRow.model_fields)


class TestDatasetSize:
    """`docs/` が手書きしているデータセットの行数が `burden_table.csv` の実際と一致する。

    再実装者は「全 N 行が一致すれば正しい」という基準としてこの数を読む。年や年収帯を足すと
    実ファイルだけが伸びて、散文の N が古いまま残る（Issue #75 で 512 → 800 に手で直した箇所）。
    `docs/verification.md` は生成物なので自動で追従するが、ここに挙げる 2 箇所は手書き。
    """

    TABLE = REPO_ROOT / "data" / "generated" / "burden_table.csv"

    @classmethod
    def _dimensions(cls) -> tuple[int, int, int]:
        """`burden_table.csv` の（年数, 年収帯数, 行数）。"""
        rows = list(csv.DictReader(cls.TABLE.read_text(encoding="utf-8").splitlines()))
        return (
            len({row["year"] for row in rows}),
            len({row["annual_income"] for row in rows}),
            len(rows),
        )

    def test_年数と年収帯数の積が実ファイルと一致する(self) -> None:
        years, incomes, rows = self._dimensions()
        found = [
            (path.name, match)
            for path in _markdown_files()
            for match in re.findall(r"(\d+) 年 × (\d+) 年収帯 = ([\d,]+) 行", path.read_text(encoding="utf-8"))
        ]

        assert found, "«N 年 × M 年収帯 = R 行» と書いた箇所が 1 つもない（表現を変えたなら本テストも直す）"
        for name, (stated_years, stated_incomes, stated_rows) in found:
            stated = (int(stated_years), int(stated_incomes), int(stated_rows.replace(",", "")))

            assert stated == (years, incomes, rows), f"{name} の «年 × 年収帯 = 行» が実ファイルと違う"

    def test_再現行数が実ファイルと一致する(self) -> None:
        _years, _incomes, rows = self._dimensions()
        found = [
            (path.name, stated)
            for path in _markdown_files()
            for stated in re.findall(r"([\d,]+) 行を再現", path.read_text(encoding="utf-8"))
        ]

        assert found, "«N 行を再現» と書いた箇所が 1 つもない（表現を変えたなら本テストも直す）"
        for name, stated in found:
            assert int(stated.replace(",", "")) == rows, f"{name} の «{stated} 行を再現» が実ファイルと違う"


def test_端数処理の一覧が実在する関数を指している() -> None:
    """`docs/formulas.md` の «端数処理の一覧» が `rounding.py` の関数名と対応していることを確かめる。

    丸めの実装を改名したときに、一覧だけが古い名前のまま残るのを防ぐ。
    """
    rounding = (REPO_ROOT / "src" / "japan_takehome" / "calculators" / "rounding.py").read_text(encoding="utf-8")
    defined = set(re.findall(r"^def (\w+)", rounding, flags=re.MULTILINE))
    referenced = set(re.findall(r"`rounding\.(\w+)`", (REPO_ROOT / "docs" / "formulas.md").read_text(encoding="utf-8")))

    assert referenced, "docs/formulas.md が rounding.py の関数を 1 つも参照していない"
    assert referenced <= defined, f"rounding.py に存在しない関数を参照している: {sorted(referenced - defined)}"
    assert defined <= referenced, f"docs/formulas.md に載っていない丸めがある: {sorted(defined - referenced)}"
