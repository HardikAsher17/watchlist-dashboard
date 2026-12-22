"""Refreshes the data and writes a daily report. Run it by hand or on a schedule; the dashboard also refreshes itself."""
import datetime as dt
import io
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

import contracts
import info
import market
import newscheck
import rules
from rules import HERE

DATA = HERE / "data"
MAX_PICKS = 10
RESULTS_DAYS = 7   # skip a stock this close to its results: a bad report can jump straight past the stop
NOTE = ("Rules-based output, not financial advice. Nothing here places an order. "
        "Win rate, return and drawdown are from a 3-year backtest of the same rule.")


# From a test of monthly picks, March 2020 to August 2026, default settings. Each stock was counted only after it
# joined the index, bought at the close and held 3 months. Companies that later left the index are missing, so the
# real odds are probably a little worse.
ODDS = ("In a 2020–2026 test, stocks passing this filter were up 10% or more after 3 months 37% of the time and down 10% or "
        "more 18% of the time. For the average S&P 500 stock it was 31% and 15%. A 10% gain is a target, not a forecast.")
SP500 = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"


def refresh_screen(s, n=60):
    """S&P 500 stocks in an uptrend with a big enough target, nearest to their buy limit first.

    Ranking by momentum was tested too. It gave the same odds of a 10% gain and more 10% losses.
    """
    try:
        r = requests.get(SP500, timeout=60)
        r.raise_for_status()
        tickers = [t.replace(".", "-") for t in pd.read_csv(io.StringIO(r.text)).Symbol]
        prices = rules.fetch(tickers)
        if len(prices) < 400:
            raise RuntimeError(f"prices for only {len(prices)} stocks")
        P = {t: L for t, L in plan(tickers, prices, s).items() if not rules.problem(L, s)}
        best = sorted(P, key=lambda t: P[t]["close"] / P[t]["buy"])[:n]
        rules.save_data("screen.json", {"as_of": str(dt.date.today()), "tickers": best, "passed": len(P),
                                                     "above50": round(100 * sum(p.Close.iloc[-1] > p.SMA50.iloc[-1] for p in prices.values()) / len(prices), 1)})
    except Exception as e:
        return f"S&P 500 screen failed today ({type(e).__name__}); using the last good list."


def load_screen():
    return rules.load_data("screen.json") or {"as_of": None, "tickers": [], "passed": 0}


def plan(tickers, prices, s):
    out = {}
    for t in tickers:
        if t in prices:
            try:
                out[t] = rules.levels(prices[t].iloc[-1], s)
            except ValueError:  # stop would be at or below zero
                pass
    return out


def choose(wl, con, scr, prices, s, facts=info.facts_for, news=None):
    """Up to 10 stocks that are a BUY LIMIT right now: your watchlist first, then contractors, then the S&P 500."""
    cands = contracts.candidates(con).ticker.tolist() if con is not None else []
    picks, skipped, from_contracts, ready, known, sectors, heard = {}, {}, 0, {}, {}, Counter(), {}
    order = [(t, "Watchlist") for t in wl] + [(t, "Contractor") for t in cands] + [(t, "S&P 500") for t in scr]

    def passes(t):
        """Levels and backtest if the stock is a buy on price alone."""
        if t not in ready:
            L = plan([t], prices, s).get(t)
            ready[t] = None
            if L and not rules.problem(L, s):
                # Each order is checked on its own. The page shows what buying all of them would cost.
                rules.risk_check({t: L}, s)
                L["backtest"] = rules.backtest(prices[t], s)
                if L["status"] == "BUY LIMIT" and L["backtest"]["return"] > 0:
                    ready[t] = L
        return ready[t]

    def look_up(t):
        """Results dates are slow to fetch, so get them for the next several stocks at once."""
        if t not in known:
            rest = [x for x, _ in order[[x for x, _ in order].index(t):]]
            batch = []
            for x in dict.fromkeys(rest):
                if len(batch) == MAX_PICKS:
                    break
                if x not in known and passes(x):
                    batch.append(x)
            known.update(facts(tuple(batch)))
            if news:
                heard.update(news(tuple((x, known[x].get("name")) for x in batch)))
        return known[t]

    for t, source in order:
        if len(picks) == MAX_PICKS:
            break
        if t in picks or t in skipped or (source == "Contractor" and from_contracts == 4):
            continue
        L = passes(t)
        if not L:
            continue
        L["live"], L["source"] = prices[t].attrs["live"], source
        L.update(look_up(t))
        if L["live"] <= L["stop"]:
            skipped[t] = "price has fallen through the stop"
        elif L["results"] and (L["results"] - dt.date.today()).days <= RESULTS_DAYS:
            skipped[t] = f"reports results on {L['results']}"
        elif t in heard and heard[t]["answer"] in newscheck.BLOCKS:
            skipped[t] = newscheck.sentence(heard[t])
        elif L["sector"] and sectors[L["sector"]] >= s["max_sector"]:
            skipped[t] = f"the list already has {sectors[L['sector']]} from {L['sector']}"
        else:
            picks[t] = L
            L["news"] = newscheck.sentence(heard[t]) if t in heard else None
            sectors[L["sector"]] += 1
            from_contracts += source == "Contractor"
    return picks, skipped


def table(picks):
    rows, trend = [], (market.load() or {}).get("sectors", {})
    for t, L in picks.items():
        b = L["backtest"]
        rows.append({"Ticker": t, "From": L["source"], "Price now": L["live"], "Buy limit": L["buy"], "Stop": L["stop"],
                     "Sell limit": L["sell"], "Target %": rules.target_pct(L), "Shares": L["shares"],
                     "Next results": L["results"], "You own": L.get("owned") or "", "News": L.get("news") or "",
                     "Sector": f"{L['sector']} ({trend[L['sector']].lower()})" if L["sector"] in trend else L["sector"],
                     "Win rate %": b["win_rate"], "Trades": b["trades"],
                     "Return %": b["return"], "Max drawdown %": b["max_dd"]})
    return pd.DataFrame(rows)


def cash_note(picks, s):
    cost = sum(L["shares"] * L["buy"] for L in picks.values())
    have = s["account"] * (1 - s["cash_buffer_pct"] / 100)
    return (f"Buying all {len(picks)} would cost ${cost:,.0f}. Your account has ${have:,.0f} after the cash buffer"
            + (", so you can't buy them all." if cost > have else "."))


def starter_contracts():
    f = HERE / "seed" / "contracts.json"
    return json.loads(f.read_text())["rows"] if f.exists() else []


def load_contracts():
    d = rules.load_data("contracts.json")
    if not d:
        return None, None
    return pd.DataFrame(contracts.fill_revenue(d["rows"], starter_contracts())), d["as_of"]


def refresh_contracts():
    """Returns a warning when the scan fails and the last good one is kept."""
    try:
        df = contracts.scan()
        if len(df) < 20:
            raise RuntimeError(f"only {len(df)} companies matched")
    except Exception as e:
        return f"Contract scan failed today ({type(e).__name__}); using the last good scan if there is one."
    last = rules.load_data("contracts.json")
    rows = contracts.fill_revenue(json.loads(df.to_json(orient="records")), last["rows"] if last else [], starter_contracts())
    rules.save_data("contracts.json", {"as_of": str(dt.date.today()), "rows": rows})


def md(df):
    cols = list(df.columns)
    fmt = lambda v: "n/a" if pd.isna(v) else f"{v:,.2f}" if isinstance(v, float) else str(v)
    return "\n".join(["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
                     + ["| " + " | ".join(fmt(v) for v in r) + " |" for r in df.itertuples(index=False)])


def refresh(s):
    """Bring every data file up to date. Returns any warnings."""
    DATA.mkdir(exist_ok=True)
    # Contract data moves slowly, so scan it once a day.
    fresh = load_contracts()[1] == str(dt.date.today())
    with ThreadPoolExecutor(1) as pool:  # the slow scan runs alongside the rest
        scan = None if fresh else pool.submit(refresh_contracts)
        notes = [refresh_screen(s), market.refresh(load_screen().get("above50"))]
        return " ".join(filter(None, [scan and scan.result(), *notes]))


def main():
    (HERE / "reports").mkdir(exist_ok=True)
    s, wl, today = rules.load_settings(), rules.load_watchlist(), str(dt.date.today())
    warn = refresh(s)
    (con, as_of), scr = load_contracts(), load_screen()
    prices = rules.fetch(list(dict.fromkeys(wl + (contracts.candidates(con).ticker.tolist() if con is not None else []) + scr["tickers"])))
    if not prices:
        raise RuntimeError("no price data")
    missing = [t for t in wl if t not in prices]
    picks, skipped = choose(wl, con, scr["tickers"], prices, s, news=newscheck.check_many)
    news = [h for t, L in picks.items() for h in info.headlines(t, L.get("name"))]

    f = DATA / "history.json"
    hist = json.loads(f.read_text()) if f.exists() else {}
    now = list(picks)
    earlier = [d for d in hist if d < today]
    hist[today] = now
    f.write_text(json.dumps(hist))
    diff = lambda old: f"New: {', '.join(t for t in now if t not in old) or 'none'}. Removed: {', '.join(t for t in old if t not in now) or 'none'}."

    lines = [f"# Recommendations for {today}", "", f"Updated {dt.datetime.now():%H:%M}. {NOTE}", "", ODDS, ""]
    if warn:
        lines += [f"**{warn}**", ""]
    if missing:
        lines += [f"**No price history for:** {', '.join(missing)}", ""]
    lines += ["**Since the last report day:** " + (diff(hist[max(earlier)]) if earlier else "nothing to compare with yet."), "",
              md(table(picks)) if picks else "Nothing qualifies today.", "", cash_note(picks, s), "", market.summary(market.load(), s), ""]
    lines += [f"- Left out {t}: {why}" for t, why in skipped.items()]
    lines += ["", "## Headlines", ""] + [f"- **{h['Ticker']}** {h['Date']}: [{h['Headline']}]({h['Link']}) ({h['Source']})" for h in news]
    path = HERE / "reports" / f"{today}.md"
    path.write_text("\n".join(lines) + "\n")
    print(path)


if __name__ == "__main__":
    if "--data-only" in sys.argv:  # started by the dashboard
        (DATA / "warning.txt").write_text(refresh(rules.DEFAULTS))
    else:
        main()
