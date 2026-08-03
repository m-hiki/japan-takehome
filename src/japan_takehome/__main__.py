"""`python -m japan_takehome` で CLI を起動する。

entry point（`japan-takehome`）と同じ `cli.app` を呼ぶだけ。
CLI の定義は `cli.py` にある。

`runpy` は `python -m` で `__name__` を `"__main__"` にするのでガードが効く。
ガードを付けておくと、このモジュールを誤って import しても CLI が走り出さない。
"""

from japan_takehome.cli import app

if __name__ == "__main__":
    app()
