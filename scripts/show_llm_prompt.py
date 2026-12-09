"""Print the full messages and raw response of any logged LLM call.

  uv run python scripts/show_llm_prompt.py binary-00042
  uv run python scripts/show_llm_prompt.py explore-01234

Main-run calls (llm/calls.jsonl) store the user prompt in full; exploratory
calls (llm/exploratory/calls.jsonl) reference their month's example set, and
this script assembles them with the same function the run used.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.llm.icl import user_prompt


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    call_id = sys.argv[1]
    folder = ROOT / ("llm/exploratory" if call_id.startswith("explore-") else "llm")
    call = next((json.loads(line) for line in (folder / "calls.jsonl").open()
                 if line.startswith(f'{{"call_id":"{call_id}"')), None)
    if call is None:
        sys.exit(f"{call_id} not found in {folder / 'calls.jsonl'}")
    systems = json.loads((folder / "system_prompts.json").read_text())
    system_msg, user_msg = call["request"]["messages"]
    if "content" in user_msg:
        user = user_msg["content"]
    else:
        sets = json.loads((folder / "example_sets.json").read_text())
        ref = user_msg["examples_ref"]
        examples = [tuple(e) for e in sets[ref["month"]][:ref["first_k"]]]
        user = user_prompt(examples, user_msg["target_row"])
    print(f"== {call_id} · {call['model']} · {call['provider']} · {call['date_utc']}")
    print(f"== options {json.dumps(call['request']['options'])} think={call['request']['think']}")
    print("\n--- system ---\n" + systems[system_msg["system_prompt_sha256"]])
    print("\n--- user ---\n" + user)
    print(f"\n--- raw response ---\n{call['raw_response']}")
    print(f"\n(label = {call['label']}, prompt tokens logged = {call['prompt_tokens']})")


if __name__ == "__main__":
    main()
