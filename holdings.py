"""Stocks you own: a verdict for each, and what selling the losers could do for your tax. Saved only in data/, which git ignores."""
import datetime as dt

import pandas as pd

import advice
import newscheck
import report
import rules

FILE = "holdings.json"
COLUMNS = ["Ticker", "Shares", "Paid per share", "Bought", "Taxable"]


def load():
    return rules.load_data(FILE) or {"lots": [], "gains": 0.0, "rate": 22}


def save(d):
    rules.save_data(FILE, d)
    (rules.HERE / "data" / FILE).chmod(0o600)


def frame(lots):
    df = pd.DataFrame(lots, columns=COLUMNS)
    df["Bought"] = pd.to_datetime(df.Bought, errors="coerce")
    df["Taxable"] = df.Taxable.map(lambda x: str(x).strip().lower() not in ("false", "0", "no")).astype(bool)
    return df.astype({"Ticker": "object", "Shares": "float", "Paid per share": "float"})


def clean(df):
    """(lots that are complete, number of rows that aren't)."""
    lots, bad = [], 0
    for r in df.to_dict("records"):
        t = rules.ticker(r["Ticker"]) if isinstance(r["Ticker"], str) else None
        n, paid = (pd.to_numeric(r[c], errors="coerce") for c in ("Shares", "Paid per share"))
        if not t and pd.isna(n) and pd.isna(paid):
            continue
        if not t or not n > 0 or not paid > 0:
            bad += 1
            continue
        lots.append({"Ticker": t, "Shares": float(n), "Paid per share": float(paid),
                     "Bought": None if pd.isna(r["Bought"]) else str(pd.Timestamp(r["Bought"]).date()),
                     "Taxable": True if pd.isna(r["Taxable"]) else bool(r["Taxable"])})
    return lots, bad


def review(lots, prices, s, today=None, news=None):
    """One row per purchase. Stocks without prices are left out. news: {ticker: answer} from newscheck."""
    today, rows = today or dt.date.today(), []
    for lot in lots:
        t, n, paid = lot["Ticker"], lot["Shares"], lot["Paid per share"]
        if t not in prices:
            continue
        df = prices[t]
        live = df.attrs["live"]
        verdict, why, _ = advice.holding(df, live, report.plan([t], {t: df}, s).get(t), s)
        if news and t in news:
            verdict, why = advice.with_news(verdict, why, news[t])
        bought = dt.date.fromisoformat(lot["Bought"]) if lot["Bought"] else None
        gain, notes = (live - paid) * n, []
        top = float(df.High.max())
        if paid > top * 1.02:
            notes.append(f"You entered ${paid:,.2f}, but it hasn't traded above ${top:,.2f} in 5 years. Is that the total you paid, "
                         "or was there a stock split?")
        harvest = lot["Taxable"] and gain < 0
        recent = [o for o in lots if o is not lot and o["Ticker"] == t and o["Bought"]
                  and 0 <= (today - dt.date.fromisoformat(o["Bought"])).days <= 30]
        if harvest and recent:
            notes.append("You bought more within the last 30 days, so some of this loss may not count yet.")
        rows.append({"Ticker": t, "Verdict": verdict, "Shares": n, "Paid": paid, "Price now": live, "Value": live * n, "Gain or loss": gain,
                     "Gain %": (live / paid - 1) * 100,
                     "Held": None if not bought else "over a year" if today > (pd.Timestamp(bought) + pd.DateOffset(years=1)).date() else "a year or less",
                     "Rebuy from": today + dt.timedelta(days=31) if harvest else None, "Taxable": lot["Taxable"],
                     "Why": why[0].upper() + why[1:] + ".", "News": newscheck.sentence(news[t]) if news and t in news else "", "Note": " ".join(notes)})
    return pd.DataFrame(rows)


def tax_use(loss, gains, rate):
    """Where a loss goes this year. gains: what you've already realized this year, negative if it's a net loss."""
    offset = min(loss, max(gains, 0))
    room = max(0, advice.LOSS_LIMIT - max(-gains, 0))
    other = min(loss - offset, room)
    return {"offset": offset, "other": other, "saves": other * rate / 100, "carry": loss - offset - other}
