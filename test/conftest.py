"""pytest 共通フィクスチャ。

外部サービス（DB / LLM / 外部 API）は原則モックする。
"""

import os

os.environ.setdefault("ENV", "test")
