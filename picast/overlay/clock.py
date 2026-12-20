"""Clock and date as ASS text, shown with mpv's ``osd-overlay``."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from picast.overlay.layout import Placement

WEEKDAYS_DE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
ASS_RES = (1920, 1080)


@dataclass(frozen=True)
class ClockStyle:
    show_date: bool = True
    show_seconds: bool = False
    font_size: int = 56  # in ASS units of a 1080-line canvas
    color: str = "FFFFFF"  # RGB hex
    outline: int = 3


def ass_color(rgb: str) -> str:
    """ASS wants &HBBGGRR&."""
    rgb = rgb.lstrip("#")
    if len(rgb) != 6:
        raise ValueError(f"expected RRGGBB, got {rgb!r}")
    return f"&H{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}&".upper()


def clock_text(now: datetime, style: ClockStyle) -> str:
    time_part = now.strftime("%H:%M:%S" if style.show_seconds else "%H:%M")
    if not style.show_date:
        return time_part
    return (
        f"{time_part}\\N{{\\fs{style.font_size // 2}}}{WEEKDAYS_DE[now.weekday()]} {now:%d.%m.%Y}"
    )


def clock_ass(now: datetime, style: ClockStyle, placement: Placement) -> str:
    """One ASS event line for ``osd-overlay`` (``format=ass-events``)."""
    x, y = placement.point(*ASS_RES)
    tags = (
        f"\\an{placement.anchor.ass_alignment}\\pos({x},{y})\\fs{style.font_size}"
        f"\\1c{ass_color(style.color)}\\3c&H000000&\\bord{style.outline}\\shad0"
    )
    return f"{{{tags}}}{clock_text(now, style)}"
