"""Shared paths, settings and field names for the data pipeline."""

from datetime import timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = PROJECT_ROOT / "data"
RAW_DATA_PATH = DATA_PATH / "raw"
FILTERED_DATA_PATH = DATA_PATH / "filtered"
PROCESSED_DATA_PATH = DATA_PATH / "clean"  # the table the models are trained on
QUARANTINE_PATH = DATA_PATH / "quarantine"
FEATURES_PATH = PROCESSED_DATA_PATH / "pit_departures.parquet"
ROW_COUNTS_PATH = PROCESSED_DATA_PATH / "row_counts.csv"
MANIFEST_PATH = PROCESSED_DATA_PATH / "manifest.json"

# Airports whose departures are prediction targets. Feature code is keyed by
# origin, so adding airports changes the target population, not the logic.
TARGET_AIRPORTS = ("PIT",)

# Prediction time is two hours before scheduled departure. An observed event
# (a weather report, a gate departure, an arrival) is usable only if it
# happened at least REALTIME_LAG before the cutoff. Both the lag and the
# weather age limit are stated assumptions: BTS and IEM record when events
# happened, not when they were published.
PREDICTION_HORIZON = timedelta(hours=2)
REALTIME_LAG = timedelta(minutes=10)
WEATHER_MAX_AGE = timedelta(hours=3)
INBOUND_MAX_GAP = timedelta(hours=12)
LATE_THRESHOLD_MINUTES = 15.0

SCHEDULED_DEPARTURE = "UTC_CRSDepTime"
TARGET = "dep_delay_minutes"

# Columns for joining, fold construction and label timing. They are never
# model inputs.
KEY_COLUMNS = (
    "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin",
    SCHEDULED_DEPARTURE, "cutoff_utc", "label_known_utc",
)

# Model inputs by tier, following the proposal and Xinran's specification
# (13 November). Each column sits in the tier its information comes from.
# Tiers are cumulative when used: tier 2 means t1 + t2, and so on.
FEATURE_TIERS = {
    "t1_schedule": (
        "Reporting_Airline", "Dest", "Distance", "sched_hour_local", "weekday", "month",
        "first_flight_of_day", "sched_departures_30m", "sched_arrivals_30m",
    ),
    "t2_airport_today": (
        "day_n_scheduled_before_cutoff", "day_n_departed", "day_mean_dep_delay_min",
        "day_frac_late", "day_n_waiting",
        "recent_n_departed", "recent_mean_dep_delay_min", "recent_frac_late",
    ),
    "t3_inbound": (
        "has_inbound", "in_status", "in_known_delay_min", "in_sched_turnaround_min",
    ),
    "t4_weather": (
        "wx_tmpf", "wx_dwpf", "wx_sknt", "wx_gust_filled", "wx_vsby", "wx_p01i",
        "wx_precip_trace", "wx_ceiling_ft_filled", "wx_ceiling_layer",
        "wx_rain", "wx_snow", "wx_thunder", "wx_fog_mist",
        "wx_runway_wind_angle_filled", "wx_age_min",
    ),
}
FEATURE_COLUMNS = tuple(column for columns in FEATURE_TIERS.values() for column in columns)

# Inbound aircraft status at the cutoff. "airborne" means the inbound left its
# origin gate (BTS DepTime); BTS has no wheels-off status in real time.
INBOUND_STATUSES = ("arrived", "airborne", "overdue", "not_due", "none")

# Deliberately ignore the cutoff. Use only to measure how much a leak would
# inflate the score; never in honest evaluation.
LEAKY_COLUMNS = (
    "leak_day_frac_late", "leak_in_arr_delay_min",
    "leak_day_n_cancelled_before_cutoff", "leak_in_cancelled",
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
    "DepDelay", "DepDel15", "ArrDelay",
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
    "Distance",
    "Cancelled", "CancellationCode", "Diverted",
]

# All four sky layers are needed: the ceiling is the lowest broken, overcast
# or obscured layer, which may be reported third or fourth.
ASOS_FIELDS = (
    "tmpf", "dwpf", "drct", "sknt", "gust", "vsby", "wxcodes", "p01i",
    "skyc1", "skyl1", "skyc2", "skyl2", "skyc3", "skyl3", "skyc4", "skyl4",
)
ASOS_COLUMNS = ["station", "valid", *ASOS_FIELDS]
