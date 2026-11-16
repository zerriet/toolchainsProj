"""Consistent failure behaviour for the pipeline scripts.

Expected failures (a missing input, a step run out of order, a data gap) raise
PipelineError with a message that says how to fix them; run() prints that one
line and exits with status 1. Anything else is a bug and keeps its full
traceback. Ctrl+C exits with status 130 and no traceback.
"""

import sys
from collections.abc import Callable
from pathlib import Path

from src.utils.constants import PROJECT_ROOT


class PipelineError(Exception):
    """An expected failure the user can fix, e.g. by running an earlier step."""


def relative(path: Path) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(PROJECT_ROOT)) if path.is_relative_to(PROJECT_ROOT) else str(path)


def require(path: Path, how: str) -> Path:
    """Return path if it exists; otherwise fail with the command that creates it."""
    if not Path(path).exists():
        raise PipelineError(f"missing {relative(path)}: {how}")
    return Path(path)


def run(main: Callable[[], int | None]) -> None:
    """Call a script's main() and turn expected failures into a clean exit."""
    try:
        code = main()
    except PipelineError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nstopped (Ctrl+C)", file=sys.stderr)
        sys.exit(130)
    sys.exit(code or 0)
