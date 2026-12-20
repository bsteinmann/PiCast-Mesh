"""Hybrid Logical Clock (HLC).

Every change in the mesh carries an HLC timestamp. Timestamps order changes
even when the wall clocks of two players differ slightly, and they are encoded
as fixed-width strings, so plain string comparison (SQLite ``>``) gives the
same order as comparing the timestamps themselves.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

MAX_COUNTER = 99_999
DEFAULT_MAX_DRIFT_MS = 60 * 60 * 1000


class ClockDriftError(ValueError):
    """A remote timestamp is too far ahead of the local wall clock."""


@dataclass(frozen=True, order=True)
class Timestamp:
    """A single HLC value: wall clock (ms), logical counter, node id as tie-breaker."""

    wall_ms: int
    counter: int
    node: str

    def __str__(self) -> str:
        return f"{self.wall_ms:015d}.{self.counter:05d}.{self.node}"

    @classmethod
    def parse(cls, text: str) -> Timestamp:
        try:
            wall, counter, node = text.split(".", 2)
            return cls(int(wall), int(counter), node)
        except ValueError as exc:
            raise ValueError(f"invalid HLC timestamp: {text!r}") from exc


def _wall_clock_ms() -> int:
    return time.time_ns() // 1_000_000


class HybridLogicalClock:
    """Thread-safe HLC for one node.

    ``max_drift_ms`` protects the mesh from a player with a badly wrong clock:
    a remote timestamp further ahead than this is rejected instead of dragging
    every other clock forward.
    """

    def __init__(
        self,
        node: str,
        wall_clock: Callable[[], int] = _wall_clock_ms,
        max_drift_ms: int = DEFAULT_MAX_DRIFT_MS,
    ) -> None:
        self._node = node
        self._wall_clock = wall_clock
        self._max_drift_ms = max_drift_ms
        self._last_wall = 0
        self._counter = 0
        self._lock = threading.Lock()

    @property
    def node(self) -> str:
        return self._node

    def now(self) -> Timestamp:
        """Timestamp for a local event (a change made on this player)."""
        with self._lock:
            physical = self._wall_clock()
            if physical > self._last_wall:
                self._last_wall, self._counter = physical, 0
            else:
                self._counter += 1
            return self._emit()

    def receive(self, remote: Timestamp) -> Timestamp:
        """Merge a timestamp seen in a message from a peer and return a newer one."""
        with self._lock:
            physical = self._wall_clock()
            ahead = remote.wall_ms - physical
            if ahead > self._max_drift_ms:
                raise ClockDriftError(
                    f"remote clock is {ahead} ms ahead (limit {self._max_drift_ms} ms)"
                )
            new_wall = max(self._last_wall, remote.wall_ms, physical)
            if new_wall == self._last_wall and new_wall == remote.wall_ms:
                counter = max(self._counter, remote.counter) + 1
            elif new_wall == self._last_wall:
                counter = self._counter + 1
            elif new_wall == remote.wall_ms:
                counter = remote.counter + 1
            else:
                counter = 0
            self._last_wall, self._counter = new_wall, counter
            return self._emit()

    def _emit(self) -> Timestamp:
        if self._counter > MAX_COUNTER:
            self._last_wall += 1
            self._counter = 0
        return Timestamp(self._last_wall, self._counter, self._node)
