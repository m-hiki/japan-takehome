"""backend テストの共通設定。外部サービスは原則モックする。"""

import os

os.environ.setdefault("ENV", "test")
