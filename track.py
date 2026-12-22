"""How each stock did after it first appeared on the daily list, next to an S&P 500 fund (SPY) over the same days."""
import datetime as dt

import pandas as pd

import rules

FUND = "SPY"
GAP = 30        # days off the list before a return counts as a new pick
ORDER_DAYS = 20  # trading days a buy limit is left open
ENOUGH = 30     # picks needed, each at least a quarter old, before the averages mean much


def picks(history):
    """[(date first listed, ticker)], oldest first."""
    seen, out = {}, []
    for day in sorted(history):
        d = dt.date.fromisoformat(day)
        for t in history[day]:
            if t not in seen or (d - seen[t]).days > GAP:
                out.append((d, t))
            seen[t] = d
    return out


def trade(df, i, s):
    """What following the buy limit, stop and sell limit from bar i would have done. Same fill rules as the backtest."""
    try:
        L = rules.levels(df.iloc[i], s)
    except ValueError:
        return "No order", None
    px, last = None, float(df.attrs.get("live") or df.Close.iloc[-1])
    for k, bar in enumerate(df.iloc[i + 1:].itertuples(), 1):
        entered = False
        if px is None:
            if k > ORDER_DAYS:
                return "Never filled", None
            if bar.Low >= L["buy"]:
                continue
            px, entered = min(bar.Open, L["buy"]) * (1 + rules.SLIPPAGE), True
        if bar.Low <= L["stop"]:
            return "Stopped out", (min(L["stop"], bar.Open) * (1 - rules.SLIPPAGE) / px - 1) * 100
        if not entered and bar.High > L["sell"]:
            return "Hit target", (max(L["sell"], bar.Open) * (1 - rules.SLIPPAGE) / px - 1) * 100
    return ("Waiting to fill", None) if px is None else ("Open", (last / px - 1) * 100)


def record(history, prices, s, today=None):
    today, fund, rows = today or dt.date.today(), prices[FUND], []
    for d, t in picks(history):
        if t not in prices or d >= today:
            continue
        df = prices[t]
        i, j = (x.index.searchsorted(pd.Timestamp(d), side="right") - 1 for x in (df, fund))
        if i < 200 or j < 0:
            continue
        what, result = trade(df, i, s)
        up, base = ((x.attrs["live"] / x.Close.iloc[k] - 1) * 100 for x, k in ((df, i), (fund, j)))
        rows.append({"Listed": d, "Ticker": t, "Price then": float(df.Close.iloc[i]), "Price now": df.attrs["live"], "Stock %": up,
                     "S&P 500 fund %": base, "Difference": up - base, "Order": what, "Order result %": result})
    return pd.DataFrame(rows)


def summary(R, today=None):
    today = today or dt.date.today()
    closed = R[R.Order.isin(["Hit target", "Stopped out"])]
    return {"n": len(R), "stock": R["Stock %"].mean(), "fund": R["S&P 500 fund %"].mean(), "beat": 100 * (R.Difference > 0).mean(),
            "filled": int(R["Order result %"].notna().sum()), "targets": int((R.Order == "Hit target").sum()),
            "stops": int((R.Order == "Stopped out").sum()), "closed": closed["Order result %"].mean() if len(closed) else None,
            "old": int((R.Listed.map(lambda d: (today - d).days) >= 90).sum())}
