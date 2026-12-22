"""Refresh the data files without making anyone wait: the page shows the last saved data while this runs."""
import subprocess
import sys
import time

import market
from rules import HERE

FILES = ("contracts.json", "screen.json", "market.json")
WARNING = HERE / "data" / "warning.txt"
state = {"process": None, "started": 0.0}


def running():
    p = state["process"]
    if p and p.poll() is None and time.time() - state["started"] > 900:
        p.kill()  # stuck
    return bool(p) and p.poll() is None


def start_if_old(max_age=3600):
    """At most one refresh at a time, and one try an hour if it keeps failing.

    It's a separate process because yfinance mixes up results when two downloads share one.
    """
    if market.age() > max_age and not running() and time.time() - state["started"] > max_age:
        state.update(started=time.time(), process=subprocess.Popen([sys.executable, str(HERE / "report.py"), "--data-only"], cwd=HERE,
                                                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))


def version():
    """Changes whenever a data file does."""
    return tuple((HERE / "data" / f).stat().st_mtime if (HERE / "data" / f).exists() else 0 for f in FILES)


def warning():
    return WARNING.read_text() if WARNING.exists() else ""
