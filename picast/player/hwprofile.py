"""Hardware profiles for Raspberry Pi 3, 4 and 5.

The numbers follow the specification (chapter "Hardware und Betriebssystem"). The mpv
``hwdec`` values are placeholders until they are verified on real hardware in
milestone M1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

DEVICE_TREE_MODEL = Path("/proc/device-tree/model")


class PiModel(StrEnum):
    PI3 = "pi3"
    PI4 = "pi4"
    PI5 = "pi5"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class CodecLimit:
    """Largest stream that plays smoothly, and whether the decoder is hardware or software."""

    width: int
    height: int
    fps: int
    hardware: bool


@dataclass(frozen=True)
class HardwareProfile:
    model: PiModel
    h264: CodecLimit | None
    hevc: CodecLimit | None
    hwdec: str  # value for mpv --hwdec, TODO(M1): verify on hardware

    def capabilities(self) -> dict[str, Any]:
        """Capability record announced to the mesh and shown in the web UI."""

        def encode(limit: CodecLimit | None) -> dict[str, Any] | None:
            if limit is None:
                return None
            return {
                "max_width": limit.width,
                "max_height": limit.height,
                "max_fps": limit.fps,
                "hardware": limit.hardware,
            }

        return {"model": self.model.value, "h264": encode(self.h264), "hevc": encode(self.hevc)}


PROFILES: dict[PiModel, HardwareProfile] = {
    PiModel.PI3: HardwareProfile(
        PiModel.PI3,
        h264=CodecLimit(1920, 1080, 30, hardware=True),
        hevc=None,
        hwdec="v4l2m2m-copy",
    ),
    PiModel.PI4: HardwareProfile(
        PiModel.PI4,
        h264=CodecLimit(1920, 1080, 60, hardware=True),
        hevc=CodecLimit(3840, 2160, 60, hardware=True),
        hwdec="auto-safe",
    ),
    PiModel.PI5: HardwareProfile(
        PiModel.PI5,
        h264=CodecLimit(1920, 1080, 60, hardware=False),
        hevc=CodecLimit(3840, 2160, 60, hardware=True),
        hwdec="auto-safe",
    ),
    PiModel.UNKNOWN: HardwareProfile(
        PiModel.UNKNOWN,
        h264=CodecLimit(1920, 1080, 30, hardware=False),
        hevc=None,
        hwdec="auto-safe",
    ),
}

COMMON_MPV_ARGS = (
    "--no-config",
    "--fs",
    "--idle=yes",
    "--force-window=yes",
    "--no-osc",
    "--osd-level=0",
    "--no-input-default-bindings",
    "--input-terminal=no",
    "--cursor-autohide=always",
    "--background=color",
    "--background-color=#000000",
    # Gapless switching: images stay until picastd moves on, videos hold their last
    # frame, and the next playlist entry is opened while the current one still plays.
    "--image-display-duration=inf",
    "--keep-open=yes",
    "--prefetch-playlist=yes",
    "--loop-file=no",
)

DEFAULT_VO = "gpu"  # TODO(M1): pi3 may need "drm" if GLES2 is too slow; picastd diag tells


def detect_model(model_string: str) -> PiModel:
    """Map the device-tree model string (e.g. "Raspberry Pi 4 Model B Rev 1.5") to a PiModel."""
    text = model_string.replace("\x00", "").strip()
    if "Zero" in text:  # Zero 2 W has a Pi 3 class SoC but only 512 MB RAM: not a target
        return PiModel.UNKNOWN
    match = re.search(r"Raspberry Pi (?:Compute Module )?(\d+)", text)
    if match is None:
        return PiModel.UNKNOWN
    models = {"3": PiModel.PI3, "4": PiModel.PI4, "400": PiModel.PI4, "5": PiModel.PI5}
    return models.get(match.group(1), PiModel.UNKNOWN)


def detect_profile(model_file: Path = DEVICE_TREE_MODEL) -> HardwareProfile:
    """Profile of the machine we are running on; unknown hardware gets a conservative one."""
    try:
        model = detect_model(model_file.read_text(errors="replace"))
    except OSError:
        model = PiModel.UNKNOWN
    return PROFILES[model]


def mpv_command(
    profile: HardwareProfile,
    socket_path: Path,
    *,
    vo: str = DEFAULT_VO,
    hwdec: str | None = None,
    scripts: tuple[Path, ...] = (),
    log_file: Path | None = None,
    extra: tuple[str, ...] = (),
) -> list[str]:
    """Command line that starts the long-running mpv process for this hardware."""
    command = ["mpv", *COMMON_MPV_ARGS, f"--vo={vo}"]
    if vo == "gpu":
        command.append("--gpu-context=drm")
    command += [f"--hwdec={hwdec or profile.hwdec}", f"--input-ipc-server={socket_path}"]
    command += [f"--script={script}" for script in scripts]
    if log_file is not None:
        command.append(f"--log-file={log_file}")
    command += extra
    return command
