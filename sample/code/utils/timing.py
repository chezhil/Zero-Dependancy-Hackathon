"""Timing helpers."""

import time


def measure(fn):
    start = time.perf_counter()
    fn()
    return time.perf_counter() - start
