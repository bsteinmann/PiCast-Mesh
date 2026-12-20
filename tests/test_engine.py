import asyncio
import itertools
from collections.abc import Iterator
from pathlib import Path

import pytest
from fake_mpv import FakeMpv

from picast.player.engine import Kind, PlaybackEngine, PlayItem, folder_source


def image(name: str, seconds: float = 0.05) -> PlayItem:
    return PlayItem(Path(name), Kind.IMAGE, seconds)


def video(name: str) -> PlayItem:
    return PlayItem(Path(name), Kind.VIDEO)


async def play(
    items: list[PlayItem],
    run_for: float,
    durations: dict[str, float] | None = None,
    broken: set[str] | None = None,
) -> tuple[FakeMpv, PlaybackEngine, list[str]]:
    switches: list[str] = []
    source: Iterator[PlayItem] = itertools.cycle(items)
    engine = PlaybackEngine(source, on_switch=lambda item, ms: switches.append(item.path.name))
    mpv = FakeMpv(engine.on_event, durations, broken)
    engine.bind(mpv)
    stop = asyncio.Event()
    task = asyncio.create_task(engine.run(stop))
    await asyncio.sleep(run_for)
    stop.set()
    await asyncio.wait_for(task, 2)
    return mpv, engine, switches


def test_images_are_shown_in_order_and_the_playlist_stays_small() -> None:
    items = [image("a.png"), image("b.png"), image("c.png")]
    mpv, engine, switches = asyncio.run(play(items, 0.5))
    assert len(mpv.shown) >= 6
    assert mpv.shown == [items[i % 3].path.name for i in range(len(mpv.shown))]
    assert mpv.max_playlist <= 2
    assert switches[: len(mpv.shown)] == mpv.shown
    assert engine.stats.summary()["switches"] == len(switches)


def test_image_duration_is_respected() -> None:
    items = [image("slow.png", 0.3), image("fast.png", 0.02)]
    mpv, _, _ = asyncio.run(play(items, 0.45))
    # slow (0.3) + fast (0.02) + slow again: in 0.45 s exactly three items reach the screen
    assert mpv.shown[:3] == ["slow.png", "fast.png", "slow.png"]
    assert len(mpv.shown) == 3


def test_videos_play_to_their_end_without_picastd_skipping_them() -> None:
    items = [video("clip.mp4"), image("pic.png", 0.05)]
    mpv, _, _ = asyncio.run(play(items, 0.6, durations={"clip.mp4": 0.2}))
    assert mpv.shown[:4] == ["clip.mp4", "pic.png", "clip.mp4", "pic.png"]
    nexts = [c for c in mpv.commands if c[0] == "playlist-next"]
    # only images are advanced by picastd, videos advance by themselves
    assert len(nexts) <= mpv.shown.count("pic.png")


def test_a_broken_file_is_skipped_and_counted() -> None:
    items = [image("good.png"), image("broken.png"), image("other.png")]
    mpv, engine, _ = asyncio.run(play(items, 0.5, broken={"broken.png"}))
    assert "broken.png" not in mpv.shown
    assert "good.png" in mpv.shown
    assert "other.png" in mpv.shown
    assert engine.stats.failed >= 1


def test_stop_ends_a_long_image_immediately() -> None:
    async def scenario() -> float:
        loop = asyncio.get_running_loop()
        start = loop.time()
        await play([image("long.png", 60), image("b.png", 60)], 0.1)
        return loop.time() - start

    assert asyncio.run(scenario()) < 1.0


def test_run_without_bind_fails() -> None:
    engine = PlaybackEngine(iter([image("a.png")]))
    with pytest.raises(RuntimeError):
        asyncio.run(engine.run())


def test_folder_source_loops_over_media_only(tmp_path: Path) -> None:
    for name in ("b.mp4", "a.png", "notes.txt", "c.JPG"):
        (tmp_path / name).write_bytes(b"")
    source = folder_source(tmp_path, image_seconds=3)
    names = [next(source).path.name for _ in range(6)]
    assert names == ["a.png", "b.mp4", "c.JPG"] * 2
    first = next(folder_source(tmp_path, 3))
    assert first.kind is Kind.IMAGE
    assert first.duration == 3


def test_folder_source_without_media_fails(tmp_path: Path) -> None:
    (tmp_path / "readme.txt").write_text("x")
    with pytest.raises(ValueError):
        next(folder_source(tmp_path))
