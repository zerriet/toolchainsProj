from .loadData import load_flight_month
from .processData import add_retrospective_cancellation_feature, save_normalized_flight_month
from .queryData import connect_flight_data, print_example_queries


def main() -> None:
    year, month = 2025, 1
    departures, cancellations = load_flight_month(year, month)
    departures_path, cancellations_path = save_normalized_flight_month(
        departures, cancellations, year, month
    )
    with connect_flight_data(departures_path, cancellations_path) as connection:
        print_example_queries(connection)
    featured_departures = add_retrospective_cancellation_feature(departures, cancellations)
    print(f"PIT rows with retrospective cancellation feature: {len(featured_departures)}")
    preview_columns = [
        "FlightDate", "Reporting_Airline", "Dest", "Cancelled", "DepDel15",
        "scheduled_departure_utc", "prediction_cutoff_utc",
        "retrospective_same_day_prior_cancellations",
    ]
    print(featured_departures[preview_columns].head().to_string(index=False))
    print("\nNormalized column types:")
    print(featured_departures[preview_columns].dtypes.to_string())
    print(
        "The cancellation count uses final BTS status. Use it for retrospective "
        "exploration only until cancellation announcement times are available."
    )


if __name__ == "__main__":
    main()
