"""CLI の検査。

コマンドの中身（計算・書き出し）は各モジュールのテストで見ているので、ここでは
**入口が壊れていないこと**と**コマンドが薄いこと**だけを固定する。
"""

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from pytest_mock import MockerFixture
from typer.testing import CliRunner

from japan_takehome import export_json, graphs, verification
from japan_takehome.cli import app
from japan_takehome.configs.config import paths
from japan_takehome.loaders.raw import SystemData

REPO_ROOT = Path(__file__).resolve().parents[2]
runner = CliRunner()


def test_entry_pointがcliのappを指している() -> None:
    """`pyproject.toml` の entry point がモジュール改名に追従していることを確かめる。"""
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        scripts = tomllib.load(handle)["project"]["scripts"]

    assert scripts["japan-takehome"] == "japan_takehome.cli:app"


ANSI = re.compile(r"\x1b\[[0-9;]*m")
"""rich の装飾。CI では色が有効になり、`python -m japan_takehome` が複数の span に分断される。"""


def test_モジュールとして実行できる() -> None:
    """`python -m japan_takehome` が動くこと（`__main__.py` の存在意義）。

    出力の照合には装飾を落としてから当てる。rich は `python ` / `-m` / ` japan_takehome` を
    別々に装飾するため、色付きのままだと文字列がつながらない（CI で実際に落ちた）。
    折り返し位置も端末幅で変わるので `COLUMNS` を固定する。
    """
    result = subprocess.run(
        [sys.executable, "-m", "japan_takehome", "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "COLUMNS": "200"},
    )
    output = ANSI.sub("", result.stdout)

    assert result.returncode == 0, result.stderr
    assert "python -m japan_takehome" in output
    assert "export-json" in output


@pytest.mark.parametrize("command", ["generate", "export-json", "docs", "plot", "verify-graphs"])
def test_各コマンドがヘルプを返す(command: str) -> None:
    result = runner.invoke(app, [command, "--help"])

    assert result.exit_code == 0, result.output


def test_引数なしならヘルプを出して終わる() -> None:
    # no_args_is_help=True。何も指定せずに実行して生成が走ってしまわないこと。
    result = runner.invoke(app, [])

    assert result.exit_code != 0
    assert "Usage:" in result.output


class TestVerifyGraphsCommand:
    """`verify-graphs` の終了コード（Issue #77）。

    古さの判定そのものは `test_graphs.py` で見ているので、ここでは
    **CI が fail 条件として読む終了コード**と、渡しているパスだけを固定する。
    実データを描き直すと遅いうえ、判定ロジックの二重テストになる。
    """

    def test_最新なら成功する(self, mocker: MockerFixture) -> None:
        mocker.patch.object(graphs, "verify_freshness", return_value=[])

        result = runner.invoke(app, ["verify-graphs"])

        assert result.exit_code == 0, result.output

    def test_古ければ終了コード1で落ちる(self, mocker: MockerFixture) -> None:
        # ここが 0 のままだと CI が素通りし、Issue #77 の事故（グラフの描き直し忘れ）が再発する。
        stale = mocker.patch.object(graphs, "verify_freshness", return_value=[Path("graphs/take_home_rate_trend.png")])

        result = runner.invoke(app, ["verify-graphs"])

        assert result.exit_code == 1, result.output
        assert stale.call_count == 1

    def test_生成データセットとgraphsを照合する(self, mocker: MockerFixture) -> None:
        # 引数を取り違えると、常に「最新」あるいは常に「古い」と答える検証になる。
        stale = mocker.patch.object(graphs, "verify_freshness", return_value=[])

        runner.invoke(app, ["verify-graphs"])

        stale.assert_called_once_with(paths.burden_table_csv, paths.graphs_dir)


class TestWriteBelongsToModules:
    """書き出しは CLI ではなくモジュール側が持つ。

    CLI にファイル I/O が戻ると、テストから呼ぶのに CLI を経由するはめになる。
    ここでは「モジュールだけを呼んで書き出せる」ことを実際に確かめる。
    """

    def test_検算ベクトルをモジュールだけで書き出せる(self, tmp_path: Path) -> None:
        output = tmp_path / "nested" / "verification.md"

        count = verification.generate(REPO_ROOT / "data" / "raw", output)

        assert count == len(verification.CASES)
        assert output.read_text(encoding="utf-8").startswith("# 検算ベクトル")

    def test_JSONをモジュールだけで書き出せる(self, tmp_path: Path, system_data: SystemData) -> None:
        output = tmp_path / "nested" / "system.json"

        years = export_json.generate(REPO_ROOT / "data" / "raw", output, REPO_ROOT)

        assert years == len(system_data.available_years)
        assert json.loads(output.read_text(encoding="utf-8"))["meta"]["version"] == export_json.read_version(REPO_ROOT)
