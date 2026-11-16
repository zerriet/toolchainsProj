"""Run independent model fits in parallel threads, sized to the machine.

Each worker thread fits one model. scikit-learn's gradient boosting uses
OpenMP, and an OpenMP thread count is a per-thread setting: a limit set in the
main thread (threadpool_limits around Parallel) never reaches joblib's worker
threads, so each worker started one OpenMP thread per core. On an 18-core
laptop that was 4 workers x 18 threads competing for 18 cores (151 threads
observed; see observationTestRunReport.md). Here the OpenMP limit is applied
inside each job, and the BLAS limit, which is process-wide, once around the
whole run.

Sizing (plan_workers): one worker per usable core while there are more jobs
than cores; when there are fewer jobs, the spare cores become extra threads
per job. Measured on 30 selection fits on 18 cores: 18x1 took 36 s, 9x2 39 s,
6x3 47 s, 3x6 63 s, and each extra worker added about 0.07 GB of memory.
"""

from collections.abc import Callable, Iterable, Sequence
from typing import Any

import joblib
from joblib import Parallel, delayed
from threadpoolctl import threadpool_limits


def usable_cores() -> int:
    """CPUs this process may actually use.

    Unlike os.cpu_count(), joblib's count respects container CPU limits
    (Docker --cpus, Kubernetes) and CPU affinity, so a cloud machine or
    container that exposes many CPUs but grants only a few is sized correctly.
    """
    return max(1, joblib.cpu_count())


def plan_workers(
    n_tasks: int,
    *,
    jobs: int | None = None,
    threads_per_job: int | None = None,
    cores: int | None = None,
) -> tuple[int, int]:
    """Choose (workers, threads per worker) for n_tasks independent fits.

    Values given explicitly (the --jobs and --threads-per-job flags) win; the
    rest are filled in so workers x threads uses each usable core once.
    """
    cores = cores or usable_cores()
    if jobs is None:
        jobs = max(1, min(n_tasks, cores // (threads_per_job or 1)))
    if threads_per_job is None:
        threads_per_job = max(1, cores // jobs)
    return jobs, threads_per_job


def run_parallel(
    fn: Callable[..., Any],
    jobs: Iterable[Sequence[Any]],
    *,
    n_jobs: int | None = None,
    threads_per_job: int | None = None,
    cost: Callable[[Sequence[Any]], Any] | None = None,
    verbose: int = 5,
) -> list[Any]:
    """Call fn(*job) for every job and return the results in the input order.

    n_jobs and threads_per_job default to plan_workers' choice for this
    machine and this number of jobs. cost, if given, ranks jobs by expected
    run time: the most expensive start first, so the run does not end with a
    few long fits on an idle machine.
    """
    jobs = [tuple(job) for job in jobs]
    n_jobs, threads_per_job = plan_workers(len(jobs), jobs=n_jobs, threads_per_job=threads_per_job)
    if verbose and jobs:
        print(f"{len(jobs)} jobs on {usable_cores()} usable cores: "
              f"{n_jobs} workers x {threads_per_job} thread{'s' if threads_per_job > 1 else ''} each")
    order = list(range(len(jobs)))
    if cost is not None:
        order.sort(key=lambda index: cost(jobs[index]), reverse=True)

    def limited(job: tuple) -> Any:
        with threadpool_limits(limits=threads_per_job, user_api="openmp"):
            return fn(*job)

    with threadpool_limits(limits=threads_per_job, user_api="blas"):
        results = Parallel(n_jobs=n_jobs, backend="threading", verbose=verbose)(
            delayed(limited)(jobs[index]) for index in order)
    ordered: list[Any] = [None] * len(jobs)
    for index, result in zip(order, results, strict=True):
        ordered[index] = result
    return ordered
