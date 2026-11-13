"""Monthly partition boundaries and paths."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, UTC
from pathlib import Path

from src.utils.constants import FILTERED_DATA_PATH, PROCESSED_DATA_PATH

MONTH_OVERLAP = timedelta(days=1.0)


@dataclass(frozen=True)
class Month:
    start: date

    @property
    def end(self) -> date:
        year, month = divmod(self.start.year * 12 + self.start.month, 12)
        return date(year, month + 1, 1)

    @property
    def label(self) -> str:
        return self.start.strftime("%Y-%m")

    def utc_bounds(self, overlap: timedelta = timedelta(0)) -> tuple[datetime, datetime]:
        return (
            datetime.combine(self.start, datetime.min.time(), UTC) - overlap,
            datetime.combine(self.end, datetime.min.time(), UTC) + overlap,
        )

    def filtered_path(self, dataset: str) -> Path:
        return FILTERED_DATA_PATH / dataset / f"{dataset}-{self.label}.parquet"

    def features_path(self) -> Path:
        return PROCESSED_DATA_PATH / f"features-{self.label}.parquet"
