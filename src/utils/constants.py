"""Shared paths and settings for raw data acquisition."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "data"
RAW_DATA_PATH = DATA_PATH / "raw"
ASOS_DATA_PATH = RAW_DATA_PATH / "asos"

BTS_COLUMNS = [
    "Year", "Month", "DayofMonth", "DayOfWeek", "FlightDate"
    "Reporting_Airline", "Flight_Number_Reporting_Airline", "Tail_Number",
    "Origin", "Dest",
    "CRSDepTime", "CRSArrTime", "DepTime", "ArrTime", "CRSElapsedTime", "ActualElapsedTime", "AirTime"
    "TaxiOut", "WheelsOff", "WheelsOn", "TaxiIn",
    "DepDelay", "ArrDelay", "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay"
    "Distance",
    "Cancelled", "CancellationCode", "Diverted", 
]

ASOS_FIELDS = (
    "tmpf", "dwpf", "drct", "sknt", "gust", "vsby", "wxcodes", "p01i",
    "skyc1", "skyl1", "skyc2", "skyl2", "skyc3", "skyl3", "skyc4", "skyl4",
    "ice_accretion_1hr", "ice_accretion_3hr",
)
ASOS_COLUMNS = ["station", "valid", *ASOS_FIELDS, "trace_precip", "precip_inches"]
