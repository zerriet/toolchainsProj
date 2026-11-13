# BTS flight data fields

Each row in the Reporting Carrier On-Time Performance file represents a scheduled
domestic nonstop flight leg. The monthly Parquet file retains all 109 named BTS
fields. Clock fields use local time at the relevant airport in `HHMM` format.
Duration and delay fields use minutes unless noted.

## Reporting airline and flight number

`Reporting_Airline` identifies the carrier reporting the flight to BTS.
`Flight_Number_Reporting_Airline` is the flight number under that carrier's code.
For example, `AA` and `1` together give **AA 1**. The same flight number can
appear on multiple dates and legs. `Tail_Number` identifies the physical aircraft,
which can change between flights with the same flight number.

BTS uses the reporting carrier code to distinguish airlines historically, even
when a familiar IATA designator has been reassigned. In a codeshare, the airline
code on a passenger's ticket can differ from the reporting carrier's code.

## Date, carrier, and aircraft

| Field | Meaning |
| --- | --- |
| `Year`, `Quarter`, `Month` | Calendar year, quarter (1–4), and month (1–12). |
| `DayofMonth`, `DayOfWeek` | Day of the month and weekday number (Monday = 1, Sunday = 7). |
| `FlightDate` | Service date of the flight. |
| `Reporting_Airline` | BTS carrier code designed to distinguish reporting airlines across years. |
| `DOT_ID_Reporting_Airline` | Numeric U.S. DOT identifier for the carrier reporting under the same operating certificate. |
| `IATA_CODE_Reporting_Airline` | IATA airline designator, such as `AA` or `DL`. |
| `Flight_Number_Reporting_Airline` | Flight number associated with the reporting carrier. |
| `Tail_Number` | Aircraft registration, when reported. |

## Airports

| Fields | Meaning |
| --- | --- |
| `Origin`, `Dest` | Scheduled origin and destination airport codes, such as `PIT` and `JFK`. |
| `OriginAirportID`, `DestAirportID` | DOT airport identifiers used to track airports across code changes. |
| `OriginAirportSeqID`, `DestAirportSeqID` | DOT identifiers for time-specific versions of airport records. |
| `OriginCityMarketID`, `DestCityMarketID` | DOT market identifiers that group airports serving the same city market. |
| `OriginCityName`, `DestCityName` | City names associated with the airports. |
| `OriginState`, `DestState` | State or territory abbreviations. |
| `OriginStateFips`, `DestStateFips` | Federal codes for the states or territories. |
| `OriginStateName`, `DestStateName` | Full state or territory names. |
| `OriginWac`, `DestWac` | BTS World Area Codes for the airports' geographic areas. |

## Schedule, actual times, and delays

CRS stands for Computer Reservations System and identifies the published schedule fields.

| Fields | Meaning |
| --- | --- |
| `CRSDepTime`, `CRSArrTime` | Scheduled gate departure and arrival clock times. |
| `DepTime`, `ArrTime` | Actual gate departure and arrival clock times. |
| `DepDelay`, `ArrDelay` | Actual time minus scheduled time. Negative values indicate early events. |
| `DepDelayMinutes`, `ArrDelayMinutes` | Delay with early values set to zero. |
| `DepDel15`, `ArrDel15` | For recorded outcomes, `1` means at least 15 minutes late and `0` means under 15 minutes late. |
| `DepartureDelayGroups`, `ArrivalDelayGroups` | Coded 15-minute delay buckets, with end buckets for very early and very late events. |
| `DepTimeBlk`, `ArrTimeBlk` | Hour-long buckets based on scheduled departure and arrival times. |
| `TaxiOut`, `TaxiIn` | Time from gate departure to takeoff and from touchdown to gate arrival, respectively. |
| `WheelsOff`, `WheelsOn` | Actual takeoff and touchdown clock times. |
| `CRSElapsedTime`, `ActualElapsedTime` | Scheduled and actual gate-to-gate durations. |
| `AirTime` | Time airborne between takeoff and touchdown. |
| `Flights` | Number of flights represented by the row, normally `1`. |
| `Distance`, `DistanceGroup` | Scheduled airport-to-airport distance in miles and its 250-mile bucket. |

## Cancellations, causes, and gate returns

| Field | Meaning |
| --- | --- |
| `Cancelled` | `1` for a cancelled flight, otherwise `0`. |
| `CancellationCode` | Reported cause. `A` = carrier, `B` = weather, `C` = National Airspace System, `D` = security. |
| `Diverted` | `1` for a diverted flight, otherwise `0`. |
| `CarrierDelay` | Delay attributed to the carrier, such as crew or maintenance issues. |
| `WeatherDelay` | Delay attributed to extreme weather under BTS reporting rules. |
| `NASDelay` | Delay attributed to the National Airspace System, including traffic management, airport operations, and some weather-related restrictions. |
| `SecurityDelay` | Delay attributed to security issues. |
| `LateAircraftDelay` | Delay attributed to the aircraft arriving late from a previous flight. |
| `FirstDepTime` | First actual gate departure clock time when gate-return reporting applies. |
| `TotalAddGTime`, `LongestAddGTime` | Total and longest single period away from the origin gate for reportable gate returns or cancellations. |

The delay cause fields are assigned after the flight outcome. `WeatherDelay`
records the carrier's attribution. The ASOS files contain observed weather.

## Diversions

| Field | Meaning |
| --- | --- |
| `DivAirportLandings` | Count of diversion landings. BTS also uses `9` for flights cancelled after an airborne return to origin. |
| `DivReachedDest` | Indicates whether a diverted flight eventually reached its scheduled destination. |
| `DivActualElapsedTime` | Actual elapsed time when a diverted flight eventually reached its scheduled destination. |
| `DivArrDelay` | Arrival delay when a diverted flight eventually reached its scheduled destination. |
| `DivDistance` | Distance in miles from the final diversion airport to the scheduled destination. Zero if the flight reached its scheduled destination. |

Each of the eight fields below appears for diversion slots `1` through `5`.
For example, `Div1Airport` records the first diversion airport.

| Field pattern | Meaning |
| --- | --- |
| `Div{n}Airport` | Airport code for diversion stop `n`. |
| `Div{n}AirportID` | DOT airport identifier. |
| `Div{n}AirportSeqID` | Time-specific DOT airport identifier. |
| `Div{n}WheelsOn`, `Div{n}WheelsOff` | Local touchdown and subsequent takeoff clock times. |
| `Div{n}TotalGTime`, `Div{n}LongestGTime` | Total and longest single period away from the gate at the diversion airport. |
| `Div{n}TailNum` | Aircraft registration associated with that diversion stop. |

[BTS TranStats field definitions](https://transtats.bts.gov/DL_SelectFields.aspx?QO_fu146_anzr=b0-gvzr+cr4s14zn0pr&gnoyr_VQ=FGJ) ·
[BTS 2025 reporting directive](https://www.bts.gov/explore-topics-and-geography/modes/aviation/number-39-technical-directive-reporting-time)
