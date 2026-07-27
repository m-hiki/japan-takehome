"""`data/raw` の読み込み（出典とスキーマを型で固定する層）。"""

from japan_takehome.loaders.raw import SystemData, load_system_data

__all__ = ["SystemData", "load_system_data"]
