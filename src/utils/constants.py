"""Shared paths and field names for the data pipeline."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = PROJECT_ROOT / "data"
RAW_DATA_PATH = DATA_PATH / "raw"
FILTERED_DATA_PATH = DATA_PATH / "filtered"
PROCESSED_DATA_PATH = DATA_PATH / "processed"
FEATURES_PATH = PROCESSED_DATA_PATH / "features.parquet"
SPLIT_DATA_PATH = DATA_PATH / "split"

SPLITS = ("train", "val", "test")
DEFAULT_RATIOS = (0.8, 0.1, 0.1)
SCHEDULED_DEPARTURE = "UTC_CRSDepTime"
TARGET = "dep_delay_minutes"

# Allowlist inputs so newly added processed fields default to analysis metadata.
FEATURE_COLUMNS = (
    "Year", "Month", "DayofMonth", "DayOfWeek", "FlightDate",
    "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest",
    "CRSDepTime", "CRSArrTime", "Distance",
    SCHEDULED_DEPARTURE, "UTC_CRSElapsedTime", "UTC_CRSArrTime",
    "station", "tmpf", "dwpf", "sknt", "gust", "vsby", "wxcodes",
    "skyc1", "skyl1", "skyc2", "skyl2", "trace_precip", "precip_inches", "freshness",
    "scheduled_turnaround", "has_previous_flight", "previous_leg_arrived_by_cutoff",
    "scheduled_departure_count", "scheduled_arrival_count", "recent_departure_count",
    "avg_dep_delay_minutes", "recent_departure_delay_rate",
    "open_runway_count", "min_runway_wind_angle",
)

ASOS_DATA_PATH = RAW_DATA_PATH / "asos"
RUNWAYS_PATH = RAW_DATA_PATH / "runways.csv"

RUNWAY_COLUMNS = ["airport_ident", "closed", "le_ident", "he_ident",
                  "le_heading_degT", "he_heading_degT"]

BTS_COLUMNS = [
    "Year", "Month", "DayofMonth", "DayOfWeek", "FlightDate",
    "Reporting_Airline", "Flight_Number_Reporting_Airline", "Tail_Number",
    "Origin", "Dest",
    "CRSDepTime", "CRSArrTime", "DepTime", "ArrTime", "CRSElapsedTime", "ActualElapsedTime", "AirTime",
    "TaxiOut", "WheelsOff", "WheelsOn", "TaxiIn",
    "DepDelay", "ArrDelay", "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
    "Distance",
    "Cancelled", "CancellationCode", "Diverted",
]

ASOS_FIELDS = (
    "tmpf", "dwpf", "drct", "sknt", "gust", "vsby", "wxcodes", "p01i",
    "skyc1", "skyl1", "skyc2", "skyl2",
)
ASOS_COLUMNS = ["station", "valid", *ASOS_FIELDS, "trace_precip", "precip_inches"]
