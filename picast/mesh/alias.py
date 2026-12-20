"""Who carries the shared mesh name ``picast.local``.

Exactly one player publishes the name at a time. The player with the best rank (lowest
number) that is still alive holds it. When the holder stops sending heartbeats for
``HANDOVER_AFTER_S`` seconds, the next one takes over; when a better-ranked player comes
back, it takes the name back. Every player evaluates the same rule on the same
heartbeats, so all of them agree without a coordinator.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

HEARTBEAT_S = 5.0
HANDOVER_AFTER_S = 15.0


@dataclass(frozen=True)
class Peer:
    player_id: str
    rank: int  # lower = preferred, set in the web UI
    last_seen: float  # seconds on a common timebase, for the local player: "now"


def choose_holder(
    peers: Iterable[Peer], now: float, timeout: float = HANDOVER_AFTER_S
) -> str | None:
    """Player id that should carry the mesh name, or None if nobody is alive."""
    alive = [p for p in peers if now - p.last_seen <= timeout]
    if not alive:
        return None
    return min(alive, key=lambda p: (p.rank, p.player_id)).player_id
