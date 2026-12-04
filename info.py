"""Results dates and headlines from Yahoo Finance."""
import datetime as dt
import re

import yfinance as yf

from rules import SKILLS, _load

KEYWORDS = _load("trader_news", SKILLS / "trader-news/news.py").KEYWORDS
GENERIC = {"national", "general", "american", "united", "first", "the", "international", "global", "advanced"}


def facts(t):
    """Next quarterly results date (often Yahoo's estimate) and sector. None when unknown."""
    k, out = yf.Ticker(t), {"results": None, "sector": None}
    try:
        out["results"] = min((d for d in k.calendar.get("Earnings Date") or [] if d >= dt.date.today()), default=None)
        out["sector"] = k.info.get("sector", "").replace("Financial Services", "Financial") or None
    except Exception:
        pass
    return out


def headlines(t, days=7, n=4):
    """Recent stories that name the company in the headline, tagged with trader-news's keywords."""
    try:
        k = yf.Ticker(t)
        words = re.findall(r"[A-Za-z0-9&'-]+", k.info.get("shortName") or t)
        stories = k.news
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
