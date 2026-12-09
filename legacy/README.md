# legacy/: the first data pipeline (superseded)

This folder holds the project's first, validated data pipeline (Mark Tan,
2026-11-09 to 11-11; `revisionHistory.md` R1–R4) and its exploration code. It is
**not used by the current pipeline**: nothing imports it, and `pytest` runs only
`tests/` (`legacy/tests/` is not collected).

It is kept because it is the reference the current pipeline was checked
against. Its validated table matched the rebuilt pipeline with zero feature
mismatches (R17), and three current modules cite it as the origin of their
logic: `src/data_preparation/features.py`, `provenance.py` and
`preprocess/asos.py`.

| Path | Contents |
|---|---|
| `study/` | The 2023–2025 PIT study pipeline: downloads with SHA-256 checks, the T − 2 h features, `leak_*` control columns, manifests, hand checks |
| `tests/` | That pipeline's tests (52 at the time) |
| `toolchainproj/` | The first pandas proof of concept and data insights |
| `pipelineValidation.md`, `dataPipelineJustification.md`, `variableDictionary.md` | Validation report, design notes and variable dictionary for that pipeline |
| `check_modelling_readiness.py` | One-off readiness check from the same period |

Use `src/` and `scripts/` for all current work (see the main
[README](../README.md) and [PIPELINE.md](../PIPELINE.md)).
