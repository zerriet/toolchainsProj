"""Write llm/calls.jsonl: every Gemma call behind a reported LLM number.

  uv run python scripts/13_export_llm_calls.py

Reads the saved replies of the two full-cohort runs (results/llm/raw.jsonl,
results/llm_multiclass/raw.jsonl) and rebuilds each request exactly as
08_llm_icl.py sent it. Rebuilding is exact because the feature table and the
prompt code are byte-identical to the run (both fingerprints are checked).

Outputs (llm/):
  calls.jsonl          one line per call: provider, model + digest, request
                       options, run date window, the full user prompt, a
                       reference to the system prompt, the raw response, the
                       parsed probability and the observed outcome (label)
  system_prompts.json  each distinct system prompt, keyed by its SHA-256
                       (it varies only by the training-period base rate)
  run_config_<task>.json  the run settings, identity and test rows from 08_llm_icl.py
                       (scripts/reproduce_results.py feeds these back to 09)
"""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.llm.icl import (MC_FORMAT, flight_row, system_prompt, system_prompt_multiclass,
                         user_prompt, user_prompt_multiclass)
from src.ml_model.folds import load_table
from src.utils.constants import FEATURES_PATH

OUT = ROOT / "llm"
OLLAMA_VERSION = "0.40.16"  # server version reported by /api/version during both runs
# Run segments, UTC, from results/synchronized/status.json. Each run was resumed
# once; replies are appended in order, so the first N lines are segment 1.
# (Per-call timestamps were not logged, so a call's date is its segment window.)
SEGMENTS = {
    "binary": [(1961, "2026-11-17T15:50:56Z", "2026-11-17T16:06:00Z"),
               (None, "2026-11-17T16:13:04Z", "2026-11-18T00:22:18Z")],
    "multiclass": [(24133, "2026-11-18T00:22:18Z", "2026-11-18T07:00:00Z"),
                   (None, "2026-11-18T07:05:31Z", "2026-11-18T19:40:16Z")],
}
RUNS = {"binary": ROOT / "results/llm", "multiclass": ROOT / "results/llm_multiclass"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    df = load_table()
    features_sha = sha256(FEATURES_PATH.read_bytes())
    prompt_sha = sha256((ROOT / "scripts/08_llm_icl.py").read_bytes() + (ROOT / "src/llm/icl.py").read_bytes())
    OUT.mkdir(exist_ok=True)
    systems: dict[str, str] = {}
    n_written = 0
    with (OUT / "calls.jsonl").open("w") as out:
        for task, folder in RUNS.items():
            config = json.loads((folder / "run_config.json").read_text())
            identity = config["run_identity"]
            # Exact rebuild is only valid on the same table and prompt code as the run.
            if identity["features_sha256"] != features_sha or identity["prompt_sha256"] != prompt_sha:
                sys.exit(f"{task}: feature table or prompt code differs from the run; cannot rebuild prompts")
            (OUT / f"run_config_{task}.json").write_text(json.dumps(config, indent=2) + "\n")
            model = identity["models"][0]
            digest = identity["model_digests"][model]
            lines = (folder / "raw.jsonl").read_text().splitlines()
            for index, line in enumerate(lines):
                rec = json.loads(line)
                row = df.loc[rec["row"]]
                if row["flight_id"] != rec["flight_id"]:
                    sys.exit(f"{task} line {index}: flight identity mismatch")
                if task == "binary":
                    system = system_prompt(rec["base_rate"])
                    user = user_prompt([], flight_row(row))
                    num_predict, fmt = 16, None
                else:
                    system = system_prompt_multiclass(np.array(rec["base_rates"]))
                    user = user_prompt_multiclass([], flight_row(row))
                    num_predict, fmt = 96, MC_FORMAT
                system_id = sha256(system.encode())
                systems.setdefault(system_id, system)
                end, start_utc, end_utc = next(s for s in SEGMENTS[task] if s[0] is None or index < s[0])
                call = {
                    "call_id": f"{task}-{index:05d}",
                    "task": task,
                    "provider": f"Ollama {OLLAMA_VERSION} (local, no API key)",
                    "model": model,
                    "model_digest": digest,
                    "date_utc": {"run_segment_start": start_utc, "run_segment_end": end_utc},
                    "request": {
                        "endpoint": "/api/chat", "think": False, "stream": False, "format": fmt,
                        "options": {"temperature": 0, "num_ctx": identity["num_ctx"], "num_predict": num_predict},
                        "messages": [{"role": "system", "system_prompt_sha256": system_id},
                                     {"role": "user", "content": user}],
                    },
                    "raw_response": rec["reply"],
                    "done_reason": rec["done_reason"],
                    "prompt_tokens": rec["prompt_tokens"],
                    "output_tokens": rec["output_tokens"],
                    "wall_s": round(rec["wall_s"], 3),
                    "parsed": {"p_late15": rec["p"], **({"probs": rec["probs"]} if "probs" in rec else {})},
                    "flight_id": rec["flight_id"],
                    # For scripts/reproduce_results.py: rebuild 09's input exactly.
                    "config": rec["config"], "table_row": int(rec["row"]), "month_start": rec["month"],
                    **({"base_rate": rec["base_rate"]} if task == "binary" else {"base_rates": rec["base_rates"]}),
                    "flight_date": str(row["FlightDate"])[:10],
                    "test_month": rec["month"][:7],
                    # Observed outcome from BTS: binary 1 = departed 15+ min late;
                    # multiclass 0 = under 15, 1 = 15-59, 2 = 60+ min late.
                    "label": int(rec["y"]),
                    "dep_delay_minutes": float(row["dep_delay_minutes"]),
                }
                out.write(json.dumps(call, separators=(",", ":")) + "\n")
                n_written += 1
    (OUT / "system_prompts.json").write_text(json.dumps(systems, indent=2) + "\n")
    print(f"wrote {n_written:,} calls and {len(systems)} distinct system prompts to {OUT}")


if __name__ == "__main__":
    main()
