"""Download the OurAirports runway inventory."""

import csv
from collections.abc import Iterator
from datetime import date
from functools import partial
from pathlib import Path

from src.utils.constants import RUNWAY_COLUMNS, RUNWAYS_PATH

from .core import DownloadJob, Downloader

RUNWAYS_URL = "https://davidmegginson.github.io/ourairports-data/runways.csv"


class RunwaysDownloader(Downloader):
    def jobs(self, start: date, end: date) -> Iterator[DownloadJob]:
        yield "OurAirports runways", partial(self._download_file, RUNWAYS_PATH, RUNWAYS_URL)

    def validate_download(self, path: Path) -> None:
        with path.open(newline="", encoding="utf-8-sig") as stream:
            columns = set(next(csv.reader(stream), []))
        if missing := set(RUNWAY_COLUMNS) - columns:
            raise ValueError(f"OurAirports CSV is missing columns: {sorted(missing)}")
