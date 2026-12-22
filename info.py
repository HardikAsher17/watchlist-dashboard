"""Results dates, sectors and headlines. Yahoo first; Nasdaq's calendar and FMP's profile when Yahoo refuses (it often does on cloud servers)."""
import datetime as dt
import functools
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
import yfinance as yf

from rules import SKILLS, _load, load_data, save_data

KEYWORDS = _load("trader_news", SKILLS / "trader-news/news.py").KEYWORDS
GENERIC = {"national", "general", "american", "united", "first", "the", "international", "global", "advanced"}


status = {}  # source: (answered, when)


def fmp_key():
    f = Path(__file__).parent / ".fmp_key"
    return f.read_text().strip() if f.exists() else os.environ.get("FMP_API_KEY")


def nasdaq_day(d):
    """Tickers reporting on one day. Empty if Nasdaq fails or takes too long."""
    try:
        r = requests.get("https://api.nasdaq.com/api/calendar/earnings", params={"date": d.isoformat()},
                         headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=6)
        out = [row["symbol"] for row in (r.json().get("data") or {}).get("rows") or []]
        mark("Nasdaq results calendar", True)
        return out
    except Exception:
        mark("Nasdaq results calendar", False)
        return []


@functools.lru_cache(maxsize=2)
def nasdaq_calendar(start, hour=0, days=14):
    """{ticker: results date} for the next two weeks from Nasdaq's public calendar. Lists confirmed dates only.

    The days are fetched together so a slow Nasdaq can't hold up the page. `hour` makes a failed day retry an hour later.
    """
    dates = [d for d in (start + dt.timedelta(days=i) for i in range(days + 1)) if d.weekday() < 5]
    out = {}
    with ThreadPoolExecutor(len(dates)) as pool:
        for d, tickers in zip(dates, pool.map(nasdaq_day, dates)):
            for t in tickers:
                out.setdefault(t, d)
    return out


def profile(t):
    """FMP company name and sector, or {} without a key or on failure."""
    key = fmp_key()
    if not key:
        return {}
    try:
        r = requests.get("https://financialmodelingprep.com/stable/profile", params={"symbol": t, "apikey": key}, timeout=20)
        return (r.json() or [{}])[0] if r.ok else {}
    except Exception:
        return {}


def mark(source, ok):
    """Remember whether a source answered, for the list in the app's menu."""
    status[source] = (ok, dt.datetime.now(dt.timezone.utc))


@functools.lru_cache(maxsize=2)
def fmp_calendar(start, hour=0):
    """{ticker: next results date} from FMP's free calendar. It covers only some companies."""
    try:
        r = requests.get("https://financialmodelingprep.com/stable/earnings-calendar", timeout=10,
                         params={"from": start.isoformat(), "to": (start + dt.timedelta(days=100)).isoformat(), "apikey": fmp_key()})
        r.raise_for_status()
        out = {}
        for x in sorted(r.json(), key=lambda x: x["date"]):
            out.setdefault(x["symbol"], dt.date.fromisoformat(x["date"]))
        mark("FMP results calendar", True)
        return out
    except Exception:
        mark("FMP results calendar", False)
        return {}


def facts(t, saved=None):
    """Next quarterly results date (often an estimate), sector and company name. Yahoo first, then the backups."""
    k, out, saved = yf.Ticker(t), {"results": None, "sector": None, "name": None}, saved or {}
    today, hour = dt.date.today(), dt.datetime.now().hour
    try:
        out["results"] = min((d for d in k.calendar.get("Earnings Date") or [] if d >= today), default=None)
        i = k.info
        out["sector"], out["name"] = i.get("sector") or None, i.get("shortName")
        mark("Yahoo company details", True)
    except Exception:
        mark("Yahoo company details", False)
    if out["results"] is None:
        old = saved.get("results")
        out["results"] = (nasdaq_calendar(today, hour).get(t) or (fmp_calendar(today, hour).get(t) if fmp_key() else None)
                          or (dt.date.fromisoformat(old) if old and old >= str(today) else None))
    for x in ("sector", "name"):
        out[x] = out[x] or saved.get(x)
    if not out["sector"] or not out["name"]:
        p = profile(t)
        out["sector"], out["name"] = out["sector"] or p.get("sector"), out["name"] or p.get("companyName")
    if out["sector"]:
        out["sector"] = out["sector"].replace("Financial Services", "Financial")
    return out


def headlines(t, name=None, days=7, n=4):
    """Recent stories that name the company in the headline, tagged with trader-news's keywords."""
    try:
        words = re.findall(r"[A-Za-z0-9&'-]+", name or t)
        stories = yf.Ticker(t).news
        mark("Yahoo headlines", True)
    except Exception:
        mark("Yahoo headlines", False)
        return []
    name = " ".join(words[:2]) if words[0].lower() in GENERIC else words[0].split(".")[0]
    match = re.compile(rf"\b{re.escape(name)}\b|\({re.escape(t)}\)|\b{re.escape(t)} stock\b", re.I)
    out = []
    for x in stories:
        c = x["content"]
        when = dt.datetime.fromisoformat(c["pubDate"].replace("Z", "+00:00"))
        if match.search(c["title"]) and (dt.datetime.now(dt.timezone.utc) - when).days < days:
            url = (c.get("clickThroughUrl") or c.get("canonicalUrl") or {}).get("url")
            out.append({"Ticker": t, "Date": when.astimezone().date(), "Headline": c["title"],
                        "About": ", ".join(k for k, rx in KEYWORDS if re.search(rx, c["title"], re.I)),
                        "Source": c["provider"]["displayName"], "Link": url})
    return out[:n]


def facts_for(tickers):
    """{ticker: facts}, fetched together. Answers are saved for the next time Yahoo refuses."""
    saved = load_data("facts.json") or {}
    with ThreadPoolExecutor(8) as pool:
        out = dict(zip(tickers, pool.map(lambda t: facts(t, saved.get(t)), tickers)))
    new = {t: {**f, "results": f["results"] and str(f["results"])} for t, f in out.items() if any(f.values())}
    if any(saved.get(t) != f for t, f in new.items()):
        save_data("facts.json", {**saved, **new})
    return out


def headlines_for(names):
    """Headlines for ((ticker, company name), ...), fetched together."""
    with ThreadPoolExecutor(8) as pool:
        return [h for found in pool.map(lambda x: headlines(*x), names) for h in found]
