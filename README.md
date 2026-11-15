# FlightDelayPredictor

## Is Your Flight Already Late?

Team 17's final project for **06-763 Systems and Toolchains for AI Engineers**.  
We ask: **two hours before a scheduled departure from Airport, can we predict whether the flight will depart late, and how much do airport conditions, inbound aircraft, and weather improve on the schedule alone?** The intended users are travelers and airport or airline operations staff.

## Team and responsibilities

Responsibilities below follow the project proposal; update them if the team
changes ownership.

| Workstream | Team members |
|---|---|
| Data pipeline | Charlie Chan and Mark |
| Modelling | Andrew Liao and Xinran Li |
| LLM extension (optional) | Andrew Liao |
| Presentation and written report | Whole team |

## How to run

Check [pipeline.md](./PIPELINE.md) to find out more

Modelling (scripts 04 to 07), results and figures, and how to reproduce them:
[docs/modeling/MODELING_RESULTS.md](./docs/modeling/MODELING_RESULTS.md).

LLM extension (scripts 08 and 09): local Gemma 4 models through Ollama, compared
with the trained models on the same test flights. Decisions and results:
[revisionHistory.md](./revisionHistory.md), R18 and R19.

```bash
uv run python scripts/08_llm_icl.py --test             # checks, a small run and a run-time estimate
uv run python scripts/08_llm_icl.py                    # binary; resumable, ends with results/llm/RESULTS.md
uv run python scripts/08_llm_icl.py --task multiclass  # under 15 / 15-59 / 60+ minutes
```
