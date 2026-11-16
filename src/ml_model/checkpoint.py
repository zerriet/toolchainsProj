"""Append-only record of finished jobs, so a long run can resume after a stop.

Each line is one finished job: its key, the identity of the feature table it
was computed from, and its result rows. Records computed from a different
table are ignored, so changing the data never mixes old and new scores.
"""

import hashlib
import json
from pathlib import Path
from threading import Lock


def file_identity(path: Path) -> str:
    """A short content hash, so a rebuilt table is never confused with the old one."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()[:16]


class Checkpoint:
    def __init__(self, path: Path, data_id: str) -> None:
        self.path = Path(path)
        self.data_id = data_id
        self._lock = Lock()
        self._done: dict[str, list[dict]] = {}
        if self.path.is_file():
            text = self.path.read_text()
            if text and not text.endswith("\n"):
                # Close a line cut off by an interrupted write before appending.
                with self.path.open("a") as stream:
                    stream.write("\n")
            for line in text.splitlines():
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue  # a line cut off by an interrupted write
                if record.get("data") == self.data_id:
                    self._done[record["key"]] = record["rows"]

    def done(self, key: str) -> bool:
        return key in self._done

    def rows(self, key: str) -> list[dict]:
        return self._done[key]

    def save(self, key: str, rows: list[dict]) -> None:
        """Record a finished job. Safe to call from several threads."""
        line = json.dumps({"key": key, "data": self.data_id, "rows": rows}) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as stream:
                stream.write(line)
            self._done[key] = rows

    def __len__(self) -> int:
        return len(self._done)
