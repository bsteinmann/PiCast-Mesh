import asyncio
from datetime import datetime, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fake_mpv import FakeMpv
from PIL import Image

from picast.overlay.clock import ClockStyle, ass_color, clock_ass, clock_text
from picast.overlay.layout import Anchor, Placement
from picast.overlay.logo import overlay_add_args, prepare_logo, to_premultiplied_bgra
from picast.overlay.manager import OverlayManager


@pytest.mark.parametrize(
    ("anchor", "alignment"),
    [
        (Anchor.TOP_LEFT, 7),
        (Anchor.TOP, 8),
        (Anchor.TOP_RIGHT, 9),
        (Anchor.LEFT, 4),
        (Anchor.CENTER, 5),
        (Anchor.RIGHT, 6),
        (Anchor.BOTTOM_LEFT, 1),
        (Anchor.BOTTOM, 2),
        (Anchor.BOTTOM_RIGHT, 3),
    ],
)
def test_ass_alignment(anchor: Anchor, alignment: int) -> None:
    assert anchor.ass_alignment == alignment


def test_offsets_move_inwards() -> None:
    assert Placement(Anchor.TOP_LEFT, 2, 4).point(1000, 500) == (20, 20)
    assert Placement(Anchor.BOTTOM_RIGHT, 2, 4).point(1000, 500) == (980, 480)
    assert Placement(Anchor.CENTER, 2, 4).point(1000, 500) == (500, 250)
    assert Placement(Anchor.TOP, 2, 4).point(1000, 500) == (500, 20)


def test_box_is_aligned_to_the_anchor_and_stays_on_screen() -> None:
    placement = Placement(Anchor.TOP_RIGHT, 2, 2)
    assert placement.box_origin(1920, 1080, 200, 100) == (1920 - 38 - 200, 22)
    assert Placement(Anchor.BOTTOM_RIGHT, 0, 0).box_origin(100, 100, 300, 300) == (0, 0)
    assert Placement(Anchor.CENTER).box_origin(1920, 1080, 100, 50) == (910, 515)


def test_premultiplied_bgra_byte_order() -> None:
    pixel = Image.new("RGBA", (1, 1), (200, 100, 50, 128))
    blue, green, red, alpha = to_premultiplied_bgra(pixel)
    assert alpha == 128
    assert (red, green, blue) == pytest.approx((100, 50, 25), abs=1)


def test_opaque_pixels_keep_their_colour() -> None:
    pixel = Image.new("RGB", (1, 1), (10, 20, 30))
    assert to_premultiplied_bgra(pixel) == bytes([30, 20, 10, 255])


def test_prepare_logo_scales_to_screen_height(tmp_path: Path) -> None:
    source = tmp_path / "logo.png"
    Image.new("RGBA", (400, 200), (255, 0, 0, 255)).save(source)
    raw = prepare_logo(source, tmp_path / "out.bgra", screen_h=1080, height_pct=10)
    assert (raw.width, raw.height) == (216, 108)
    assert raw.path.stat().st_size == raw.width * raw.height * 4
    args = overlay_add_args(1, raw, Placement(Anchor.TOP_LEFT, 0, 0), 1920, 1080)
    assert args == [1, 0, 0, str(raw.path), 0, "bgra", 216, 108, 864]


def test_logo_opacity_reduces_alpha(tmp_path: Path) -> None:
    source = tmp_path / "logo.png"
    Image.new("RGBA", (10, 10), (255, 255, 255, 255)).save(source)
    raw = prepare_logo(source, tmp_path / "o.bgra", 100, height_pct=10, opacity=0.5)
    assert raw.path.read_bytes()[3] in (127, 128)


def test_ass_color_is_bgr() -> None:
    assert ass_color("#FF8000") == "&H0080FF&"
    with pytest.raises(ValueError):
        ass_color("123")


def test_clock_text_in_german() -> None:
    moment = datetime(2027, 3, 5, 9, 7, 3)  # a Friday
    assert clock_text(moment, ClockStyle(show_date=False)) == "09:07"
    assert clock_text(moment, ClockStyle(show_date=False, show_seconds=True)) == "09:07:03"
    assert clock_text(moment, ClockStyle()).endswith("Fr 05.03.2027")


def test_clock_ass_tags() -> None:
    text = clock_ass(datetime(2027, 3, 5, 9, 7), ClockStyle(), Placement(Anchor.TOP_LEFT, 2, 2))
    assert text.startswith("{\\an7\\pos(38,22)\\fs56")
    assert "09:07" in text


def test_manager_sends_overlay_commands(tmp_path: Path) -> None:
    logo = tmp_path / "logo.png"
    Image.new("RGBA", (100, 100), (0, 0, 255, 255)).save(logo)

    def fixed_now(tz: tzinfo | None = None) -> datetime:
        return datetime(2027, 3, 5, 12, 0, tzinfo=tz)

    async def scenario() -> FakeMpv:
        mpv = FakeMpv(lambda event: None)
        manager = OverlayManager(mpv, tmp_path, ZoneInfo("Europe/Berlin"), now=fixed_now)
        await manager.show_logo(logo, Placement(Anchor.BOTTOM_RIGHT))
        manager.start_clock(ClockStyle(show_date=False), Placement(Anchor.TOP_LEFT))
        await asyncio.sleep(0.05)
        manager.stop_clock()
        await manager.set_ticker("Hallo")
        return mpv

    mpv = asyncio.run(scenario())
    names = [c[0] for c in mpv.commands]
    assert "overlay-add" in names
    assert "osd-overlay" in names
    clock_call = next(c for c in mpv.commands if c[0] == "osd-overlay")
    assert clock_call[1]["format"] == "ass-events"
    assert "12:00" in clock_call[1]["data"]
    assert ("script-message", "picast-ticker", "Hallo") in mpv.commands
