"""Puts overlays on the running mpv and keeps them current."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any, Protocol

from picast.overlay.clock import ASS_RES, ClockStyle, clock_ass
from picast.overlay.layout import Placement
from picast.overlay.logo import overlay_add_args, prepare_logo

log = logging.getLogger(__name__)

LOGO_OVERLAY_ID = 1  # overlay-add ids (bitmaps), 0..63
CLOCK_OSD_ID = 1  # osd-overlay ids (ASS text), separate number space


class OverlayIpc(Protocol):
    async def command(self, *args: Any, timeout: float = ...) -> Any: ...
    async def command_named(self, name: str, timeout: float = ..., **params: Any) -> Any: ...
    async def get_property(self, name: str) -> Any: ...


class OverlayManager:
    def __init__(
        self,
        ipc: OverlayIpc,
        runtime_dir: Path,
        tz: tzinfo,
        now: Callable[[tzinfo], datetime] = datetime.now,
    ) -> None:
        self._ipc = ipc
        self._runtime_dir = runtime_dir
        self._tz = tz
        self._now = now
        self._clock_task: asyncio.Task[None] | None = None

    async def screen_size(self) -> tuple[int, int]:
        """Output size in pixels; 1920x1080 until mpv knows it."""
        try:
            dims = await self._ipc.get_property("osd-dimensions")
        except Exception:  # noqa: BLE001 - property is unavailable before the first frame
            dims = None
        if isinstance(dims, dict) and dims.get("w") and dims.get("h"):
            return int(dims["w"]), int(dims["h"])
        return 1920, 1080

    async def show_logo(
        self, source: Path, placement: Placement, height_pct: float = 8.0, opacity: float = 1.0
    ) -> None:
        width, height = await self.screen_size()
        raw = prepare_logo(
            source, self._runtime_dir / "overlay-logo.bgra", height, height_pct, opacity
        )
        args = overlay_add_args(LOGO_OVERLAY_ID, raw, placement, width, height)
        await self._ipc.command("overlay-add", *args)
        log.info(
            "logo %s at %s (%dx%d on %dx%d)",
            source.name,
            args[1:3],
            raw.width,
            raw.height,
            width,
            height,
        )

    async def hide_logo(self) -> None:
        await self._ipc.command("overlay-remove", LOGO_OVERLAY_ID)

    async def update_clock(self, style: ClockStyle, placement: Placement) -> None:
        await self._ipc.command_named(
            "osd-overlay",
            id=CLOCK_OSD_ID,
            format="ass-events",
            data=clock_ass(self._now(self._tz), style, placement),
            res_x=ASS_RES[0],
            res_y=ASS_RES[1],
            z=1,
        )

    def start_clock(self, style: ClockStyle, placement: Placement) -> None:
        self.stop_clock()
        self._clock_task = asyncio.create_task(self._clock_loop(style, placement))

    def stop_clock(self) -> None:
        if self._clock_task is not None:
            self._clock_task.cancel()
            self._clock_task = None

    async def _clock_loop(self, style: ClockStyle, placement: Placement) -> None:
        loop = asyncio.get_running_loop()
        while True:
            try:
                await self.update_clock(style, placement)
            except Exception as exc:  # noqa: BLE001 - keep the clock alive, mpv may restart
                log.warning("clock update failed: %s", exc)
            # Wake up just after the next full second so the display never lags.
            await asyncio.sleep(1.0 - (loop.time() % 1.0) + 0.02)

    async def set_ticker(self, text: str) -> None:
        """Text for the mpv Lua ticker script (empty string hides it)."""
        await self._ipc.command("script-message", "picast-ticker", text)
