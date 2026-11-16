"""Phases 4-5: model-ready types, the published contract, and fold-friendly loading."""

from datetime import date, timedelta

import polars as pl
import pytest

from src.data_preparation.schema import features_schema
from src.data_preparation.table import model_ready, select_targets
from src.dataset import FlightDelayDataLoader, FlightDelayDataset, tier_columns
from src.utils.constants import FEATURE_COLUMNS, FEATURE_TIERS, LEAKY_COLUMNS

from .conftest import DAY, flight, report, utc


@pytest.fixture
def table(build):
    flights = [
        flight(number=str(n), tail=f"N{n}", dep=f"{6 + n:02d}00", dep_delay=float(5 * n),
               day=DAY + timedelta(days=offset))
        for offset in (0, 20, 40)  # 15 Jan, 4 Feb, 24 Feb
        for n in range(1, 5)
    ]
    reports = [report(utc(h, 0, DAY + timedelta(days=offset))) for offset in (0, 20, 40) for h in range(9, 16)]
    return model_ready(select_targets(build(flights, reports)))


def test_types_are_model_ready(table):
    assert not [name for name, dtype in table.schema.items() if isinstance(dtype, pl.Duration)]
    features_schema().validate(table, lazy=True)
    for name in ("sched_hour_local", "weekday", "month"):
        assert table.schema[name] == pl.Int8
    assert table.schema["in_known_delay_min"] == pl.Float64


@pytest.mark.parametrize(("column", "value", "message"), [
    ("wx_valid_utc", pl.col("cutoff_utc"), "wx_valid_utc must be before"),
    ("in_event_utc", pl.col("cutoff_utc") - timedelta(minutes=5), "in_event_utc must be before"),
    ("cutoff_utc", pl.col("UTC_CRSDepTime") - timedelta(hours=1), "Wrong cutoff"),
    ("wx_age_min", pl.lit(181.0), "older than the maximum age"),
])
def test_schema_blocks_information_from_after_the_deadline(table, column, value, message):
    from pandera.errors import SchemaErrors

    corrupted = table.with_columns(value.cast(table.schema[column]).alias(column))
    with pytest.raises(SchemaErrors, match=message):
        features_schema().validate(corrupted, lazy=True)


def test_identifiers_and_dates_are_not_features():
    for name in ("Flight_Number_Reporting_Airline", "FlightDate", "Year", "Tail_Number",
                 "UTC_CRSDepTime", "station", "open_runway_count"):
        assert name not in FEATURE_COLUMNS
    assert not set(LEAKY_COLUMNS) & set(FEATURE_COLUMNS)


def test_table_is_sorted_by_scheduled_departure(table):
    assert table["UTC_CRSDepTime"].is_sorted()


def test_tiers_are_cumulative():
    assert tier_columns(1) == FEATURE_TIERS["t1_schedule"]
    assert tier_columns(4) == FEATURE_COLUMNS
    assert tier_columns(2, leaky=True)[-len(LEAKY_COLUMNS):] == LEAKY_COLUMNS
    with pytest.raises(ValueError):
        tier_columns(5)


def test_dataset_window_selects_one_fold(tmp_path, table):
    path = tmp_path / "pit_departures.parquet"
    table.write_parquet(path, row_group_size=3)
    train = FlightDelayDataset(path, end=date(2025, 2, 1), tier=1)
    test = FlightDelayDataset(path, start=date(2025, 2, 1), end=date(2025, 3, 1))
    assert train.y.collect().height == 4 and test.y.collect().height == 8
    assert train.X.collect().columns == list(FEATURE_TIERS["t1_schedule"])
    assert FlightDelayDataset(path).months() == [date(2025, 1, 1), date(2025, 2, 1)]


@pytest.mark.parametrize("shuffle", [False, True])
def test_loader_stays_inside_the_window(tmp_path, table, shuffle):
    path = tmp_path / "pit_departures.parquet"
    table.write_parquet(path, row_group_size=3)
    dataset = FlightDelayDataset(path, start=date(2025, 2, 1))
    loader = FlightDelayDataLoader(dataset, batch_size=3, shuffle=shuffle, seed=0)
    batches = list(loader)
    delays = sorted(value for batch in batches for value in batch.y.to_list())
    assert delays == sorted(dataset.y.collect().to_series().to_list())
    assert len(batches) == len(loader) == 3
