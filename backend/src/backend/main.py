"""backend の FastAPI アプリケーション。"""

from fastapi import FastAPI

from backend.api.health import router as health_router
from backend.configs.config import config

app = FastAPI(title="backend", version="0.1.0")
app.include_router(health_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "backend", "env": config.env}
