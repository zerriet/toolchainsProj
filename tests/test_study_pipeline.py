"""Regression tests for the useful teammate changes and review findings."""
import contextlib
import csv
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import polars as pl

from toolchainproj.loadData import download_flight_month
from toolchainproj.study import checks, hand_check, pipeline
from toolchainproj.study.download import bts_hashes, verify_weather, weather_url
from toolchainproj.study.provenance import write_manifest


def flight(**changes):
    row = {"FlightDate": date(2025, 1, 5), "Reporting_Airline": "WN", "Tail_Number": "N001",
           "Flight_Number_Reporting_Airline": "001", "Origin": "PIT", "Dest": "BNA",
           "CRSDepTime": 600, "DepTime": 558, "DepDelay": -2., "DepDel15": 0.,
           "CRSArrTime": 630, "ArrTime": 628, "ArrDelay": -2., "Cancelled": 0.,
           "CancellationCode": None, "Diverted": 0., "Distance": 462., "CRSElapsedTime": 90.}
    row.update(changes)
    return row


def legs(*rows):
    return pl.DataFrame(rows, schema=pipeline.BTS_COLS)


def weather(**changes):
    row = {"station": "PIT", "valid": "2025-01-05 12:30", "tmpf": "20", "dwpf": "10", "sknt": "5",
           "gust": "M", "vsby": "10", "p01i": "T", "wxcodes": "-SN",
           "skyc1": "FEW", "skyl1": "800", "skyc2": "BKN", "skyl2": "1500",
           "skyc3": "OVC", "skyl3": "3000", "skyc4": "M", "skyl4": "M"}
    row.update(changes)
    return row


original_extract = pipeline.extract_legs


class StudyRegressionTests(unittest.TestCase):
    def test_arrival_elapsed_minutes_across_both_dst_transitions(self):
        for day, elapsed, hour in [(date(2025, 3, 8), 240., 11), (date(2025, 11, 1), 360., 12)]:
            with self.subTest(day=day):
                frame = pipeline.add_utc_times(legs(flight(FlightDate=day, Origin="LAX", Dest="PIT",
                       CRSDepTime=2300, CRSArrTime=700, CRSElapsedTime=elapsed)))
                checks.check_legs(frame)
                self.assertEqual(frame["sched_arr_utc"][0], datetime.combine(day + timedelta(days=1), datetime.min.time(), UTC).replace(hour=hour))
                self.assertFalse(frame["arrival_clock_mismatch"][0])

    def test_arrival_inconsistency_retains_target_and_dst_departure_stops(self):
        result = pipeline.add_utc_times(legs(flight(CRSArrTime=700)))
        self.assertEqual(result.height, 1)
        self.assertTrue(result["arrival_clock_mismatch"][0])
        self.assertIsNone(result["sched_arr_utc"][0])
        checks.check_legs(result)
        with self.assertRaisesRegex(ValueError, "Ambiguous/nonexistent"):
            pipeline.add_utc_times(legs(flight(FlightDate=date(2025, 3, 9), CRSDepTime=230)))

    def test_weather_all_layers_missing_and_conflicts(self):
        result = pipeline.normalize_weather(pl.DataFrame([weather()]))
        self.assertEqual(result["wx_ceiling_ft_filled"][0], 1500.)
        self.assertTrue(result["wx_precip_trace"][0])
        self.assertEqual(result["wx_gust_filled"][0], 5.)
        missing = {f"sky{k}{i}": "M" for i in range(1, 5) for k in ("c", "l")}
        result = pipeline.normalize_weather(pl.DataFrame([weather(**missing, wxcodes="M")]))
        self.assertIsNone(result["wx_ceiling_ft_filled"][0])
        self.assertIsNone(result["wx_thunder"][0])
        self.assertEqual(pipeline.normalize_weather(pl.DataFrame([weather(), weather()])).height, 1)
        for rows in ([weather(), weather(tmpf="21")], [weather(tmpf="inf")],
                     [weather(station="JFK")], [weather(skyc1="UNKNOWN")], [weather(vsby="-1")]):
            with self.assertRaises(ValueError):
                pipeline.normalize_weather(pl.DataFrame(rows))

    def test_weather_conflicts_are_all_quarantined_only_with_explicit_report(self):
        rows = [weather(), weather(tmpf="21"), weather(valid="2025-01-05 11:30")]
        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / "conflicts.csv"
            clean = pipeline.normalize_weather(pl.DataFrame(rows), conflict_report=report)
            self.assertEqual(clean.height, 1)
            self.assertEqual(clean["wx_time"][0].hour, 11)
            self.assertEqual(pl.read_csv(report).height, 2)
        with self.assertRaisesRegex(ValueError, "conflicting weather"):
            pipeline.normalize_weather(pl.DataFrame(rows))

    def test_cancelled_gate_departure_does_not_change_past_features(self):
        wx = pipeline.normalize_weather(pl.DataFrame([weather()]))
        outcomes = []
        for cancelled in [0., 1.]:
            frame = pipeline.add_utc_times(legs(flight(Cancelled=cancelled),
                      flight(Flight_Number_Reporting_Airline="002", Tail_Number="N002", CRSDepTime=1000,
                             CRSArrTime=1030, DepTime=1000, DepDelay=0., ArrTime=1030, ArrDelay=0.)))
            result = pipeline.build(frame, wx).filter(pl.col("Flight_Number_Reporting_Airline") == "002")
            outcomes.append(result.select("pit_n_departed", "pit_n_waiting", "pit_mean_delay_departed").row(0))
        self.assertEqual(outcomes, [(1, 0, -2.), (1, 0, -2.)])

    def test_inbound_status_ignores_final_cancellation_and_does_not_claim_airborne(self):
        wx = pipeline.normalize_weather(pl.DataFrame([weather()]))
        for cancelled in [0., 1.]:
            frame = pipeline.add_utc_times(legs(
                flight(Origin="BNA", Dest="PIT", CRSDepTime=600, CRSArrTime=830,
                       DepTime=605, DepDelay=5., ArrTime=835, ArrDelay=5., Cancelled=cancelled),
                flight(Flight_Number_Reporting_Airline="002", CRSDepTime=1000, CRSArrTime=1030)))
            result = pipeline.build(frame, wx).row(0, named=True)
            self.assertEqual(result["in_status"], "gate_departed")
            self.assertEqual(result["in_known_delay"], 5.)

    def test_unknown_inbound_delay_is_not_elapsed_since_schedule(self):
        frame = pipeline.add_utc_times(legs(
            flight(Origin="BNA", Dest="PIT", CRSDepTime=600, CRSArrTime=830, DepTime=None, DepDelay=None,
                   ArrTime=None, ArrDelay=None, Cancelled=1., DepDel15=None),
            flight(Flight_Number_Reporting_Airline="002", CRSDepTime=1000, CRSArrTime=1030)))
        result = pipeline.build(frame, pipeline.normalize_weather(pl.DataFrame([weather()]))).row(0, named=True)
        self.assertEqual(result["in_status"], "not_observed_departed")
        self.assertIsNone(result["in_known_delay"])
        self.assertEqual(result["in_elapsed_since_schedule_min"], 60.)

    def test_strict_cutoff_weather_availability_and_staleness(self):
        frame = pipeline.add_utc_times(legs(flight(CRSDepTime=1000, CRSArrTime=1030)))
        # Cutoff is 13:00Z, assumed lag 10m: the report at 12:50Z is not eligible.
        wx = pipeline.normalize_weather(pl.DataFrame([weather(valid="2025-01-05 12:49"),
                                                       weather(valid="2025-01-05 12:50", tmpf="40")]))
        result = pipeline.build(frame, wx).row(0, named=True)
        self.assertEqual(result["wx_tmpf"], 20.)
        self.assertEqual(result["wx_age_minutes"], 11.)
        checks.check_departures(pl.DataFrame([result], schema=pipeline.build(frame, wx).schema))
        stale = pipeline.normalize_weather(pl.DataFrame([weather(valid="2025-01-05 09:59")]))
        self.assertIsNone(pipeline.build(frame, stale)["wx_time"][0])

    def test_null_actual_departure_is_waiting_and_exact_event_not_used(self):
        frame = pipeline.add_utc_times(legs(
            flight(DepTime=None, DepDelay=None, DepDel15=None, Cancelled=1.),
            flight(Flight_Number_Reporting_Airline="003", CRSDepTime=700, CRSArrTime=730, DepTime=800, DepDelay=60.),
            flight(Flight_Number_Reporting_Airline="002", Tail_Number="N002", CRSDepTime=1000, CRSArrTime=1030)))
        result = pipeline.build(frame, pipeline.normalize_weather(pl.DataFrame([weather()]))).filter(
            pl.col("Flight_Number_Reporting_Airline") == "002")
        self.assertEqual(result["pit_n_departed"][0], 0)
        self.assertEqual(result["pit_n_waiting"][0], 2)

    def test_schema_rejects_duplicate_and_missing_operated_label(self):
        frame = pipeline.add_utc_times(legs(flight()))
        with self.assertRaises(Exception):
            checks.check_legs(pl.concat([frame, frame]))
        result = pipeline.build(frame, pipeline.normalize_weather(pl.DataFrame([weather()])))
        for bad in [result.with_columns(pl.lit(None, dtype=pl.Float64).alias("DepDel15")),
                    result.with_columns(pl.lit(1.).alias("DepDel15")),
                    result.with_columns(pl.col("cutoff_utc").alias("wx_info_time"))]:
            with self.assertRaises(Exception):
                checks.check_departures(bad)

    def test_checksum_mode_verifies_zip_and_reextracts_csv(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            z = directory / "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2025_1.zip"
            with zipfile.ZipFile(z, "w") as archive:
                archive.writestr("inside.csv", "original\n")
            digest = hashlib.sha256(z.read_bytes()).hexdigest()
            z.with_suffix(".csv").write_text("modified")
            path = download_flight_month(2025, 1, directory, expected_sha256=digest)
            self.assertEqual(path.read_text(), "original\n")
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                download_flight_month(2025, 1, directory, expected_sha256="0" * 64)
            self.assertEqual(path.read_text(), "original\n")
        self.assertEqual(len(bts_hashes()), 36)
        self.assertIn("data=skyc4", weather_url(2025))

    def test_weather_cache_identity_and_content(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            path = directory / "kpit_2025_layers4_v1.csv"
            path.write_text("weather")
            write_manifest(path.with_suffix(".json"), [], {"url": weather_url(2025)}, [path])
            self.assertEqual(verify_weather(2025, directory), path)
            path.write_text("changed")
            with self.assertRaisesRegex(ValueError, "checksum"):
                verify_weather(2025, directory)

    def test_weather_acquisition_validates_before_publishing_and_reuses_cache(self):
        from toolchainproj.study.download import fetch_weather
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            payload = pl.DataFrame([weather()]).write_csv().encode()
            with patch("urllib.request.urlopen", return_value=io.BytesIO(payload)) as request:
                path = fetch_weather(2025, directory)
                self.assertEqual(fetch_weather(2025, directory), path)
                self.assertEqual(request.call_count, 1)
            self.assertTrue(path.with_suffix(".json").exists())
            with patch("urllib.request.urlopen", return_value=io.BytesIO(b"<html>Error</html>")):
                with self.assertRaises(ValueError):
                    fetch_weather(2024, directory)
            self.assertFalse((directory / "kpit_2024_layers4_v1.csv").exists())

    def test_study_cli_reuses_existing_cache_and_publishes_separate_outputs(self):
        from toolchainproj.study import download
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rawdir, interim, clean, output = [root / name for name in ["flights", "interim", "clean", "results"]]
            rawdir.mkdir()
            monthly = root / "processed" / "pit_departures_2025_01.parquet"
            monthly.parent.mkdir()
            monthly.write_bytes(b"existing monthly output")
            record = flight()
            record["FlightDate"] = record["FlightDate"].isoformat()
            buffer = io.StringIO()
            writer = csv.DictWriter(buffer, fieldnames=list(pipeline.BTS_COLS), quoting=csv.QUOTE_ALL)
            writer.writeheader()
            writer.writerow(record)
            archive = rawdir / "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2025_1.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("different-member-name.csv", buffer.getvalue())
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            def verified(year, month, directory=rawdir):
                return download_flight_month(year, month, directory, expected_sha256=digest)
            raw_weather = root / "weather.csv"
            pl.DataFrame([weather()]).write_csv(raw_weather)
            with patch.object(pipeline, "verified_flight_month", side_effect=verified), patch.object(
                    pipeline, "load_weather", return_value=(pipeline.normalize_weather(pl.read_csv(raw_weather)), [raw_weather])), patch.object(
                    pipeline, "extract_legs", wraps=lambda months: original_extract(months, rawdir)), patch.object(
                    pipeline, "INTERIM", interim), patch.object(pipeline, "CLEAN", clean), patch.object(
                    pipeline, "RESULTS", output), patch("toolchainproj.loadData.urlretrieve", side_effect=AssertionError("No network expected")), contextlib.redirect_stdout(io.StringIO()):
                pipeline.main(["--start-year", "2025", "--end-year", "2025", "--month", "1"])
                pipeline.main(["--start-year", "2025", "--end-year", "2025", "--month", "1"])
            self.assertEqual(monthly.read_bytes(), b"existing monthly output")
            target = pl.read_parquet(clean / "pit_departures.parquet")
            self.assertEqual(target["Flight_Number_Reporting_Airline"][0], "001")
            manifest = json.loads((clean / "manifest.json").read_text())
            self.assertEqual(manifest["config"]["months"], [[2025, 1]])
            self.assertEqual(len(manifest["inputs"]), 3)
            self.assertEqual(len(manifest["outputs"]), 2)
            self.assertTrue((output / "counts.csv").exists())

    def test_independent_audit_requires_all_cases(self):
        frame = pipeline.add_utc_times(legs(flight()))
        target = pipeline.build(frame, pipeline.normalize_weather(pl.DataFrame([weather()])))
        with patch.object(hand_check.pl, "read_parquet", side_effect=[target, frame]), patch.object(
                hand_check, "load_wx", return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "coverage incomplete"):
                hand_check.choose()

    def test_independent_recompute_matches_and_mismatch_exits_nonzero(self):
        source = [flight(), flight(Flight_Number_Reporting_Airline="002", Tail_Number="N002", CRSDepTime=1000,
                                    CRSArrTime=1030, DepTime=1000, DepDelay=0., ArrTime=1030, ArrDelay=0.)]
        frame = pipeline.add_utc_times(legs(*source))
        wxraw = [weather()]
        result = pipeline.build(frame, pipeline.normalize_weather(pl.DataFrame(wxraw))).filter(
            pl.col("Flight_Number_Reporting_Airline") == "002")
        raw = [{c: (v.isoformat() if isinstance(v, date) else str(v) if v is not None else "")
                for c, v in row.items()} for row in source]
        key = result.row(0, named=True)
        with patch.object(hand_check, "raw_days", return_value=raw), patch.object(
                hand_check, "study_config", return_value={"weather_availability_lag_minutes_assumed": 10}):
            _, independent = hand_check.recompute(key, [(datetime(2025, 1, 5, 12, 30, tzinfo=UTC), wxraw[0])])
        self.assertEqual([field for field in hand_check.FIELDS if not hand_check.same(key.get(field), independent.get(field))], [])
        with tempfile.TemporaryDirectory() as temp, patch.object(hand_check, "RESULTS", Path(temp)), patch.object(
                hand_check, "choose", return_value=result.with_columns(pl.lit("fixture").alias("case"))), patch.object(
                hand_check, "load_wx", return_value=[]), patch.object(hand_check, "recompute", return_value=(
                    {"raw": raw[-1], "sched_dep": key["sched_dep_utc"]},
                    {**independent, "pit_n_departed": 999, "inbound": None})):
            with self.assertRaises(SystemExit) as caught, contextlib.redirect_stdout(io.StringIO()):
                hand_check.main()
            self.assertEqual(caught.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
