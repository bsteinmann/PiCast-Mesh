"""Playback engine: plays a stream of items in one mpv process without black gaps.

How the switch stays seamless: mpv's own playlist always holds the current item at
index 0 and the next one at index 1. With ``--prefetch-playlist`` mpv opens the next file
while the current one still plays, and ``--keep-open`` holds the last video frame.

* image: shown until its duration is over, then picastd sends ``playlist-next``.
* video: plays to its end, mpv moves on to index 1 by itself.

After each switch picastd removes the old entry and appends the next item, so the
playlist never grows. The time from the switch until mpv reports ``playback-restart``
(first frame of the new item on screen) is measured and kept in ``stats``.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

log = logging.getLogger(__name__)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
VIDEO_SUFFIXES = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".ts"}

POS_OBSERVER = 1
START_TIMEOUT_S = 10.0
ADVANCE_GRACE_S = 15.0
MAX_VIDEO_S = 6 * 3600.0


class Kind(StrEnum):
    IMAGE = "image"
    VIDEO = "video"


@dataclass(frozen=True)
class PlayItem:
    path: Path
    kind: Kind
    duration: float = 10.0  # images only; videos play to their end

    @classmethod
    def from_path(cls, path: Path, image_seconds: float = 10.0) -> PlayItem:
        suffix = path.suffix.lower()
        if suffix in IMAGE_SUFFIXES:
            return cls(path, Kind.IMAGE, image_seconds)
        if suffix in VIDEO_SUFFIXES:
            return cls(path, Kind.VIDEO)
        raise ValueError(f"unsupported media type: {path.name}")


def folder_source(folder: Path, image_seconds: float = 10.0) -> Iterator[PlayItem]:
    """Endless loop over the media files of a folder, sorted by name."""
    items = []
    for path in sorted(folder.iterdir()):
        try:
            items.append(PlayItem.from_path(path, image_seconds))
        except ValueError:
            continue
    if not items:
        raise ValueError(f"no images or videos in {folder}")
    while True:
        yield from items


class MpvLike(Protocol):
    async def command(self, *args: Any, timeout: float = ...) -> Any: ...
    async def get_property(self, name: str) -> Any: ...
    async def observe_property(self, observer_id: int, name: str) -> None: ...
    async def loadfile(self, path: str | Path, mode: str = ...) -> None: ...


@dataclass
class SwitchStats:
    """How long switches took: from the switch until the new item's first frame."""

    samples_ms: list[float] = field(default_factory=list)
    failed: int = 0
    timeouts: int = 0

    def add(self, ms: float) -> None:
        self.samples_ms.append(ms)

    def summary(self) -> dict[str, Any]:
        samples = sorted(self.samples_ms)
        if not samples:
            return {"switches": 0, "failed": self.failed, "timeouts": self.timeouts}
        return {
            "switches": len(samples),
            "avg_ms": round(sum(samples) / len(samples), 1),
            "p95_ms": round(samples[min(len(samples) - 1, int(len(samples) * 0.95))], 1),
            "max_ms": round(samples[-1], 1),
            "failed": self.failed,
            "timeouts": self.timeouts,
        }


class PlaybackEngine:
    def __init__(
        self,
        source: Iterator[PlayItem],
        on_switch: Callable[[PlayItem, float | None], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._on_switch = on_switch
        self._clock = clock
        self._events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._ipc: MpvLike | None = None
        self.stats = SwitchStats()
        self.current: PlayItem | None = None

    def on_event(self, event: dict[str, Any]) -> None:
        """Pass this to ``MpvIpc(on_event=...)``."""
        self._events.put_nowait(event)

    def bind(self, ipc: MpvLike) -> None:
        self._ipc = ipc

    async def run(self, stop: asyncio.Event | None = None) -> None:
        ipc = self._require_ipc()
        stop = stop or asyncio.Event()
        await ipc.observe_property(POS_OBSERVER, "playlist-pos")

        current = next(self._source)
        started = self._clock()
        await ipc.loadfile(current.path, "replace")
        upcoming = next(self._source)
        await ipc.loadfile(upcoming.path, "append")
        ok = await self._wait_started(current)
        self._report(current, started, ok)

        while not stop.is_set():
            switched_at = await self._play(current, stop, failed=not ok)
            if switched_at is None:  # stopped
                return
            ok = await self._wait_started(upcoming)
            self._report(upcoming, switched_at, ok)
            await ipc.command("playlist-remove", 0)
            current, upcoming = upcoming, next(self._source)
            await ipc.loadfile(upcoming.path, "append")

    async def _play(self, item: PlayItem, stop: asyncio.Event, failed: bool) -> float | None:
        """Play ``item`` (index 0) until it is time for index 1. Returns the switch time."""
        ipc = self._require_ipc()
        self.current = item
        if failed:
            # At start-up mpv already moved past the broken file by itself (index 1 existed).
            # Later the broken file was the last entry, mpv went idle: start index 1 now.
            event_time = await self._wait_advance(0.3)
            if event_time is not None:
                return event_time
            switched_at = self._clock()
            await ipc.command("playlist-play-index", 1)
            await self._wait_advance(START_TIMEOUT_S)
            return switched_at

        if item.kind is Kind.IMAGE:
            if await _sleep_or_stop(item.duration, stop):
                return None
            switched_at = self._clock()
            await ipc.command("playlist-next", "force")
            await self._wait_advance(START_TIMEOUT_S)
            return switched_at

        duration = await self._duration()
        limit = (duration + ADVANCE_GRACE_S) if duration else MAX_VIDEO_S
        waiter = asyncio.create_task(self._wait_advance(limit))
        stopper = asyncio.create_task(stop.wait())
        done, _ = await asyncio.wait({waiter, stopper}, return_when=asyncio.FIRST_COMPLETED)
        stopper.cancel()
        if waiter not in done:
            waiter.cancel()
            return None
        event_time = waiter.result()
        if event_time is not None:
            return event_time
        log.warning("video %s did not end within %.0f s, skipping", item.path.name, limit)
        self.stats.timeouts += 1
        switched_at = self._clock()
        await ipc.command("playlist-next", "force")
        await self._wait_advance(START_TIMEOUT_S)
        return switched_at

    async def _duration(self) -> float | None:
        try:
            value = await self._require_ipc().get_property("duration")
        except Exception:  # noqa: BLE001 - mpv answers an error while the value is unknown
            return None
        return float(value) if isinstance(value, int | float) and value > 0 else None

    async def _wait_started(self, item: PlayItem) -> bool:
        """Wait until ``item`` shows its first frame; False if mpv could not play it."""
        event = await self._wait_for(
            lambda e: (
                e.get("event") == "playback-restart"
                or (e.get("event") == "end-file" and e.get("reason") == "error")
            ),
            START_TIMEOUT_S,
        )
        if event is None:
            log.warning("no playback-restart within %.0f s", START_TIMEOUT_S)
            self.stats.timeouts += 1
            return True  # assume it plays, the next switch will show
        if event.get("event") == "end-file":
            self.stats.failed += 1
            log.error("mpv could not play %s, skipping it", item.path)
            return False
        return True

    async def _wait_advance(self, timeout: float) -> float | None:
        """Wait until mpv moved to index 1; returns the time it happened, None on timeout."""
        event = await self._wait_for(
            lambda e: (
                e.get("event") == "property-change"
                and e.get("id") == POS_OBSERVER
                and e.get("data") == 1
            ),
            timeout,
        )
        return None if event is None else self._clock()

    async def _wait_for(
        self, predicate: Callable[[dict[str, Any]], bool], timeout: float
    ) -> dict[str, Any] | None:
        deadline = self._clock() + timeout
        while True:
            remaining = deadline - self._clock()
            if remaining <= 0:
                return None
            try:
                event = await asyncio.wait_for(self._events.get(), remaining)
            except TimeoutError:
                return None
            if predicate(event):
                return event

    def _report(self, item: PlayItem, since: float, ok: bool) -> None:
        elapsed = (self._clock() - since) * 1000 if ok else None
        if elapsed is not None:
            self.stats.add(elapsed)
        if self._on_switch is not None:
            self._on_switch(item, elapsed)

    def _require_ipc(self) -> MpvLike:
        if self._ipc is None:
            raise RuntimeError("call bind() before run()")
        return self._ipc


async def _sleep_or_stop(seconds: float, stop: asyncio.Event) -> bool:
    """Sleep; returns True if ``stop`` was set in the meantime."""
    try:
        await asyncio.wait_for(stop.wait(), seconds)
    except TimeoutError:
        return False
    return True
