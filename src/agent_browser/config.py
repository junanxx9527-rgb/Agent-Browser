from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppConfig:
    public_base_url: str | None
    cors_origin: str
    max_body_bytes: int
    environment: str
    database_path: Path
    require_api_key: bool

    @property
    def is_production(self) -> bool:
        return self.environment.casefold() == "production"


def env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().casefold() in {"1", "true", "yes", "on"}


def load_config() -> AppConfig:
    root = Path(__file__).resolve().parents[2]
    environment = os.getenv("AGENT_BROWSER_ENV", "development")
    db_path = Path(os.getenv("AGENT_BROWSER_DB_PATH", str(root / "local" / "agent_browser.sqlite3")))
    return AppConfig(
        public_base_url=os.getenv("AGENT_BROWSER_PUBLIC_BASE_URL"),
        cors_origin=os.getenv("AGENT_BROWSER_CORS_ORIGIN", "*"),
        max_body_bytes=int(os.getenv("AGENT_BROWSER_MAX_BODY_BYTES", "1048576")),
        environment=environment,
        database_path=db_path,
        require_api_key=env_bool("AGENT_BROWSER_REQUIRE_API_KEY", environment.casefold() == "production"),
    )
