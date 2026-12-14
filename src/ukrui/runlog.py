"""Timing and result log for comparison and benchmark scripts in analysis/.

Each row is (time, host, run, step, layer, measure, value), appended to a
CSV, so runs on different machines and dates can be stacked and compared.
"""

import csv
import socket
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

GB = 1024**3
COLUMNS = ["time", "host", "run", "step", "layer", "measure", "value"]


class RunLog:
    """Prints rows and appends them to a CSV in long format."""

    def __init__(self, path: str | Path, run: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run = run
        self.stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.host = socket.gethostname()

    def add(self, step: str, layer: str, measure: str, value) -> None:
        """Record one value."""
        print(f"{step:<12} {layer:<40} {measure:<18} {value}")
        write_header = not self.path.exists()
        with self.path.open("a", newline="") as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow(COLUMNS)
            writer.writerow([self.stamp, self.host, self.run, step, layer, measure, value])

    def timed(self, step: str, layer: str, func):
        """Run func(), record its seconds and peak GB allocated, return its result.

        tracemalloc sees numpy's array allocations, so the peak covers the
        arrays func creates, not memory already held (e.g. its inputs).
        Arrays allocated inside numba-compiled code are not seen.
        """
        tracemalloc.start()
        start = time.perf_counter()
        result = func()
        seconds = time.perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        self.add(step, layer, "seconds", round(seconds, 2))
        self.add(step, layer, "peak_gb", round(peak / GB, 2))
        return result
