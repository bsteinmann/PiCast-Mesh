"""``picastd diag``: measure which mpv settings work best on this Raspberry Pi.

For each test clip, video output and hardware decoder the clip plays for a few seconds
on the real screen. mpv reports which decoder it actually used and how many frames it
dropped, picastd measures the CPU load. The result is a JSON report plus a
recommendation; it decides the final ``hwdec`` and ``vo`` values of the profiles (M1).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from picast import __version__
from picast.core.settings import Settings
from picast.player.hwprofile import DEVICE_TREE_MODEL, PiModel, detect_profile, mpv_command
from picast.player.mpv_ipc import MpvError, MpvIpc
from picast.player.process import MpvProcess
from picast.player.runtime import runtime_dir

log = logging.getLogger(__name__)

HWDEC_CANDIDATES: dict[PiModel, tuple[str, ...]] = {
    PiModel.PI3: ("v4l2m2m-copy", "drm-copy", "drm", "no"),
    PiModel.PI4: ("drm", "drm-copy", "v4l2m2m-copy", "no"),
    PiModel.PI5: ("drm", "drm-copy", "no"),
    PiModel.UNKNOWN: ("auto-safe", "no"),
}
VO_CANDIDATES = ("gpu", "drm")

CLIPS = {
    "h264-1080p30": ("1920x1080", 30, "libx264"),
    "h264-720p30": ("1280x720", 30, "libx264"),
    "hevc-2160p30": ("3840x2160", 30, "libx265"),
}
CLIPS_FOR_MODEL: dict[PiModel, tuple[str, ...]] = {
    PiModel.PI3: ("h264-1080p30", "h264-720p30"),
    PiModel.PI4: ("h264-1080p30", "hevc-2160p30"),
    PiModel.PI5: ("h264-1080p30", "hevc-2160p30"),
    PiModel.UNKNOWN: ("h264-720p30",),
}

PROPERTIES = (
    "hwdec-current",
    "video-codec",
    "video-params",
    "container-fps",
    "estimated-vf-fps",
    "display-fps",
    "frame-drop-count",
    "decoder-frame-drop-count",
    "mistimed-frame-count",
    "vo-delayed-frame-count",
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--clip", type=Path, action="append", help="own test clip(s)")
    parser.add_argument("--seconds", type=float, default=8.0, help="play time per test")
    parser.add_argument("--quick", action="store_true", help="first clip, first two decoders")
    parser.add_argument("--report", type=Path, default=Path("picast-diag.json"))


# --- system information --------------------------------------------------------------


def _run(*command: str, timeout: float = 10.0) -> str | None:
    if shutil.which(command[0]) is None:
        return None
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return (result.stdout or result.stderr).strip() or None


def _read(path: str | Path) -> str | None:
    try:
        return Path(path).read_text(errors="replace").replace("\x00", "").strip()
    except OSError:
        return None


def parse_os_release(text: str | None) -> str | None:
    if not text:
        return None
    match = re.search(r'^PRETTY_NAME="?([^"\n]*)"?', text, re.MULTILINE)
    return match.group(1) if match else None


def parse_meminfo_mb(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"^MemTotal:\s+(\d+) kB", text, re.MULTILINE)
    return int(match.group(1)) // 1024 if match else None


def cpu_temperature() -> float | None:
    raw = _read("/sys/class/thermal/thermal_zone0/temp")
    try:
        return round(int(raw) / 1000, 1) if raw else None
    except ValueError:
        return None


def drm_connectors() -> list[dict[str, Any]]:
    connectors = []
    for status_file in sorted(Path("/sys/class/drm").glob("card*-*/status")):
        folder = status_file.parent
        modes = (_read(folder / "modes") or "").splitlines()
        connectors.append({"name": folder.name, "status": _read(status_file), "modes": modes[:5]})
    return connectors


def system_info() -> dict[str, Any]:
    mpv_version = _run("mpv", "--version")
    ffmpeg_version = _run("ffmpeg", "-version")
    return {
        "picast": __version__,
        "model": _read(DEVICE_TREE_MODEL),
        "profile": detect_profile().model.value,
        "os": parse_os_release(_read("/etc/os-release")),
        "kernel": platform.release(),
        "arch": platform.machine(),
        "python": platform.python_version(),
        "memory_mb": parse_meminfo_mb(_read("/proc/meminfo")),
        "mpv": mpv_version.splitlines()[0] if mpv_version else None,
        "ffmpeg": ffmpeg_version.splitlines()[0] if ffmpeg_version else None,
        "temperature_c": cpu_temperature(),
        "throttled": _run("vcgencmd", "get_throttled"),
        "displays": drm_connectors(),
    }


# --- CPU load --------------------------------------------------------------------------


def read_cpu_times(text: str | None = None) -> tuple[int, int]:
    """(busy, total) jiffies from the first line of /proc/stat."""
    text = text if text is not None else (_read("/proc/stat") or "")
    fields = [int(value) for value in text.splitlines()[0].split()[1:]] if text else []
    if len(fields) < 4:
        return 0, 0
    idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
    return sum(fields) - idle, sum(fields)


def cpu_percent(before: tuple[int, int], after: tuple[int, int]) -> float | None:
    busy, total = after[0] - before[0], after[1] - before[1]
    return round(100 * busy / total, 1) if total > 0 else None


# --- test clips ------------------------------------------------------------------------


def generate_clip(name: str, folder: Path, seconds: int = 10) -> Path | None:
    """Encode a synthetic test clip with ffmpeg (moving pattern, so drops are visible)."""
    size, fps, encoder = CLIPS[name]
    target = folder / f"{name}.mkv"
    if target.exists():
        return target
    folder.mkdir(parents=True, exist_ok=True)
    print(f"Erzeuge Testclip {name} (kann auf dem Pi 3 eine Minute dauern) ...", flush=True)
    command = [
        "ffmpeg", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps}:duration={seconds}",
        "-c:v", encoder, "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        str(target),
    ]  # fmt: skip
    try:
        subprocess.run(command, check=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as exc:
        log.error("could not create %s: %s", name, exc)
        target.unlink(missing_ok=True)
        return None
    return target


# --- one playback test -----------------------------------------------------------------


async def playback_test(
    clip: Path, vo: str, hwdec: str, seconds: float, run_dir: Path
) -> dict[str, Any]:
    socket_path = run_dir / "diag-mpv.sock"
    command = mpv_command(
        detect_profile(),
        socket_path,
        vo=vo,
        hwdec=hwdec,
        log_file=run_dir / f"diag-{vo}-{hwdec}.log",
        extra=("--loop-file=inf", str(clip)),
    )
    result: dict[str, Any] = {"clip": clip.name, "vo": vo, "hwdec": hwdec}
    process = MpvProcess(command, socket_path)
    ipc = MpvIpc(socket_path)
    await process.start()
    try:
        await ipc.connect(attempts=50, delay=0.1)
        await asyncio.sleep(1.5)  # skip start-up, decoder init is not representative
        before = read_cpu_times()
        await asyncio.sleep(seconds)
        result["cpu_percent"] = cpu_percent(before, read_cpu_times())
        for name in PROPERTIES:
            try:
                result[name] = await ipc.get_property(name)
            except MpvError:
                result[name] = None
        result["ok"] = True
    except MpvError as exc:
        result["ok"] = False
        result["error"] = str(exc)
    finally:
        with contextlib.suppress(MpvError):
            await ipc.close()
        await process.stop()
    params = result.pop("video-params", None)
    if isinstance(params, dict):
        result["size"] = f"{params.get('w')}x{params.get('h')}"
        result["pixelformat"] = params.get("pixelformat")
    result["temperature_c"] = cpu_temperature()
    return result


def score(result: dict[str, Any]) -> tuple[int, int, float]:
    """Lower is better: failures last, then dropped frames, then CPU load."""
    if not result.get("ok"):
        return (2, 0, 0.0)
    drops = sum(
        int(result.get(key) or 0)
        for key in ("frame-drop-count", "decoder-frame-drop-count", "mistimed-frame-count")
    )
    return (0 if drops == 0 else 1, drops, float(result.get("cpu_percent") or 100.0))


def recommend(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Best vo/hwdec per clip."""
    best: dict[str, Any] = {}
    for clip in sorted({r["clip"] for r in results}):
        candidates = sorted((r for r in results if r["clip"] == clip), key=score)
        top = candidates[0]
        best[clip] = {
            "vo": top["vo"],
            "hwdec": top["hwdec"],
            "hwdec_used": top.get("hwdec-current"),
            "smooth": score(top)[0] == 0,
            "cpu_percent": top.get("cpu_percent"),
        }
    return best


async def run(args: argparse.Namespace) -> int:
    run_dir = runtime_dir(Settings.from_env())
    info = system_info()
    model = detect_profile().model
    print(json.dumps(info, indent=2, ensure_ascii=False))
    if shutil.which("mpv") is None:
        print("mpv ist nicht installiert: sudo apt install mpv")
        return 1

    clips: list[Path] = list(args.clip or [])
    if not clips:
        names = CLIPS_FOR_MODEL[model][:1] if args.quick else CLIPS_FOR_MODEL[model]
        clips = [c for c in (generate_clip(n, run_dir / "clips") for n in names) if c]
    if not clips:
        print("Keine Testclips: ffmpeg fehlt oder ist fehlgeschlagen. Eigenen Clip mit --clip.")
        return 1

    hwdecs = HWDEC_CANDIDATES[model][:2] if args.quick else HWDEC_CANDIDATES[model]
    results: list[dict[str, Any]] = []
    total = len(clips) * len(VO_CANDIDATES) * len(hwdecs)
    started = time.monotonic()
    for clip in clips:
        for vo in VO_CANDIDATES:
            for hwdec in hwdecs:
                print(
                    f"[{len(results) + 1}/{total}] {clip.name}  vo={vo}  hwdec={hwdec}", flush=True
                )
                result = await playback_test(clip, vo, hwdec, args.seconds, run_dir)
                results.append(result)
                print(
                    f"      benutzt={result.get('hwdec-current')}  "
                    f"drops={score(result)[1]}  cpu={result.get('cpu_percent')}%  "
                    f"ok={result.get('ok')}",
                    flush=True,
                )

    report = {
        "system": info,
        "results": results,
        "recommendation": recommend(results),
        "duration_s": round(time.monotonic() - started),
    }
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print("\nEmpfehlung:")
    print(json.dumps(report["recommendation"], indent=2, ensure_ascii=False))
    print(f"\nBericht gespeichert: {args.report.resolve()}")
    return 0
