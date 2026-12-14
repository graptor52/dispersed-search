import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from dispersed import pipeline


def test_results_come_back_in_order_even_when_downloads_finish_out_of_order():
    done = []

    def fetch(k):
        time.sleep(0.05 if k % 2 else 0.0)  # odd keys are slow
        done.append(k)

    with ThreadPoolExecutor(4) as ex:
        got = list(pipeline.pipelined(range(10), fetch, lambda k: ex.submit(lambda: k * 10), downloads=4))
    assert got == [(k, k * 10) for k in range(10)]
    assert sorted(done) == list(range(10))


def test_downloads_run_ahead_of_the_work_and_in_parallel():
    live, peak, lock = [0], [0], threading.Lock()

    def fetch(k):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.05)
        with lock:
            live[0] -= 1

    with ThreadPoolExecutor(1) as ex:
        list(pipeline.pipelined(range(12), fetch, lambda k: ex.submit(lambda: k), downloads=6))
    assert 2 <= peak[0] <= 6


def test_a_failed_download_is_left_to_the_compute_step_to_report():
    def fetch(k):
        raise OSError("server busy")

    def compute(k):
        raise RuntimeError("could not read the elevation for tile %d" % k)

    with ThreadPoolExecutor(1) as ex:
        with pytest.raises(RuntimeError, match="tile 0"):
            list(pipeline.pipelined([0, 1], fetch, lambda k: ex.submit(compute, k), downloads=2))
