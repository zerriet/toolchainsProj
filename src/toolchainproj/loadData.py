import csv
import shutil
import zipfile
from pathlib import Path
from urllib.request import urlretrieve

import pandas as pd

from .processData import normalize_flight_data


def download_flight_month(
    year: int,
    month: int,
    output_dir: Path = Path("data/flights"),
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

    if not csv_path.exists():
        if not destination.exists():
            # A partial download must not look like a complete ZIP.
            temporary = destination.with_suffix(".zip.part")
            print(f"Fetching {url}")
            urlretrieve(url, temporary)
            temporary.replace(destination)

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
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return normalized (non-cancelled PIT departures, cancellations) frames.

    Preserve the nationwide source CSV so cancellations and inbound legs remain
    available. Cancellation status, rather than label presence, defines the split.
    """
    csv_path = download_flight_month(year, month, output_dir)
    departures = []
    cancellations = []
    source_count = 0

    with csv_path.open(newline="", encoding="utf-8-sig") as file:
        flights = csv.DictReader(file)
        required = {"Origin", "Cancelled", "DepDel15", "FlightDate", "CRSDepTime"}
        missing = required - set(flights.fieldnames or [])
        if missing:
            raise ValueError(f"Missing required columns: {sorted(missing)}")

        for flight in flights:
            source_count += 1
            if flight["Origin"] != "PIT":
                continue

            cancelled = float(flight["Cancelled"])
            if cancelled == 1:
                cancellations.append(flight)
            elif cancelled == 0:
                label = flight["DepDel15"].strip()
                if not label or float(label) not in (0, 1):
                    raise ValueError(
                        f"Invalid DepDel15 for non-cancelled PIT flight at CSV line {flights.line_num}"
                    )
                departures.append(flight)
            else:
                raise ValueError(f"Invalid Cancelled flag at CSV line {flights.line_num}")

    print(f"Nationwide source rows: {source_count}")
    print(f"PIT source rows: {len(departures) + len(cancellations)}")
    print(f"Non-cancelled PIT departures: {len(departures)}")
    print(f"PIT cancellations retained separately: {len(cancellations)}")
    # Keep headers even when a partition has no rows, so its schema is preserved.
    departures_df = normalize_flight_data(pd.DataFrame(departures, columns=flights.fieldnames))
    cancellations_df = normalize_flight_data(pd.DataFrame(cancellations, columns=flights.fieldnames))
    return departures_df, cancellations_df
