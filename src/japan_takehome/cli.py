"""CLI の定義。

`generate`（data/raw → data/generated）、`export-json`（data/raw → data/generated/system.json）、
`docs`（data/raw → docs/verification.md）、`plot`（data/generated → graphs）の 4 コマンド。
いずれも make から呼ばれる。

**各コマンドはパスを渡してユースケースを呼び、結果をログに出すだけ**にする。
書き出しや `mkdir` はそれぞれのモジュール側が持つ（テストからも直接呼べるようにするため）。

実行は `japan-takehome <command>`（entry point）または `python -m japan_takehome`。
"""

import typer

from japan_takehome import export_json, graphs, pipeline, verification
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


@app.command("export-json")
def export_json_command() -> None:
    """制度データを `data/generated/system.json` へ書き出す。"""
    export_json.generate(paths.raw_dir, paths.system_json, paths.root)


@app.command()
def docs() -> None:
    """検算ベクトル（`docs/verification.md`）を再生成する。"""
    verification.generate(paths.raw_dir, paths.verification_md)


@app.command()
def plot() -> None:
    """生成データセットからグラフを再生成する。"""
    outputs = graphs.plot(paths.burden_table_csv, paths.graphs_dir)
    logger.info("完了: %d 件のグラフ", len(outputs))
