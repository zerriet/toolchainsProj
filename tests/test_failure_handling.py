"""Expected failures stop with a message saying how to fix them; data gaps are never silent."""

from datetime import date

import polars as pl
import pytest

from src.data_preparation.table import check_weather_coverage
from src.data_preparation.validated_raw import bts_files, load_bts
from src.ml_model.folds import monthly_folds
from src.ml_model.tasks import load_selection
from src.utils.cli import PipelineError, require, run

from .conftest import bts_frame, flight


@pytest.mark.parametrize(("raised", "code"), [(None, 0), (PipelineError("run step 04 first"), 1),
                                              (KeyboardInterrupt(), 130)])
def test_run_turns_expected_failures_into_clean_exits(capsys, raised, code):
    def main():
        if raised:
            raise raised

    with pytest.raises(SystemExit) as exit_info:
        run(main)
    assert exit_info.value.code == code
    if code == 1:
        assert "error: run step 04 first" in capsys.readouterr().err


def test_unexpected_errors_keep_their_traceback():
    def main():
        raise ZeroDivisionError("a real bug")

    with pytest.raises(ZeroDivisionError):
        run(main)


def test_require_names_the_fix(tmp_path):
    with pytest.raises(PipelineError, match="missing .*selection.json: run 04"):
        require(tmp_path / "selection.json", "run 04")
    assert require(tmp_path, "unused") == tmp_path


def test_missing_bts_month_is_an_error_not_a_hole(tmp_path):
    for month in ("2025_01", "2025_03"):
        (tmp_path / f"bts_{month}.parquet").touch()
    with pytest.raises(PipelineError, match="1 BTS month.*2025-02.*--start 2025-02 --end 2025-02"):
        bts_files(tmp_path, start=date(2025, 1, 1), end=date(2025, 3, 1))
    assert len(bts_files(tmp_path, start=date(2025, 3, 1), end=date(2025, 3, 1))) == 1


def test_unreadable_file_stops_the_run(tmp_path):
    path = tmp_path / "bts_2025_01.parquet"
    path.write_bytes(b"not a parquet file")
    with pytest.raises(PipelineError, match="cannot read .*delete it"):
        load_bts([path])


def test_whole_file_failure_blocks_but_bad_rows_are_dropped(tmp_path):
    good, bad = flight(number="1"), flight(number="2", Cancelled=7.0)
    path = tmp_path / "bts_2025_01.parquet"
    bts_frame(good, bad).write_parquet(path)
    assert load_bts([path])["Flight_Number_Reporting_Airline"].to_list() == ["1"]

    bts_frame(good).with_columns(pl.col("Cancelled").cast(pl.String)).write_parquet(path)
    with pytest.raises(PipelineError, match="not usable"):
        load_bts([path])  # wrong type for a whole column


def test_file_from_an_older_downloader_says_to_refetch(tmp_path):
    path = tmp_path / "bts_2025_01.parquet"
    bts_frame(flight()).drop("DepDel15").write_parquet(path)
    with pytest.raises(PipelineError, match=r"lacks columns \['DepDel15'\].*rerun scripts/01_download.py"):
        load_bts([path])


def test_a_month_without_weather_is_an_error():
    targets = pl.DataFrame({
        "FlightDate": [date(2025, 1, 5), date(2025, 2, 5)],
        "wx_valid_utc": [1, None],
    })
    with pytest.raises(PipelineError, match="1 month.*2025-02"):
        check_weather_coverage(targets)
    check_weather_coverage(targets.head(1))


def test_empty_fold_range_says_what_the_table_covers():
    import pandas as pd

    df = pd.DataFrame({"month_start": pd.to_datetime(["2025-01-01", "2025-02-01"])})
    with pytest.raises(PipelineError, match="no rows in 2030-01 .. 2030-12; .* 2025-01 .. 2025-02"):
        monthly_folds(df, "2030-01", "2030-12")


def test_missing_selection_for_a_task_names_the_command(tmp_path):
    path = tmp_path / "selection.json"
    with pytest.raises(PipelineError, match="run scripts/04_select.py first"):
        load_selection("binary", path)
    path.write_text('{"binary": {"lr": {"C": 0.01}}}')
    assert load_selection("binary", path) == {"lr": {"C": 0.01}}
    with pytest.raises(PipelineError, match="04_select.py --task multiclass"):
        load_selection("multiclass", path)
