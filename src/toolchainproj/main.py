import argparse
from pathlib import Path

from .loadData import flight_months, load_flight_month
from .processData import save_normalized_flight_month
from .queryData import connect_flight_data, print_example_queries


def process_flight_period(
    start_year: int = 2023,
    end_year: int = 2025,
    month: int | None = None,
    raw_dir: Path = Path("data/flights"),
    processed_dir: Path = Path("data/flights/processed"),
) -> list[tuple[Path, Path]]:
    """Process each selected month and return its (departures, cancellations) paths.

    Frames stay local to each iteration; only output paths accumulate. Raw files
    are reused on rerun, while normalized files are rebuilt with current rules.
    A failed month stops the run, preserving previously completed monthly files.
    """
    months = flight_months(start_year, end_year, month)
    outputs = []
    for index, (year, selected_month) in enumerate(months, start=1):
        print(f"\n[{index:02d}/{len(months):02d}] Processing {year}-{selected_month:02d}")
        try:
            departures, cancellations = load_flight_month(year, selected_month, raw_dir)
            paths = save_normalized_flight_month(
                departures, cancellations, year, selected_month, processed_dir
            )
        except Exception as error:
            raise RuntimeError(f"Failed processing {year}-{selected_month:02d}: {error}") from error
        outputs.append(paths)
        del departures, cancellations
    print(f"\nCompleted {len(outputs)} month(s); wrote {2 * len(outputs)} Parquet files.")
    return outputs


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Process monthly BTS PIT flights (default: 2023–2025).")
    parser.add_argument("--start-year", type=int, default=2023)
    parser.add_argument("--end-year", type=int, default=2025)
    parser.add_argument("--month", type=int, help="Process one month; start/end year must match.")
    args = parser.parse_args(argv)
    try:
        flight_months(args.start_year, args.end_year, args.month)
    except ValueError as error:
        parser.error(str(error))

    outputs = process_flight_period(args.start_year, args.end_year, args.month)
    departures_paths = [paths[0] for paths in outputs]
    cancellations_paths = [paths[1] for paths in outputs]
    with connect_flight_data(departures_paths, cancellations_paths) as connection:
        print_example_queries(connection)
    print(
        "Cancellation summaries use final BTS status and are retrospective. "
        "The exploratory cancellation-feature function remains available in processData.py; "
        "its output is not included in the saved departures."
    )


if __name__ == "__main__":
    main()
