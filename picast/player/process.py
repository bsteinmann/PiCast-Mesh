"""Start and stop the long-running mpv process."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path

log = logging.getLogger(__name__)


class MpvProcess:
    """One mpv child process. ``start`` removes a stale IPC socket first."""

    def __init__(self, command: list[str], socket_path: Path) -> None:
        self._command = command
        self._socket_path = socket_path
        self._proc: asyncio.subprocess.Process | None = None

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def start(self) -> None:
        self._socket_path.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(FileNotFoundError):
            self._socket_path.unlink()
        log.info("starting mpv: %s", " ".join(self._command))
        self._proc = await asyncio.create_subprocess_exec(
            *self._command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )

    async def wait(self) -> int:
        """Wait until mpv exits; returns its exit code and logs the tail of stderr."""
        assert self._proc is not None
        _, stderr = await self._proc.communicate()
        code = self._proc.returncode if self._proc.returncode is not None else -1
        if code != 0:
            tail = stderr.decode(errors="replace").strip().splitlines()[-10:]
            log.error("mpv exited with %s:\n%s", code, "\n".join(tail))
        return code

    async def stop(self, timeout: float = 5.0) -> None:
        if not self.running:
            return
        assert self._proc is not None
        self._proc.terminate()
        try:
            await asyncio.wait_for(self._proc.wait(), timeout)
        except TimeoutError:
            self._proc.kill()
            await self._proc.wait()
