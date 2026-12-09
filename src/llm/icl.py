"""In-context learning (ICL) prompts for the binary >= 15-minute task.

Flights are written as CSV rows with the same honest t1..t4 features the trees
see. Example sets are nested and class-balanced: the first k examples of a
month's list are always k/2 late and k/2 on time, so a 16-shot prompt extends
the 4-shot one. That isolates the number of examples, and lets Ollama reuse
the shared prompt prefix.
"""

import json
import math
import re

import numpy as np
import pandas as pd

from src.dataset import tier_columns

FEATURES = list(tier_columns(4))

LEGEND = {
    "Reporting_Airline": "carrier code",
    "Dest": "destination airport",
    "Distance": "miles",
    "sched_hour_local": "scheduled departure hour, PIT local time",
    "weekday": "1 = Monday .. 7 = Sunday",
    "month": "1-12",
    "first_flight_of_day": "1 if the aircraft has no earlier arrival at PIT that day",
    "sched_departures_30m": "other PIT departures scheduled within 30 min",
    "sched_arrivals_30m": "PIT arrivals scheduled within 30 min",
    "day_n_scheduled_before_cutoff": "PIT departures today scheduled before the prediction time",
    "day_n_departed": "of those, how many have left the gate",
    "day_mean_dep_delay_min": "mean delay (min) of today's departed PIT flights",
    "day_frac_late": "share of today's departed PIT flights 15+ min late",
    "day_n_waiting": "today's earlier PIT flights not yet departed",
    "recent_n_departed": "PIT departures in the last ~2 h",
    "recent_mean_dep_delay_min": "their mean delay (min)",
    "recent_frac_late": "their share 15+ min late",
    "has_inbound": "1 if the incoming aircraft is known",
    "in_status": "incoming aircraft: arrived / airborne / overdue / not_due / none",
    "in_known_delay_min": "incoming aircraft's known delay (min)",
    "in_sched_turnaround_min": "scheduled minutes between its arrival and this departure",
    "wx_tmpf": "temperature F",
    "wx_dwpf": "dew point F",
    "wx_sknt": "wind knots",
    "wx_gust_filled": "gust knots",
    "wx_vsby": "visibility miles",
    "wx_p01i": "precipitation inches",
    "wx_precip_trace": "1 if trace precipitation",
    "wx_ceiling_ft_filled": "cloud ceiling feet (12000 = none)",
    "wx_ceiling_layer": "1 if a ceiling was reported",
    "wx_rain": "1 if rain", "wx_snow": "1 if snow", "wx_thunder": "1 if thunder",
    "wx_fog_mist": "1 if fog or mist",
    "wx_runway_wind_angle_filled": "degrees between wind and the best runway",
    "wx_age_min": "age of the weather report (min)",
}
assert set(LEGEND) == set(FEATURES), set(FEATURES) ^ set(LEGEND)

HEADER = ",".join(FEATURES)
QUESTION = "Probability that this flight departs 15+ minutes late?"


def _cell(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA:
        return "NA"
    if isinstance(v, (float, np.floating)):
        s = f"{v:.2f}".rstrip("0").rstrip(".")
        return "0" if s == "-0" else s
    return str(v)


def flight_row(row: pd.Series) -> str:
    return ",".join(_cell(row[c]) for c in FEATURES)


def system_prompt(base_rate: float) -> str:
    legend = "\n".join(f"- {c}: {d}" for c, d in LEGEND.items())
    return (
        "You predict whether a commercial flight departing Pittsburgh (PIT) will leave the gate "
        "15 or more minutes late. The prediction is made 2 hours before scheduled departure, and "
        "every feature uses only information available at that time.\n\n"
        f"Flights are CSV rows with these columns:\n{legend}\n\n"
        f"Historically {base_rate:.0%} of PIT departures leave 15+ minutes late.\n"
        "Reply with only the probability, a number between 0 and 1."
    )


def user_prompt(examples: list[tuple[str, int]], target: str) -> str:
    parts = []
    if examples:
        parts.append("Past flights with known outcomes (late = 1 if it departed 15+ min late). "
                     "They were chosen to be half late and half on time, so they do not show "
                     "the real late rate.\n" + HEADER + ",late\n"
                     + "\n".join(f"{r},{y}" for r, y in examples))
    parts.append("Flight to predict:\n" + HEADER + "\n" + target + "\n\n" + QUESTION)
    return "\n\n".join(parts)


def nested_balanced(late: np.ndarray, on_time: np.ndarray, k_max: int,
                    rng: np.random.Generator) -> np.ndarray:
    """Row ids whose every even-length prefix is half late, half on time."""
    pairs = k_max // 2
    a = rng.choice(late, pairs, replace=False)
    b = rng.choice(on_time, pairs, replace=False)
    order = []
    for x, z in zip(a, b):
        order.extend([x, z] if rng.random() < 0.5 else [z, x])
    return np.array(order)


# ----- three classes: under 15, 15-59, 60+ minutes (src/ml_model/tasks.py) -----

CLASS_KEYS = ("under_15", "from_15_to_59", "60_plus")
CLASS_TEXT = ("under_15 = under 15 minutes late (including early)",
              "from_15_to_59 = 15 to 59 minutes late", "60_plus = 60 or more minutes late")
# Ollama structured output: the reply must be this JSON object.
MC_FORMAT = {"type": "object", "properties": {k: {"type": "number"} for k in CLASS_KEYS},
             "required": list(CLASS_KEYS)}


def system_prompt_multiclass(base_rates) -> str:
    legend = "\n".join(f"- {c}: {d}" for c, d in LEGEND.items())
    rates = ", ".join(f"{r:.0%} {k}" for k, r in zip(CLASS_KEYS, base_rates))
    return (
        "You predict how late a commercial flight departing Pittsburgh (PIT) will leave the gate. "
        "The prediction is made 2 hours before scheduled departure, and every feature uses only "
        "information available at that time.\n\n"
        f"Delay classes: {'; '.join(CLASS_TEXT)}.\n\n"
        f"Flights are CSV rows with these columns:\n{legend}\n\n"
        f"Historically PIT departures are {rates}.\n"
        "Reply with only a JSON object giving the probability of each class, for example "
        '{"under_15": 0.8, "from_15_to_59": 0.15, "60_plus": 0.05}. '
        "Each probability is between 0 and 1 and the three add up to 1."
    )


def user_prompt_multiclass(examples: list[tuple[str, int]], target: str) -> str:
    parts = []
    if examples:
        parts.append("Past flights with known outcomes (delay_class: under_15, from_15_to_59 or "
                     "60_plus). They were chosen to be one third of each class, so they do "
                     "not show the real class rates.\n" + HEADER + ",delay_class\n"
                     + "\n".join(f"{r},{CLASS_KEYS[y]}" for r, y in examples))
    parts.append("Flight to predict:\n" + HEADER + "\n" + target + "\n\n"
                 "Probabilities of the three delay classes, as JSON?")
    return "\n\n".join(parts)


def nested_stratified(groups: list[np.ndarray], k_max: int, rng: np.random.Generator) -> np.ndarray:
    """Row ids in blocks of one per group (random order inside a block), so every
    prefix whose length is a multiple of len(groups) is balanced across groups."""
    per = k_max // len(groups)
    draws = [rng.choice(g, per, replace=False) for g in groups]
    return np.array([x for block in zip(*draws) for x in rng.permutation(block)])


_NUMBER = re.compile(r"(\d*\.\d+|\d+)\s*(%?)")


def parse_probabilities(text: str, tol: float = 0.05) -> list[float] | None:
    """[p_under_15, p_15_59, p_60_plus] from a JSON reply; None if unusable.

    Strict on purpose: every class must be present, each value must lie in [0, 1],
    and the raw values must sum to 1 within tol (then they are renormalized).
    Echoed class labels such as "0,1,2" are therefore rejected, not rescaled."""
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        obj = json.loads(m.group(0)) if m else None
        vals = [float(obj[k]) for k in CLASS_KEYS]
    except (ValueError, TypeError, KeyError):
        return None
    if any(not 0 <= v <= 1 for v in vals) or abs(sum(vals) - 1) > tol:
        return None
    return [v / sum(vals) for v in vals]


def parse_probability(text: str) -> float:
    """First number in the reply as a probability; NaN if there is none in [0, 1]."""
    m = _NUMBER.search(text or "")
    if not m:
        return float("nan")
    p = float(m.group(1))
    if m.group(2) or 1 < p <= 100:
        p /= 100
    return p if 0 <= p <= 1 else float("nan")


def reference_probs(df: pd.DataFrame, folds, predictions: pd.DataFrame,
                    models=("baseline", "lr__t4_weather", "hgb__t4_weather")) -> pd.DataFrame:
    """Class probabilities (<model>__p<c> columns) of Xinran's models for every
    test row, indexed like df.

    05_evaluate.py writes predictions in fold order with no flight id, so we
    rebuild that order and check dates and delays match row by row.
    """
    idx = np.concatenate([f.test_index for f in folds])
    if len(idx) != len(predictions):
        raise ValueError(f"{len(predictions)} reference rows, {len(idx)} test rows in the table")
    dates_ok = (pd.to_datetime(df.loc[idx, "FlightDate"]).dt.date.to_numpy()
                == pd.to_datetime(predictions["FlightDate"]).dt.date.to_numpy()).all()
    delays_ok = np.allclose(df.loc[idx, "dep_delay_minutes"].to_numpy(float),
                            predictions["dep_delay_minutes"].to_numpy(float), equal_nan=True)
    if not (dates_ok and delays_ok):
        raise ValueError("reference predictions do not line up with this feature table")
    if "flight_id" in predictions and "flight_id" in df:
        if not np.array_equal(df.loc[idx, "flight_id"].to_numpy(), predictions["flight_id"].to_numpy()):
            raise ValueError("reference flight identities do not match the feature table")
    cols = [c for c in predictions.columns if c.rsplit("__p", 1)[0] in models]
    return pd.DataFrame(predictions[cols].to_numpy(), columns=cols, index=idx)
