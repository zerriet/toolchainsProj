# Flight delay dataset and dataloader

## Build the splits

From the repository root, run the splitter after preparing the processed
feature Parquets.

```bash
uv run python scripts/03_split_data.py
```

It writes one Parquet per split to `data/split/`. Flights are ordered by
scheduled UTC departure and allocated approximately 80% to `train`, 10% to
`val`, and 10% to `test`, with the earliest flights in training. Flights
with the same scheduled departure timestamp stay together. Rows missing a
scheduled UTC departure or target are excluded. Use `--ratios TRAIN VAL TEST`
to change the fractions and `--help` to see the input and output path options.

## Load a split

```python
from src.dataset import FlightDelayDataset

dataset = FlightDelayDataset("val")
X, y, metadata = dataset.collect()
```

`collect()` loads the whole split as aligned Polars objects. `X` and
`metadata` are DataFrames, and `y` is a Series containing signed departure
delay in minutes. The `dataset.X`, `dataset.y`, and `dataset.metadata`
properties are lazy Polars views for reading selected columns or computing
summaries. The constructor accepts `split_dir` for a custom split directory.
See the [column reference](dataset-columns.md) for meanings and null handling.

## Iterate in batches

```python
from src.dataset import FlightDelayDataLoader, FlightDelayDataset

loader = FlightDelayDataLoader(
    FlightDelayDataset("train"),
    batch_size=4096,
    shuffle=True,
    seed=42,
    columns=["Distance", "tmpf", "sknt"],
)

for epoch in range(2):
    loader.set_epoch(epoch)
    for X_batch, y_batch in loader:
        # Apply your preprocessing and pass the batch to your model.
        ...
```

The loader streams aligned `(X_batch, y_batch)` pairs with native Polars
types. It reads all model features by default, or only the feature columns
specified by `columns`. Batches preserve the split's chronological order
with the default `shuffle=False`.

| Option | Behavior |
| --- | --- |
| `batch_size` | Number of rows per batch. Defaults to 1,024. |
| `drop_last` | Set to `True` to skip a final partial batch. Defaults to `False`. |
| `shuffle` | When enabled, permutes Parquet row groups and mixes rows within bounded windows. |
| `seed`, `set_epoch(epoch)` | A fixed seed and epoch reproduce the order for the same file and loader settings. Set the epoch before iterating to vary the order across training epochs. |
| `shuffle_batches` | Number of batches per shuffle window. Defaults to 32. Larger windows mix more rows and use more memory. |

`len(loader)` returns the number of batches, accounting for `drop_last`.
Apply your model's encoding and missing-value handling to the returned inputs.
