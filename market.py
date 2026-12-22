"""The market-regime-daily workflow from claude-trading-skills, plus sector-analyst.

market-top-detector needs the free Financial Modeling Prep key in .fmp_key,
or in the FMP_API_KEY setting when hosted. The rest work without it.
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from rules import HERE, SKILLS, load_data, save_data

CSV = "https://tradermonty.github.io/market-breadth-analysis/market_breadth_"
FILE = HERE / "data/market.json"


def run(script, *args, env=None):
    r = subprocess.run([sys.executable, str(SKILLS / script), *map(str, args)], capture_output=True, text=True, timeout=180, env=env)
    if r.returncode:
        raise RuntimeError(f"{script}: {r.stderr.strip()[-300:]}")
    return r.stdout


def newest(folder, pattern):
    p = sorted(Path(folder).glob(pattern))[-1]
    return p, json.loads(p.read_text())


def slow(name, script, pattern, *args):
    """Run an FMP skill at most every 6 hours: the free plan allows 250 requests a day. None if it fails."""
    keep = HERE / f"data/{name}.json"
    if keep.exists() and time.time() - keep.stat().st_mtime < 5.9 * 3600:
        return keep
    try:
        key = HERE / ".fmp_key"  # passed through the environment so it never shows up in a process list or a log
        env = {**os.environ, **({"FMP_API_KEY": key.read_text().strip()} if key.exists() else {})}
        with tempfile.TemporaryDirectory() as d:
            run(script, *args, "--output-dir", d, env=env)
            shutil.copyfile(newest(d, pattern)[0], keep)
        return keep
    except Exception:
        return None


def refresh(above50=None):
    """Run the skills in order, each feeding the next. Returns a warning if it fails."""
    try:
        with tempfile.TemporaryDirectory() as d:
            run("market-breadth-analyzer/scripts/market_breadth_analyzer.py", "--detail-url", CSV + "data.csv",
                "--summary-url", CSV + "summary.csv", "--output-dir", d)
            run("uptrend-analyzer/scripts/uptrend_analyzer.py", "--output-dir", d)
            bp, b = newest(d, "market_breadth_2*.json")
            up, u = newest(d, "uptrend_analysis_2*.json")
            extra = []
            top = above50 and slow("top_risk", "market-top-detector/scripts/market_top_detector.py", "market_top_2*.json",
                                   "--breadth-50dma", above50)
            regime = slow("regime", "macro-regime-detector/scripts/macro_regime_detector.py", "macro_regime_2*.json")
            for flag, path in (("--top-risk", top), ("--regime", regime)):
                extra += [flag, path] if path else []
            run("exposure-coach/scripts/calculate_exposure.py", "--breadth", bp, "--uptrend", up, *extra, "--json-only", "--output-dir", d)
            _, e = newest(d, "exposure_posture_*.json")
        raw = run("sector-analyst/scripts/analyze_sector_rotation.py", "--json")
        sectors = json.loads(raw[raw.index("{"):])
        save_data("market.json", {
            "breadth": b["composite"]["composite_score"], "uptrend": u["composite"]["composite_score"],
            "ceiling": e["exposure_ceiling_pct"], "verdict": e["recommendation"].replace("_", " ").lower(),
            "confidence": e["confidence"].lower(), "why": e["rationale"], "missing": [m for m in e["inputs_missing"] if m in ("regime", "top_risk")],
            "date": sectors["meta"]["date"], "sectors": {r["sector"]: r["trend"] for r in sectors["ranking"]}})
    except Exception as err:
        return f"Market check failed ({type(err).__name__}); using the last good one."


def load():
    return load_data("market.json")


def current(days=4):
    """The market check, or None if it's too old to act on. Four days covers a long weekend."""
    m = load()
    return m if m and (dt.date.today() - dt.date.fromisoformat(m["date"])).days <= days else None


def age():
    """Seconds since the last successful refresh."""
    return time.time() - FILE.stat().st_mtime if FILE.exists() else float("inf")


def summary(m, s):
    if not m:
        return "No market check yet."
    t = (f"Market check for {m['date']}: exposure-coach says {m['verdict']}, with at most {m['ceiling']}% of your account "
         f"(${s['account'] * m['ceiling'] / 100:,.0f}) in stocks. Confidence: {m['confidence']}. "
         f"Its reasons: {m['why']}")
    if m["missing"]:
        t += f" The limit is stricter than usual because {len(m['missing'])} of its inputs weren't available."
    return t
