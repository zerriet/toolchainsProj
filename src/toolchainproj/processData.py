import csv
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd


def normalize_flight_data(flights: pd.DataFrame) -> pd.DataFrame:
    """Normalize raw PIT records into a typed copy, without scaling or imputing."""
    required = {"Origin", "Cancelled", "DepDel15", "FlightDate", "CRSDepTime"}
    missing = required - set(flights.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    normalized = flights.copy()
    for column in normalized.columns:
        # Nullable strings preserve identifiers, leading zeroes, and real missingness.
        values = normalized[column].astype("string").str.strip()
        normalized[column] = values.mask(values.eq(""), pd.NA)

    for column in list(normalized.columns):
        if column == "" or str(column).startswith("Unnamed:"):
            if normalized[column].notna().any():
                raise ValueError(f"Unnamed column {column!r} contains data")
            normalized = normalized.drop(columns=column)

    if normalized["Origin"].isna().any() or not normalized["Origin"].eq("PIT").all():
        raise ValueError("Timezone normalization currently supports PIT departures only")

    binary_columns = ("Cancelled", "Diverted", "DepDel15", "ArrDel15", "DivReachedDest")
    for column in binary_columns:
        if column in normalized:
            values = pd.to_numeric(normalized[column], errors="raise")
            if not values.dropna().isin([0, 1]).all():
                raise ValueError(f"{column} must contain only 0, 1, or missing values")
            normalized[column] = values.astype("Int8")
    if normalized["Cancelled"].isna().any():
        raise ValueError("Cancelled must not be missing")
    operated = normalized["Cancelled"].eq(0)
    if normalized.loc[operated, "DepDel15"].isna().any():
        raise ValueError("Non-cancelled departures must have a DepDel15 label")

    integer_columns = (
        "Year", "Quarter", "Month", "DayofMonth", "DayOfWeek", "Flights",
        "DepartureDelayGroups", "ArrivalDelayGroups", "DistanceGroup", "DivAirportLandings",
        "retrospective_same_day_prior_cancellations",
    )
    for column in integer_columns:
        if column in normalized:
            normalized[column] = pd.to_numeric(normalized[column], errors="raise").astype("Int64")

    measurement_columns = (
        "DepDelay", "DepDelayMinutes", "ArrDelay", "ArrDelayMinutes",
        "TaxiOut", "TaxiIn", "CRSElapsedTime", "ActualElapsedTime", "AirTime", "Distance",
        "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
        "TotalAddGTime", "LongestAddGTime", "DivActualElapsedTime", "DivArrDelay", "DivDistance",
    )
    diversion_measurements = tuple(
        f"Div{number}{suffix}"
        for number in range(1, 6)
        for suffix in ("TotalGTime", "LongestGTime")
    )
    for column in measurement_columns + diversion_measurements:
        if column in normalized:
            normalized[column] = pd.to_numeric(normalized[column], errors="raise").astype("Float64")

    time_columns = (
        "CRSDepTime", "DepTime", "CRSArrTime", "ArrTime", "WheelsOff", "WheelsOn", "FirstDepTime",
    ) + tuple(f"Div{number}Wheels{event}" for number in range(1, 6) for event in ("On", "Off"))
    for column in time_columns:
        if column not in normalized:
            continue
        present = normalized[column].dropna()
        if not present.str.fullmatch(r"[0-9]{1,4}").all():
            raise ValueError(f"{column} must contain HHMM clock times")
        values = pd.to_numeric(present, errors="raise")
        valid = values.eq(2400) | (values.between(0, 2359) & values.mod(100).lt(60))
        if not valid.all():
            raise ValueError(f"Invalid HHMM value in {column}")
        normalized[column] = normalized[column].str.zfill(4)

    if normalized[["FlightDate", "CRSDepTime"]].isna().any().any():
        raise ValueError("FlightDate and CRSDepTime must not be missing")
    normalized["FlightDate"] = pd.to_datetime(
        normalized["FlightDate"], format="%Y-%m-%d", errors="raise"
    )
    schedules = [
        _pit_schedule_utc({"FlightDate": date.strftime("%Y-%m-%d"), "CRSDepTime": time})
        for date, time in zip(normalized["FlightDate"], normalized["CRSDepTime"])
    ]
    normalized["scheduled_departure_utc"] = pd.Series(
        schedules, index=normalized.index, dtype="datetime64[ns, UTC]"
    )
    normalized["prediction_cutoff_utc"] = normalized["scheduled_departure_utc"] - pd.Timedelta(hours=2)
    return normalized


def save_normalized_flight_month(
    departures: pd.DataFrame,
    cancellations: pd.DataFrame,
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
        frame.to_parquet(temporary, engine="pyarrow", compression="snappy", index=False)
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


def _pit_schedule_utc(flight: dict[str, str]) -> datetime:
    """Convert a PIT local schedule to UTC; reject ambiguous or nonexistent times."""
    hhmm = flight["CRSDepTime"].strip()
    if not hhmm.isdigit():
        raise ValueError(f"Invalid CRSDepTime: {hhmm!r}")
    value = int(hhmm)
    if value != 2400 and not (0 <= value < 2400 and value % 100 < 60):
        raise ValueError(f"Invalid CRSDepTime: {hhmm!r}")

    local = datetime.fromisoformat(flight["FlightDate"]).replace(hour=0, minute=0)
    local += timedelta(hours=value // 100, minutes=value % 100)
    pit_timezone = ZoneInfo("America/New_York")
    possible_times = set()
    for fold in (0, 1):
        utc = local.replace(tzinfo=pit_timezone, fold=fold).astimezone(timezone.utc)
        if utc.astimezone(pit_timezone).replace(tzinfo=None) == local:
            possible_times.add(utc)
    if len(possible_times) != 1:
        raise ValueError(f"Ambiguous or nonexistent PIT schedule: {local}")
    return possible_times.pop()


def add_retrospective_cancellation_feature(
    departures: pd.DataFrame,
    cancellations: pd.DataFrame,
) -> pd.DataFrame:
    """Count same-day cancellations scheduled strictly before each flight's T-2h.

    Final BTS cancellation status may have become known after T-2h. This is a
    retrospective proxy for exploration, not a verified prediction-time feature.
    Inputs are normalized frames returned by load_flight_month. Return a copy.
    """
    cancellation_schedules = defaultdict(list)
    for frame, expected_flag in ((departures, 0), (cancellations, 1)):
        if frame[["Origin", "Cancelled", "scheduled_departure_utc", "prediction_cutoff_utc"]].isna().any().any():
            raise ValueError("Feature inputs must have populated origin, status, and schedule timestamps")
        if not frame["Origin"].eq("PIT").all() or not frame["Cancelled"].eq(expected_flag).all():
            raise ValueError("Target and cancellation inputs must contain the correct PIT partition")

    for scheduled in cancellations["scheduled_departure_utc"]:
        local_date = scheduled.tz_convert("America/New_York").date()
        cancellation_schedules[local_date].append(scheduled)
    for schedules in cancellation_schedules.values():
        schedules.sort()

    counts = []
    for scheduled, cutoff in zip(departures["scheduled_departure_utc"], departures["prediction_cutoff_utc"]):
        local_date = scheduled.tz_convert("America/New_York").date()
        count = bisect_left(cancellation_schedules.get(local_date, []), cutoff)
        counts.append(count)
    result = departures.copy()
    result["retrospective_same_day_prior_cancellations"] = pd.Series(
        counts, index=result.index, dtype="Int64"
    )
    return result
