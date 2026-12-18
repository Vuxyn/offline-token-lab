"""Metric computations for the benchmark.

Rates (from the research design):
  RAR = accepted replays / replay attempts * 100%
  RDR = detected rollbacks / rollback attempts * 100%
  FPR = normal attempts wrongly rejected / normal attempts * 100%

Latency is measured with time.perf_counter_ns() around validate() calls.
Memory is reported two ways: tracemalloc (Python heap during the measured
batch) and peak RSS of the process (resource.getrusage).
"""

import resource
import statistics
import tracemalloc
from dataclasses import dataclass


def rate(numerator: int, denominator: int) -> float:
    """Percentage rate; 0.0 when there were no attempts."""
    if denominator == 0:
        return 0.0
    return 100.0 * numerator / denominator


@dataclass
class LatencyStats:
    n: int
    mean_ms: float
    median_ms: float
    p95_ms: float
    min_ms: float
    max_ms: float

    def as_row(self) -> dict:
        return {
            "n": self.n,
            "mean_ms": round(self.mean_ms, 4),
            "median_ms": round(self.median_ms, 4),
            "p95_ms": round(self.p95_ms, 4),
            "min_ms": round(self.min_ms, 4),
            "max_ms": round(self.max_ms, 4),
        }


def latency_stats(samples_ns: list[int]) -> LatencyStats:
    """Summarise raw perf_counter_ns samples (nanoseconds)."""
    if not samples_ns:
        raise ValueError("no latency samples")
    ms = sorted(ns / 1e6 for ns in samples_ns)
    n = len(ms)
    p95_index = max(0, min(n - 1, int(0.95 * n) - 1))
    return LatencyStats(
        n=n,
        mean_ms=sum(ms) / n,
        median_ms=statistics.median(ms),
        p95_ms=ms[p95_index],
        min_ms=ms[0],
        max_ms=ms[-1],
    )


@dataclass
class MemoryStats:
    tracemalloc_current_mb: float
    tracemalloc_peak_mb: float
    peak_rss_mb: float


def memory_stats() -> MemoryStats:
    """Current memory figures. tracemalloc must have been started by the caller."""
    current, peak = tracemalloc.get_traced_memory()
    ru_maxrss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return MemoryStats(
        tracemalloc_current_mb=current / (1024 * 1024),
        tracemalloc_peak_mb=peak / (1024 * 1024),
        peak_rss_mb=ru_maxrss_kb / 1024.0,
    )


def file_size_bytes(path) -> int:
    from pathlib import Path

    p = Path(path)
    return p.stat().st_size if p.exists() else 0
