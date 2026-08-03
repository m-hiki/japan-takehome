"""プロジェクトのパス設定。

本プロジェクトは外部サービスへ接続しないため、設定は「どこを読み、どこへ書くか」だけを持つ。
データの流れは `data/raw`（人が編集する唯一の場所）→ `data/generated` → `graphs` の一方向。
"""

from pathlib import Path

_MARKER = "pyproject.toml"


def _find_project_root() -> Path:
    """`pyproject.toml` を目印にプロジェクトルートを解決する。

    カレントディレクトリから遡って探し、見つからなければこのファイルの位置から逆算する
    （`src/japan_takehome/configs/config.py` の 3 階層上がルート）。
    """
    for candidate in (Path.cwd(), *Path.cwd().parents):
        if (candidate / _MARKER).is_file():
            return candidate
    return Path(__file__).resolve().parents[3]


class Paths:
    """入出力ディレクトリの集約。"""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root if root is not None else _find_project_root()

    @property
    def raw_dir(self) -> Path:
        """制度データ（人が編集する唯一の場所）。"""
        return self.root / "data" / "raw"

    @property
    def generated_dir(self) -> Path:
        """生成データセットの出力先。"""
        return self.root / "data" / "generated"

    @property
    def graphs_dir(self) -> Path:
        """グラフ（PNG）の出力先。"""
        return self.root / "graphs"

    @property
    def docs_dir(self) -> Path:
        """ドキュメント。`verification.md` だけが生成物で、他は人が書く。"""
        return self.root / "docs"

    @property
    def verification_md(self) -> Path:
        """検算ベクトル（自動生成）。"""
        return self.docs_dir / "verification.md"

    @property
    def burden_table_csv(self) -> Path:
        return self.generated_dir / "burden_table.csv"

    @property
    def burden_table_parquet(self) -> Path:
        return self.generated_dir / "burden_table.parquet"

    @property
    def system_json(self) -> Path:
        """制度データの JSON（別実装へ渡す形）。"""
        return self.generated_dir / "system.json"


paths = Paths()
