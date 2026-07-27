"""batch コンポーネントの CLI エントリポイント（typer）。"""

import typer

from batch.configs.config import config
from batch.configs.log import logger

app = typer.Typer(help="バッチ処理 CLI")


@app.callback()
def _main() -> None:
    """バッチ処理 CLI。

    コマンドを1つだけにしても常にサブコマンド名を必須にするためのコールバック
    （typer の単一コマンド最適化を無効化する）。
    """


@app.command()
def hello(name: str = typer.Option("world", help="宛先の名前")) -> None:
    """サンプルコマンド。実際のユースケースに置き換える。"""
    logger.info("hello を実行 (env=%s)", config.env)
    typer.echo(f"hello, {name}")


if __name__ == "__main__":
    app()
