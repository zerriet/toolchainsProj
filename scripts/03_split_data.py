"""Split processed flight data chronologically for departure-delay modeling."""

import argparse
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dataset import FlightDelayDataset
from src.utils.constants import DEFAULT_RATIOS, PROCESSED_DATA_PATH, SPLIT_DATA_PATH


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DATA_PATH)
    parser.add_argument("--split-dir", type=Path, default=SPLIT_DATA_PATH)
    parser.add_argument(
        "--ratios", type=float, nargs=3, metavar=("TRAIN", "VAL", "TEST"),
        default=DEFAULT_RATIOS, help="Row fractions (default 0.8 0.1 0.1)",
    )
    args = parser.parse_args(argv)

    try:
        counts = FlightDelayDataset.split_processed(
            processed_dir=args.processed_dir, split_dir=args.split_dir, ratios=tuple(args.ratios)
        )
    except (FileNotFoundError, ValueError) as error:
        parser.error(str(error))
    for split, count in counts.items():
        print(f"Saved {count:,} rows to {args.split_dir / f'{split}.parquet'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
