"""Monthly BTS flight archive downloads and Parquet conversion."""

import csv
import io
import zipfile
from collections.abc import Iterator
from datetime import date
from functools import partial
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as arrow_csv
import pyarrow.parquet as pq

from src.utils.constants import PROJECT_ROOT, RAW_DATA_PATH

from .core import DownloadJob, Downloader, months_by_year

BTS_URL = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
)

BTS_TEXT_FIELDS = {
    "Reporting_Airline", "IATA_CODE_Reporting_Airline", "Tail_Number",
    "Flight_Number_Reporting_Airline", "Origin", "OriginCityName", "OriginState",
    "OriginStateFips", "OriginStateName", "Dest", "DestCityName", "DestState",
    "DestStateFips", "DestStateName", "CRSDepTime", "DepTime", "DepTimeBlk",
    "WheelsOff", "WheelsOn", "CRSArrTime", "ArrTime", "ArrTimeBlk",
    "CancellationCode", "FirstDepTime",
} | {
    f"Div{index}{field}"
    for index in range(1, 6)
    for field in ("Airport", "WheelsOn", "WheelsOff", "TailNum")
}


def convert_bts(archive_path: Path, parquet_path: Path) -> None:
    """Stream the nationwide CSV to Parquet with stable types across batches."""
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    part = parquet_path.with_suffix(".parquet.part")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            members = [name for name in archive.namelist() if name.lower().endswith(".csv")]
            if len(members) != 1:
                raise ValueError(f"Expected one CSV in {archive_path.name}, found {len(members)}")
            with archive.open(members[0]) as source:
                with io.TextIOWrapper(source, encoding="utf-8-sig", newline="") as header:
                    columns = [name for name in next(csv.reader(header), []) if name]
            if "FlightDate" not in columns:
                raise ValueError(f"BTS CSV in {archive_path.name} is missing FlightDate")
            # BTS ends its header with an empty field. Keep every named column.
            column_types = {name: pa.float64() for name in columns}
            column_types.update({name: pa.string() for name in BTS_TEXT_FIELDS.intersection(columns)})
            column_types["FlightDate"] = pa.date32()
            options = arrow_csv.ConvertOptions(
                include_columns=columns, column_types=column_types, strings_can_be_null=True,
            )
            with archive.open(members[0]) as source:
                reader = arrow_csv.open_csv(source, convert_options=options)
                with pq.ParquetWriter(part, reader.schema, compression="zstd") as writer:
                    for batch in reader:
                        writer.write_batch(batch)
        part.replace(parquet_path)
    finally:
        part.unlink(missing_ok=True)


class BTSDownloader(Downloader):
    def __init__(self, *, workers: int = 6):
        super().__init__(workers=workers)

    def jobs(self, start: date, end: date) -> Iterator[DownloadJob]:
        for year, months in months_by_year(start, end):
            for month in months:
                dest = RAW_DATA_PATH / "bts" / f"bts_{year}_{month:02d}.parquet"
                url = BTS_URL.format(year=year, month=month)
                yield str(dest.relative_to(PROJECT_ROOT)), partial(self._download_month, dest, url)

    def validate_download(self, path: Path) -> None:
        try:
            with zipfile.ZipFile(path) as archive:
                if any(name.lower().endswith(".csv") for name in archive.namelist()):
                    return
        except zipfile.BadZipFile as error:
            raise ValueError(f"Invalid BTS ZIP archive: {error}") from error
        raise ValueError("BTS archive contains no CSV")

    def _download_month(self, dest: Path, url: str) -> str:
        archive = dest.parent / ".downloads" / dest.with_suffix(".zip").name
        if dest.is_file():
            archive.unlink(missing_ok=True)
            return "Skipped existing"
        self._download_file(archive, url)
        try:
            convert_bts(archive, dest)
        except zipfile.BadZipFile as error:
            raise ValueError(f"Invalid BTS ZIP archive: {error}") from error
        archive.unlink()
        return "Saved"
