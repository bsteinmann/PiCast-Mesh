from pathlib import Path

import pytest

from picast.player.hwprofile import (
    PROFILES,
    PiModel,
    detect_model,
    detect_profile,
    mpv_command,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Raspberry Pi 3 Model B Plus Rev 1.3\x00", PiModel.PI3),
        ("Raspberry Pi 4 Model B Rev 1.5\x00", PiModel.PI4),
        ("Raspberry Pi 400 Rev 1.0", PiModel.PI4),
        ("Raspberry Pi Compute Module 4 Rev 1.0", PiModel.PI4),
        ("Raspberry Pi 5 Model B Rev 1.0", PiModel.PI5),
        ("Raspberry Pi Zero 2 W Rev 1.0", PiModel.UNKNOWN),
        ("Some Other Board", PiModel.UNKNOWN),
    ],
)
def test_detect_model(text: str, expected: PiModel) -> None:
    assert detect_model(text) == expected


def test_detect_profile_reads_the_device_tree_file(tmp_path: Path) -> None:
    model_file = tmp_path / "model"
    model_file.write_text("Raspberry Pi 5 Model B Rev 1.0\x00")
    assert detect_profile(model_file).model == PiModel.PI5


def test_missing_device_tree_gives_the_conservative_profile(tmp_path: Path) -> None:
    assert detect_profile(tmp_path / "does-not-exist").model == PiModel.UNKNOWN


def test_pi5_decodes_h264_in_software_but_hevc_in_hardware() -> None:
    profile = PROFILES[PiModel.PI5]
    assert profile.h264 is not None
    assert not profile.h264.hardware
    assert profile.hevc is not None
    assert profile.hevc.hardware


def test_pi3_has_no_hevc() -> None:
    assert PROFILES[PiModel.PI3].hevc is None


def test_mpv_command_contains_socket_and_hwdec() -> None:
    command = mpv_command(PROFILES[PiModel.PI3], Path("/run/picast/mpv.sock"))
    assert command[0] == "mpv"
    assert "--hwdec=v4l2m2m-copy" in command
    assert "--input-ipc-server=/run/picast/mpv.sock" in command
    assert "--vo=gpu" in command
    assert "--gpu-context=drm" in command
    assert "--prefetch-playlist=yes" in command


def test_mpv_command_overrides() -> None:
    command = mpv_command(
        PROFILES[PiModel.PI3],
        Path("/tmp/s"),
        vo="drm",
        hwdec="no",
        scripts=(Path("/x/ticker.lua"),),
        log_file=Path("/tmp/mpv.log"),
        extra=("clip.mkv",),
    )
    assert "--vo=drm" in command
    assert not any(arg.startswith("--gpu-context") for arg in command)
    assert "--hwdec=no" in command
    assert "--script=/x/ticker.lua" in command
    assert "--log-file=/tmp/mpv.log" in command
    assert command[-1] == "clip.mkv"
