import argparse
from pathlib import Path

import duckdb
import pandas as pd

from .loadData import flight_months


EXAMPLE_QUERIES = {
    "Partition checks": """
        SELECT
            'departures' AS partition,
            COUNT(*) AS rows,
            COUNT(*) FILTER (WHERE Cancelled = 1) AS cancelled_rows,
            COUNT(*) FILTER (WHERE DepDel15 IS NULL) AS missing_labels
        FROM departures
        UNION ALL
        SELECT
            'cancellations' AS partition,
            COUNT(*) AS rows,
            COUNT(*) FILTER (WHERE Cancelled = 1) AS cancelled_rows,
            COUNT(*) FILTER (WHERE DepDel15 IS NULL) AS missing_labels
        FROM cancellations
    """,
    "Daily retrospective summary": """
        WITH departure_counts AS (
            SELECT
                FlightDate,
                COUNT(*) AS departures,
                CAST(SUM(DepDel15) AS BIGINT) AS delayed_departures
            FROM departures
            GROUP BY FlightDate
        ), cancellation_counts AS (
            SELECT FlightDate, COUNT(*) AS cancellations
            FROM cancellations
            GROUP BY FlightDate
        )
        SELECT
            COALESCE(d.FlightDate, c.FlightDate) AS flight_date,
            COALESCE(d.departures, 0) AS departures,
            COALESCE(d.delayed_departures, 0) AS delayed_departures,
            ROUND(100.0 * d.delayed_departures / NULLIF(d.departures, 0), 2)
                AS departure_delay_percent,
            COALESCE(c.cancellations, 0) AS cancellations
        FROM departure_counts AS d
        FULL OUTER JOIN cancellation_counts AS c ON d.FlightDate = c.FlightDate
        ORDER BY flight_date
    """,
    "Cancelled flights with populated labels": """
        SELECT
            FlightDate,
            Reporting_Airline,
            Flight_Number_Reporting_Airline,
            Dest,
            Cancelled,
            DepTime,
            DepDelay,
            DepDel15
        FROM cancellations
        WHERE DepDel15 IS NOT NULL
        ORDER BY FlightDate, Reporting_Airline, Flight_Number_Reporting_Airline
    """,
}


def connect_flight_data(
    departures_path: Path | list[Path],
    cancellations_path: Path | list[Path],
) -> duckdb.DuckDBPyConnection:
    """Open views over one monthly pair or explicit lists of monthly Parquet files.

    Use as a context manager so the connection is closed after querying.
    """
    departures_paths = [departures_path] if isinstance(departures_path, Path) else departures_path
    cancellations_paths = [cancellations_path] if isinstance(cancellations_path, Path) else cancellations_path
    if not departures_paths or len(departures_paths) != len(cancellations_paths):
        raise ValueError("Provide the same nonzero number of departure and cancellation files")
    for paths in (departures_paths, cancellations_paths):
        if len(set(paths)) != len(paths):
            raise ValueError("Duplicate Parquet paths would double-count flight records")
    for path in departures_paths + cancellations_paths:
        if not path.is_file():
            raise FileNotFoundError(f"Parquet file not found: {path}")

    connection = duckdb.connect(":memory:")
    try:
        connection.execute("SET TimeZone = 'UTC'")
        # Views refer to the Parquet files; they do not copy them into tables.
        connection.read_parquet([str(path) for path in departures_paths]).create_view("departures")
        connection.read_parquet([str(path) for path in cancellations_paths]).create_view("cancellations")
    except Exception:
        connection.close()
        raise
    return connection


def run_example_queries(connection: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    """Return query results as pandas DataFrames for inspection or further work."""
    return {
        name: connection.execute(sql).fetchdf()
        for name, sql in EXAMPLE_QUERIES.items()
    }


def print_example_queries(connection: duckdb.DuckDBPyConnection) -> None:
    for name, result in run_example_queries(connection).items():
        print(f"\n{name} ({len(result)} result rows; showing up to 10):")
        print(result.head(10).to_string(index=False))


def connect_flight_period(
    start_year: int = 2023,
    end_year: int = 2025,
    month: int | None = None,
    output_dir: Path = Path("data/flights/processed"),
) -> duckdb.DuckDBPyConnection:
    """Query an exact period; require every selected monthly pair to exist."""
    months = flight_months(start_year, end_year, month)
    departures = [output_dir / f"pit_departures_{year}_{m:02d}.parquet" for year, m in months]
    cancellations = [output_dir / f"pit_cancellations_{year}_{m:02d}.parquet" for year, m in months]
    return connect_flight_data(departures, cancellations)


def main(argv: list[str] | None = None) -> None:
    """Query an existing period without downloading or normalizing source files."""
    parser = argparse.ArgumentParser(description="Query PIT Parquet files (default: 2023–2025).")
    parser.add_argument("--start-year", type=int, default=2023)
    parser.add_argument("--end-year", type=int, default=2025)
    parser.add_argument("--month", type=int, help="Query one month; start/end year must match.")
    args = parser.parse_args(argv)
    try:
        flight_months(args.start_year, args.end_year, args.month)
    except ValueError as error:
        parser.error(str(error))
    with connect_flight_period(args.start_year, args.end_year, args.month) as connection:
        print_example_queries(connection)


if __name__ == "__main__":
    main()
