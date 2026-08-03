"""`python -m japan_takehome` で CLI を起動する。

entry point（`japan-takehome`）と同じ `cli.app` を呼ぶだけ。
CLI の定義は `cli.py` にある。
"""

from japan_takehome.cli import app

app()
