"""Inspect uploaded media with ffprobe and warn if a player cannot play it smoothly."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from picast.player.hwprofile import HardwareProfile

IMAGE_CODECS = {"mjpeg", "png", "gif", "webp", "bmp", "tiff", "jpeg2000"}


@dataclass(frozen=True)
class MediaInfo:
    kind: str  # "image" or "video"
    codec: str | None
    width: int
    height: int
    fps: float | None
    duration: float | None


def _parse_rate(rate: str | None) -> float | None:
    if not rate:
        return None
    try:
        numerator, _, denominator = rate.partition("/")
        value = float(numerator) / float(denominator or 1)
    except (ValueError, ZeroDivisionError):
        return None
    return value or None


def parse_ffprobe(data: dict[str, Any]) -> MediaInfo:
    """Build a MediaInfo from ``ffprobe -print_format json -show_streams -show_format``."""
    streams = [s for s in data.get("streams", []) if s.get("codec_type") == "video"]
    if not streams:
        raise ValueError("no video or image stream found")
    stream = streams[0]
    format_name = str(data.get("format", {}).get("format_name", ""))
    codec = stream.get("codec_name")
    is_image = (
        "image2" in format_name or format_name.endswith("_pipe") or codec in IMAGE_CODECS
    ) and format_name not in {"mov,mp4,m4a,3gp,3g2,mj2", "matroska,webm", "avi"}
    duration = data.get("format", {}).get("duration")
    return MediaInfo(
        kind="image" if is_image else "video",
        codec=codec,
        width=int(stream.get("width", 0)),
        height=int(stream.get("height", 0)),
        fps=None if is_image else _parse_rate(stream.get("avg_frame_rate")),
        duration=None if is_image or duration is None else float(duration),
    )


def probe(path: str | Path) -> MediaInfo:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            str(path),
        ],
        capture_output=True,
        check=True,
        text=True,
        timeout=30,
    )
    return parse_ffprobe(json.loads(result.stdout))


def warnings_for(info: MediaInfo, profile: HardwareProfile) -> list[str]:
    """German hints shown in the web UI when a video may not play well on ``profile``."""
    if info.kind != "video":
        return []
    model = profile.model.value
    limit = {"h264": profile.h264, "hevc": profile.hevc}.get(info.codec or "")
    if limit is None:
        return [
            f"Codec {info.codec} wird auf {model} nur in Software decodiert, "
            "flüssige Wiedergabe ist nicht garantiert."
        ]
    messages: list[str] = []
    if info.width > limit.width or info.height > limit.height:
        messages.append(
            f"Auflösung {info.width}x{info.height} ist für {info.codec} auf {model} "
            f"zu hoch (maximal {limit.width}x{limit.height})."
        )
    if info.fps is not None and info.fps > limit.fps + 0.5:
        messages.append(
            f"{info.fps:.0f} Bilder/s sind für {info.codec} auf {model} zu viel "
            f"(maximal {limit.fps})."
        )
    if not limit.hardware:
        messages.append(f"{info.codec} wird auf {model} in Software decodiert.")
    return messages
