"""Public companies with US government contracts, from usaspending.gov."""
import datetime as dt
import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests
import yfinance as yf

from rules import HERE

API = "https://api.usaspending.gov/api/v2/"
TYPES = ["A", "B", "C", "D"]  # contracts only, no grants or loans
SUFFIX = {"INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "HOLDINGS", "HOLDING", "PLC", "LTD",
          "LIMITED", "LLC", "LP", "THE"}


def norm(name):
    name = re.sub(r"\(.*?\)", " ", name.upper()).replace("&", " AND ")
    return " ".join(w for w in re.sub(r"[^A-Z0-9 ]", "", name.replace("-", " ")).split() if w not in SUFFIX)


def ticker_names():
    """Company name -> ticker, from Nasdaq's daily list of every US-listed stock."""
    out = {}
    for f, test, etf in (("nasdaqlisted", 3, 6), ("otherlisted", 6, 4)):
        r = requests.get(f"https://www.nasdaqtrader.com/dynamic/SymDir/{f}.txt", timeout=60)
        r.raise_for_status()
        for line in r.text.splitlines()[1:-1]:
            c = line.split("|")
            m = re.match(r"(.+?)\s*-?\s*(Class [A-C] )?(Common Stock|Common Shares|Ordinary Shares)", c[1])
            if m and c[test] == "N" and c[etf] == "N":
                out.setdefault(norm(m.group(1)), c[0].replace(".", "-"))
    for a in pd.read_csv(HERE / "contract_aliases.csv").itertuples():
        out[norm(a.recipient_name)] = a.ticker
    return out


def post(path, body):
    waits = (10, 20, 90)  # answers normally take under a second, but some hang; asking again is quicker than waiting
    for attempt, wait in enumerate(waits):
        try:
            r = requests.post(API + path, json=body, timeout=wait)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if attempt == len(waits) - 1:
                raise


def windows(today=None):
    """Defense contracts are published about 90 days late, so end at the last full month 120+ days ago."""
    end = ((today or dt.date.today()) - dt.timedelta(days=120)).replace(day=1)  # exclusive
    return end.replace(year=end.year - 2), end.replace(year=end.year - 1), end


def two_years(rid):
    """(latest 12 months, prior 12 months) of contract dollars for one parent company, subsidiaries included."""
    a, b, c = windows()
    tot = []
    for s, e in ((b, c), (a, b)):
        d = post("search/spending_over_time/", {"group": "fiscal_year", "filters": {
            "recipient_id": rid, "award_type_codes": TYPES,
            "time_period": [{"start_date": str(s), "end_date": str(e - dt.timedelta(days=1))}]}})
        tot.append(sum(x["aggregated_amount"] or 0 for x in d["results"]))
    return tot


def revenue(t):
    try:
        i = yf.Ticker(t).info
        return i.get("totalRevenue") if i.get("financialCurrency") == "USD" else None
    except Exception:
        return None


def scan(pages=8, keep=80):
    names, ids = ticker_names(), {}
    for p in range(1, pages + 1):
        for r in post("recipient/", {"order": "desc", "sort": "amount", "page": p, "limit": 100,
                                     "award_type": "contracts"})["results"]:
            t = names.get(norm(r["name"] or ""))
            if t and r["recipient_level"] == "P":
                ids.setdefault(t, {"name": r["name"], "ids": [], "amt": 0})
                ids[t]["ids"].append(r["id"])
                ids[t]["amt"] += r["amount"]
    top = sorted(ids, key=lambda t: -ids[t]["amt"])[:keep]
    with ThreadPoolExecutor(6) as ex:
        sums = list(ex.map(lambda t: [two_years(i) for i in ids[t]["ids"]], top))
        revs = list(ex.map(revenue, top))
    rows = []
    for t, parts, rev in zip(top, sums, revs):
        now, before = sum(x[0] for x in parts), sum(x[1] for x in parts)
        if now <= 0:
            continue
        rows.append({
            "ticker": t, "company": ids[t]["name"], "latest": now, "prior": before, "revenue": rev,
            "share": 100 * now / rev if rev else None,
            "boost": 100 * (now - before) / rev if rev else None,
            # A company re-registering under a new ID looks like explosive growth.
            "suspect": before < 0.2 * now,
        })
    return pd.DataFrame(rows)


def fill_revenue(rows, *older):
    """Where Yahoo gave no revenue, use the last known one. Yearly revenue moves slowly, and without it nothing can be a candidate."""
    known = {r["ticker"]: r["revenue"] for old in reversed(older) for r in old if r.get("revenue")}
    out = []
    for r in rows:
        rev = r.get("revenue") or known.get(r["ticker"])
        if rev and not r.get("revenue"):
            r = {**r, "revenue": rev, "share": 100 * r["latest"] / rev, "boost": 100 * (r["latest"] - r["prior"]) / rev, "older_revenue": True}
        out.append(r)
    return out


def candidates(df):
    """Contracts are at least 5% of revenue and growing, with a believable history. Biggest boost first."""
    return df[(df.share >= 5) & (df.boost > 0) & ~df.suspect].sort_values("boost", ascending=False)


if __name__ == "__main__":
    pd.set_option("display.width", 220, "display.max_rows", 200)
    d = scan()
    print(windows())
    print(d.round(1).to_string())
    print(candidates(d).ticker.tolist())
