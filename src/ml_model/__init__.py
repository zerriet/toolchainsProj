"""Modelling side: rolling-origin folds, baselines, models and metrics.

The data side (src/data_preparation) writes one time-sorted table of operated
PIT departures. Everything fitted (encoders, imputers, scalers, baselines,
models) is fitted here, per fold, on training months only.
"""
