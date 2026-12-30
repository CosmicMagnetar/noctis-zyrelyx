"""Watches the machine so Noctis doesn't make it lag.

Reads overall CPU use from /proc/stat on Linux, adds up `ps` on macOS, and falls
back to the load average elsewhere. When use stays over the limit, the scheduler stops
starting harnesses side by side and queues them one at a time instead.
"""

from __future__ import annotations

import os
import subprocess
import time


def _read_proc_stat() -> tuple[int, int] | None:
    try:
        with open("/proc/stat") as f:
            parts = f.readline().split()[1:]
    except OSError:
        return None
    vals = list(map(int, parts))
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return idle, sum(vals)


def _read_ps() -> float | None:
    """Every process's share of the CPU, added up, as a percentage of the whole machine."""
    try:
        out = subprocess.run(["ps", "-A", "-o", "%cpu="], capture_output=True, text=True, timeout=5).stdout
        used = sum(float(v.replace(",", ".")) for v in out.split())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return min(100.0, used / (os.cpu_count() or 1)) if out.strip() else None


class CpuMonitor:
    def __init__(self, limit: float = 85.0):
        self.limit = limit
        self._last = _read_proc_stat()

    def percent(self, sample_seconds: float = 0.2) -> float:
        if self._last is None:
            used = _read_ps()
            if used is not None:
                return used
            try:
                load1 = os.getloadavg()[0]
            except (OSError, AttributeError):
                return 0.0
            return min(100.0, 100.0 * load1 / (os.cpu_count() or 1))
        time.sleep(sample_seconds)
        now = _read_proc_stat()
        idle = now[0] - self._last[0]
        total = now[1] - self._last[1]
        self._last = now
        return 0.0 if total <= 0 else 100.0 * (1 - idle / total)

    def busy(self) -> bool:
        return self.percent() >= self.limit


class FixedCpu(CpuMonitor):
    """A monitor that reports a set value; for tests and demos."""

    def __init__(self, value: float, limit: float = 85.0):
        self.limit, self.value = limit, value
        self._last = None

    def percent(self, sample_seconds: float = 0) -> float:
        return self.value
