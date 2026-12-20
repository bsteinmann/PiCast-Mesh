import argparse
import asyncio
import json
import os
import stat
import sys
from pathlib import Path

import pytest
from PIL import Image

from picast.player import demo


@pytest.fixture
def fake_mpv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put a fake ``mpv`` first on PATH; returns the file that logs its commands."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    launcher = bin_dir / "mpv"
    script = Path(__file__).with_name("fake_mpv_bin.py")
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
    launcher.chmod(launcher.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "mpv-commands.jsonl"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_MPV_LOG", str(log))
    monkeypatch.setenv("PICAST_RUNTIME_DIR", str(tmp_path / "run"))
    return log


def test_demo_runs_end_to_end(tmp_path: Path, fake_mpv: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    for name, colour in (("a.png", "red"), ("b.png", "blue")):
        Image.new("RGB", (64, 36), colour).save(media / name)
    logo = tmp_path / "logo.png"
    Image.new("RGBA", (50, 50), (255, 255, 255, 200)).save(logo)
    parser = argparse.ArgumentParser()
    demo.add_arguments(parser)
    report = tmp_path / "report.json"
    args = parser.parse_args(
        [str(media), "--image-seconds", "0.3", "--logo", str(logo), "--clock",
         "--ticker", "Hallo Welt", "--seconds", "3.5", "--report", str(report)]
    )  # fmt: skip

    assert asyncio.run(demo.run(args)) == 0

    summary = json.loads(report.read_text())
    assert summary["switches"] >= 4
    assert summary["failed"] == 0
    commands = [json.loads(line) for line in fake_mpv.read_text().splitlines()]
    names = [c["name"] if isinstance(c, dict) else c[0] for c in commands]
    assert "overlay-add" in names
    assert "osd-overlay" in names
    assert ["script-message", "picast-ticker", "Hallo Welt"] in commands
    overlay = next(c for c in commands if isinstance(c, list) and c[0] == "overlay-add")
    assert overlay[7:9] == [58, 58]  # 8 % of the 720-line screen the fake reports
