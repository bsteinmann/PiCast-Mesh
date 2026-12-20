from typing import Any

import pytest

from picast.media.probe import MediaInfo, parse_ffprobe, warnings_for
from picast.player.hwprofile import PROFILES, PiModel


def ffprobe_video(codec: str, width: int, height: int, rate: str = "30/1") -> dict[str, Any]:
    return {
        "streams": [
            {
                "codec_type": "video",
                "codec_name": codec,
                "width": width,
                "height": height,
                "avg_frame_rate": rate,
            }
        ],
        "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "12.5"},
    }


def test_parse_video() -> None:
    info = parse_ffprobe(ffprobe_video("h264", 1920, 1080, "30000/1001"))
    assert info.kind == "video"
    assert info.codec == "h264"
    assert (info.width, info.height) == (1920, 1080)
    assert info.fps == pytest.approx(29.97, abs=0.01)
    assert info.duration == 12.5


def test_parse_image() -> None:
    data = {
        "streams": [{"codec_type": "video", "codec_name": "mjpeg", "width": 800, "height": 600}],
        "format": {"format_name": "image2"},
    }
    info = parse_ffprobe(data)
    assert info.kind == "image"
    assert info.fps is None
    assert info.duration is None


def test_parse_without_video_stream_fails() -> None:
    with pytest.raises(ValueError):
        parse_ffprobe({"streams": [{"codec_type": "audio"}], "format": {}})


def test_pi3_warns_about_hevc_and_high_frame_rates() -> None:
    pi3 = PROFILES[PiModel.PI3]
    hevc = MediaInfo("video", "hevc", 1920, 1080, 30.0, 10.0)
    assert any("nur in Software" in m for m in warnings_for(hevc, pi3))
    fast = MediaInfo("video", "h264", 1920, 1080, 60.0, 10.0)
    assert any("Bilder/s" in m for m in warnings_for(fast, pi3))


def test_pi4_plays_4k_hevc_without_warnings() -> None:
    clip = MediaInfo("video", "hevc", 3840, 2160, 30.0, 10.0)
    assert warnings_for(clip, PROFILES[PiModel.PI4]) == []


def test_pi5_notes_software_decoding_for_h264() -> None:
    clip = MediaInfo("video", "h264", 1920, 1080, 30.0, 10.0)
    messages = warnings_for(clip, PROFILES[PiModel.PI5])
    assert len(messages) == 1
    assert "Software" in messages[0]


def test_resolution_above_the_limit_is_reported() -> None:
    clip = MediaInfo("video", "h264", 3840, 2160, 30.0, 10.0)
    assert any("Auflösung" in m for m in warnings_for(clip, PROFILES[PiModel.PI4]))


def test_images_never_warn() -> None:
    assert (
        warnings_for(MediaInfo("image", "png", 8000, 6000, None, None), PROFILES[PiModel.PI3]) == []
    )
