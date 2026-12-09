# LLM calls behind our reported numbers

Every Gemma call behind an LLM number in the talk, report and dashboard:
**140,110 calls** = 70,055 test flights × 2 tasks (late ≥ 15 min; three classes
under 15 / 15–59 / 60+ min). Written by `scripts/13_export_llm_calls.py` from
the saved replies of the full-cohort runs.

| File | Contents |
|---|---|
| `calls.jsonl` | One line per call (fields below) |
| `system_prompts.json` | The 4 distinct system prompts, keyed by SHA-256. They differ only by the rounded training-period delay rate |
| `run_config_binary.json`, `run_config_multiclass.json` | Run settings and identity from `scripts/08_llm_icl.py`, including the test rows |

## Provider and model

- **Provider:** [Ollama](https://ollama.com) 0.40.16, running locally on a laptop. **No API key**, no external service.
- **Model:** `gemma4:26b`, digest `5571076f3d70050487b26b341705799e0ab29b808164f90d20d4cf84f699d251` (the exact weights).
- **Request:** `/api/chat`, `temperature 0`, `num_ctx 4096`, thinking off, no examples in the prompt. `num_predict` is 16 (binary) or 96 (three classes). Three-class calls also send a JSON schema (`request.format`).
- **Dates:** binary 2026-11-17 15:50 UTC to 2026-11-18 00:22 UTC; three-class 2026-11-18 00:22 to 19:40 UTC. Each run was resumed once. Per-call timestamps were not logged, so each call records the UTC window of its run segment.

## Fields in `calls.jsonl`

`call_id`, `task`, `provider`, `model`, `model_digest`, `date_utc` (segment window),
`request` (endpoint, options, format, and `messages`: the system prompt by
`system_prompt_sha256` plus the full user prompt), `raw_response` (complete; the
longest is 58 characters), `done_reason`, `prompt_tokens`, `output_tokens`,
`wall_s`, `parsed` (`p_late15`; for three classes also `probs`), `flight_id`,
`flight_date`, `test_month`, `label` (the observed outcome from BTS: binary
1 = departed 15+ min late; three-class 0/1/2 = under 15 / 15–59 / 60+ min) and
`dep_delay_minutes`. `config`, `table_row`, `month_start` and the base rate(s) let
`scripts/reproduce_results.py` rebuild the original results input.

## How the prompts were checked

The prompts are rebuilt by the same code as the run, on the same feature table.
The export refuses to run unless both the table and the prompt code match the
run's recorded fingerprints. Replaying 12 random calls on Ollama 0.40.19 gave
**identical prompt token counts in 12/12** and identical replies in 11/12 (the
twelfth: 0.06 vs 0.064).

## What the LLM is checked against

Each call's `label` is the flight's **observed outcome** from the BTS records,
so every one of the 140,110 calls has a ground-truth label. The reported
numbers compare Gemma's probabilities with these labels (ROC-AUC with
day-bootstrap 95% intervals, `scripts/09_llm_results.py`):

| Task | Gemma 4 26B | Boosted trees, same flights |
|---|---|---|
| Late ≥ 15 min, ROC-AUC | 0.733 (0.727–0.739) | 0.828 |
| 60+ min, ROC-AUC | 0.712 (0.703–0.721) | 0.833 |

Recompute both without Ollama: `uv run python scripts/reproduce_results.py`.

## Exploratory study (`exploratory/`)

Andrew Liao's earlier study, behind the exploratory numbers in the report and
talk: **20,981 binary calls**, five Gemma 4 sizes (e2b, E4B, 12b, 26b, 31b) on
1,000 sampled test flights (50 per month, 2025-01..2026-08) with 0–256 labelled
examples, plus thinking budgets on 100-flight subsets. Written by
`scripts/14_export_exploratory_llm_calls.py` from his files as received
(`exploratory/original/`).

| File | Contents |
|---|---|
| `calls.jsonl` | One line per call, same fields as above. Examples are referenced (`examples_ref`: month, first k) instead of repeated |
| `example_sets.json` | Each month's 256 example flights (CSV row, label), in prompt order |
| `system_prompts.json`, `run_config.json` | System prompts by SHA-256; the run's settings and test rows |
| `original/` | The study's `raw.jsonl` and `run_config.json` exactly as received |

Print any call's full prompt: `uv run python scripts/show_llm_prompt.py explore-01234`.

- **Provider:** Ollama, local, no API key. Server version and model digests were
  not recorded by the original run. Requests: `temperature 0`, `num_ctx 65536`.
- **Dates:** 2026-11-14 to 2026-11-15 (revisionHistory R18–R19); per-call
  timestamps were not logged.
- **Prompts rebuilt and checked:** the seeded sampling reproduces the run's
  recorded test rows exactly, and 9/9 replayed prompts (0, 4 and 16 examples)
  match the logged prompt token counts.
- **Not reconstructable:** 519 thinking calls whose budget ran out were re-asked
  with the model's own thinking appended; that thinking was not logged, so only
  the first request and the final reply are recorded (`forced_followup`).
- **Checked against:** the observed BTS outcome of each flight (`label`). 3 of
  20,981 replies were unreadable and fall back to the training late rate.

| Gemma 4 26B on the sample | ROC-AUC |
|---|---|
| No examples (1,000 flights) | 0.785 (0.751–0.820) |
| 4 / 16 / 64 / 256 examples | 0.751 / 0.719 / 0.714 / 0.712 |
| Thinking off → 1,024-token budget (100 flights) | 0.709 → 0.792 |
| Trees / LR / baseline, same 1,000 flights | 0.866 / 0.821 / 0.739 |

The fixed setting for the full-cohort run (26B, no examples, thinking off) came
from this study; on all 70,055 flights it scores 0.733 (above).
