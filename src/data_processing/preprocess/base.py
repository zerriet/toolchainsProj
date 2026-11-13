"""Shared preprocessing and persistence."""

from abc import ABC, abstractmethod
from pathlib import Path
from tempfile import TemporaryDirectory

import polars as pl

from src.utils.constants import FILTERED_DATA_PATH
from src.utils.station_codes import US_STATION_CODES

STATION_TO_AIRPORT = {station: airport for station, (airport, _) in US_STATION_CODES.items()}
ALLOWED_AIRPORTS = sorted(set(STATION_TO_AIRPORT.values()))


class Preprocessor(ABC):
    """Transform a validated dataset and publish its filtered Parquet file."""

    filename: str

    @abstractmethod
    def transform(self, frame: pl.DataFrame) -> pl.LazyFrame:
        """Build the lazy plan for the dataset."""

    def run(self, frame: pl.DataFrame, *, output_path: Path | None = None) -> pl.DataFrame:
        return self.save(self.transform(frame).collect(), output_path=output_path)

    def save(self, result: pl.DataFrame, *, output_path: Path | None = None) -> pl.DataFrame:
        path = output_path if output_path is not None else FILTERED_DATA_PATH / self.filename
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as directory:
            staged = Path(directory) / path.name
            result.write_parquet(staged)
            staged.replace(path)
        return result
