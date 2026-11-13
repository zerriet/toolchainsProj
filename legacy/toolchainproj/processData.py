import csv
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl


def normalize_flight_data(flights: pl.DataFrame) -> pl.DataFrame:
    """Normalize raw PIT records with Polars, without scaling or imputing.

    Expressions operate on whole columns. with_columns returns a new frame;
    identifiers stay strings unless explicitly listed as numeric below.
    """
    required = {"Origin", "Cancelled", "DepDel15", "FlightDate", "CRSDepTime"}
    missing = required - set(flights.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    normalized = flights.with_columns(
        pl.all().cast(pl.String).str.strip_chars().replace("", None)
    )
    unnamed = [c for c in normalized.columns if c == "" or c.startswith("Unnamed:")]
    for column in unnamed:
        if normalized[column].null_count() != normalized.height:
            raise ValueError(f"Unnamed column {column!r} contains data")
    normalized = normalized.drop(unnamed)

    if normalized["Origin"].null_count() or not (normalized["Origin"] == "PIT").all():
        raise ValueError("Timezone normalization currently supports PIT departures only")

    binary_columns = ("Cancelled", "Diverted", "DepDel15", "ArrDel15", "DivReachedDest")
    integer_columns = (
        "Year", "Quarter", "Month", "DayofMonth", "DayOfWeek", "Flights",
        "DepartureDelayGroups", "ArrivalDelayGroups", "DistanceGroup", "DivAirportLandings",
        "retrospective_same_day_prior_cancellations",
    )
    measurement_columns = (
        "DepDelay", "DepDelayMinutes", "ArrDelay", "ArrDelayMinutes",
        "TaxiOut", "TaxiIn", "CRSElapsedTime", "ActualElapsedTime", "AirTime", "Distance",
        "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
        "TotalAddGTime", "LongestAddGTime", "DivActualElapsedTime", "DivArrDelay", "DivDistance",
    ) + tuple(
        f"Div{number}{suffix}"
        for number in range(1, 6)
        for suffix in ("TotalGTime", "LongestGTime")
    )
    time_columns = (
        "CRSDepTime", "DepTime", "CRSArrTime", "ArrTime", "WheelsOff", "WheelsOn", "FirstDepTime",
    ) + tuple(f"Div{number}Wheels{event}" for number in range(1, 6) for event in ("On", "Off"))

    try:
        # BTS serializes integers as e.g. "1.00". Validate before casting because
        # a float-to-integer cast alone could silently truncate fractional values.
        for column in binary_columns + integer_columns:
            if column not in normalized.columns:
                continue
            values = normalized[column].cast(pl.Float64, strict=True)
            if column in binary_columns:
                invalid = values.is_not_null() & ~values.is_in([0.0, 1.0])
            else:
                invalid = values.is_not_null() & (~values.is_finite() | (values != values.floor()))
            if invalid.any():
                raise ValueError(f"Invalid integer or binary value in {column}")
            dtype = pl.Int8 if column in binary_columns else pl.Int64
            normalized = normalized.with_columns(values.cast(dtype, strict=True).alias(column))

        normalized = normalized.with_columns(
            pl.col(c).cast(pl.Float64, strict=True) for c in measurement_columns
            if c in normalized.columns
        )
        # A Float64 type also accepts NaN and infinity. Only finite measurements
        # or null are meaningful here; keep blanks distinct from numeric values.
        for column in measurement_columns:
            if column not in normalized.columns:
                continue
            values = normalized[column]
            if (values.is_not_null() & ~values.is_finite()).any():
                raise ValueError(f"{column} must contain finite numbers or missing values")
        if normalized["Cancelled"].null_count():
            raise ValueError("Cancelled must not be missing")
        if normalized.filter((pl.col("Cancelled") == 0) & pl.col("DepDel15").is_null()).height:
            raise ValueError("Non-cancelled departures must have a DepDel15 label")

        for column in time_columns:
            if column not in normalized.columns:
                continue
            values = normalized[column].drop_nulls()
            if not values.str.contains(r"^[0-9]{1,4}$").all():
                raise ValueError(f"{column} must contain HHMM clock times")
            numbers = values.cast(pl.Int32, strict=True)
            valid = (numbers == 2400) | (numbers.is_between(0, 2359) & (numbers % 100 < 60))
            if not valid.all():
                raise ValueError(f"Invalid HHMM value in {column}")
            normalized = normalized.with_columns(pl.col(column).str.pad_start(4, "0"))

        if normalized["FlightDate"].null_count() or normalized["CRSDepTime"].null_count():
            raise ValueError("FlightDate and CRSDepTime must not be missing")
        normalized = normalized.with_columns(
            pl.col("FlightDate").str.strptime(pl.Datetime("us"), "%Y-%m-%d", strict=True)
        )
        # Add HHMM to local midnight first, so 2400 means next-day midnight.
        # Attach the PIT timezone before converting to UTC; reject DST ambiguity.
        hhmm = pl.col("CRSDepTime").cast(pl.Int32)
        local_schedule = pl.col("FlightDate") + pl.duration(
            hours=hhmm // 100, minutes=hhmm % 100
        )
        normalized = normalized.with_columns(
            local_schedule.dt.replace_time_zone(
                "America/New_York", ambiguous="raise", non_existent="raise"
            )
            .dt.convert_time_zone("UTC")
            .cast(pl.Datetime("ns", "UTC"))
            .alias("scheduled_departure_utc")
        ).with_columns(
            (pl.col("scheduled_departure_utc") - pl.duration(hours=2, time_unit="ns"))
            .alias("prediction_cutoff_utc")
        )
    except pl.exceptions.PolarsError as error:
        raise ValueError(f"Invalid flight data: {error}") from error
    return normalized


def save_normalized_flight_month(
    departures: pl.DataFrame,
    cancellations: pl.DataFrame,
    year: int,
    month: int,
    output_dir: Path = Path("data/flights/processed"),
) -> tuple[Path, Path]:
    """Save the two normalized partitions as Parquet and return their paths."""
    if not 1 <= month <= 12:
        raise ValueError("month must be between 1 and 12")
    output_dir.mkdir(parents=True, exist_ok=True)
    departures_path = output_dir / f"pit_departures_{year}_{month:02d}.parquet"
    cancellations_path = output_dir / f"pit_cancellations_{year}_{month:02d}.parquet"

    for frame, path in ((departures, departures_path), (cancellations, cancellations_path)):
        # Publish each file only after its complete Parquet payload is written.
        temporary = path.with_suffix(".parquet.part")
        frame.write_parquet(temporary, compression="snappy")
        temporary.replace(path)
        print(f"Saved {len(frame)} rows to {path}")
    return departures_path, cancellations_path


def extract_pit_missing_departure_labels(csv_path: Path) -> list[dict[str, str]]:
    """Return PIT departures whose DepDel15 label is blank."""
    with csv_path.open(newline="", encoding="utf-8-sig") as file:
        flights = csv.DictReader(file)
        return [
            flight for flight in flights
            if flight["Origin"] == "PIT" and not flight["DepDel15"].strip()
        ]


def extract_pit_cancelled_with_departure_labels(csv_path: Path) -> list[dict[str, str]]:
    """Return cancelled PIT departures that still have a DepDel15 label.

    These survive filtering out missing labels. The number of matches depends
    on the input month; January 2025 has two.
    """
    with csv_path.open(newline="", encoding="utf-8-sig") as file:
        flights = csv.DictReader(file)
        return [
            flight for flight in flights
            if flight["Origin"] == "PIT"
            and float(flight["Cancelled"]) == 1
            and flight["DepDel15"].strip()
        ]


def add_retrospective_cancellation_feature(
    departures: pl.DataFrame,
    cancellations: pl.DataFrame,
) -> pl.DataFrame:
    """Count same-day cancellations scheduled strictly before each flight's T-2h.

    Final BTS cancellation status may have become known after T-2h. This is a
    retrospective proxy for exploration, not a verified prediction-time feature.
    Inputs are normalized frames returned by load_flight_month. Return a copy.
    """
    cancellation_schedules = defaultdict(list)
    for frame, expected_flag in ((departures, 0), (cancellations, 1)):
        required = ["Origin", "Cancelled", "scheduled_departure_utc", "prediction_cutoff_utc"]
        if any(frame[column].null_count() for column in required):
            raise ValueError("Feature inputs must have populated origin, status, and schedule timestamps")
        if not (frame["Origin"] == "PIT").all() or not (frame["Cancelled"] == expected_flag).all():
            raise ValueError("Target and cancellation inputs must contain the correct PIT partition")

    pit_timezone = ZoneInfo("America/New_York")
    for scheduled in cancellations["scheduled_departure_utc"]:
        local_date = scheduled.astimezone(pit_timezone).date()
        cancellation_schedules[local_date].append(scheduled)
    for schedules in cancellation_schedules.values():
        schedules.sort()

    counts = []
    schedules_and_cutoffs = departures.select("scheduled_departure_utc", "prediction_cutoff_utc")
    for scheduled, cutoff in schedules_and_cutoffs.iter_rows():
        local_date = scheduled.astimezone(pit_timezone).date()
        counts.append(bisect_left(cancellation_schedules.get(local_date, []), cutoff))
    return departures.with_columns(
        pl.Series("retrospective_same_day_prior_cancellations", counts, dtype=pl.Int64)
    )
