"""Phase 3, tier 3: the inbound aircraft as observable at the deadline.

Target: PIT 10:00 local. Cutoff 08:00 local, deadline 07:50 local.
The inbound flies JFK -> PIT (both Eastern time).
"""

import pytest

from src.data_preparation.table import select_targets

from .conftest import flight, one


def target_row(build, *inbound_flights):
    departures = build([*inbound_flights, flight(number="100", dep="1000")])
    return one(select_targets(departures), Flight_Number_Reporting_Airline="100")


def inbound(dep: str, elapsed: float = 60, delay: float | None = 0.0, **kwargs) -> dict:
    return flight(origin="JFK", dest="PIT", dep=dep, elapsed=elapsed, number="10",
                  dep_delay=delay, **kwargs)


def test_arrived_one_minute_before_the_deadline(build):
    row = target_row(build, inbound("0644", delay=5.0))  # lands 07:49
    assert row["in_status"] == "arrived"
    assert row["in_known_delay_min"] == 5.0
    assert row["has_inbound"] is True


def test_arrival_exactly_at_the_deadline_is_not_yet_known(build):
    row = target_row(build, inbound("0645", delay=5.0))  # left 06:50, lands 07:50
    assert row["in_status"] == "airborne"
    assert row["in_known_delay_min"] == 5.0  # its departure delay


def test_overdue_inbound_reports_time_since_scheduled_departure(build):
    # Scheduled to leave JFK at 07:30 but actually left at 08:30.
    row = target_row(build, inbound("0730", delay=60.0))
    assert row["in_status"] == "overdue"
    assert row["in_known_delay_min"] == 30.0  # cutoff 08:00 minus scheduled 07:30


def test_inbound_not_due_before_the_cutoff(build):
    row = target_row(build, inbound("0815"))
    assert row["in_status"] == "not_due"
    assert row["in_known_delay_min"] is None


def test_cancelled_inbound_stays_a_candidate_and_looks_overdue(build):
    row = target_row(build, inbound("0700", cancelled=True))
    assert row["in_status"] == "overdue"
    assert row["leak_in_cancelled"] is True


def test_no_inbound_leg(build):
    row = target_row(build)
    assert row["in_status"] == "none"
    assert row["has_inbound"] is False
    assert row["first_flight_of_day"] is True


def test_inbound_that_fed_an_earlier_turn_is_not_matched(build):
    # N1 landed at 07:00, flew PIT -> JFK at 08:00 and was not back in time.
    row = target_row(
        build,
        inbound("0600"),
        flight(origin="PIT", dest="JFK", dep="0800", elapsed=60, number="20"),
    )
    assert row["in_status"] == "none"


@pytest.mark.parametrize(("dep", "day_offset", "first_flight"), [
    ("0600", 0, False),  # lands 07:00 the same morning
    ("2130", -1, True),  # lands 22:30 the previous evening, 11.5 h before
])
def test_first_flight_of_day(build, dep, day_offset, first_flight):
    from datetime import timedelta

    from .conftest import DAY

    row = target_row(build, inbound(dep, day=DAY + timedelta(days=day_offset)))
    assert row["first_flight_of_day"] is first_flight
    assert row["has_inbound"] is True


def test_scheduled_turnaround_minutes(build):
    row = target_row(build, inbound("0700"))  # scheduled to land 08:00
    assert row["in_sched_turnaround_min"] == 120.0
