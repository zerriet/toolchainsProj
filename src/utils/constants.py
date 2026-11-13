"""Shared paths and field names for the data pipeline."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = PROJECT_ROOT / "data"
RAW_DATA_PATH = DATA_PATH / "raw"
FILTERED_DATA_PATH = DATA_PATH / "filtered"
PROCESSED_DATA_PATH = DATA_PATH / "processed"
FEATURES_PATH = PROCESSED_DATA_PATH / "features.parquet"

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
