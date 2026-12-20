"""Paths the player needs at run time, with fallbacks for manual test runs over SSH."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from picast.core.settings import Settings

TICKER_SCRIPT = "ticker.lua"


def runtime_dir(settings: Settings) -> Path:
    """``/run/picast`` under systemd; a private temp dir when started by hand."""
    for candidate in (
        settings.runtime_dir,
        Path(os.environ["XDG_RUNTIME_DIR"]) / "picast" if "XDG_RUNTIME_DIR" in os.environ else None,
        Path(tempfile.gettempdir()) / f"picast-{os.getuid()}",
    ):
        if candidate is None:
            continue
        try:
            candidate.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        if os.access(candidate, os.W_OK):
            return candidate
    raise RuntimeError("no writable runtime directory found")


def scripts_dir() -> Path | None:
    """Folder with the mpv Lua scripts: env override, installed copy, or the source tree."""
    candidates = [
        Path(os.environ["PICAST_SCRIPTS_DIR"]) if "PICAST_SCRIPTS_DIR" in os.environ else None,
        Path("/opt/picast/mpv-scripts"),
        Path(__file__).resolve().parents[2] / "mpv-scripts",
    ]
    for candidate in candidates:
        if candidate is not None and (candidate / TICKER_SCRIPT).is_file():
            return candidate
    return None
