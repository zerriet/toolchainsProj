# Flight delay dataset and dataloader

The pipeline writes one table, `data/processed/pit_departures.parquet`, sorted
by scheduled UTC departure. It is not split. Build rolling-origin folds by
choosing time windows on it: train on every month before the test month, then
test on that month.

## Select a fold

```python
from datetime import date
from src.dataset import FlightDelayDataset

train = FlightDelayDataset(end=date(2024, 2, 1))
test = FlightDelayDataset(start=date(2024, 2, 1), end=date(2024, 3, 1))
X, y, metadata = test.collect()
```

`start` is inclusive and `end` exclusive, compared with `UTC_CRSDepTime`.
`X` and `metadata` are Polars DataFrames and `y` is a Series of signed
departure delay in minutes. The `X`, `y` and `metadata` properties are lazy
views for reading selected columns. `months()` lists the months present.

**Fold boundary:** a training flight scheduled late on the last day before the
test month may not have departed until the test month began, so its label was
not known at the boundary. Drop training rows with
`label_known_utc >= test start`.

## Feature tiers

```python
from src.dataset import tier_columns

FlightDelayDataset(tier=2)        # t1 schedule + t2 airport today
tier_columns(3)                   # the column names for tiers 1-3
FlightDelayDataset(leaky=True)    # adds the leak_* comparison columns
```

Tiers are cumulative and follow the proposal: t1 schedule, t2 the airport's
day so far, t3 the inbound aircraft, t4 weather. The `leak_*` columns ignore
the cutoff on purpose. Use them only to measure how much a leak would inflate
the score, never in honest evaluation.

## Iterate in batches

For mini-batch models such as an MLP:

```python
from src.dataset import FlightDelayDataLoader, FlightDelayDataset

loader = FlightDelayDataLoader(
    FlightDelayDataset(end=date(2024, 2, 1)),
    batch_size=4096,
    shuffle=True,
    seed=42,
)
for epoch in range(2):
    loader.set_epoch(epoch)
    for X_batch, y_batch in loader:
        ...
```

The loader only reads rows inside the dataset's window, so shuffling reorders
rows within one fold's training months and never crosses into its test month.

| Option | Behavior |
| --- | --- |
| `batch_size` | Rows per batch. Defaults to 1,024. |
| `drop_last` | Skip a final partial batch. Defaults to `False`. |
| `shuffle` | Permute Parquet row groups and mix rows within bounded windows. |
| `seed`, `set_epoch(epoch)` | Reproduce an order for the same file and settings. |
| `shuffle_batches` | Batches per shuffle window. Defaults to 32. |
| `columns` | A subset of the dataset's feature columns. |

Fit scaling, imputation and encoding on each fold's training rows only, for
example with a scikit-learn `Pipeline`.
