"""Where an overlay element sits: one of nine anchors plus an offset in percent of the screen.

Percent offsets keep one overlay profile valid on 1080p, 4K and (later) portrait screens.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Anchor(StrEnum):
    TOP_LEFT = "top-left"
    TOP = "top"
    TOP_RIGHT = "top-right"
    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"
    BOTTOM_LEFT = "bottom-left"
    BOTTOM = "bottom"
    BOTTOM_RIGHT = "bottom-right"

    @property
    def fractions(self) -> tuple[float, float]:
        """Horizontal and vertical position of the anchor: 0 = left/top, 1 = right/bottom."""
        column = 0.0 if "left" in self.value else 1.0 if "right" in self.value else 0.5
        row = 0.0 if "top" in self.value else 1.0 if "bottom" in self.value else 0.5
        return column, row

    @property
    def ass_alignment(self) -> int:
        """ASS ``\\an`` value (numpad layout: 7 8 9 / 4 5 6 / 1 2 3)."""
        column, row = self.fractions
        return {1.0: 1, 0.5: 4, 0.0: 7}[row] + {0.0: 0, 0.5: 1, 1.0: 2}[column]


@dataclass(frozen=True)
class Placement:
    anchor: Anchor = Anchor.TOP_RIGHT
    offset_x_pct: float = 2.0  # towards the screen centre
    offset_y_pct: float = 2.0

    def point(self, screen_w: int, screen_h: int) -> tuple[int, int]:
        """Screen coordinates of the anchor point, moved inwards by the offset."""
        column, row = self.anchor.fractions
        dx = screen_w * self.offset_x_pct / 100 * (1 - 2 * column) if column != 0.5 else 0
        dy = screen_h * self.offset_y_pct / 100 * (1 - 2 * row) if row != 0.5 else 0
        return round(screen_w * column + dx), round(screen_h * row + dy)

    def box_origin(self, screen_w: int, screen_h: int, box_w: int, box_h: int) -> tuple[int, int]:
        """Top-left corner for a box of ``box_w`` x ``box_h`` aligned to the anchor.

        The result is clamped so the box stays fully on screen.
        """
        column, row = self.anchor.fractions
        px, py = self.point(screen_w, screen_h)
        x = round(px - box_w * column)
        y = round(py - box_h * row)
        return (
            max(0, min(x, screen_w - box_w)),
            max(0, min(y, screen_h - box_h)),
        )
