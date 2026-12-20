"""``picastd demo``: loop a folder of images and videos with logo, clock and ticker.

Milestone M1 test tool. It runs without database or web UI and prints every switch with
its measured time, plus a summary at the end.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import signal
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from picast.core.settings import Settings
from picast.overlay.clock import ClockStyle
from picast.overlay.layout import Anchor, Placement
from picast.overlay.manager import OverlayManager
from picast.player.engine import PlaybackEngine, PlayItem, folder_source
from picast.player.hwprofile import DEFAULT_VO, detect_profile, mpv_command
from picast.player.mpv_ipc import MpvIpc
from picast.player.process import MpvProcess
from picast.player.runtime import TICKER_SCRIPT, runtime_dir, scripts_dir

log = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("folder", type=Path, help="folder with images and videos")
    parser.add_argument("--image-seconds", type=float, default=8.0)
    parser.add_argument("--logo", type=Path, help="PNG with transparency")
    parser.add_argument("--logo-anchor", type=Anchor, default=Anchor.TOP_RIGHT)
    parser.add_argument("--logo-height", type=float, default=8.0, help="percent of screen")
    parser.add_argument("--clock", action="store_true", help="show clock and date")
    parser.add_argument("--clock-anchor", type=Anchor, default=Anchor.TOP_LEFT)
    parser.add_argument("--ticker", help="scrolling text along the bottom")
    parser.add_argument("--vo", default=DEFAULT_VO, help="mpv video output (gpu or drm)")
    parser.add_argument("--hwdec", help="override the hardware decoder of the profile")
    parser.add_argument("--seconds", type=float, help="stop after this many seconds")
    parser.add_argument("--report", type=Path, help="write the summary as JSON")


async def run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    run_dir = runtime_dir(settings)
    profile = detect_profile()
    socket_path = run_dir / "mpv.sock"
    scripts = scripts_dir()
    ticker_script = (scripts / TICKER_SCRIPT,) if scripts and args.ticker else ()
    command = mpv_command(
        profile,
        socket_path,
        vo=args.vo,
        hwdec=args.hwdec,
        scripts=ticker_script,
        log_file=run_dir / "mpv.log",
    )

    def on_switch(item: PlayItem, ms: float | None) -> None:
        shown = f"{ms:6.0f} ms" if ms is not None else "  FEHLER "
        print(f"{datetime.now():%H:%M:%S}  {shown}  {item.kind.value:5}  {item.path.name}")

    engine = PlaybackEngine(folder_source(args.folder, args.image_seconds), on_switch=on_switch)
    process = MpvProcess(command, socket_path)
    await process.start()
    ipc = MpvIpc(socket_path, on_event=engine.on_event)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    exit_code = 0
    started = loop.time()
    try:
        await ipc.connect()
        engine.bind(ipc)
        overlays = OverlayManager(ipc, run_dir, ZoneInfo(settings.timezone))
        engine_task = asyncio.create_task(engine.run(stop))
        mpv_task = asyncio.create_task(process.wait())
        timer = asyncio.create_task(asyncio.sleep(args.seconds)) if args.seconds else None
        await asyncio.sleep(1.5)  # let mpv open the output so the screen size is known
        await _start_overlays(overlays, args)
        waiters = {engine_task, mpv_task, asyncio.create_task(stop.wait())}
        if timer is not None:
            waiters.add(timer)
        done, _ = await asyncio.wait(waiters, return_when=asyncio.FIRST_COMPLETED)
        if mpv_task in done:
            log.error("mpv stopped unexpectedly, see %s", run_dir / "mpv.log")
            exit_code = 1
        elif engine_task in done and engine_task.exception() is not None:
            log.error("playback failed: %s", engine_task.exception())
            exit_code = 1
        stop.set()
        overlays.stop_clock()
        engine_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await engine_task
    finally:
        await ipc.close()
        await process.stop()

    summary = {
        "runtime_s": round(loop.time() - started, 1),
        "model": profile.model.value,
        "vo": args.vo,
        "hwdec": args.hwdec or profile.hwdec,
        **engine.stats.summary(),
    }
    print(json.dumps(summary, indent=2))
    if args.report:
        args.report.write_text(json.dumps(summary, indent=2))
    return exit_code


async def _start_overlays(overlays: OverlayManager, args: argparse.Namespace) -> None:
    if args.logo:
        try:
            await overlays.show_logo(args.logo, Placement(args.logo_anchor), args.logo_height)
        except Exception as exc:  # noqa: BLE001 - a broken logo must not stop the test
            log.error("logo failed: %s", exc)
    if args.clock:
        overlays.start_clock(ClockStyle(), Placement(args.clock_anchor))
    if args.ticker:
        await overlays.set_ticker(args.ticker)
