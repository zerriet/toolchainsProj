import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import polars as pl
from polars.testing import assert_frame_equal

from flightdelaypredictor.loadData import load_flight_month
from flightdelaypredictor.processData import (
    add_retrospective_cancellation_feature,
    normalize_flight_data,
    save_normalized_flight_month,
)


def flight(date="2025-01-05", time="1000", cancelled="0.00", label="0.00", origin="PIT"):
    return {
        "FlightDate": date,
        "CRSDepTime": time,
        "Origin": origin,
        "Cancelled": cancelled,
        "DepDel15": label,
    }


def normalized_rows(rows):
    return normalize_flight_data(pl.DataFrame(rows, schema={name: pl.String for name in flight()}))


class FlightLoadingTests(unittest.TestCase):
    def load_rows(self, rows):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "flights.csv"
            with path.open("w", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
            with patch("flightdelaypredictor.loadData.download_flight_month", return_value=path):
                with redirect_stdout(io.StringIO()):
                    result = load_flight_month(2025, 1)
            with path.open(newline="") as file:
                self.assertEqual(list(csv.DictReader(file)), rows)
            return result

    def test_partition_uses_cancellation_status_even_when_labels_exist(self):
        rows = [
            flight(label="0.00"),
            flight(label="1.00"),
            flight(cancelled="1.00", label=""),
            flight(cancelled="1.00", label="0.00"),
            flight(cancelled="1.00", label="1.00"),
            flight(origin="JFK"),
        ]
        departures, cancellations = self.load_rows(rows)
        self.assertIsInstance(departures, pl.DataFrame)
        self.assertEqual(len(departures), 2)
        self.assertTrue((departures["Cancelled"] == 0).all())
        self.assertEqual(departures["DepDel15"].to_list(), [0, 1])
        self.assertEqual(len(cancellations), 3)
        self.assertTrue((cancellations["Cancelled"] == 1).all())
        self.assertTrue(cancellations["DepDel15"][0] is None)
        self.assertEqual(cancellations["DepDel15"][1:].to_list(), [0, 1])

    def test_empty_partition_keeps_normalized_schema(self):
        departures, cancellations = self.load_rows([flight()])
        self.assertTrue(cancellations.is_empty())
        self.assertEqual(departures.columns, cancellations.columns)
        self.assertEqual(str(cancellations["DepDel15"].dtype), "Int8")
        self.assertEqual(cancellations.schema["scheduled_departure_utc"], pl.Datetime("ns", "UTC"))

    def test_non_cancelled_missing_or_invalid_labels_fail(self):
        for label in ("", " ", "2", "nan"):
            with self.subTest(label=label), self.assertRaises(ValueError):
                self.load_rows([flight(label=label)])

    def test_invalid_cancellation_status_fails(self):
        with self.assertRaises(ValueError):
            self.load_rows([flight(cancelled="2")])

    def test_missing_required_column_fails(self):
        row = flight()
        del row["DepDel15"]
        with self.assertRaisesRegex(ValueError, "Missing required columns"):
            self.load_rows([row])

    def test_csv_scan_preserves_identifiers_and_normalizes_whitespace(self):
        departures, _ = self.load_rows([
            {**flight(origin=" PIT "), "Flight_Number_Reporting_Airline": "0007", "Tail_Number": "NA"}
        ])
        self.assertEqual(departures["Flight_Number_Reporting_Airline"][0], "0007")
        self.assertEqual(departures["Tail_Number"][0], "NA")
        self.assertEqual(departures["Origin"][0], "PIT")

    def test_no_pit_rows_preserves_both_empty_partition_schemas(self):
        departures, cancellations = self.load_rows([flight(origin="JFK")])
        self.assertTrue(departures.is_empty())
        self.assertTrue(cancellations.is_empty())
        self.assertEqual(departures.schema, cancellations.schema)
        self.assertEqual(departures.schema["DepDel15"], pl.Int8)

    def test_wrong_source_month_is_not_published_under_requested_month(self):
        for date in ("2024-01-05", "2025-02-05"):
            with self.subTest(date=date), self.assertRaisesRegex(ValueError, "outside requested month"):
                self.load_rows([flight(date=date)])


class CancellationFeatureTests(unittest.TestCase):
    def test_cutoff_day_boundaries_and_original_rows_preserved(self):
        departures = [flight(time="1000"), flight(time="0600"), flight(time="0030")]
        cancellations = [
            flight(time="0900", cancelled="1"),
            flight(date="2025-01-04", time="2300", cancelled="1"),
            flight(time="0759", cancelled="1"),
            flight(time="0800", cancelled="1"),
            flight(date="2025-01-06", time="0600", cancelled="1"),
        ]
        departures_df = normalized_rows(departures)
        results = add_retrospective_cancellation_feature(departures_df, normalized_rows(cancellations))
        field = "retrospective_same_day_prior_cancellations"
        self.assertEqual(results[field].to_list(), [1, 0, 0])
        self.assertNotIn(field, departures_df.columns)
        self.assertEqual(str(results[field].dtype), "Int64")

    def test_no_cancellations_gives_zero(self):
        result = add_retrospective_cancellation_feature(normalized_rows([flight()]), normalized_rows([]))
        self.assertEqual(result["retrospective_same_day_prior_cancellations"][0], 0)

    def test_spring_clock_change_uses_two_elapsed_hours(self):
        departures = [flight(date="2025-03-09", time="0400")]
        cancellations = [
            flight(date="2025-03-09", time="0059", cancelled="1"),
            flight(date="2025-03-09", time="0100", cancelled="1"),
            flight(date="2025-03-09", time="0130", cancelled="1"),
        ]
        result = add_retrospective_cancellation_feature(normalized_rows(departures), normalized_rows(cancellations))
        self.assertEqual(result["retrospective_same_day_prior_cancellations"][0], 1)

    def test_midnight_rolls_to_next_local_day(self):
        self.assertEqual(
            normalized_rows([flight(date="2025-01-05", time="2400")])["scheduled_departure_utc"][0],
            datetime(2025, 1, 6, 5, tzinfo=timezone.utc),
        )

    def test_ambiguous_nonexistent_and_invalid_times_fail(self):
        cases = [("2025-11-02", "0130"), ("2025-03-09", "0230"), ("2025-01-05", "1260")]
        for date, time in cases:
            with self.subTest(date=date, time=time), self.assertRaises(ValueError):
                normalized_rows([flight(date=date, time=time)])

    def test_feature_rejects_mixed_target_and_cancellation_inputs(self):
        with self.assertRaises(ValueError):
            add_retrospective_cancellation_feature(normalized_rows([flight(cancelled="1")]), normalized_rows([]))
        with self.assertRaises(ValueError):
            add_retrospective_cancellation_feature(normalized_rows([flight()]), normalized_rows([flight(cancelled="0")]))


class ParquetStorageTests(unittest.TestCase):
    def test_round_trip_preserves_values_types_missingness_and_utc(self):
        departures = normalize_flight_data(pl.DataFrame([
            {**flight(), "Flight_Number_Reporting_Airline": "0007", "DepDelay": "-2.00"},
        ]))
        cancellations = normalize_flight_data(pl.DataFrame([
            {**flight(cancelled="1", label=""), "Flight_Number_Reporting_Airline": "0042", "DepDelay": ""},
        ]))
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory) / "processed"
            with redirect_stdout(io.StringIO()):
                paths = save_normalized_flight_month(departures, cancellations, 2025, 1, output_dir)
            self.assertEqual(paths[0].name, "pit_departures_2025_01.parquet")
            self.assertEqual(paths[1].name, "pit_cancellations_2025_01.parquet")
            for frame, path in zip((departures, cancellations), paths):
                assert_frame_equal(pl.read_parquet(path), frame)
            self.assertFalse(list(output_dir.glob("*.part")))

            # A rerun replaces the existing partition rather than appending rows.
            empty_cancellations = cancellations.head(0)
            with redirect_stdout(io.StringIO()):
                save_normalized_flight_month(departures, empty_cancellations, 2025, 1, output_dir)
            assert_frame_equal(pl.read_parquet(paths[1]), empty_cancellations)


class NormalizationTests(unittest.TestCase):
    def test_missing_values_zero_labels_identifiers_and_source_preserved(self):
        rows = [
            {**flight(), "Tail_Number": "NA", "Flight_Number_Reporting_Airline": "0007", "DepDelay": "-2.00", "ArrDelay": "", "": ""},
            {**flight(cancelled="1", label=""), "Tail_Number": "  ", "Flight_Number_Reporting_Airline": "0042", "DepDelay": "", "ArrDelay": "", "": ""},
        ]
        original = pl.DataFrame(rows)
        snapshot = original.clone()
        normalized = normalize_flight_data(original)
        assert_frame_equal(original, snapshot)
        self.assertNotIn("", normalized.columns)
        self.assertEqual(normalized["DepDel15"][0], 0)
        self.assertTrue(normalized["DepDel15"][1] is None)
        self.assertEqual(str(normalized["DepDel15"].dtype), "Int8")
        self.assertEqual(str(normalized["DepDelay"].dtype), "Float64")
        self.assertEqual(normalized["DepDelay"][0], -2)
        self.assertTrue(normalized["DepDelay"][1] is None)
        self.assertTrue(normalized["ArrDelay"].null_count() == 2)
        self.assertEqual(normalized["Tail_Number"][0], "NA")
        self.assertTrue(normalized["Tail_Number"][1] is None)
        self.assertEqual(normalized["Flight_Number_Reporting_Airline"][0], "0007")
        self.assertEqual(str(normalized["Flight_Number_Reporting_Airline"].dtype), "String")

    def test_clock_padding_dates_and_utc_cutoff(self):
        row = {**flight(time="659"), "ArrTime": "2400"}
        normalized = normalize_flight_data(pl.DataFrame([row]))
        self.assertEqual(normalized["CRSDepTime"][0], "0659")
        self.assertEqual(normalized["ArrTime"][0], "2400")
        self.assertEqual(normalized["FlightDate"][0], datetime(2025, 1, 5))
        self.assertEqual(normalized["scheduled_departure_utc"][0], datetime(2025, 1, 5, 11, 59, tzinfo=timezone.utc))
        self.assertEqual(normalized["prediction_cutoff_utc"][0], datetime(2025, 1, 5, 9, 59, tzinfo=timezone.utc))

    def test_populated_unnamed_column_is_not_silently_discarded(self):
        with self.assertRaisesRegex(ValueError, "Unnamed column"):
            normalize_flight_data(pl.DataFrame([{**flight(), "": "unexpected"}]))

    def test_malformed_measurement_is_not_silently_converted_to_missing(self):
        for value in ("oops", "NaN", "nan"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_flight_data(pl.DataFrame([{**flight(), "DepDelay": value}]))

    def test_fractional_calendar_values_are_not_truncated(self):
        for value in ("1.5", "NaN", "inf"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_flight_data(pl.DataFrame([{**flight(), "Month": value}]))

    def test_infinite_measurements_are_rejected_including_diversion_fields(self):
        for column in ("DepDelay", "Div1TotalGTime"):
            for value in ("inf", "-inf", "Infinity", "-Infinity"):
                with self.subTest(column=column, value=value), self.assertRaisesRegex(
                    ValueError, "finite numbers"
                ):
                    normalize_flight_data(pl.DataFrame([{**flight(), column: value}]))

    def test_invalid_flags_and_times_are_rejected(self):
        cases = [{"Diverted": "2"}, {"DepTime": "1260"}, {"FlightDate": "not-a-date"}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                normalize_flight_data(pl.DataFrame([{**flight(), **changes}]))

    def test_other_airports_are_not_assigned_pit_timezone(self):
        with self.assertRaisesRegex(ValueError, "PIT departures only"):
            normalized_rows([flight(origin="LAX")])


if __name__ == "__main__":
    unittest.main()
