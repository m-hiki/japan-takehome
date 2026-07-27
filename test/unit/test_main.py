"""main モジュールのユニットテスト。"""

from app.configs.config import Settings


def test_settings_defaults() -> None:
    settings = Settings()
    assert settings.log_level == "INFO"
