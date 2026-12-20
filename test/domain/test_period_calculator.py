from datetime import datetime, timezone

import pytest

from src.domain.services.period_calculator import PeriodCalculator

UTC = timezone.utc


def _start(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def test_period_starts_at_exact_confirmation_instant():
    calculator = PeriodCalculator()
    start = _start(2026, 12, 17, 18, 30)

    period_start, period_end = calculator.calculate(start)

    assert period_start == start
    assert period_start.tzinfo is UTC
    assert period_end == _start(2027, 1, 17, 18, 30)


@pytest.mark.parametrize(
    ("start", "expected_end"),
    [
        (_start(2026, 1, 31, 18, 30), _start(2026, 2, 28, 18, 30)),
        (_start(2028, 1, 31, 18, 30), _start(2028, 2, 29, 18, 30)),
        (_start(2028, 2, 29, 18, 30), _start(2028, 3, 29, 18, 30)),
        (_start(2026, 3, 31, 15, 0), _start(2026, 4, 30, 15, 0)),
        (_start(2026, 12, 31, 6, 0), _start(2027, 1, 31, 6, 0)),
    ],
)
def test_clamps_period_end_to_last_day_of_next_month(
    start: datetime, expected_end: datetime
):
    calculator = PeriodCalculator()

    _, period_end = calculator.calculate(start)

    assert period_end == expected_end


def test_uses_mexico_city_calendar_day_not_utc_day():
    calculator = PeriodCalculator()
    # 2026-01-31 18:30 UTC == 2026-01-31 12:30 in America/Mexico_City (UTC-6).
    start = _start(2026, 1, 31, 18, 30)

    _, period_end = calculator.calculate(start)

    # 2026-02-28 12:30 local == 2026-02-28 18:30 UTC.
    assert period_end == _start(2026, 2, 28, 18, 30)


def test_mexico_city_day_boundary_uses_local_date():
    calculator = PeriodCalculator()
    # 2026-05-01 02:00 UTC is still 2026-04-30 20:00 in Mexico City.
    # By UTC date the end would be 2026-06-01; by local date it is
    # 2026-05-30 20:00 local == 2026-05-31 02:00 UTC.
    start = _start(2026, 5, 1, 2, 0)

    _, period_end = calculator.calculate(start)

    assert period_end == _start(2026, 5, 31, 2, 0)


def test_rejects_naive_start():
    calculator = PeriodCalculator()

    with pytest.raises(ValueError, match="timezone-aware"):
        calculator.calculate(datetime(2026, 1, 31, 12, 0))


def test_rejects_empty_timezone_name():
    with pytest.raises(ValueError, match="timezone_name"):
        PeriodCalculator("")


def test_end_is_always_after_start():
    calculator = PeriodCalculator()
    start = _start(2026, 1, 31, 18, 30)

    period_start, period_end = calculator.calculate(start)

    assert period_end > period_start
