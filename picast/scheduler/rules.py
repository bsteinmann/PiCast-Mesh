"""Schedule rules of a single content item.

A content item is playable when *all* conditions hold at the same time:

* start/end   wall-clock date and time at the site (local time zone). Start is inclusive.
              End is inclusive at minute resolution: with end 23:59 the item still plays
              during the whole minute 23:59.
* weekdays    0 = Monday ... 6 = Sunday. Empty means every day.
* windows     daily time windows, e.g. 07:00-09:00. Empty means all day. A window that
              crosses midnight (22:00-02:00) belongs to the weekday it *starts* on.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, tzinfo
from typing import Any


@dataclass(frozen=True)
class TimeWindow:
    start: time
    end: time

    def __post_init__(self) -> None:
        if self.start == self.end:
            raise ValueError(
                "a time window needs different start and end; omit windows for all day"
            )

    @classmethod
    def parse(cls, text: str) -> TimeWindow:
        """Parse ``"07:00-09:00"``."""
        try:
            start, end = text.split("-")
            return cls(time.fromisoformat(start.strip()), time.fromisoformat(end.strip()))
        except ValueError as exc:
            raise ValueError(f"invalid time window: {text!r}") from exc

    def __str__(self) -> str:
        return f"{self.start:%H:%M}-{self.end:%H:%M}"


@dataclass(frozen=True)
class Schedule:
    start: datetime | None = None
    end: datetime | None = None
    weekdays: frozenset[int] = frozenset()
    windows: tuple[TimeWindow, ...] = ()

    def __post_init__(self) -> None:
        for moment in (self.start, self.end):
            if moment is not None and moment.tzinfo is not None:
                raise ValueError("start and end are local wall-clock times and must be naive")
        if self.start is not None and self.end is not None and self.start > self.end:
            raise ValueError("start must not be after end")
        if any(day not in range(7) for day in self.weekdays):
            raise ValueError("weekdays must be 0 (Monday) to 6 (Sunday)")

    def is_active(self, now: datetime, tz: tzinfo) -> bool:
        """Whether the content may play at ``now`` (timezone-aware) for a site in ``tz``."""
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        local = now.astimezone(tz).replace(tzinfo=None)
        if self.start is not None and local < self.start:
            return False
        if self.end is not None and local.replace(second=0, microsecond=0) > self.end:
            return False
        return self._in_window(local)

    def _day_allowed(self, weekday: int) -> bool:
        return not self.weekdays or weekday in self.weekdays

    def _in_window(self, local: datetime) -> bool:
        weekday, at = local.weekday(), local.time()
        if not self.windows:
            return self._day_allowed(weekday)
        for window in self.windows:
            if window.start < window.end:
                if window.start <= at < window.end and self._day_allowed(weekday):
                    return True
            else:  # crosses midnight
                if at >= window.start and self._day_allowed(weekday):
                    return True
                if at < window.end and self._day_allowed((weekday - 1) % 7):
                    return True
        return False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Schedule:
        return cls(
            start=datetime.fromisoformat(data["start"]) if data.get("start") else None,
            end=datetime.fromisoformat(data["end"]) if data.get("end") else None,
            weekdays=frozenset(data.get("weekdays", [])),
            windows=tuple(TimeWindow.parse(w) for w in data.get("windows", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start.isoformat(timespec="minutes") if self.start else None,
            "end": self.end.isoformat(timespec="minutes") if self.end else None,
            "weekdays": sorted(self.weekdays),
            "windows": [str(w) for w in self.windows],
        }
