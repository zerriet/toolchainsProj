"""Print the saved modelling handoff insights without rebuilding data or reports."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from .study.provenance import sha256


def print_modelling_summary(results_dir: Path = Path("results/study")) -> None:
    """Print population, weather, missingness and checks from one saved audit.

    This is a report reader, not a new validation run. Check the report hashes
    and reconcile monthly counts before displaying the saved readiness status.
    Raw files, Parquet, models and reports are never modified by this function.
    """
    results_dir = Path(results_dir)
    manifest_path = results_dir / "readiness_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Missing {manifest_path}. Run the full pipeline and then "
            "uv run python scripts/check_modelling_readiness.py."
        )
    manifest = json.loads(manifest_path.read_text())
    for name in ("readiness.json", "coverage_monthly.csv"):
        path = results_dir / name
        # Match by basename so a copied evidence folder can also be inspected.
        expected = [digest for source, digest in manifest["outputs"].items()
                    if Path(source).name == name]
        if len(expected) != 1 or sha256(path) != expected[0]:
            raise ValueError(
                f"Saved audit checksum mismatch for {path}. "
                "Rerun scripts/check_modelling_readiness.py to refresh the evidence."
            )

    summary = json.loads((results_dir / "readiness.json").read_text())
    with (results_dir / "coverage_monthly.csv").open(newline="") as stream:
        monthly = list(csv.DictReader(stream))
    if len(monthly) != summary["months"] or len({row["ym"] for row in monthly}) != len(monthly):
        raise ValueError("Monthly coverage does not match the saved audit period")

    # Sum counts first: averaging monthly delay percentages would weight months
    # equally even when their flight populations differ.
    yearly = defaultdict(lambda: {"departures": 0, "cancellations": 0, "delayed": 0})
    for row in monthly:
        year = row["ym"].split("-")[0]
        for column in yearly[year]:
            yearly[year][column] += int(row[column])
    for column, key in (("departures", "operated_targets"),
                        ("cancellations", "cancelled_departures"),
                        ("delayed", "delayed_targets")):
        if sum(row[column] for row in yearly.values()) != summary[key]:
            raise ValueError(f"Monthly {column} totals disagree with readiness.json")
    if sum(int(row["cancellations_with_labels"]) for row in monthly) != summary["cancelled_with_labels"]:
        raise ValueError("Labelled cancellation totals disagree with readiness.json")

    def share(count: int, total: int) -> str:
        return f"{100 * count / total:.2f}%" if total else "n/a (no rows)"

    targets = summary["operated_targets"]
    weather = summary["weather"]
    usable = sum(row["usable_reports"] for row in weather)
    observed_hours = sum(row["hours_with_report"] for row in weather)
    expected_hours = sum(row["expected_hours"] for row in weather)
    audit = summary["independent_audit"]
    fold = summary["first_fold"]
    train_months = fold["train_months"]

    print("PIT MODELLING DATA SUMMARY")
    print(f"Reporting dates: {summary['date_min']} to {summary['date_max']} ({summary['months']} months)")
    print(f"Saved audit: {manifest['created_utc']}")
    print("Source: saved audit snapshot; this command does not rerun validation.")
    print(f"Recorded status: {summary['status'].replace('_', ' ')}")

    print("\nFLIGHT POPULATION")
    print("Target: probability of gate departure at least 15 minutes late (DepDel15).")
    print(f"Nationwide source rows: {summary['nationwide_source_rows']:,}")
    print(f"PIT-touching legs: {summary['pit_touching_legs']:,}; PIT arrivals: {summary['pit_arrivals']:,}")
    print(f"Operated PIT targets: {targets:,}")
    print(f"Delayed operated targets: {summary['delayed_targets']:,} ({share(summary['delayed_targets'], targets)})")
    print(f"Cancellations excluded and retained separately: {summary['cancelled_departures']:,}")
    print(f"Cancellations still carrying labels: {summary['cancelled_with_labels']:,} (excluded regardless of label)")
    print(f"Monthly Parquet files: {summary['monthly_files']}; monthly/study columns: "
          f"{summary['monthly_schema_columns']}/{summary['study_schema_columns']}")
    print("\nYear    Operated  Cancelled    Delayed  Delay rate")
    for year, row in sorted(yearly.items()):
        print(f"{year}  {row['departures']:>10,} {row['cancellations']:>10,} "
              f"{row['delayed']:>10,}  {share(row['delayed'], row['departures'])}")

    print("\nWEATHER COVERAGE")
    print(f"Usable reports: {usable:,}")
    print(f"UTC hours with a usable report: {observed_hours:,}/{expected_hours:,} "
          f"({share(observed_hours, expected_hours)})")
    print(f"Targets with an eligible report: {summary['matched_weather_targets']:,}/{targets:,} "
          f"({share(summary['matched_weather_targets'], targets)})")
    print(f"Targets without an eligible report: {summary['unmatched_weather_targets']:,}")
    print(f"Maximum matched observation age: {summary['max_weather_age_minutes']} minutes")
    print("Year  Raw reports  Usable reports  Missing UTC hours  Quarantined rows")
    for row in weather:
        print(f"{row['year']}  {row['raw_reports']:>11,} {row['usable_reports']:>15,} "
              f"{len(row['missing_hours']):>18,} {row['quarantined_rows']:>17,}")

    print("\nMISSING DEFAULT PREDICTORS")
    print("Report matching and populated measurements are different checks.")
    missing = {name: count for name, count in summary["feature_missing_counts"].items() if count}
    for name, count in missing.items():
        print(f"  {name}: {count:,}/{targets:,} ({share(count, targets)})")
    print(f"Other default predictors with no nulls: {len(summary['default_predictors']) - len(missing)}")
    print("Missing weather codes do not establish absence of snow/rain/etc.")
    print("Preserve source nulls: fit LR imputation/encoding on training folds; HGB handles numeric missingness.")

    print("\nSAVED VALIDATION AND MODELLING CHECKS")
    print(f"Missing target labels: {summary['missing_target_labels']:,}; missing target tails: {summary['missing_tail_targets']:,}")
    print(f"Arrival-clock inconsistencies: {summary['arrival_clock_mismatches_all_legs']:,} legs, "
          f"including {summary['arrival_clock_mismatches_targets']:,} operated targets")
    print("Those rows are retained; inconsistent arrival times are null and cannot feed inbound matches.")
    print(f"Targets without an inbound match: {summary['no_inbound_match']:,} ({share(summary['no_inbound_match'], targets)})")
    print(f"Weather report-selection disagreements in independent SQL: {summary['weather_join_mismatches']:,}")
    print(f"Independent raw-data audit: {audit['flights']} flights x {audit['fields_per_flight']} fields; "
          f"{audit['mismatches']} mismatches")
    training = f"{train_months[0]} to {train_months[-1]}" if train_months else "not recorded"
    print(f"First temporal fold: train {training}; test {fold['test_month']}; "
          f"{fold['test_rows']:,} flights, {len(fold['probability_columns'])} probability outputs")
    print("The first fold is an integration check, not the complete model-performance study.")

    print("\nMODELLING HANDOFF")
    print("Data: data/study/clean/pit_departures.parquet, alongside manifest.json")
    print(f"Use the {len(summary['default_predictors'])} default allowlisted features; DepDel15 is y, never X.")
    print("Definitions: variableDictionary.md; full results: pipelineValidation.md")
    print("Documented limits:")
    for limit in summary["limits"]:
        print(f"  - {limit}")
    print(f"\nEvidence: {results_dir / 'readiness.json'}")
    print(f"Detailed monthly counts: {results_dir / 'coverage_monthly.csv'}")
    print(f"Monthly missingness: {results_dir / 'feature_missingness_monthly.csv'}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=Path("results/study"),
                        help="Folder containing saved readiness reports and their manifest")
    args = parser.parse_args(argv)
    try:
        print_modelling_summary(args.results_dir)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Unable to print modelling summary: {error}\n")


if __name__ == "__main__":
    main()
