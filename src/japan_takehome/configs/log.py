"""ロガー設定。"""

import logging


def _build_logger() -> logging.Logger:
    logger = logging.getLogger("japan_takehome")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger


logger = _build_logger()
