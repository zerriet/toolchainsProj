"""Validate and preprocess monthly datasets, then build monthly feature Parquets."""

import argparse
import sys
from pathlib import Path

from tqdm import tqdm

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data_preparation.features import build_features
from src.data_preparation.preprocess import preprocess_asos, preprocess_bts, preprocess_runways
from src.data_preparation.validated_raw import available_months, load_asos, load_bts, load_runways


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)

    months = available_months()
    tqdm.write("Validating runways and preparing open-runway headings and counts")
    runways = preprocess_runways(load_runways())
    with tqdm(months, desc="Preparing features", unit="month") as progress:
        for month in progress:
            progress.set_postfix_str(month.label)
            tqdm.write(f"{month.label}: validating and preprocessing BTS and ASOS")
            flights = preprocess_bts(load_bts(month=month), month=month)
            weather = preprocess_asos(load_asos(month=month), month=month)
            features = build_features(flights, weather, runways, verbose=True, month=month)
            tqdm.write(f"Saved {features.height:,} rows × {features.width} columns to {month.features_path()}")
            del features, flights, weather
    return 0


if __name__ == "__main__":
    sys.exit(main())
