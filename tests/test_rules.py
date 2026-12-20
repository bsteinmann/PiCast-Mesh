from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from picast.scheduler.rules import Schedule, TimeWindow

BERLIN = ZoneInfo("Europe/Berlin")


def at(text: str) -> datetime:
    """Local Berlin wall-clock time as an aware datetime."""
    return datetime.fromisoformat(text).replace(tzinfo=BERLIN)


def test_empty_schedule_is_always_active() -> None:
    assert Schedule().is_active(at("2027-03-03T12:00"), BERLIN)


def test_start_is_inclusive_and_end_covers_its_whole_minute() -> None:
    schedule = Schedule(start=datetime(2027, 1, 10, 6, 0), end=datetime(2027, 2, 28, 23, 59))
    assert not schedule.is_active(at("2027-01-10T05:59:59"), BERLIN)
    assert schedule.is_active(at("2027-01-10T06:00"), BERLIN)
    assert schedule.is_active(at("2027-02-28T23:59:59"), BERLIN)
    assert not schedule.is_active(at("2027-03-01T00:00"), BERLIN)


def test_weekdays_monday_to_friday() -> None:
    schedule = Schedule(weekdays=frozenset({0, 1, 2, 3, 4}))
    assert schedule.is_active(at("2027-03-05T10:00"), BERLIN)  # Friday
    assert not schedule.is_active(at("2027-03-06T10:00"), BERLIN)  # Saturday


def test_several_windows_per_day() -> None:
    schedule = Schedule(windows=(TimeWindow.parse("07:00-09:00"), TimeWindow.parse("16:00-19:00")))
    assert schedule.is_active(at("2027-03-03T07:00"), BERLIN)
    assert not schedule.is_active(at("2027-03-03T09:00"), BERLIN)  # end exclusive
    assert not schedule.is_active(at("2027-03-03T12:00"), BERLIN)
    assert schedule.is_active(at("2027-03-03T18:59"), BERLIN)


def test_window_crossing_midnight_belongs_to_the_day_it_starts() -> None:
    # Friday only, 22:00-02:00: plays Friday night and early Saturday, not Saturday night.
    schedule = Schedule(weekdays=frozenset({4}), windows=(TimeWindow.parse("22:00-02:00"),))
    assert schedule.is_active(at("2027-03-05T23:00"), BERLIN)  # Friday 23:00
    assert schedule.is_active(at("2027-03-06T01:00"), BERLIN)  # Saturday 01:00
    assert not schedule.is_active(at("2027-03-06T23:00"), BERLIN)  # Saturday 23:00
    assert not schedule.is_active(at("2027-03-05T01:00"), BERLIN)  # Friday 01:00 (from Thursday)


def test_evaluation_uses_the_site_time_zone_across_daylight_saving() -> None:
    schedule = Schedule(windows=(TimeWindow.parse("08:00-09:00"),))
    utc = ZoneInfo("UTC")
    # 2027-03-27 is CET (UTC+1), 2027-03-29 is CEST (UTC+2): 07:30 UTC is 8:30 or 9:30 local.
    assert schedule.is_active(datetime(2027, 3, 27, 7, 30, tzinfo=utc), BERLIN)
    assert not schedule.is_active(datetime(2027, 3, 29, 7, 30, tzinfo=utc), BERLIN)


def test_dict_round_trip() -> None:
    schedule = Schedule(
        start=datetime(2027, 1, 10, 6, 0),
        end=datetime(2027, 2, 28, 23, 59),
        weekdays=frozenset({0, 4}),
        windows=(TimeWindow.parse("22:00-02:00"),),
    )
    assert Schedule.from_dict(schedule.to_dict()) == schedule


def test_invalid_input_is_rejected() -> None:
    with pytest.raises(ValueError):
        TimeWindow.parse("09:00-09:00")
    with pytest.raises(ValueError):
        TimeWindow.parse("nonsense")
    with pytest.raises(ValueError):
        Schedule(weekdays=frozenset({7}))
    with pytest.raises(ValueError):
        Schedule(start=datetime(2027, 2, 1), end=datetime(2027, 1, 1))
    with pytest.raises(ValueError):
        Schedule().is_active(datetime(2027, 3, 3, 12, 0), BERLIN)  # naive "now"
