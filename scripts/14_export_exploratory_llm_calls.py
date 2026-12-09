"""Write llm/exploratory/: every call of Andrew Liao's exploratory LLM study.

  uv run python scripts/14_export_exploratory_llm_calls.py [path/to/raw.jsonl]

The study (revisionHistory R18-R19) scored five Gemma 4 sizes on 1,000 sampled
test flights (50 per month, 2025-01..2026-08) with 0-256 labelled examples, and
thinking budgets on 100-flight subsets. Its numbers in our report and talk
(e.g. Gemma 26B 0.785 [0.751, 0.820]; thinking 0.709 -> 0.792) come from these
calls. Input: llm/exploratory/original/{raw.jsonl, run_config.json}, as received.

The study did not store prompts. They are rebuilt here by the same code and
seeded sampling: the plan reproduces the run's recorded test rows exactly, and
replayed prompts match the logged prompt token counts. Because a 256-example
prompt is ~150 KB, each month's examples are stored once (example_sets.json)
and each call references them; scripts/show_llm_prompt.py prints any call's
full messages.
"""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.llm.icl import flight_row, system_prompt
from src.ml_model.folds import load_table, monthly_folds
from src.ml_model.tasks import make_labels
from src.utils.constants import TARGET

SOURCE = ROOT / "llm/exploratory/original"  # Andrew's files as received
OUT = ROOT / "llm/exploratory"
DATE = "2026-11-14 to 2026-11-15 (revisionHistory R18-R19; per-call timestamps not logged)"


def main() -> None:
    raw = Path(sys.argv[1]) if len(sys.argv) > 1 else SOURCE / "raw.jsonl"
    config = json.loads((raw.parent / "run_config.json").read_text())
    spec = importlib.util.spec_from_file_location("icl08", ROOT / "scripts/08_llm_icl.py")
    icl08 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(icl08)

    df = load_table()
    y = make_labels(df[TARGET].to_numpy(), "binary")
    folds = monthly_folds(df, config["first"], "2026-08")
    plan = {p["month"]: p for p in icl08.plan(df, folds, config["per_month"], max(config["shots"]), "binary")}
    # Seeded sampling must reproduce the run's own record of its test flights.
    for month, rows in config["test_rows"].items():
        if sorted(plan[month]["test"].tolist()) != sorted(rows):
            sys.exit(f"{month}: rebuilt test rows differ from the run; cannot rebuild prompts")

    OUT.mkdir(parents=True, exist_ok=True)
    examples = {m: [[flight_row(df.loc[i]), int(y[i])] for i in p["examples"]] for m, p in plan.items()}
    (OUT / "example_sets.json").write_text(json.dumps(examples) + "\n")
    systems: dict[str, str] = {}
    n = 0
    with raw.open() as src, (OUT / "calls.jsonl").open("w") as out:
        for index, line in enumerate(src):
            rec = json.loads(line)
            row = df.loc[rec["row"]]
            if int(y[rec["row"]]) != rec["y"]:
                sys.exit(f"line {index}: label differs from the feature table")
            month = rec["month"]
            system = system_prompt(plan[month]["base"])
            system_id = hashlib.sha256(system.encode()).hexdigest()
            systems.setdefault(system_id, system)
            budget = 0 if rec["think"] == "off" else int(rec["think"])
            call = {
                "call_id": f"explore-{index:05d}",
                "study": "exploratory, binary (Andrew Liao); sampled test flights",
                "task": "binary",
                "provider": "Ollama (local, no API key; server version not recorded)",
                "model": rec["model"],
                "model_digest": None,  # not recorded by the original run
                "date_utc": DATE,
                "request": {
                    "endpoint": "/api/chat", "think": budget > 0, "stream": False, "format": None,
                    "options": {"temperature": 0, "num_ctx": config["num_ctx"],
                                "num_predict": budget + 32 if budget else 16},
                    "messages": [
                        {"role": "system", "system_prompt_sha256": system_id},
                        {"role": "user", "assembled_by": "src.llm.icl.user_prompt(examples, target)",
                         "examples_ref": {"month": month, "first_k": rec["k"]},
                         "target_row": flight_row(row)},
                    ],
                },
                "forced_followup": bool(rec["forced"]),  # thinking ran out; a second request
                # appended FORCE_ANSWER with the model's thinking, which was not logged
                "raw_response": rec["reply"],
                "done_reason": rec["done_reason"],
                "prompt_tokens": rec["prompt_tokens"],
                "output_tokens": rec["output_tokens"],
                "thinking_chars": rec["thinking_chars"],
                "wall_s": round(rec["wall_s"], 3),
                "parsed": {"p_late15": rec["p"]},
                "config": rec["config"],
                "flight_id": row["flight_id"],
                "flight_date": str(row["FlightDate"])[:10],
                "test_month": month[:7],
                "table_row": int(rec["row"]),
                "base_rate": rec["base_rate"],
                "label": int(rec["y"]),  # observed: 1 = departed 15+ min late
            }
            out.write(json.dumps(call, separators=(",", ":")) + "\n")
            n += 1
    (OUT / "system_prompts.json").write_text(json.dumps(systems, indent=2) + "\n")
    (OUT / "run_config.json").write_text(json.dumps(config, indent=2) + "\n")
    print(f"wrote {n:,} exploratory calls, {len(examples)} example sets and "
          f"{len(systems)} system prompts to {OUT}")


if __name__ == "__main__":
    main()
