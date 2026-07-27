"""ロガー設定。"""

import logging

from app.configs.config import config


def _build_logger() -> logging.Logger:
    logger = logging.getLogger("app")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(config.log_level)
    return logger


logger = _build_logger()
