"""Download routine and special ASOS reports by station and year."""

import csv
import sys
import urllib.parse
from collections import defaultdict
from collections.abc import Iterator, Sequence
from datetime import date, datetime, time
from functools import partial
from hashlib import blake2s
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as arrow_csv
import pyarrow.parquet as pq
from tqdm import tqdm

from src.utils.constants import ASOS_DATA_PATH, ASOS_FIELDS
from src.utils.station_codes import US_STATION_CODES

from .core import DownloadJob, Downloader, months_by_year

ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
ASOS_MIN_REQUEST_INTERVAL = 3.0
ASOS_REPORT_TYPES = ("3", "4")  # Routine and special reports
ASOS_REPORT_TYPES_KEY = b"asos.report_types"
ASOS_COVERED_MONTHS = b"asos.covered_months"
ASOS_FIELDS_KEY = b"asos.fields"
ASOS_TEXT_FIELDS = {"station", "wxcodes", "p01i", "skyc1", "skyc2", "skyc3", "skyc4"}


def weather_url(station: str, start: date, end: date) -> str:
    params = [
        ("station", station),
        *[("data", field) for field in ASOS_FIELDS],
        ("year1", start.year), ("month1", start.month), ("day1", start.day),
        ("year2", end.year), ("month2", end.month), ("day2", end.day),
        ("tz", "Etc/UTC"), ("format", "onlycomma"), ("latlon", "no"),
        ("missing", "M"), ("trace", "T"), ("direct", "no"),
        *[("report_type", report_type) for report_type in ASOS_REPORT_TYPES],
    ]
    return f"{ASOS_URL}?{urllib.parse.urlencode(params)}"


def covered_months(path: Path) -> set[int]:
    if not path.is_file():
        return set()
    metadata = pq.read_metadata(path).metadata or {}
    report_types = ",".join(ASOS_REPORT_TYPES).encode()
    if metadata.get(ASOS_REPORT_TYPES_KEY) != report_types or ASOS_COVERED_MONTHS not in metadata:
        raise ValueError(f"Unsupported ASOS file at {path}. Move it aside before downloading.")
    if metadata.get(ASOS_FIELDS_KEY) != ",".join(ASOS_FIELDS).encode():
        # Saved before the field list changed: refetch the whole year rather
        # than mixing reports with different columns.
        return set()
    return {int(month) for month in metadata[ASOS_COVERED_MONTHS].split(b",")}


def read_weather(
    source: Path, station: str, start: date, end: date, missing_months: dict[int, set[int]],
) -> dict[int, pa.Table]:
    """Group reports from uncached months by UTC calendar year."""
    columns = ["station", "valid", *ASOS_FIELDS]
    types = {
        name: pa.string() if name in ASOS_TEXT_FIELDS else pa.float64()
        for name in columns
    }
    types["valid"] = pa.timestamp("ms")
    options = arrow_csv.ConvertOptions(
        include_columns=columns, column_types=types, strings_can_be_null=True,
        null_values=["", "M"], timestamp_parsers=["%Y-%m-%d %H:%M"],
    )
    start_time = datetime.combine(start, time.min)
    end_time = datetime.combine(end, time.min)
    batches = defaultdict(list)
    months_by_request_year = {
        year: pa.array(sorted(months), type=pa.int64())
        for year, months in missing_months.items()
    }
    with tqdm(desc=f"Converting {station} ASOS reports", unit=" rows", unit_scale=True,
              leave=False, disable=None) as progress:
        with arrow_csv.open_csv(source, convert_options=options) as reader:
            for batch in reader:
                timestamps = batch.column("valid")
                bounds = pc.min_max(timestamps).as_py()
                if timestamps.null_count or bounds["min"] < start_time or bounds["max"] >= end_time:
                    raise ValueError("IEM returned missing timestamps or timestamps outside the requested months")
                if pc.unique(batch.column("station")).to_pylist() != [station]:
                    raise ValueError(f"IEM returned records outside the requested station {station}")
                table = pa.Table.from_batches([batch])
                table = table.set_column(1, "valid", pc.assume_timezone(timestamps, "UTC"))
                years = pc.year(timestamps)
                months = pc.month(timestamps)
                for year in pc.unique(years).to_pylist():
                    if year not in months_by_request_year:
                        continue
                    wanted = pc.and_(
                        pc.equal(years, year),
                        pc.is_in(months, value_set=months_by_request_year[year]),
                    )
                    rows = table.filter(wanted)
                    if rows.num_rows:
                        batches[year].append(rows)
                progress.update(batch.num_rows)
    return {year: pa.concat_tables(parts) for year, parts in batches.items()}


def save_weather(path: Path, reports: pa.Table, months: set[int]) -> None:
    """Save all reports in chronological order."""
    reports = reports.sort_by("valid")
    metadata = {
        ASOS_COVERED_MONTHS: ",".join(map(str, sorted(months))).encode(),
        ASOS_REPORT_TYPES_KEY: ",".join(ASOS_REPORT_TYPES).encode(),
        ASOS_FIELDS_KEY: ",".join(ASOS_FIELDS).encode(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory) / path.name
        pq.write_table(reports.replace_schema_metadata(metadata), staged, compression="zstd")
        staged.replace(path)


class ASOSDownloader(Downloader):
    def __init__(self, stations: Sequence[str] | None = None, workers: int = 6):
        super().__init__(min_request_interval=ASOS_MIN_REQUEST_INTERVAL, workers=workers)
        self._stations = tuple[str, ...](US_STATION_CODES if stations is None else stations)

    def jobs(self, start: date, end: date) -> Iterator[DownloadJob]:
        for station in self._stations:
            label = f"ASOS {station} {start:%Y-%m} to {end:%Y-%m}"
            yield label, partial(self._download_station, station, start, end)

    def validate_download(self, path: Path) -> None:
        with path.open(newline="", encoding="utf-8-sig") as stream:
            columns = set(next(csv.reader(stream), []))
        if not {"station", "valid", *ASOS_FIELDS} <= columns:
            raise ValueError("IEM returned an unexpected CSV header")

    def _download_station(self, station: str, start: date, end: date) -> str:
        requested = {year: set(months) for year, months in months_by_year(start, end)}
        paths = {
            year: ASOS_DATA_PATH / station / f"{station.lower()}_{year}.parquet"
            for year in requested
        }
        existing = {year: covered_months(path) for year, path in paths.items()}
        missing = {
            year: months - existing[year]
            for year, months in requested.items()
            if not months <= existing[year]
        }
        if not missing:
            return "Skipped existing"

        stop = date(end.year + 1, 1, 1) if end.month == 12 else date(end.year, end.month + 1, 1)
        url = weather_url(station, start, stop)
        request_id = blake2s(url.encode(), digest_size=12).hexdigest()
        source = ASOS_DATA_PATH / ".downloads" / f"asos_{station}_{request_id}.csv"
        label = f"ASOS {station} {start:%Y-%m} to {end:%Y-%m}"
        with tqdm(total=2, unit="step", leave=False, disable=None) as progress:
            message = f"{label}: requesting data (IEM may take time to respond)"
            progress.set_description_str(message)
            if progress.disable:
                tqdm.write(message, file=sys.stderr)
            self._download_file(source, url)
            message = f"{label}: converting to Parquet"
            progress.set_description_str(message)
            if progress.disable:
                tqdm.write(message, file=sys.stderr)
            progress.update()
            fresh = read_weather(source, station, start, stop, missing)
            for year, reports in fresh.items():
                path = paths[year]
                if existing[year]:
                    reports = pa.concat_tables([pq.read_table(path, columns=reports.column_names), reports])
                save_weather(path, reports, existing[year] | requested[year])
            progress.update()
        source.unlink()
        status = f"Saved {len(fresh)} yearly files"
        if empty_years := sorted(missing.keys() - fresh.keys()):
            status += ". No ASOS reports for the requested missing months in "
            status += ", ".join(map(str, empty_years))
        return status
