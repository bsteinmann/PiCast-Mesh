from picast.player.diag import (
    cpu_percent,
    parse_meminfo_mb,
    parse_os_release,
    read_cpu_times,
    recommend,
    score,
)


def test_parse_os_release() -> None:
    text = 'NAME="Debian"\nPRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\nID=debian\n'
    assert parse_os_release(text) == "Debian GNU/Linux 12 (bookworm)"
    assert parse_os_release(None) is None


def test_parse_meminfo() -> None:
    assert parse_meminfo_mb("MemTotal:         948304 kB\nMemFree: 1 kB\n") == 926


def test_cpu_percent_from_proc_stat() -> None:
    before = read_cpu_times("cpu  100 0 100 800 0 0 0 0 0 0\n")
    after = read_cpu_times("cpu  150 0 150 900 0 0 0 0 0 0\n")
    assert before == (200, 1000)
    assert cpu_percent(before, after) == 50.0
    assert cpu_percent((0, 0), (0, 0)) is None


def test_score_prefers_smooth_then_low_cpu() -> None:
    smooth_busy = {"ok": True, "frame-drop-count": 0, "cpu_percent": 80}
    smooth_idle = {"ok": True, "frame-drop-count": 0, "cpu_percent": 20}
    dropping = {"ok": True, "frame-drop-count": 12, "cpu_percent": 5}
    failed = {"ok": False}
    ranked = sorted([failed, dropping, smooth_busy, smooth_idle], key=score)
    assert ranked == [smooth_idle, smooth_busy, dropping, failed]


def test_recommend_per_clip() -> None:
    results = [
        {
            "clip": "a.mkv",
            "vo": "gpu",
            "hwdec": "no",
            "ok": True,
            "cpu_percent": 90,
            "frame-drop-count": 30,
        },
        {
            "clip": "a.mkv",
            "vo": "gpu",
            "hwdec": "v4l2m2m-copy",
            "ok": True,
            "cpu_percent": 35,
            "frame-drop-count": 0,
            "hwdec-current": "v4l2m2m-copy",
        },
        {"clip": "b.mkv", "vo": "drm", "hwdec": "drm", "ok": False},
    ]
    best = recommend(results)
    assert best["a.mkv"]["hwdec"] == "v4l2m2m-copy"
    assert best["a.mkv"]["smooth"] is True
    assert best["b.mkv"]["smooth"] is False
