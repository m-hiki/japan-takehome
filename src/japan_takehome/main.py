"""CLI エントリポイント。

`generate`（data/raw → data/generated）と `plot`（data/generated → graphs）の 2 コマンドだけを持つ。
どちらも make から呼ばれる（`make generate` / `make plot`）。
"""

import typer

from japan_takehome import graphs, pipeline
from japan_takehome.configs.config import paths
from japan_takehome.configs.log import logger

app = typer.Typer(
    help="日本の給与所得者の税・社会保険負担推移データセットを生成する。",
    no_args_is_help=True,
    add_completion=False,
)


@app.command()
def generate() -> None:
    """`data/raw` の制度データからデータセットを再生成する。"""
    frame = pipeline.generate(paths.raw_dir, paths.generated_dir)
    years = int(frame["year"].nunique())
    logger.info("完了: %d 年 × %d 年収帯", years, len(frame) // years)


@app.command()
def plot() -> None:
    """生成データセットからグラフを再生成する。"""
    outputs = graphs.plot(paths.burden_table_csv, paths.graphs_dir)
    logger.info("完了: %d 件のグラフ", len(outputs))


if __name__ == "__main__":
    app()
