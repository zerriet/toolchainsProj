"""Phases 1-2: labels, and which flights are feature inputs versus targets."""

from datetime import timedelta

import polars as pl
import pytest
from pandera.errors import SchemaErrors

from src.data_preparation.schema import features_schema
from src.data_preparation.table import model_ready, select_targets

from .conftest import flight, one, report, utc


@pytest.mark.parametrize("delay", [-5.0, 0.0, 14.0, 15.0, 16.0, 240.0])
def test_label_is_signed_minutes_and_matches_bts_flag(build, delay):
    table = model_ready(select_targets(build([flight(dep_delay=delay)])))
    row = one(table, Flight_Number_Reporting_Airline="100")
    assert row["dep_delay_minutes"] == delay
    assert row["DepDel15"] == int(delay >= 15)
    assert row["label_known_utc"] == row["UTC_DepTime"] + timedelta(minutes=10)
    features_schema().validate(table)


def test_schema_blocks_a_label_that_disagrees_with_bts(build):
    table = model_ready(select_targets(build([flight(dep_delay=20.0, DepDel15=0.0)])))
    with pytest.raises(SchemaErrors, match="DepDel15 disagrees"):
        features_schema().validate(table, lazy=True)


def test_cancelled_departure_is_counted_in_features_but_not_a_target(build):
    departures = build([
        flight(number="100", dep="1000"),
        flight(number="200", dep="1015", tail="N2", cancelled=True),
    ])
    targets = select_targets(departures)
    assert targets["Flight_Number_Reporting_Airline"].to_list() == ["100"]
    # The cancelled 10:15 flight was on the timetable at the cutoff.
    assert one(targets, Flight_Number_Reporting_Airline="100")["sched_departures_30m"] == 1


def test_diverted_departure_is_a_target(build):
    targets = select_targets(build([flight(dep_delay=7.0, diverted=True)]))
    row = one(targets, Flight_Number_Reporting_Airline="100")
    assert row["Diverted"] and row["DepDelay"] == 7.0


def test_operated_flight_without_delay_is_an_error_not_a_dropped_row(build):
    departures = build([flight(dep_delay=None)])
    with pytest.raises(ValueError, match="no DepDelay"):
        select_targets(departures)


def test_tail_swap_is_kept_and_flagged(build):
    # The inbound N1 lands at 10:30, after this flight has already left at
    # 10:00 on time, so the airline must have used another aircraft.
    departures = build([
        flight(origin="JFK", dest="PIT", dep="0800", elapsed=90, number="10", dep_delay=60.0),
        flight(number="100", dep="1000", dep_delay=0.0),
    ])
    row = one(select_targets(departures), Flight_Number_Reporting_Airline="100")
    assert row["tail_swap_suspected"] is True


def test_palm_beach_flights_get_a_time_zone(build):
    targets = select_targets(build([flight(dest="PBI", elapsed=150)]))
    row = one(targets, Flight_Number_Reporting_Airline="100")
    assert row["UTC_CRSArrTime"] == utc(17, 30)


def test_arrival_before_departure_is_nulled_not_dropped(build):
    departures = build([flight(CRSArrTime="0900", CRSElapsedTime=-60.0)])
    row = one(select_targets(departures), Flight_Number_Reporting_Airline="100")
    assert row["inconsistent_scheduled_arrival"] is True
    assert row["UTC_CRSArrTime"] is None


def test_arrival_clock_that_disagrees_with_elapsed_time_is_nulled(build):
    # 10:00 + 90 min is 11:30, but the published arrival clock says 12:00.
    departures = build([flight(dep="1000", elapsed=90, CRSArrTime="1200")])
    row = one(select_targets(departures), Flight_Number_Reporting_Airline="100")
    assert row["inconsistent_scheduled_arrival"] is True
    assert row["UTC_CRSArrTime"] is None


def test_actual_times_use_utc_arithmetic_on_daylight_saving_nights():
    from datetime import date

    from src.data_preparation.preprocess import BTSPreprocessor

    from .conftest import bts_frame

    # Clocks jump from 02:00 to 03:00 EST/EDT on 9 March 2025. Scheduled to land
    # at 01:50 EST, 39 minutes late: the local clock reading 02:29 does not exist.
    night = date(2025, 3, 9)
    row = flight(origin="JFK", dest="PIT", dep="0050", elapsed=60, dep_delay=39.0, day=night)
    legs = BTSPreprocessor().transform(bts_frame(row)).collect()
    assert legs["ArrTime"][0] == "0229"
    assert legs["UTC_ArrTime"][0] == utc(7, 29, night)
    assert legs["UTC_DepTime"][0] == utc(6, 29, night)
