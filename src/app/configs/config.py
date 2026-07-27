"""アプリケーション設定。

環境変数は必ずこの `config` を介して参照する（環境変数への直接アクセスは禁止）。
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "dev"
    log_level: str = "INFO"


config = Settings()
