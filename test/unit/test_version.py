"""`make version` の抽出ロジックを検査する。

リリースは `.github/workflows/release.yml` がタグと `pyproject.toml` の version を
突き合わせて可否を決める。抽出が壊れるとリリースが落ちる（あるいは通ってしまう）ため、
`make version` の出力が pyproject の値と一致することを固定する。

抽出を `sed 's/version = "\\(.*\\)"/\\1/'` と書くと `.*` が貪欲なため行末のコメントまで
拾ってしまう。実際にこの形で `2026.8.0  # CalVer（…）` を返す不具合を出した。
"""

import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_version(cwd: Path) -> str:
    result = subprocess.run(["make", "--silent", "version"], cwd=cwd, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def _pyproject_version(path: Path) -> str:
    with path.open("rb") as handle:
        version: str = tomllib.load(handle)["project"]["version"]
    return version


def test_makeのversionがpyprojectと一致する() -> None:
    assert _make_version(REPO_ROOT) == _pyproject_version(REPO_ROOT / "pyproject.toml")


@pytest.mark.parametrize(
    "line",
    [
        'version = "9999.1.0"',
        'version = "9999.1.0"  # 行末コメント',
        'version = "9999.1.0"\t# タブ区切りのコメント',
        'version = "9999.1.0"   ',
    ],
    ids=["plain", "comment", "tab-comment", "trailing-space"],
)
def test_行末に何が付いていても閉じ引用符までしか拾わない(tmp_path: Path, line: str) -> None:
    # Makefile と pyproject.toml だけを写した最小のツリーで確かめる。
    shutil.copy(REPO_ROOT / "Makefile", tmp_path / "Makefile")
    original = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    current = next(ln for ln in original.splitlines() if ln.startswith("version = "))
    (tmp_path / "pyproject.toml").write_text(original.replace(current, line, 1), encoding="utf-8")

    assert _make_version(tmp_path) == "9999.1.0"
