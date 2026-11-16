"""Phase 3, tier 4: weather normalization and matching at the deadline.

Target: PIT 10:00 local = 15:00 UTC. Cutoff 13:00 UTC, deadline 12:50 UTC.
"""

import polars as pl
import pytest

from src.data_preparation.table import select_targets

from .conftest import flight, one, report, utc


def target_row(build, *reports):
    departures = build([flight(number="100", dep="1000")], list(reports))
    return one(select_targets(departures), Flight_Number_Reporting_Airline="100")


def test_report_at_the_deadline_is_excluded(build):
    row = target_row(build, report(utc(12, 49), tmpf=31.0), report(utc(12, 50), tmpf=99.0))
    assert row["wx_tmpf"] == 31.0
    assert row["wx_age_min"] == 11.0  # measured from the cutoff


def test_report_older_than_three_hours_is_not_used(build):
    row = target_row(build, report(utc(9, 59)))
    assert row["wx_valid_utc"] is None and row["wx_tmpf"] is None and row["wx_age_min"] is None
    row = target_row(build, report(utc(10, 0)))
    assert row["wx_age_min"] == 180.0


def test_missing_values_are_not_forward_filled(build):
    row = target_row(build, report(utc(12, 0), tmpf=30.0), report(utc(12, 30), tmpf=None))
    assert row["wx_tmpf"] is None


def test_rule_based_fills_are_separate_columns(build):
    row = target_row(build, report(utc(12, 0), sknt=12.0, gust=None))
    assert row["wx_gust"] is None
    assert row["wx_gust_filled"] == 12.0


@pytest.mark.parametrize(("layers", "ceiling", "filled", "layer"), [
    ({"skyc1": "FEW", "skyl1": 800.0, "skyc2": "SCT", "skyl2": 2000.0,
      "skyc3": "OVC", "skyl3": 4500.0}, 4500.0, 4500.0, True),
    ({"skyc1": "CLR", "skyl1": None}, None, 12_000.0, False),
    ({"skyc1": "BKN", "skyl1": None}, None, None, True),   # height unknown
    ({"skyc1": None, "skyl1": None}, None, None, False),   # sky not reported
    ({"skyc1": "VV ", "skyl1": 200.0}, 200.0, 200.0, True),  # IEM pads "VV" with a space
])
def test_ceiling_uses_all_four_layers(build, layers, ceiling, filled, layer):
    row = target_row(build, report(utc(12, 0), **layers))
    assert row["wx_ceiling_ft"] == ceiling
    assert row["wx_ceiling_ft_filled"] == filled
    assert row["wx_ceiling_layer"] is layer


def test_weather_code_flags(build):
    row = target_row(build, report(utc(12, 0), wxcodes="-SN BR"))
    assert (row["wx_snow"], row["wx_fog_mist"], row["wx_rain"], row["wx_thunder"]) == (True, True, False, False)
    row = target_row(build, report(utc(12, 0), wxcodes=None))
    assert row["wx_codes_reported"] is False
    assert (row["wx_snow"], row["wx_rain"]) == (False, False)


def test_trace_precipitation_is_flagged(build):
    row = target_row(build, report(utc(12, 0), p01i="T"))
    assert row["wx_precip_trace"] is True
    assert row["wx_p01i"] == pytest.approx(0.001)


def test_conflicting_reports_are_quarantined(build):
    departures = build(
        [flight(number="100", dep="1000")],
        [
            report(utc(12, 0), tmpf=30.0),
            report(utc(12, 30), tmpf=33.0),
            report(utc(12, 30), tmpf=35.0),  # same station and minute, different value
            report(utc(12, 0), tmpf=30.0),   # exact duplicate: deduplicated, not a conflict
        ],
    )
    assert build.asos.quarantined_rows == 2
    assert pl.read_parquet(build.asos.quarantine_path).height == 2
    assert one(select_targets(departures), Flight_Number_Reporting_Airline="100")["wx_tmpf"] == 30.0


@pytest.mark.parametrize(("drct", "sknt", "angle", "filled"), [
    (280.0, 8.0, 8.0, 8.0),      # 8 degrees off the 272 runway heading
    (180.0, 8.0, 48.0, 48.0),    # closest axis is 132/312
    (None, 0.0, None, 0.0),      # calm: no crosswind
    (None, 6.0, None, None),     # variable wind: unknown
])
def test_runway_wind_angle(build, drct, sknt, angle, filled):
    row = target_row(build, report(utc(12, 0), drct=drct, sknt=sknt))
    assert row["wx_runway_wind_angle"] == angle
    assert row["wx_runway_wind_angle_filled"] == filled
