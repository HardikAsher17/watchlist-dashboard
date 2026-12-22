"""Is there recent news that should stop a purchase? Headlines from Yahoo, plus the company's own 8-K filings from the SEC.

Rules only: it matches words in headlines, so it can miss things or misread them. Several stories about one event count once.
"""
import datetime as dt
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import requests
import yfinance as yf

import info
import rules

DAYS = 30          # how far back headlines count
FILING_DAYS = 90   # how far back SEC filings count
# (topic, pattern). Serious news blocks a BUY whatever else is reported.
SERIOUS = [
    ("bankruptcy", r"bankrupt\w*|chapter 11|insolven\w*|going concern"),
    ("delisting", r"delist\w*"),
    ("accounts in doubt", r"restat(e|es|ed|ing|ement)\b.{0,40}(results|earnings|financ|accounts)|accounting (probe|scandal|irregularit\w+|fraud|error\w*)|auditor (resign|quit)\w*"),
    ("fraud or criminal case", r"fraud|indict(ed|ment)\w*|criminal(ly)? (charge\w*|probe|investigation)|(SEC|DOJ|Justice Department) (charges|sues)|charged with"),
    ("missed debt payment", r"(defaults?|defaulted) on|misses (debt|interest|bond) payment"),
    ("trading halted", r"trading (is |was )?(halted|suspended)|halts trading"),
]
BAD = [
    ("credit rating cut", r"(cuts?|lowers?|downgrades?|slashes)\b.{0,40}\b(credit|debt) rating|credit rating\b.{0,30}\b(cut|downgrade\w*|lowered)"),
    ("analyst downgrade or target cut", r"downgrade[sd]?\b|(cuts?|slash(es)?|lowers?|trims?)\b.{0,45}\btargets?\b|targets? (cut|slashed|lowered)|price target cuts?"),
    ("weak results or outlook", r"miss(es|ed)?\b.{0,40}(estimate|expectation|forecast|revenue|earnings|EPS|sales)|(revenues?|earnings|EPS|sales) miss\b|(cuts?|lowers?|slashes|withdraws)\b.{0,40}(guidance|outlook|forecast)|(soft|weak|disappointing)\b.{0,20}(outlook|guidance|forecast|results|quarter)|outlook falls short|profit warning"),
    ("lawsuit or investigation", r"lawsuits?|class action|\bsue[sd]?\b|subpoena\w*|\bprobe[sd]?\b|investigat(ion|ions|ed|es|ing)|antitrust|safety review"),
    ("product recall", r"recall(s|ed|ing)?\b"),
    ("job cuts", r"layoffs?|lays? off|job cuts|cuts?\b.{0,25}\b(staff|jobs|workers|workforce)"),
    ("senior departure", r"(CEO|CFO|chief|chairman|president)\b.{0,40}\b(resigns?|steps? down|quits?|exits?|departs?|ousted|fired)|(resigns?|steps down|ousted|fires?)\b.{0,25}\b(CEO|CFO|chief|chairman)"),
    ("share sale or dilution", r"dilut(ion|ive|es)|(stock|share|equity|secondary|convertible)\b.{0,15}\boffering|resale (filing|registration)"),
    ("regulator said no", r"(FDA|regulators?|court|judge)\b.{0,25}\b(rejects?|rejected|blocks?|blocked|bans?|declines)|complete response letter|clinical hold|trial (fails|failed|failure)"),
    ("data breach or outage", r"data breach|cyber ?attack|hacked|ransomware|outage"),
    ("trade restrictions", r"export (curbs?|ban|controls?|restrictions)|sanction(s|ed)"),
    ("short seller", r"short[- ]seller (report|accus|alleg)\w*"),
    ("margin call or loan trouble", r"margin call"),
]
GOOD = [
    ("good results or outlook", r"beats?\b.{0,40}(estimate|expectation|forecast|earnings|revenue|EPS|sales)|(earnings|sales|revenue)\b.{0,12} beat|(raises|lifts|boosts|hikes)\b.{0,40}(guidance|outlook|forecast)|(outlook|EPS view|guidance) (raised|rises)|record (revenue|profit|earnings|quarter|sales|margins)"),
    ("analyst upgrade or target raise", r"upgrade[sd]?\b.{0,30}\b(to|by|at|on)\b|(raises|lifts|hikes|boosts)\b.{0,45}\btarget|target raised"),
    ("contract or deal won", r"\b(wins?|won|awarded|secures?|lands)\b.{0,60}(contract|order|deal|award|commitments|task order)"),
    ("approval", r"(wins?|gets?|receives?|secures?|grants?)\b.{0,50}\bapproval|FDA approv\w+|receive\b.{0,60}\bapproval"),
    ("buyback or higher dividend", r"buyback|repurchase program|(raises|hikes|increases|boosts)\b.{0,20}\bdividend"),
    ("case won or closed", r"(dismiss(es|ed|al)|cleared of|acquitted|drops (probe|case|lawsuit|charges)|ends (probe|investigation))"),
]
# Questions, forecasts and opinion pieces are listed but don't count.
OPINION = re.compile(r"\?|^(why|what|how|is|are|should|could|can|will|does|do|did|where|when|who|prediction|forget|missed)\b|\bprediction\b|: buy or sell|better buy|here.s what|how to |bull case|bear case|fair value|\bmay\b|\bcould\b", re.I)
CLAUSE = re.compile(r"[;.:—–|]\s|\bwhile\b|\beven as\b|\bbut\b|\bdespite\b|\bas\b|\bafter\b|, (?=[A-Z])", re.I)
COMMON = info.GENERIC | {"super", "applied", "new", "public", "southern", "western", "northern", "eastern", "best", "home", "bank", "capital", "digital",
                         "energy", "american", "us", "u.s.", "old", "great", "global", "trump", "warner", "sun", "one", "live", "open", "service", "air"}
FILINGS = {"1.03": ("bankruptcy", "serious"), "4.02": ("past accounts can't be relied on", "serious"),
           "3.01": ("exchange listing notice", "bad"), "1.05": ("cybersecurity incident", "bad"), "2.04": ("debt due early", "bad"),
           "2.06": ("large write-down", "bad"), "4.01": ("auditor changed", "bad"), "5.02": ("director or senior officer change", "note"),
           "1.02": ("major agreement ended", "note"), "2.05": ("restructuring costs", "note"), "3.02": ("new shares sold privately", "note"),
           "5.01": ("change of control", "note"), "2.02": ("results", "note"), "2.01": ("bought or sold a business", "note"), "1.01": ("major agreement signed", "note")}
FILE, SAVING = "news.json", threading.Lock()
BLOCKS = ("serious", "bad")  # answers that keep a stock off the daily list
SELL_ITEMS = {"1.03", "4.02"}


def names(t, name):
    """A pattern that finds the company in a headline."""
    words = re.findall(r"[A-Za-z0-9&'.-]+", name or t)
    first = words[0].rstrip(".,")
    short = " ".join(words[:2]).rstrip(".,") if first.lower().removesuffix(".") in COMMON and len(words) > 1 else re.sub(r"\.com$", "", first, flags=re.I)
    options = [rf"(?=[A-Z0-9])(?i:{re.escape(short)})(?!-?\w)", rf"\((?:[A-Za-z]+: ?)?{re.escape(t)}\)", rf"\b{re.escape(t)} (?i:stock|shares)\b"]
    if len(t) >= 4:
        options.append(rf"\b{re.escape(t)}\b")
    return re.compile("|".join(options))


def judge(title, who, t):
    """(level, topic) for one headline: serious, bad, good or note."""
    other = [x for x in re.findall(r"\((?:[A-Za-z]+: ?)?([A-Z]{1,5})\)", title) if x != t]
    if OPINION.search(title) or (other and f"{t})" not in title):
        return "note", ""
    parts = [p for p in CLAUSE.split(title) if p]
    mine = [p for p in parts if who.search(p)]
    if len(mine) == len(parts) or len(parts) == 1:
        mine = [title]
    elif mine and parts[0] is mine[0] and not re.search(r"\b[A-Z][a-z]+ (Stock )?(Falls|Sinks|Up|Down|Drops|Slips|Tumbles|Plunges|Soars|Rises)\b", " ".join(p for p in parts if p not in mine)):
        mine = [title]  # the headline opens with this company and no other one moves in the rest of it
    text = " . ".join(mine)
    text = re.sub(rf"({who.pattern})( \w+)? (sues|suing)\b", r"\1", text)  # being the one who sues isn't bad news
    if re.search(GOOD[-1][1], text, re.I):
        return "good", GOOD[-1][0]
    for level, table in (("serious", SERIOUS), ("bad", BAD), ("good", GOOD)):
        for topic, rx in table:
            if re.search(rx, text, re.I):
                return level, topic
    return "note", ""


def headlines(t, name, today):
    """([story], oldest date seen). Raises if Yahoo doesn't answer."""
    raw = yf.Ticker(t).get_news(count=200)
    who, out, seen, oldest = names(t, name), [], set(), today
    for x in raw:
        c = x.get("content") or {}
        try:
            day, title = dt.datetime.fromisoformat(c["pubDate"].replace("Z", "+00:00")).astimezone().date(), c["title"]
        except (KeyError, ValueError):
            continue
        oldest = min(oldest, day)
        key = re.sub(r"\W+", "", title.lower())
        if not who.search(title) or (today - day).days > DAYS or key in seen:
            continue
        seen.add(key)
        level, topic = judge(title, who, t)
        out.append({"date": day, "title": title, "level": level, "topic": topic, "source": (c.get("provider") or {}).get("displayName") or "",
                    "link": (c.get("clickThroughUrl") or c.get("canonicalUrl") or {}).get("url")})
    return out, oldest, len(raw)


def filings(t, today):
    """The company's 8-K filings. None if they can't be read (or it doesn't file any, like many foreign companies and funds)."""
    cik = None
    try:
        for f in yf.Ticker(t).sec_filings or []:
            m = re.search(r"_(\d{1,10})$", f.get("edgarUrl") or "")
            if m:
                cik = m.group(1)
                break
    except Exception:
        pass
    cik = cik or info.profile(t).get("cik")
    if not cik:
        return None
    r = requests.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers={"User-Agent": "stock-dashboard/1.0"}, timeout=10)
    r.raise_for_status()
    d = r.json()
    if t not in [x.upper() for x in d.get("tickers") or []]:
        return None
    n, out = d["filings"]["recent"], []
    for day, form, items, acc, doc in zip(n["filingDate"], n["form"], n["items"], n["accessionNumber"], n["primaryDocument"]):
        day = dt.date.fromisoformat(day)
        if not form.startswith("8-K") or (today - day).days > FILING_DAYS:
            continue
        for i in items.split(","):
            if i in FILINGS:
                topic, level = FILINGS[i]
                out.append({"date": day, "title": f"SEC filing: {topic}", "level": level, "topic": topic, "source": "SEC 8-K", "item": i,
                            "link": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"})
    return out


def check(t, name=None, today=None):
    """Everything found, and an overall answer: serious, bad, mixed, good, quiet or unknown."""
    today = today or dt.date.today()
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(headlines, t, name, today), pool.submit(filings, t, today)
    try:
        stories, oldest, seen = a.result()
        info.mark("Yahoo headlines", True)
    except Exception:
        stories, oldest, seen = None, today, 0
        info.mark("Yahoo headlines", False)
    try:
        filed = b.result()
        if filed is not None:
            info.mark("SEC filings", True)
    except Exception:
        filed = None
        info.mark("SEC filings", False)
    answer = combine(stories, filed, oldest, seen)
    remember({t: answer})
    return answer


def remember(answers):
    """Keep the short form of each answer, so the list, your holdings and Search agree and the next page opens faster."""
    now = dt.datetime.now().timestamp()
    new = {t: {"at": now, **{k: n[k] for k in ("answer", "serious", "bad", "good")},
               "sell": [{"date": str(x["date"]), "topic": x["topic"]} for x in n["sell"]]} for t, n in answers.items() if n["answer"] != "unknown"}
    if new:
        with SAVING:
            old = {t: n for t, n in (rules.load_data(FILE) or {}).items() if now - n["at"] < 86400}
            rules.save_data(FILE, old | new)


def check_many(names, max_age=3600):
    """{ticker: short answer} for ((ticker, company name), ...). Answers under an hour old are reused; the rest are checked together."""
    now, saved = dt.datetime.now().timestamp(), rules.load_data(FILE) or {}
    out = {t: {**saved[t], "sell": [{**x, "date": dt.date.fromisoformat(x["date"])} for x in saved[t]["sell"]]}
           for t, _ in names if t in saved and now - saved[t]["at"] < max_age}
    todo = [x for x in names if x[0] not in out]
    if todo:
        with ThreadPoolExecutor(8) as pool:
            out.update(zip([t for t, _ in todo], pool.map(lambda x: check(*x), todo)))
    return out


def combine(stories, filed, oldest=None, seen=0):
    found = sorted((stories or []) + (filed or []), key=lambda x: ({"serious": 0, "bad": 1, "good": 2}.get(x["level"], 3), -x["date"].toordinal()))
    topics = {k: list(dict.fromkeys(x["topic"] for x in found if x["level"] == k)) for k in ("serious", "bad", "good")}
    if topics["serious"]:
        answer = "serious"
    elif not stories and (stories is None or not seen):
        answer = "unknown"
    elif len(topics["bad"]) > len(topics["good"]):
        answer = "bad"
    elif topics["bad"]:
        answer = "mixed"
    else:
        answer = "good" if topics["good"] else "quiet"
    return {"answer": answer, **topics, "items": found, "headlines": len(stories or []), "filings": filed is not None, "oldest": oldest,
            "sell": [x for x in filed or [] if x["item"] in SELL_ITEMS]}


def sentence(n):
    """The answer in words."""
    bad, good = ", ".join(n["serious"] + n["bad"]), ", ".join(n["good"])
    return {"serious": f"serious news: {', '.join(n['serious'])}", "bad": f"more bad news than good: {bad}" + (f" (good: {good})" if good else ""),
            "mixed": f"mixed: {bad}, but also {good}", "good": f"good news: {good}", "quiet": "nothing notable found",
            "unknown": "the news couldn't be checked"}[n["answer"]]
