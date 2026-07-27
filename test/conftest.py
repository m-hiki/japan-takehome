"""pytest 共通フィクスチャ。

本プロジェクトは外部サービスへ接続しないためモックは不要。`data/raw` の実データを読む
テストのために、リポジトリルートとローダの結果を共有する。
"""

from pathlib import Path

import pytest

from japan_takehome.loaders.raw import SystemData, load_system_data

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def raw_dir() -> Path:
    """`data/raw`（制度データ）のパス。"""
    return REPO_ROOT / "data" / "raw"


@pytest.fixture(scope="session")
def system_data(raw_dir: Path) -> SystemData:
    """`data/raw` を読み込んだ制度データ全体。"""
    return load_system_data(raw_dir)
