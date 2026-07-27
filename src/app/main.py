"""アプリケーションのエントリポイント。

用途に応じて typer CLI や FastAPI アプリに置き換える。
"""

from app.configs.config import config
from app.configs.log import logger


def main() -> None:
    """エントリポイント（`app` コンソールスクリプトから起動）。"""
    logger.info("app started (env=%s)", config.env)


if __name__ == "__main__":
    main()
