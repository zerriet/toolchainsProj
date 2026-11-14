"""Phase 3, tiers 1-2: timetable traffic and the airport's day so far.

Target: PIT 10:00 local. Cutoff 08:00 local, deadline 07:50 local.
"""

import pytest

from src.data_preparation.table import select_targets

from .conftest import flight, one


def target_row(build, *others):
    tails = (f"N{index}" for index in range(10, 100))
    flights = [{**other, "Tail_Number": next(tails)} for other in others]
    departures = build([*flights, flight(number="100", dep="1000")])
    return one(select_targets(departures), Flight_Number_Reporting_Airline="100")


def pit(dep: str, number: str, delay: float | None = 0.0, **kwargs) -> dict:
    return flight(dep=dep, number=number, dep_delay=delay, **kwargs)


def test_scheduled_counts_use_the_timetable_and_include_cancellations(build):
    row = target_row(
        build,
        pit("0930", "1"),                    # exactly 30 min before: counted
        pit("1030", "2", cancelled=True),    # exactly 30 min after, later cancelled: counted
        pit("1031", "3"),                    # outside the window
        flight(origin="JFK", dest="PIT", dep="0900", elapsed=75, number="4"),  # lands 10:15
    )
    assert row["sched_departures_30m"] == 2
    assert row["sched_arrivals_30m"] == 1


def test_day_so_far_applies_the_publication_lag(build):
    row = target_row(
        build,
        pit("0600", "1", delay=20.0),   # left 06:20: departed, late
        pit("0700", "2", delay=49.0),   # left 07:49: departed, late
        pit("0730", "3", delay=20.0),   # left 07:50, at the deadline: still waiting
        pit("0745", "4", cancelled=True),  # cancelled later: waiting at the cutoff
        pit("0800", "5"),               # scheduled at the cutoff: not before it
    )
    assert row["day_n_scheduled_before_cutoff"] == 4
    assert row["day_n_departed"] == 2
    assert row["day_n_waiting"] == 2
    assert row["day_mean_dep_delay_min"] == pytest.approx(34.5)
    assert row["day_frac_late"] == 1.0
    assert row["leak_day_n_cancelled_before_cutoff"] == 1


def test_day_so_far_ignores_the_previous_day(build):
    from datetime import timedelta

    from .conftest import DAY

    row = target_row(build, pit("0700", "1", day=DAY - timedelta(days=1)))
    assert row["day_n_scheduled_before_cutoff"] == 0
    assert row["day_mean_dep_delay_min"] is None  # no departures: undefined, not zero


def test_recent_window_is_four_hours_before_to_the_deadline(build):
    row = target_row(
        build,
        pit("0559", "1"),               # left 05:59, before T-4h (06:00)
        pit("0600", "2", delay=10.0),   # left 06:10
        pit("0700", "3", delay=50.0),   # left 07:50, at the deadline
    )
    assert row["recent_n_departed"] == 1
    assert row["recent_mean_dep_delay_min"] == 10.0
    assert row["recent_frac_late"] == 0.0
