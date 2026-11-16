"""Parallel fits stay within their thread budget; long runs can resume."""

import threading

import pytest
from sklearn.utils._openmp_helpers import _openmp_effective_n_threads

from src.ml_model.checkpoint import Checkpoint
from src.ml_model.parallel import plan_workers, run_parallel, usable_cores


def test_thread_limit_reaches_the_worker_threads():
    # The bug this replaces: a limit set in the main thread left every worker
    # thread with one OpenMP thread per core.
    def probe(_):
        return threading.current_thread() is not threading.main_thread(), _openmp_effective_n_threads()

    results = run_parallel(probe, [(i,) for i in range(4)], n_jobs=2, threads_per_job=2, verbose=0)
    assert all(in_worker for in_worker, _ in results)
    assert {threads for _, threads in results} == {2}


def test_most_expensive_jobs_start_first_and_results_keep_input_order():
    started = []

    def work(name, size):
        started.append(name)
        return name

    jobs = [("small", 1), ("large", 30), ("medium", 10)]
    results = run_parallel(work, jobs, n_jobs=1, cost=lambda job: job[1], verbose=0)
    assert started == ["large", "medium", "small"]
    assert results == ["small", "large", "medium"]


@pytest.mark.parametrize(("n_tasks", "cores", "expected"), [
    (360, 18, (18, 1)),  # selection on an 18-core laptop: one fit per core
    (12, 18, (12, 1)),   # 12 evaluation folds: one wave, nothing waits
    (1, 18, (1, 18)),    # a single fit gets the whole machine
    (360, 4, (4, 1)),    # a 4-vCPU cloud machine
    (2, 4, (2, 2)),      # fewer jobs than cores: spare cores become threads
    (0, 8, (1, 8)),      # everything already saved
])
def test_workers_are_sized_to_the_machine(n_tasks, cores, expected):
    assert plan_workers(n_tasks, cores=cores) == expected


def test_explicit_settings_win():
    assert plan_workers(360, jobs=6, cores=18) == (6, 3)
    assert plan_workers(360, threads_per_job=2, cores=18) == (9, 2)
    assert plan_workers(360, jobs=4, threads_per_job=4, cores=18) == (4, 4)
    assert usable_cores() >= 1


def test_checkpoint_resumes_and_ignores_other_data(tmp_path):
    path = tmp_path / "progress.jsonl"
    first = Checkpoint(path, "table-a")
    first.save("job-1", [{"log_loss": 0.3}])
    with path.open("a") as stream:
        stream.write('{"key": "job-2", "data": "table-a", "ro')  # interrupted write

    resumed = Checkpoint(path, "table-a")
    assert resumed.done("job-1") and not resumed.done("job-2")
    assert resumed.rows("job-1") == [{"log_loss": 0.3}]
    assert len(Checkpoint(path, "table-b")) == 0  # a rebuilt table starts over

    resumed.save("job-2", [{"log_loss": 0.4}])  # must not join the broken line
    assert Checkpoint(path, "table-a").rows("job-2") == [{"log_loss": 0.4}]
