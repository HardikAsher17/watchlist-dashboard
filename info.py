"""Results dates, sectors and headlines. Yahoo first; Nasdaq's calendar and FMP's profile when Yahoo refuses (it often does on cloud servers)."""
import datetime as dt
import functools
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
import yfinance as yf

from rules import SKILLS, _load

KEYWORDS = _load("trader_news", SKILLS / "trader-news/news.py").KEYWORDS
GENERIC = {"national", "general", "american", "united", "first", "the", "international", "global", "advanced"}


def fmp_key():
    f = Path(__file__).parent / ".fmp_key"
    return f.read_text().strip() if f.exists() else os.environ.get("FMP_API_KEY")


def nasdaq_day(d):
    """Tickers reporting on one day. Empty if Nasdaq fails or takes too long."""
    try:
        r = requests.get("https://api.nasdaq.com/api/calendar/earnings", params={"date": d.isoformat()},
                         headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=6)
        return [row["symbol"] for row in (r.json().get("data") or {}).get("rows") or []]
    except Exception:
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


def facts(t):
    """Next quarterly results date (Yahoo's, often an estimate, else Nasdaq's within 14 days), sector and company name."""
    k, out = yf.Ticker(t), {"results": None, "sector": None, "name": None}
    try:
        out["results"] = min((d for d in k.calendar.get("Earnings Date") or [] if d >= dt.date.today()), default=None)
    except Exception:
        pass
    try:
        i = k.info
        out["sector"], out["name"] = i.get("sector") or None, i.get("shortName")
    except Exception:
        pass
    if out["results"] is None:
        out["results"] = nasdaq_calendar(dt.date.today(), dt.datetime.now().hour).get(t)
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
    except Exception:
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
    """{ticker: facts}, fetched together."""
    with ThreadPoolExecutor(8) as pool:
        return dict(zip(tickers, pool.map(facts, tickers)))


def headlines_for(names):
    """Headlines for ((ticker, company name), ...), fetched together."""
    with ThreadPoolExecutor(8) as pool:
        return [h for found in pool.map(lambda x: headlines(*x), names) for h in found]
