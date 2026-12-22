"""Every US-listed stock and fund with its name, for the search box. From Nasdaq's public daily list."""
import datetime as dt
import re

import requests

import rules

DAYS = 7
SKIP = re.compile(r"\b(warrants?|units?|rights?|preferred|notes? due|debentures?)\b", re.I)
TAIL = re.compile(r"\s*(-\s+)?(\b(Class [A-Z]|Series [A-Z]|New)\b\s*)?\b(Common Stock|Common Shares?|Ordinary Shares?|American Depositary|Depositary Shares?|"
                  r"Common Units|Shares of Beneficial|Subordinate Voting|Capital Stock)\b.*$", re.I)


def parse(text, etf, test):
    out = {}
    for line in text.splitlines()[1:]:
        c = line.split("|")
        if len(c) < 7 or c[test] != "N" or not re.fullmatch(r"[A-Z]{1,5}(\.[A-Z])?", c[0]):
            continue
        if c[etf] != "Y" and SKIP.search(c[1]):
            continue
        name = c[1].strip() if c[etf] == "Y" else TAIL.sub("", c[1]).strip(" -,") or c[1].strip()
        out[c[0].replace(".", "-")] = name
    return out


def load():
    """{ticker: name}, at most a week old when Nasdaq answers. {} if there has never been a list."""
    saved = rules.load_data("symbols.json") or {}
    if saved and (dt.date.today() - dt.date.fromisoformat(saved["as_of"])).days < DAYS:
        return saved["names"]
    try:
        names = {}
        for f, etf, test in (("nasdaqlisted", 6, 3), ("otherlisted", 4, 6)):
            r = requests.get(f"https://www.nasdaqtrader.com/dynamic/SymDir/{f}.txt", timeout=15)
            r.raise_for_status()
            names |= parse(r.text, etf, test)
        if len(names) > 5000:
            names = dict(sorted(names.items()))
            rules.save_data("symbols.json", {"as_of": str(dt.date.today()), "names": names})
            return names
    except requests.RequestException:
        pass
    return saved.get("names", {})


def labels(names):
    """{what the dropdown shows: ticker}: every ticker in order, then every company name in order."""
    return {f"{t} · {n}": t for t, n in sorted(names.items())} | {f"{n} · {t}": t for t, n in sorted(names.items(), key=lambda x: (x[1].lower(), x[0]))}


def find(text, names):
    """The ticker for text typed without picking from the list: a ticker, or the start of a company's name."""
    t = text.strip().upper().replace(".", "-")
    if not t or t in names:
        return t
    starts = sorted((len(n), k) for k, n in names.items() if n.lower().startswith(text.strip().lower()))
    return starts[0][1] if starts and len(t) > 2 else t
