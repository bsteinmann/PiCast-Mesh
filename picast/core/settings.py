"""Runtime settings, read from environment variables with sensible defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path("/var/lib/picast")
    runtime_dir: Path = Path("/run/picast")
    timezone: str = "Europe/Berlin"
    host: str = "0.0.0.0"
    port: int = 8080  # HTTPS on 443 follows in milestone M2

    @classmethod
    def from_env(cls) -> Settings:
        defaults = cls()
        return cls(
            data_dir=Path(os.environ.get("PICAST_DATA_DIR", defaults.data_dir)),
            runtime_dir=Path(os.environ.get("PICAST_RUNTIME_DIR", defaults.runtime_dir)),
            timezone=os.environ.get("PICAST_TIMEZONE", defaults.timezone),
            host=os.environ.get("PICAST_HOST", defaults.host),
            port=int(os.environ.get("PICAST_PORT", defaults.port)),
        )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "picast.db"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def mpv_socket(self) -> Path:
        return self.runtime_dir / "mpv.sock"
