from pathlib import Path

import duckdb
import pandas as pd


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
    departures_path: Path,
    cancellations_path: Path,
) -> duckdb.DuckDBPyConnection:
    """Open an in-memory DuckDB connection with views over both Parquet files.

    Use as a context manager so the connection is closed after querying.
    """
    for path in (departures_path, cancellations_path):
        if not path.is_file():
            raise FileNotFoundError(f"Parquet file not found: {path}")

    connection = duckdb.connect(":memory:")
    try:
        connection.execute("SET TimeZone = 'UTC'")
        # Views refer to the Parquet files; they do not copy them into tables.
        connection.read_parquet(str(departures_path)).create_view("departures")
        connection.read_parquet(str(cancellations_path)).create_view("cancellations")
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


def main() -> None:
    """Query existing January 2025 files without rerunning acquisition or cleaning."""
    output_dir = Path("data/flights/processed")
    with connect_flight_data(
        output_dir / "pit_departures_2025_01.parquet",
        output_dir / "pit_cancellations_2025_01.parquet",
    ) as connection:
        print_example_queries(connection)


if __name__ == "__main__":
    main()
