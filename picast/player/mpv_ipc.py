"""Asynchronous client for mpv's JSON IPC (``--input-ipc-server``)."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any


class MpvError(RuntimeError):
    """mpv reported an error, or the connection to it failed."""


class MpvIpc:
    def __init__(
        self, socket_path: str | Path, on_event: Callable[[dict[str, Any]], None] | None = None
    ) -> None:
        self._path = str(socket_path)
        self._on_event = on_event
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._task: asyncio.Task[None] | None = None

    async def connect(self, attempts: int = 50, delay: float = 0.1) -> None:
        """Connect, retrying while mpv is still starting up and has not created the socket."""
        last_error: OSError | None = None
        for _ in range(attempts):
            try:
                self._reader, self._writer = await asyncio.open_unix_connection(self._path)
                break
            except (FileNotFoundError, ConnectionRefusedError) as exc:
                last_error = exc
                await asyncio.sleep(delay)
        else:
            raise MpvError(f"cannot connect to mpv at {self._path}") from last_error
        self._task = asyncio.create_task(self._read_loop())

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(OSError):
                await self._writer.wait_closed()

    @property
    def connected(self) -> bool:
        return self._task is not None and not self._task.done()

    async def command(self, *args: Any, timeout: float = 5.0) -> Any:
        """Run an mpv command and return its ``data``; raises MpvError on failure."""
        return await self._send(list(args), str(args[0]), timeout)

    async def command_named(self, name: str, timeout: float = 5.0, **params: Any) -> Any:
        """Run a command with named arguments (``{"name": ..., ...}``), e.g. ``osd-overlay``."""
        return await self._send({"name": name, **params}, name, timeout)

    async def observe_property(self, observer_id: int, name: str) -> None:
        """Ask mpv to send ``property-change`` events for ``name``."""
        await self.command("observe_property", observer_id, name)

    async def _send(self, command: list[Any] | dict[str, Any], label: str, timeout: float) -> Any:
        if self._writer is None:
            raise MpvError("not connected")
        request_id = next(self._ids)
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            payload = {"command": command, "request_id": request_id}
            self._writer.write(json.dumps(payload).encode() + b"\n")
            await self._writer.drain()
            reply = await asyncio.wait_for(future, timeout)
        except TimeoutError as exc:
            raise MpvError(f"mpv did not answer {label!r} within {timeout} s") from exc
        except (ConnectionError, BrokenPipeError) as exc:
            raise MpvError("connection to mpv lost") from exc
        finally:
            self._pending.pop(request_id, None)
        if reply.get("error") != "success":
            raise MpvError(f"{label}: {reply.get('error')}")
        return reply.get("data")

    async def loadfile(self, path: str | Path, mode: str = "replace") -> None:
        await self.command("loadfile", str(path), mode)

    async def set_property(self, name: str, value: Any) -> None:
        await self.command("set_property", name, value)

    async def get_property(self, name: str) -> Any:
        return await self.command("get_property", name)

    async def _read_loop(self) -> None:
        assert self._reader is not None
        try:
            while line := await self._reader.readline():
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "request_id" in message:
                    future = self._pending.get(message["request_id"])
                    if future is not None and not future.done():
                        future.set_result(message)
                elif "event" in message and self._on_event is not None:
                    self._on_event(message)
        finally:
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(MpvError("connection to mpv closed"))
