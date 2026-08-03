"""CLI エントリポイント。

`generate`（data/raw → data/generated）、`plot`（data/generated → graphs）、
`docs`（data/raw → docs/verification.md）、`export-json`（data/raw → data/generated/system.json）
の 4 コマンドを持つ。いずれも make から呼ばれる。
"""

import typer

from japan_takehome import export_json, graphs, pipeline, verification
from japan_takehome.configs.config import paths
from japan_takehome.configs.log import logger
from japan_takehome.loaders.raw import load_system_data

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


@app.command()
def docs() -> None:
    """検算ベクトル（`docs/verification.md`）を再生成する。"""
    content = verification.build_markdown(load_system_data(paths.raw_dir))
    paths.verification_md.write_text(content, encoding="utf-8")
    logger.info("生成: %s（%d 件）", paths.verification_md, len(verification.CASES))


@app.command("export-json")
def export_json_command() -> None:
    """制度データを `data/generated/system.json` へ書き出す。"""
    system_data = load_system_data(paths.raw_dir)
    version = export_json.read_version(paths.root)
    paths.generated_dir.mkdir(parents=True, exist_ok=True)
    paths.system_json.write_text(export_json.dump(system_data, version), encoding="utf-8")
    logger.info("生成: %s（%d 年・v%s）", paths.system_json, len(system_data.available_years), version)


if __name__ == "__main__":
    app()
