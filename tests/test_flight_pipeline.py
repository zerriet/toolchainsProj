import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from toolchainproj.loadData import load_flight_month
from toolchainproj.processData import (
    _pit_schedule_utc,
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
    return normalize_flight_data(pd.DataFrame(rows, columns=flight().keys()))


class FlightLoadingTests(unittest.TestCase):
    def load_rows(self, rows):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "flights.csv"
            with path.open("w", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
            with patch("toolchainproj.loadData.download_flight_month", return_value=path):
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
        self.assertIsInstance(departures, pd.DataFrame)
        self.assertEqual(len(departures), 2)
        self.assertTrue(departures["Cancelled"].eq(0).all())
        self.assertEqual(departures["DepDel15"].tolist(), [0, 1])
        self.assertEqual(len(cancellations), 3)
        self.assertTrue(cancellations["Cancelled"].eq(1).all())
        self.assertTrue(pd.isna(cancellations["DepDel15"].iloc[0]))
        self.assertEqual(cancellations["DepDel15"].iloc[1:].tolist(), [0, 1])

    def test_empty_partition_keeps_normalized_schema(self):
        departures, cancellations = self.load_rows([flight()])
        self.assertTrue(cancellations.empty)
        self.assertEqual(departures.columns.tolist(), cancellations.columns.tolist())
        self.assertEqual(str(cancellations["DepDel15"].dtype), "Int8")
        self.assertEqual(str(cancellations["scheduled_departure_utc"].dtype), "datetime64[ns, UTC]")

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
        self.assertEqual(results[field].tolist(), [1, 0, 0])
        self.assertNotIn(field, departures_df.columns)
        self.assertEqual(str(results[field].dtype), "Int64")

    def test_no_cancellations_gives_zero(self):
        result = add_retrospective_cancellation_feature(normalized_rows([flight()]), normalized_rows([]))
        self.assertEqual(result["retrospective_same_day_prior_cancellations"].iloc[0], 0)

    def test_spring_clock_change_uses_two_elapsed_hours(self):
        departures = [flight(date="2025-03-09", time="0400")]
        cancellations = [
            flight(date="2025-03-09", time="0059", cancelled="1"),
            flight(date="2025-03-09", time="0100", cancelled="1"),
            flight(date="2025-03-09", time="0130", cancelled="1"),
        ]
        result = add_retrospective_cancellation_feature(normalized_rows(departures), normalized_rows(cancellations))
        self.assertEqual(result["retrospective_same_day_prior_cancellations"].iloc[0], 1)

    def test_midnight_rolls_to_next_local_day(self):
        self.assertEqual(
            _pit_schedule_utc(flight(date="2025-01-05", time="2400")),
            datetime(2025, 1, 6, 5, tzinfo=timezone.utc),
        )

    def test_ambiguous_nonexistent_and_invalid_times_fail(self):
        cases = [("2025-11-02", "0130"), ("2025-03-09", "0230"), ("2025-01-05", "1260")]
        for date, time in cases:
            with self.subTest(date=date, time=time), self.assertRaises(ValueError):
                _pit_schedule_utc(flight(date=date, time=time))

    def test_feature_rejects_mixed_target_and_cancellation_inputs(self):
        with self.assertRaises(ValueError):
            add_retrospective_cancellation_feature(normalized_rows([flight(cancelled="1")]), normalized_rows([]))
        with self.assertRaises(ValueError):
            add_retrospective_cancellation_feature(normalized_rows([flight()]), normalized_rows([flight(cancelled="0")]))


class ParquetStorageTests(unittest.TestCase):
    def test_round_trip_preserves_values_types_missingness_and_utc(self):
        departures = normalize_flight_data(pd.DataFrame([
            {**flight(), "Flight_Number_Reporting_Airline": "0007", "DepDelay": "-2.00"},
        ]))
        cancellations = normalize_flight_data(pd.DataFrame([
            {**flight(cancelled="1", label=""), "Flight_Number_Reporting_Airline": "0042", "DepDelay": ""},
        ]))
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory) / "processed"
            with redirect_stdout(io.StringIO()):
                paths = save_normalized_flight_month(departures, cancellations, 2025, 1, output_dir)
            self.assertEqual(paths[0].name, "pit_departures_2025_01.parquet")
            self.assertEqual(paths[1].name, "pit_cancellations_2025_01.parquet")
            for frame, path in zip((departures, cancellations), paths):
                pd.testing.assert_frame_equal(pd.read_parquet(path), frame)
            self.assertFalse(list(output_dir.glob("*.part")))

            # A rerun replaces the existing partition rather than appending rows.
            empty_cancellations = cancellations.iloc[:0]
            with redirect_stdout(io.StringIO()):
                save_normalized_flight_month(departures, empty_cancellations, 2025, 1, output_dir)
            pd.testing.assert_frame_equal(pd.read_parquet(paths[1]), empty_cancellations)


class NormalizationTests(unittest.TestCase):
    def test_missing_values_zero_labels_identifiers_and_source_preserved(self):
        rows = [
            {**flight(), "Tail_Number": "NA", "Flight_Number_Reporting_Airline": "0007", "DepDelay": "-2.00", "ArrDelay": "", "": ""},
            {**flight(cancelled="1", label=""), "Tail_Number": "  ", "Flight_Number_Reporting_Airline": "0042", "DepDelay": "", "ArrDelay": "", "": ""},
        ]
        original = pd.DataFrame(rows, index=[10, 20])
        snapshot = original.copy(deep=True)
        normalized = normalize_flight_data(original)
        pd.testing.assert_frame_equal(original, snapshot)
        self.assertEqual(normalized.index.tolist(), [10, 20])
        self.assertNotIn("", normalized.columns)
        self.assertEqual(normalized.loc[10, "DepDel15"], 0)
        self.assertTrue(pd.isna(normalized.loc[20, "DepDel15"]))
        self.assertEqual(str(normalized["DepDel15"].dtype), "Int8")
        self.assertEqual(str(normalized["DepDelay"].dtype), "Float64")
        self.assertEqual(normalized.loc[10, "DepDelay"], -2)
        self.assertTrue(pd.isna(normalized.loc[20, "DepDelay"]))
        self.assertTrue(normalized["ArrDelay"].isna().all())
        self.assertEqual(normalized.loc[10, "Tail_Number"], "NA")
        self.assertTrue(pd.isna(normalized.loc[20, "Tail_Number"]))
        self.assertEqual(normalized.loc[10, "Flight_Number_Reporting_Airline"], "0007")
        self.assertEqual(str(normalized["Flight_Number_Reporting_Airline"].dtype), "string")

    def test_clock_padding_dates_and_utc_cutoff(self):
        row = {**flight(time="659"), "ArrTime": "2400"}
        normalized = normalize_flight_data(pd.DataFrame([row]))
        self.assertEqual(normalized.loc[0, "CRSDepTime"], "0659")
        self.assertEqual(normalized.loc[0, "ArrTime"], "2400")
        self.assertEqual(normalized.loc[0, "FlightDate"], pd.Timestamp("2025-01-05"))
        self.assertEqual(normalized.loc[0, "scheduled_departure_utc"], pd.Timestamp("2025-01-05 11:59Z"))
        self.assertEqual(normalized.loc[0, "prediction_cutoff_utc"], pd.Timestamp("2025-01-05 09:59Z"))

    def test_populated_unnamed_column_is_not_silently_discarded(self):
        with self.assertRaisesRegex(ValueError, "Unnamed column"):
            normalize_flight_data(pd.DataFrame([{**flight(), "": "unexpected"}]))

    def test_malformed_measurement_is_not_silently_converted_to_missing(self):
        with self.assertRaises(ValueError):
            normalize_flight_data(pd.DataFrame([{**flight(), "DepDelay": "oops"}]))

    def test_invalid_flags_and_times_are_rejected(self):
        cases = [{"Diverted": "2"}, {"DepTime": "1260"}, {"FlightDate": "not-a-date"}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                normalize_flight_data(pd.DataFrame([{**flight(), **changes}]))

    def test_other_airports_are_not_assigned_pit_timezone(self):
        with self.assertRaisesRegex(ValueError, "PIT departures only"):
            normalized_rows([flight(origin="LAX")])


if __name__ == "__main__":
    unittest.main()
