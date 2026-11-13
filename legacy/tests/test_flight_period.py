import csv
import io
import re
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import polars as pl

from flightdelaypredictor.loadData import flight_months
from flightdelaypredictor.main import process_flight_period
from flightdelaypredictor.processData import normalize_flight_data
from flightdelaypredictor.queryData import connect_flight_data, connect_flight_period, run_example_queries


def flight(year, month, cancelled="0"):
    return {
        "FlightDate": f"{year}-{month:02d}-05",
        "CRSDepTime": "1000",
        "Origin": "PIT",
        "Dest": "CLT",
        "Reporting_Airline": "AA",
        "Flight_Number_Reporting_Airline": "0007",
        "Cancelled": cancelled,
        "DepTime": "",
        "DepDelay": "",
        "DepDel15": "" if cancelled == "1" else str(month % 2),
    }


class FlightPeriodTests(unittest.TestCase):
    def test_default_period_is_all_36_months_in_order(self):
        months = flight_months()
        self.assertEqual(len(months), 36)
        self.assertEqual(months[0], (2023, 1))
        self.assertEqual(months[-1], (2025, 12))
        self.assertEqual(months[11:13], [(2023, 12), (2024, 1)])
        self.assertEqual(len(set(months)), 36)
        self.assertEqual(flight_months(2025, 2025, 1), [(2025, 1)])

    def test_invalid_period_fails_before_download(self):
        for args in ((2025, 2023), (0, 2025), (2023, 10000), (2023, 2025, 1), (2025, 2025, 13)):
            with self.subTest(args=args), patch("flightdelaypredictor.main.load_flight_month") as loader:
                with self.assertRaises(ValueError):
                    process_flight_period(*args)
                loader.assert_not_called()

    def test_36_month_pipeline_queries_and_rerun_with_offline_source_zips(self):
        # Substitute only the HTTP transfer. Exercise extraction, normalization,
        # monthly filenames, Parquet writing, and cross-year SQL with real code.
        def fake_download(url, destination):
            match = re.search(r"1987_present_(\d{4})_(\d{1,2})\.zip$", url)
            self.assertIsNotNone(match, url)
            year, month = map(int, match.groups())
            rows = [flight(year, month), flight(year, month, "1")]
            csv_text = io.StringIO()
            writer = csv.DictWriter(csv_text, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
            with zipfile.ZipFile(destination, "w") as archive:
                archive.writestr("actual_BTS_member.csv", csv_text.getvalue())

        with tempfile.TemporaryDirectory() as directory:
            raw_dir = Path(directory) / "raw"
            # File paths containing quotes must remain safe for DuckDB.
            processed_dir = Path(directory) / "team's processed data"
            with patch("flightdelaypredictor.loadData.urlretrieve", side_effect=fake_download) as download:
                with redirect_stdout(io.StringIO()):
                    outputs = process_flight_period(raw_dir=raw_dir, processed_dir=processed_dir)
                self.assertEqual(download.call_count, 36)
                self.assertEqual(len(outputs), 36)
                self.assertEqual(outputs[0][0].name, "pit_departures_2023_01.parquet")
                self.assertEqual(outputs[-1][1].name, "pit_cancellations_2025_12.parquet")
                self.assertEqual(len(list(processed_dir.glob("*.parquet"))), 72)
                self.assertEqual(len(list(raw_dir.glob("*.zip"))), 36)
                self.assertEqual(len(list(raw_dir.glob("*.csv"))), 36)

                with connect_flight_period(output_dir=processed_dir) as connection:
                    self.assertEqual(connection.execute("SELECT COUNT(*), SUM(DepDel15) FROM departures").fetchone(), (36, 18))
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM cancellations").fetchone()[0], 36)
                    results = run_example_queries(connection)
                    self.assertEqual(len(results["Daily retrospective summary"]), 36)
                    self.assertEqual(connection.execute("SELECT MIN(FlightDate), MAX(FlightDate) FROM departures").fetchone()[0].year, 2023)

                # Reuse raw files but replace the outputs; never append duplicates.
                with redirect_stdout(io.StringIO()):
                    process_flight_period(raw_dir=raw_dir, processed_dir=processed_dir)
                self.assertEqual(download.call_count, 36)
                with connect_flight_period(output_dir=processed_dir) as connection:
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM departures").fetchone()[0], 36)
                with connect_flight_period(2025, 2025, 1, processed_dir) as connection:
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM departures").fetchone()[0], 1)
                self.assertFalse(list(Path(directory).rglob("*.part")))

                # A missing month must raise rather than quietly query a partial study.
                outputs[-1][1].unlink()
                with self.assertRaisesRegex(FileNotFoundError, "pit_cancellations_2025_12"):
                    connect_flight_period(output_dir=processed_dir)

    def test_failure_names_month_and_stops_before_later_months(self):
        frame = normalize_flight_data(pl.DataFrame([flight(2023, 1)]))
        with tempfile.TemporaryDirectory() as directory:
            with patch("flightdelaypredictor.main.load_flight_month", side_effect=[(frame, frame.head(0)), OSError("source unavailable")]) as loader:
                with redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "2023-02"):
                    process_flight_period(processed_dir=Path(directory))
                self.assertEqual(loader.call_count, 2)
                self.assertTrue((Path(directory) / "pit_departures_2023_01.parquet").is_file())

    def test_query_rejects_empty_unpaired_and_duplicate_file_lists(self):
        path = Path("unused.parquet")
        for departures, cancellations in (([], []), ([path], []), ([path, path], [path, path])):
            with self.subTest(departures=departures, cancellations=cancellations), self.assertRaises(ValueError):
                connect_flight_data(departures, cancellations)


if __name__ == "__main__":
    unittest.main()
