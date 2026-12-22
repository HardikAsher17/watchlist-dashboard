"""Option ideas built on the stock levels: sell a put at the buy limit, sell a call at the sell limit.

Prices are Yahoo's: the bid/ask midpoint during market hours, otherwise the last trade.
Volatility is solved from that price with the Black-Scholes pricer from options-strategy-advisor.
Black-Scholes treats these as European options with no dividends, so the chances are estimates.
"""
import datetime as dt
import math

import yfinance as yf

import info
from rules import SKILLS, _load

BS = _load("black_scholes", SKILLS / "options-strategy-advisor/scripts/black_scholes.py").OptionPricer
MIN_DAYS, MAX_DAYS = 21, 60


def rate():
    """13-week Treasury bill yield, as a decimal."""
    try:
        return float(yf.Ticker("^IRX").history(period="5d").Close.iloc[-1]) / 100
    except Exception:
        return 0.04


def implied_vol(kind, price, S, K, T, r):
    """The volatility at which Black-Scholes gives this option price (bisection). None if no volatility fits."""
    f = lambda v: getattr(BS(S, K, T, r, v), f"{kind}_price")() - price
    lo, hi = 0.01, 5.0
    if f(lo) > 0 or f(hi) < 0:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) < 0 else (lo, mid)
    return (lo + hi) / 2


def expiry(dates, results, today=None):
    """Nearest expiry 3 to 8 weeks out that ends before the next results date."""
    today = today or dt.date.today()
    for d in sorted(dt.date.fromisoformat(x) for x in dates):
        if MIN_DAYS <= (d - today).days <= MAX_DAYS and (results is None or d < results):
            return d
    return None


def quote(row, S, K, T, r, kind):
    live = row.bid > 0 and row.ask > 0
    price = (row.bid + row.ask) / 2 if live else row.lastPrice
    if not price or price <= 0:
        return None
    iv = implied_vol(kind, price, S, K, T, r)
    if iv is None:
        return None
    p = BS(S, K, T, r, iv)
    d2 = p._d2()
    return {"price": price, "live": live, "iv": iv, "last_trade": row.lastTradeDate.date(),
            "spread": (row.ask - row.bid) / price if live else None, "oi": int(row.openInterest or 0),
            # Black-Scholes chance of finishing below (put) or above (call) the strike
            "chance": (1 - _N(d2)) if kind == "put" else _N(d2)}


def _N(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def ideas(t, L, s, r):
    """A cash-secured put at the buy limit and a covered call at the sell limit, or the reason there are none."""
    k = yf.Ticker(t)
    try:
        dates = k.options
        info.mark("Yahoo option prices", True)
    except Exception:
        info.mark("Yahoo option prices", False)
        return {"why": "Yahoo didn't return option prices"}
    if not dates:
        return {"why": "no listed options"}
    exp = expiry(dates, L.get("results"))
    if exp is None:
        return {"why": "no expiry 3–8 weeks out before the next results"}
    try:
        chain = k.option_chain(str(exp))
    except Exception:
        return {"why": "Yahoo didn't return option prices"}
    S = L["live"]
    days = (exp - dt.date.today()).days
    T = days / 365
    out = {"expiry": exp, "days": days}
    puts = chain.puts[chain.puts.strike <= L["buy"]]
    calls = chain.calls[chain.calls.strike >= L["sell"]]
    if len(puts):
        row = puts.iloc[-1]
        q = quote(row, S, row.strike, T, r, "put")
        if q:
            K = float(row.strike)
            out["put"] = {**q, "strike": K, "collateral": K * 100, "income": q["price"] * 100,
                          "net_buy": K - q["price"], "yearly": q["price"] / K * 365 / days * 100,
                          "fits": K * 100 <= s["account"] * s["max_position_pct"] / 100}
    if len(calls):
        row = calls.iloc[0]
        q = quote(row, S, row.strike, T, r, "call")
        if q:
            K = float(row.strike)
            out["call"] = {**q, "strike": K, "income": q["price"] * 100, "own_cost": S * 100,
                           "if_called": (K - S + q["price"]) * 100, "yearly": q["price"] / S * 365 / days * 100,
                           "fits": S * 100 <= s["account"] * s["max_position_pct"] / 100}
    if "put" not in out and "call" not in out:
        out["why"] = "no usable prices near the levels"
    return out


def stale(q):
    return not q["live"] and (dt.date.today() - q["last_trade"]).days > 4


def note(q):
    if stale(q):
        return f"last traded {q['last_trade']:%b %-d}"
    if not q["live"]:
        return "last trade, market closed"
    return "wide spread" if q["spread"] > 0.10 else ""


def puts_table(rows):
    import pandas as pd
    return pd.DataFrame([{"Ticker": t, "Expiry": o["expiry"], "Days": o["days"], "Strike": o["put"]["strike"],
                          "Premium": o["put"]["price"], "You get": o["put"]["income"], "Cash held": o["put"]["collateral"],
                          "Net buy price": o["put"]["net_buy"], "Chance of buying %": o["put"]["chance"] * 100,
                          "Yearly return %": o["put"]["yearly"], "Volatility %": o["put"]["iv"] * 100,
                          "Fits your limits": "yes" if o["put"]["fits"] else "no", "Note": note(o["put"])}
                         for t, o in rows.items() if "put" in o])


def calls_table(rows):
    import pandas as pd
    return pd.DataFrame([{"Ticker": t, "Expiry": o["expiry"], "Days": o["days"], "Strike": o["call"]["strike"],
                          "Premium": o["call"]["price"], "You get": o["call"]["income"], "100 shares cost": o["call"]["own_cost"],
                          "Gain if called": o["call"]["if_called"], "Chance called away %": o["call"]["chance"] * 100,
                          "Yearly return %": o["call"]["yearly"], "Volatility %": o["call"]["iv"] * 100,
                          "Fits your limits": "yes" if o["call"]["fits"] else "no", "Note": note(o["call"])}
                         for t, o in rows.items() if "call" in o])


FORMULAS = [
    ("Premium", "bid/ask midpoint in market hours, otherwise the last trade", "per share; one contract is 100 shares"),
    ("You get", "premium × 100", "paid to you when you sell the option"),
    ("Cash held", "strike × 100", "your broker sets this aside until expiry"),
    ("Net buy price", "strike − premium", "what each share really costs if you're assigned"),
    ("Gain if called", "(strike − price now + premium) × 100", "if you buy 100 shares today and they're called away"),
    ("Yearly return", "premium ÷ strike (put) or ÷ price now (call) × 365 ÷ days", "if nothing happens, repeated all year"),
    ("Volatility", "the volatility at which Black-Scholes matches the premium", "solved with options-strategy-advisor's pricer"),
    ("Chance of buying", "N(−d2) from Black-Scholes", "chance the price ends below the strike at expiry"),
    ("Chance called away", "N(d2) from Black-Scholes", "chance the price ends above the strike at expiry"),
    ("Fits your limits", "cash held (put) or 100 shares (call) ≤ account × max position %", "from your sidebar settings"),
]
