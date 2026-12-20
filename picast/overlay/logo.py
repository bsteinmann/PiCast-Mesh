"""Logo / watermark: a PNG with transparency, shown with mpv's ``overlay-add``.

mpv expects raw pixels in ``bgra`` byte order with *premultiplied* alpha.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from picast.overlay.layout import Placement


@dataclass(frozen=True)
class RawOverlay:
    path: Path
    width: int
    height: int

    @property
    def stride(self) -> int:
        return self.width * 4


def to_premultiplied_bgra(image: Image.Image) -> bytes:
    """Raw premultiplied BGRA bytes of ``image``."""
    rgba = image.convert("RGBA")
    premultiplied = rgba.convert("RGBa")
    red, green, blue, alpha = premultiplied.split()
    return Image.merge("RGBA", (blue, green, red, alpha)).tobytes()


def prepare_logo(
    source: Path,
    target: Path,
    screen_h: int,
    height_pct: float = 8.0,
    opacity: float = 1.0,
) -> RawOverlay:
    """Scale the logo to ``height_pct`` of the screen height and write it as raw BGRA."""
    with Image.open(source) as original:
        image = original.convert("RGBA")
    height = max(1, round(screen_h * height_pct / 100))
    width = max(1, round(image.width * height / image.height))
    image = image.resize((width, height), Image.Resampling.LANCZOS)
    if opacity < 1.0:
        alpha = image.getchannel("A").point(lambda value: round(value * opacity))
        image.putalpha(alpha)
    target.parent.mkdir(parents=True, exist_ok=True)
    # mpv maps the file when the overlay is added: always write a new file, never rewrite it.
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(to_premultiplied_bgra(image))
    tmp.replace(target)
    return RawOverlay(target, width, height)


def overlay_add_args(
    overlay_id: int, raw: RawOverlay, placement: Placement, screen_w: int, screen_h: int
) -> list[object]:
    """Arguments for ``overlay-add`` (after the command name)."""
    x, y = placement.box_origin(screen_w, screen_h, raw.width, raw.height)
    return [overlay_id, x, y, str(raw.path), 0, "bgra", raw.width, raw.height, raw.stride]
