import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import pandas as pd
import polars as pl

from flightdelaypredictor.processData import normalize_flight_data, save_normalized_flight_month
from flightdelaypredictor.queryData import connect_flight_data, run_example_queries


def flight(date, label, cancelled="0"):
    return {
        "FlightDate": date,
        "CRSDepTime": "1000",
        "Origin": "PIT",
        "Dest": "CLT",
        "Reporting_Airline": "AA",
        "Flight_Number_Reporting_Airline": "0007",
        "Cancelled": cancelled,
        "DepTime": "",
        "DepDelay": "",
        "DepDel15": label,
    }


class DuckDBQueryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # A quoted filename must work without being interpolated into SQL.
        self.output_dir = Path(temporary.name) / "month's data"
        self.departures = normalize_flight_data(pl.DataFrame([
            flight("2025-01-05", "0"),
            flight("2025-01-05", "1"),
            flight("2025-01-05", "1"),
            flight("2025-01-06", "1"),
        ]))
        self.cancellations = normalize_flight_data(pl.DataFrame([
            flight("2025-01-05", "", "1"),
            flight("2025-01-05", "0", "1"),
            flight("2025-01-05", "1", "1"),
            flight("2025-01-07", "", "1"),
        ]))

    def save(self, cancellations):
        with redirect_stdout(io.StringIO()):
            return save_normalized_flight_month(
                self.departures, cancellations, 2025, 1, self.output_dir
            )

    def test_partition_daily_aggregates_and_labelled_cancellations(self):
        paths = self.save(self.cancellations)
        original_bytes = [path.read_bytes() for path in paths]
        with connect_flight_data(*paths) as connection:
            results = run_example_queries(connection)
            self.assertEqual(
                connection.execute("SELECT Flight_Number_Reporting_Airline FROM departures LIMIT 1").fetchone()[0],
                "0007",
            )
            self.assertEqual(
                connection.execute("SELECT scheduled_departure_utc FROM departures LIMIT 1").fetchone()[0].isoformat(),
                "2025-01-05T15:00:00+00:00",
            )

        counts = results["Partition checks"].set_index("partition")
        self.assertEqual(counts.loc["departures", "rows"], 4)
        self.assertEqual(counts.loc["departures", "cancelled_rows"], 0)
        self.assertEqual(counts.loc["cancellations", "rows"], 4)
        self.assertEqual(counts.loc["cancellations", "missing_labels"], 2)

        daily = results["Daily retrospective summary"].set_index("flight_date")
        day5 = daily.loc[pd.Timestamp("2025-01-05")]
        self.assertEqual(day5["departures"], 3)
        self.assertEqual(day5["delayed_departures"], 2)
        self.assertEqual(day5["cancellations"], 3)
        self.assertAlmostEqual(day5["departure_delay_percent"], 66.67)
        self.assertEqual(daily.loc[pd.Timestamp("2025-01-06"), "cancellations"], 0)
        self.assertEqual(daily.loc[pd.Timestamp("2025-01-07"), "departures"], 0)
        self.assertTrue(pd.isna(daily.loc[pd.Timestamp("2025-01-07"), "departure_delay_percent"]))
        self.assertEqual(results["Cancelled flights with populated labels"]["DepDel15"].tolist(), [0, 1])
        self.assertEqual([path.read_bytes() for path in paths], original_bytes)

    def test_empty_cancellation_partition_is_queryable(self):
        paths = self.save(self.cancellations.head(0))
        with connect_flight_data(*paths) as connection:
            results = run_example_queries(connection)
        counts = results["Partition checks"].set_index("partition")
        self.assertEqual(counts.loc["cancellations", "rows"], 0)
        self.assertTrue(results["Cancelled flights with populated labels"].empty)
        self.assertTrue(results["Daily retrospective summary"]["cancellations"].eq(0).all())

    def test_missing_parquet_reports_the_path(self):
        missing = self.output_dir / "missing.parquet"
        with self.assertRaisesRegex(FileNotFoundError, "missing.parquet"):
            connect_flight_data(missing, missing)


if __name__ == "__main__":
    unittest.main()
