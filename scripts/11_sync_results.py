"""Rebuild one 20-month evaluation cohort, including full-cohort Gemma inference.

Logs and resumable status: results/synchronized/. Old sampled LLM folders are
archived before inference. The interim tracked snapshot explicitly says LLM
pending; only the final export certifies both LLM tasks as complete.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGES = ("download", "prepare", "select", "binary", "multiclass", "mlp", "trained-export",
          "llm-binary", "llm-multiclass", "export", "figures", "analysis", "verify")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start-at", choices=STAGES, default=None)
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()
    work = ROOT / "results/synchronized"
    work.mkdir(parents=True, exist_ok=True)
    state_path = work / "status.json"
    state = json.loads(state_path.read_text()) if args.resume and state_path.exists() else {"stages": {}}
    python = [sys.executable, "-u"]
    inference = ["scripts/08_llm_icl.py", "--all-test-flights", "--models", "gemma4:26b", "--shots", "0",
                 "--think-budgets", "", "--num-ctx", "4096", "--workers", "2", "--hours", "168",
                 "--first", "2025-01", "--last", "2026-08"]
    commands = {
        "download": python + ["scripts/01_download.py", "--start", "2023-01", "--end", "2026-08", "--workers", "4"],
        "prepare": python + ["scripts/02_prepare_data.py", "--start", "2023-01", "--end", "2026-08"],
        "select": python + ["scripts/04_select.py"],
        "binary": python + ["scripts/05_evaluate.py", "--task", "binary", "--first", "2025-01", "--last", "2026-08"],
        "multiclass": python + ["scripts/05_evaluate.py", "--task", "multiclass", "--first", "2025-01", "--last", "2026-08"],
        "mlp": python + ["scripts/08_mlp.py", "--first", "2025-01", "--last", "2026-08"],
        "trained-export": python + ["scripts/10_export_dashboard.py", "--unified", "--allow-pending-llm"],
        "llm-binary": python + inference + ["--task", "binary"],
        "llm-multiclass": python + inference + ["--task", "multiclass"],
        "export": python + ["scripts/10_export_dashboard.py", "--unified"],
        "figures": python + ["scripts/06_figures.py"],
        "analysis": python + ["scripts/07_analysis.py"],
        "verify": python + ["scripts/12_verify_results.py"],
    }
    # A changed solver/prompt must not silently reuse a completed stage marker.
    sources = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
               for folder in (ROOT / "src", ROOT / "scripts") for p in sorted(folder.rglob("*.py"))}
    if args.resume and state.get("source_sha256") not in (None, sources):
        old = state.get("source_sha256", {})
        changed = {name for name in old.keys() | sources.keys() if old.get(name) != sources.get(name)}
        completed_scripts = {item["command"][2] for item in state["stages"].values()
                             if item.get("status") == "complete" and item["command"][2]
                             not in {"scripts/10_export_dashboard.py", "scripts/12_verify_results.py"}}
        for name in ("trained-export", "export", "verify"):
            item = state["stages"].get(name)
            if item and item["command"][2] in changed:
                item["status"] = "needs-refresh"
        unsafe = {name for name in changed if name.startswith("src/") or name in completed_scripts}
        # The LLM records the actual prompt/source digest when inference starts,
        # which may be later than the orchestrator's initial snapshot.
        if "scripts/08_llm_icl.py" in unsafe:
            prompt = hashlib.sha256((ROOT / "scripts/08_llm_icl.py").read_bytes() + (ROOT / "src/llm/icl.py").read_bytes()).hexdigest()
            configs = [ROOT / "results" / folder / "run_config.json" for folder in ("llm", "llm_multiclass")
                       if (ROOT / "results" / folder / "run_config.json").exists()]
            if configs and all(json.loads(p.read_text()).get("run_identity", {}).get("prompt_sha256") == prompt for p in configs):
                unsafe.remove("scripts/08_llm_icl.py")
        if unsafe:
            sys.exit(f"Completed model sources changed: {sorted(unsafe)}; review outputs before a new synchronization run")
        state["pending_source_updates"] = sorted(changed)
    state["source_sha256"] = sources
    start_at = args.start_at or state.get("entry_stage", next((s for s in STAGES if s in state["stages"]), "download"))
    state.setdefault("entry_stage", start_at)
    state["cohort_range"] = ["2025-01", "2026-08"]
    def save():
        state["updated_utc"] = datetime.now(UTC).isoformat()
        temporary = state_path.with_suffix(".json.part")
        temporary.write_text(json.dumps(state, indent=2) + "\n")
        temporary.replace(state_path)
    # Preserve legacy sampled inference; it is never resumed on the new table.
    for folder in (ROOT / "results/llm", ROOT / "results/llm_multiclass"):
        config = folder / "run_config.json"
        if folder.exists() and (not config.exists() or not json.loads(config.read_text()).get("all_test_flights")):
            archive = folder.with_name(folder.name + "_before_unified_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
            shutil.move(str(folder), archive)
            print(f"Archived sampled results: {archive}", flush=True)
    save()
    for stage in STAGES[STAGES.index(start_at):]:
        if args.resume and state["stages"].get(stage, {}).get("status") == "complete":
            print(f"Skipping completed stage {stage}", flush=True)
            continue
        print(f"=== {stage} ===", flush=True)
        entry = {"status": "running", "started_utc": datetime.now(UTC).isoformat(), "command": commands[stage]}
        state["stages"][stage] = entry
        save()
        log_path = work / f"{stage}.log"
        with log_path.open("a") as log:
            code = subprocess.call(commands[stage], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        # A full-cohort deadline/missing-call exit is explicitly incomplete.
        entry.update(status="complete" if code == 0 else "failed", exit_code=code,
                     finished_utc=datetime.now(UTC).isoformat(), log=str(log_path.relative_to(ROOT)))
        save()
        if code:
            sys.exit(f"Stage {stage} exited {code}; inspect {log_path}, then resume with --resume")
        print(f"Completed {stage}; log: {log_path}", flush=True)
    state["status"] = "complete"
    save()
    print("All trained and LLM results verified on one cohort; tracked summary and dashboard refreshed.", flush=True)


if __name__ == "__main__":
    main()
