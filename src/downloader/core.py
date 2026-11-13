"""Shared download scheduling, HTTP retries, and resumable transfers."""

import http.client
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, date
from email.utils import parsedate_to_datetime
from pathlib import Path
from random import uniform
from threading import Lock

from tqdm import tqdm

DownloadJob = tuple[str, Callable[[], str]]

CHROME_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def months_by_year(start: date, end: date) -> Iterator[tuple[int, range]]:
    """Yield the selected months for each year, including both endpoints."""
    for year in range(start.year, end.year + 1):
        first = start.month if year == start.year else 1
        last = end.month if year == end.year else 12
        yield year, range(first, last + 1)


def copy_response(response, output, filename: str, total: int | None, offset: int = 0) -> None:
    received = 0
    with tqdm(
        desc=filename, total=total, initial=offset, unit="B",
        unit_scale=True, unit_divisor=1024, leave=False, disable=None,
    ) as progress:
        while chunk := response.read1(1 << 20):
            output.write(chunk)
            received += len(chunk)
            progress.update(len(chunk))
    if total is not None and offset + received != total:
        raise OSError(f"Incomplete transfer ({offset + received} of {total} bytes)")


def rate_limit_delay(retry_after: str, attempt: int) -> float:
    retry_after = retry_after.strip()
    if retry_after.isascii() and retry_after.isdecimal():
        return float(retry_after)
    if retry_after:
        try:
            retry_at = parsedate_to_datetime(retry_after)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
            return max(0.0, retry_at.timestamp() - time.time())
        except (ValueError, OverflowError):
            pass
    return 3 * 2**attempt


class Downloader(ABC):
    """Plan and run download jobs with a source-specific format and schedule."""

    def __init__(self, *, workers: int = 1, min_request_interval: float = 0.0):
        if workers < 1:
            raise ValueError("workers must be positive")
        self._workers = workers
        self._min_request_interval = min_request_interval
        self._retry_at: dict[str, float] = {}
        self._next_request_at = 0.0
        self._request_lock = Lock()

    @abstractmethod
    def jobs(self, start: date, end: date) -> Iterator[DownloadJob]:
        """Yield a label and callable for each download job."""

    @abstractmethod
    def validate_download(self, path: Path) -> None:
        """Raise ValueError if the downloaded source has an unexpected format."""

    def run(self, start: date, end: date) -> bool:
        """Run all jobs and return whether every job succeeded."""
        jobs = self.jobs(start, end)
        succeeded = True
        if self._workers == 1:
            for job in jobs:
                succeeded = self._run_job(job) and succeeded
            return succeeded

        with ThreadPoolExecutor(max_workers=self._workers) as executor:
            pending = [executor.submit(self._run_job, job) for job in jobs]
            try:
                for future in as_completed(pending):
                    succeeded = future.result() and succeeded
            except KeyboardInterrupt:
                executor.shutdown(cancel_futures=True)
                raise
        return succeeded

    @staticmethod
    def _run_job(job: DownloadJob) -> bool:
        label, action = job
        try:
            status = action()
        except (OSError, ValueError, http.client.HTTPException) as error:
            tqdm.write(f"Failed {label}: {error}", file=sys.stderr)
            return False
        tqdm.write(f"{label}: {status}", file=sys.stderr)
        return True

    def _wait_for_host(self, host: str) -> None:
        while True:
            with self._request_lock:
                now = time.monotonic()
                retry_delay = self._retry_at.get(host, 0.0) - now
                remaining = max(retry_delay, self._next_request_at - now)
                if remaining <= 0:
                    self._next_request_at = now + self._min_request_interval
                    return
            jitter = uniform(0, 1) if retry_delay > 0 else 0
            time.sleep(remaining + jitter)

    def _transfer(self, url: str, part: Path, tag_path: Path) -> None:
        headers = {"User-Agent": CHROME_USER_AGENT, "Accept-Encoding": "identity"}
        offset = part.stat().st_size if part.exists() else 0
        tag = tag_path.read_text() if offset and tag_path.exists() else ""
        if tag:
            headers.update({"Range": f"bytes={offset}-", "If-Range": tag})

        request = urllib.request.Request(url, headers=headers)
        self._wait_for_host(urllib.parse.urlsplit(url).netloc)
        with urllib.request.urlopen(request, timeout=120) as response:
            if response.status == 206 and tag:
                content_range = re.fullmatch(
                    r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", "")
                )
                if content_range and response.headers.get("ETag", tag) == tag:
                    start, end, total = map(int, content_range.groups())
                    if start == offset and start <= end == total - 1:
                        with part.open("ab") as output:
                            copy_response(response, output, part.stem, total, offset)
                        return
                tag_path.unlink(missing_ok=True)
                raise OSError("Server returned an unexpected byte range")

            if response.status != 200:
                raise OSError(f"Unexpected HTTP status {response.status}")

            with part.open("wb") as output:
                tag_path.unlink(missing_ok=True)
                etag = response.headers.get("ETag", "")
                if etag.startswith('"') and etag.endswith('"'):
                    tag_path.write_text(etag)
                copy_response(response, output, part.stem, response.length)

    def _download_file(self, dest: Path, url: str) -> str:
        if dest.is_file():
            try:
                self.validate_download(dest)
            except ValueError:
                # Keep the previous file until a replacement passes validation.
                pass
            else:
                return "Skipped existing"
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(dest.suffix + ".part")
        tag_path = part.with_suffix(".part.etag")
        host = urllib.parse.urlsplit(url).netloc
        for attempt in range(3):
            try:
                self._transfer(url, part, tag_path)
            except urllib.error.HTTPError as error:
                if error.code == 429:
                    retry_after = error.headers.get("Retry-After", "") if error.headers else ""
                    delay = rate_limit_delay(retry_after, attempt)
                    with self._request_lock:
                        retry_at = time.monotonic() + delay
                        self._retry_at[host] = max(self._retry_at.get(host, 0.0), retry_at)
                    tqdm.write(f"HTTP 429 from {host}. Pausing requests for {delay:.0f}s.", file=sys.stderr)
                    if attempt == 2:
                        raise
                    continue
                if error.code == 416 and tag_path.exists():
                    tag_path.unlink()
                elif not 500 <= error.code <= 599:
                    raise
                if attempt == 2:
                    raise
            except (OSError, http.client.HTTPException):
                if attempt == 2:
                    raise
            else:
                try:
                    self.validate_download(part)
                except ValueError:
                    part.unlink()
                    tag_path.unlink(missing_ok=True)
                    raise
                part.replace(dest)
                tag_path.unlink(missing_ok=True)
                return "Downloaded"
            time.sleep(2 ** attempt)
