"""In-process stand-in for mpv that behaves like its playlist and sends its events."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from picast.player.mpv_ipc import MpvError


class FakeMpv:
    def __init__(
        self,
        on_event: Callable[[dict[str, Any]], None],
        durations: dict[str, float] | None = None,
        broken: set[str] | None = None,
        start_delay: float = 0.01,
    ) -> None:
        self.on_event = on_event
        self.durations = durations or {}  # video name -> seconds
        self.broken = broken or set()
        self.start_delay = start_delay
        self.playlist: list[str] = []
        self.pos = -1
        self.shown: list[str] = []  # names in the order they reached the screen
        self.commands: list[tuple[Any, ...]] = []
        self.max_playlist = 0
        self._observed: dict[str, int] = {}
        self._advance: asyncio.TimerHandle | None = None
        self._generation = 0

    # --- MpvLike --------------------------------------------------------------------

    async def command(self, *args: Any, timeout: float = 5.0) -> Any:
        self.commands.append(args)
        name = args[0]
        if name == "playlist-next":
            if self.pos + 1 >= len(self.playlist):
                raise MpvError("playlist-next: error running command")
            self._set_pos(self.pos + 1)
        elif name == "playlist-play-index":
            index = int(args[1])
            if not 0 <= index < len(self.playlist):
                raise MpvError("playlist-play-index: error running command")
            self._set_pos(index)
        elif name == "playlist-remove":
            index = int(args[1])
            del self.playlist[index]
            if index < self.pos:
                self._set_pos(self.pos - 1, start=False)
            elif index == self.pos:  # removing the file that plays stops it
                self._set_pos(-1, start=False)
        elif name == "observe_property":
            self._observed[args[2]] = int(args[1])
        elif name in {"overlay-add", "overlay-remove", "script-message"}:
            pass
        else:
            raise MpvError(f"{name}: unknown in fake")
        return None

    async def command_named(self, name: str, timeout: float = 5.0, **params: Any) -> Any:
        self.commands.append((name, params))
        return None

    async def get_property(self, name: str) -> Any:
        if name == "duration":
            current = self.playlist[self.pos]
            if current in self.durations:
                return self.durations[current]
            raise MpvError("get_property: property unavailable")
        if name == "osd-dimensions":
            return {"w": 1920, "h": 1080}
        raise MpvError(f"get_property {name}: unknown in fake")

    async def observe_property(self, observer_id: int, name: str) -> None:
        await self.command("observe_property", observer_id, name)

    async def loadfile(self, path: str | Path, mode: str = "replace") -> None:
        name = Path(path).name
        self.commands.append(("loadfile", name, mode))
        if mode == "replace":
            self.playlist = [name]
            self._set_pos(0)
        elif mode == "append":
            self.playlist.append(name)
        else:
            raise MpvError(f"loadfile mode {mode}")
        self.max_playlist = max(self.max_playlist, len(self.playlist))

    # --- simulation -----------------------------------------------------------------

    def _emit(self, event: dict[str, Any]) -> None:
        asyncio.get_running_loop().call_soon(self.on_event, event)

    def _set_pos(self, pos: int, start: bool = True) -> None:
        self.pos = pos
        if "playlist-pos" in self._observed:
            self._emit(
                {
                    "event": "property-change",
                    "id": self._observed["playlist-pos"],
                    "name": "playlist-pos",
                    "data": pos,
                }
            )
        if start:
            self._generation += 1  # a new file starts: pending timers of the old one expire
            if self._advance is not None:
                self._advance.cancel()
            asyncio.get_running_loop().call_later(self.start_delay, self._started, self._generation)

    def _started(self, generation: int) -> None:
        if generation != self._generation:
            return
        name = self.playlist[self.pos]
        if name in self.broken:
            self._emit({"event": "end-file", "reason": "error"})
            if self.pos + 1 < len(self.playlist):
                self._set_pos(self.pos + 1)
            else:  # end of playlist: mpv goes idle
                self._set_pos(-1, start=False)
            return
        self.shown.append(name)
        self._emit({"event": "playback-restart"})
        if name in self.durations:  # video: mpv moves on by itself at its end
            self._advance = asyncio.get_running_loop().call_later(
                self.durations[name], self._video_ended, generation
            )

    def _video_ended(self, generation: int) -> None:
        if generation == self._generation and self.pos + 1 < len(self.playlist):
            self._set_pos(self.pos + 1)
