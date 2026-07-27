"""batch CLI のユニットテスト。"""

from typer.testing import CliRunner

from batch.main import app

runner = CliRunner()


def test_hello() -> None:
    result = runner.invoke(app, ["hello", "--name", "alpaca"])
    assert result.exit_code == 0
    assert "hello, alpaca" in result.stdout
