import hashlib
import shutil
import zipfile
from pathlib import Path
from urllib.request import urlretrieve

import polars as pl

from .processData import normalize_flight_data


def flight_months(
    start_year: int = 2023,
    end_year: int = 2025,
    month: int | None = None,
) -> list[tuple[int, int]]:
    """List an inclusive year range, or one month within a single year."""
    if not 1 <= start_year <= end_year <= 9999:
        raise ValueError("years must satisfy 1 <= start_year <= end_year <= 9999")
    if month is not None:
        if not 1 <= month <= 12:
            raise ValueError("month must be between 1 and 12")
        if start_year != end_year:
            raise ValueError("select a single year when specifying month")
        return [(start_year, month)]
    return [(year, month) for year in range(start_year, end_year + 1) for month in range(1, 13)]


def download_flight_month(
    year: int,
    month: int,
    output_dir: Path = Path("data/flights"),
    *,
    expected_sha256: str | None = None,
) -> Path:
    """Download and extract one BTS month, returning the local CSV path."""
    if not 1 <= month <= 12:
        raise ValueError("month must be between 1 and 12")

    filename = (
        "On_Time_Reporting_Carrier_On_Time_Performance_"
        f"1987_present_{year}_{month}.zip"
    )
    url = f"https://www.transtats.bts.gov/PREZIP/{filename}"

    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / filename
    csv_path = destination.with_suffix(".csv")

    if not csv_path.exists() or expected_sha256 is not None:
        if not destination.exists():
            # A partial download must not look like a complete ZIP.
            temporary = destination.with_suffix(".zip.part")
            print(f"Fetching {url}")
            urlretrieve(url, temporary)
            temporary.replace(destination)

        if expected_sha256 is not None:
            with destination.open("rb") as source:
                actual = hashlib.file_digest(source, "sha256").hexdigest()
            if actual != expected_sha256:
                raise ValueError(f"SHA256 mismatch for {destination.name}: {actual}")

        # Verified mode re-extracts: an old CSV must not bypass ZIP verification.
        with zipfile.ZipFile(destination) as archive:
            # Read the actual member name; BTS CSV names can differ from ZIP names.
            csv_members = [
                name for name in archive.namelist()
                if name.lower().endswith(".csv")
            ]
            if len(csv_members) != 1:
                raise ValueError(
                    f"Expected one CSV in {destination.name}, found {len(csv_members)}"
                )

            print(f"Extracting {csv_members[0]}")
            temporary_csv = csv_path.with_suffix(".csv.part")
            with archive.open(csv_members[0]) as source, temporary_csv.open("wb") as target:
                shutil.copyfileobj(source, target)
            temporary_csv.replace(csv_path)

    print(f"Using {csv_path}")
    return csv_path


def load_flight_month(
    year: int,
    month: int,
    output_dir: Path = Path("data/flights"),
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Return normalized (non-cancelled PIT departures, cancellations) frames.

    Preserve the nationwide source CSV so cancellations and inbound legs remain
    available. Cancellation status, rather than label presence, defines the split.
    """
    csv_path = download_flight_month(year, month, output_dir)
    # Disable inference: flight numbers, identifiers, and HHMM are not quantities.
    flights = pl.scan_csv(csv_path, infer_schema=False)
    required = {"Origin", "Cancelled", "DepDel15", "FlightDate", "CRSDepTime"}
    missing = required - set(flights.collect_schema().names())
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    # This separate scalar scan audits nationwide rows without collecting them.
    source_count = flights.select(pl.len()).collect(engine="streaming").item()
    pit = flights.filter(pl.col("Origin").str.strip_chars() == "PIT").collect(engine="streaming")
    normalized = normalize_flight_data(pit)
    # Do not publish a cached/wrongly named source under another month's filename.
    outside_month = normalized.filter(
        (pl.col("FlightDate").dt.year() != year)
        | (pl.col("FlightDate").dt.month() != month)
    )
    if outside_month.height:
        raise ValueError(f"PIT FlightDate values outside requested month {year}-{month:02d} in {csv_path}")
    departures = normalized.filter(pl.col("Cancelled") == 0)
    cancellations = normalized.filter(pl.col("Cancelled") == 1)
    print(f"Nationwide source rows: {source_count}")
    print(f"PIT source rows: {len(departures) + len(cancellations)}")
    print(f"Non-cancelled PIT departures: {len(departures)}")
    print(f"PIT cancellations retained separately: {len(cancellations)}")
    # Filtering typed frames preserves the schema even when a partition is empty.
    return departures, cancellations
