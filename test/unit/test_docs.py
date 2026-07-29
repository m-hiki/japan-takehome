"""ドキュメントの構造を検査する。

年を追加するたびに `docs/` の表を手で書き換えるため、表の列数がずれたり見出しが重複したりする。
実際に PR #19 と #21 で、節を挿入する際の文字列置換を誤って表を壊した。目視では見落とすので、
機械的に検査する。
"""

import re
from collections import Counter
from pathlib import Path

import pytest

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
