import pytest

from picast.core.hlc import ClockDriftError, HybridLogicalClock, Timestamp


class FakeClock:
    def __init__(self, ms: int) -> None:
        self.ms = ms

    def __call__(self) -> int:
        return self.ms


def test_local_events_are_strictly_increasing_even_within_one_millisecond() -> None:
    clock = FakeClock(1_000)
    hlc = HybridLogicalClock("a" * 8, clock)
    first, second, third = hlc.now(), hlc.now(), hlc.now()
    assert first < second < third
    assert (first.wall_ms, second.wall_ms, third.wall_ms) == (1_000, 1_000, 1_000)
    assert (first.counter, second.counter, third.counter) == (0, 1, 2)


def test_counter_resets_when_the_wall_clock_moves_on() -> None:
    clock = FakeClock(1_000)
    hlc = HybridLogicalClock("n", clock)
    hlc.now()
    hlc.now()
    clock.ms = 1_001
    assert hlc.now() == Timestamp(1_001, 0, "n")


def test_clock_going_backwards_never_produces_an_older_timestamp() -> None:
    clock = FakeClock(5_000)
    hlc = HybridLogicalClock("n", clock)
    before = hlc.now()
    clock.ms = 4_000
    assert hlc.now() > before


def test_receive_moves_the_clock_past_the_remote_timestamp() -> None:
    clock = FakeClock(1_000)
    hlc = HybridLogicalClock("local", clock)
    remote = Timestamp(2_000, 7, "remote")
    merged = hlc.receive(remote)
    assert merged > remote
    assert hlc.now() > merged


def test_receive_rejects_clocks_far_in_the_future() -> None:
    clock = FakeClock(1_000)
    hlc = HybridLogicalClock("local", clock, max_drift_ms=10_000)
    with pytest.raises(ClockDriftError):
        hlc.receive(Timestamp(1_000 + 10_001, 0, "remote"))


def test_counter_overflow_advances_the_wall_clock_part() -> None:
    clock = FakeClock(1_000)
    hlc = HybridLogicalClock("n", clock)
    stamps = [hlc.now() for _ in range(100_002)]
    assert stamps == sorted(stamps)
    assert len(set(stamps)) == len(stamps)


def test_string_form_sorts_like_the_timestamps() -> None:
    stamps = [
        Timestamp(2, 0, "b"),
        Timestamp(1, 99_999, "z"),
        Timestamp(1, 5, "a"),
        Timestamp(1_000_000_000_000, 0, "a"),
        Timestamp(1, 5, "b"),
    ]
    assert sorted(str(s) for s in stamps) == [str(s) for s in sorted(stamps)]


def test_parse_round_trip_and_errors() -> None:
    stamp = Timestamp(1_767_000_000_000, 12, "0190a3f2-1111")
    assert Timestamp.parse(str(stamp)) == stamp
    with pytest.raises(ValueError):
        Timestamp.parse("garbage")
