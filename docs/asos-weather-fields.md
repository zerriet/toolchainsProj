# IEM ASOS weather data fields

The downloader saves one Parquet file per station per UTC calendar year, such as
`data/raw/asos/PIT/pit_2025.parquet`. Each row is a routine or special METAR
observation from the Iowa Environmental Mesonet (IEM). Routine reports are
typically hourly, and special reports can appear between them. The Parquet
files preserve all returned reports, their UTC timestamps, and gaps in coverage.

## Observation and measurements

| Field | Meaning |
| --- | --- |
| `station` | IEM station identifier, such as `PIT` for Pittsburgh International Airport. |
| `valid` | Observation date and time, stored as a UTC timestamp. |
| `tmpf` | Air temperature in degrees Fahrenheit, typically measured about 2 meters above ground. |
| `dwpf` | Dew point in degrees Fahrenheit, typically measured about 2 meters above ground. It is the temperature at which the air would reach saturation if cooled at constant pressure. |
| `drct` | Direction the wind comes from, in degrees clockwise from true north. |
| `sknt` | Reported wind speed in knots. |
| `gust` | Reported wind gust speed in knots, when available. |
| `vsby` | Reported visibility in statute miles. |
| `wxcodes` | Space-separated METAR codes for weather at the time of observation. For example, `-RA BR` means light rain and mist. |
| `p01i` | Precipitation in inches since the station's previous hourly precipitation reset. The reset timing varies by station, so consecutive reports can cover overlapping periods. |
| `ice_accretion_1hr` | Reported ice buildup over one hour, in inches. |
| `ice_accretion_3hr` | Reported ice buildup over three hours, in inches. |

## Cloud layers

Coverage and height fields with the same number describe the same reported layer.
Heights are in feet above ground level. Common coverage codes are `FEW` (few),
`SCT` (scattered), `BKN` (broken), and `OVC` (overcast).

| Fields | Meaning |
| --- | --- |
| `skyc1`, `skyl1` | Coverage code and base height for the first reported layer. |
| `skyc2`, `skyl2` | Coverage code and base height for the second reported layer. |
| `skyc3`, `skyl3` | Coverage code and base height for the third reported layer. |
| `skyc4`, `skyl4` | Coverage code and base height for the fourth reported layer. |

For example, if a report has few clouds at 900 feet, a broken layer at
2,200 feet, and an overcast layer at 3,800 feet, the ceiling is 2,200 feet.
The broken layer is the lowest layer that qualifies as a ceiling.

## Missing values and trace precipitation

- IEM uses `M` for unavailable values. The downloader stores those as nulls
  in Parquet. A null can represent a missing
report value, a measurement the sensor did not report, or a value removed by
quality control.
- `T` in `p01i` or an ice accretion field means a trace amount below the
  measurable reporting threshold. These fields are stored as strings to
  preserve the distinction between trace, missing values, and numeric zero.
- Consecutive `p01i` values can include the same precipitation. Summing every  
report can overstate a daily total.

[IEM download variable definitions](https://mesonet.agron.iastate.edu/request/download.phtml) ·
[NOAA Aviation Weather Center METAR guide](https://aviationweather.gov/help/data/)
