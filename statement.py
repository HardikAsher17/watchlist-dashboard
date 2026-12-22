"""Find the stocks in a broker's PDF statement. Read in memory on the machine running the app; nothing is saved or sent anywhere."""
import io
import re

import pandas as pd

import rules

MAX_MB, MAX_PAGES = 20, 80
# Column roles, checked in this order against each column's heading.
ROLES = [("skip", r"gain|loss|yield|income|%|percent|change|beginning|prior|previous|accrued|dividend|rating"),
         ("unit", r"(average|avg|unit|per[ -]share|/ ?share).*(cost|basis|paid|purchase)|(cost|basis|paid|purchase).*(average|avg|unit|per[ -]share|/ ?share|price)"),
         ("total", r"cost|basis|amount invested"),
         ("value", r"value"),
         ("date", r"acquired|purchased|purchase date|open date|trade date"),
         ("shares", r"quantity|qty|shares|units"),
         ("price", r"price|last|close"),
         ("symbol", r"symbol|ticker|\bsym\b"),
         ("skip", r".")]
ACTIVITY = re.compile(r"transaction|debit|credit|settle|activity|proceeds|commission|fees?\b|action|sold|sale", re.I)
NUMBER = re.compile(r"^\$?\(?[-+]?\$?(\d[\d,]*\.?\d*|\.\d+)\)?[a-zA-Z*†]?$")
DATE = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-](\d{4}|\d{2})$")
OPTION = re.compile(r"\b(call|put)s?\b.*\d|\d.*\b(call|put)s?\b", re.I)
CASH = re.compile(r"money market|cash|sweep|bank deposit|\btotal\b|subtotal", re.I)
NOT_TICKERS = {"INC", "CORP", "CO", "LTD", "PLC", "LLC", "ETF", "COM", "CLASS", "CL", "ADR", "NEW", "USD", "CASH", "MARGIN", "TOTAL", "THE", "N/A", "NA"}


MONTH_DATE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}\b,?|\b20\d\d\b", re.I)


class Unreadable(Exception):
    """The message is shown to the user."""


def number(text):
    if not NUMBER.match(text):
        return None
    v = float(re.sub(r"[^\d.]", "", text))
    return -v if "(" in text or "-" in text else v


def lines_of(page):
    """Words grouped into lines, top to bottom."""
    out = []
    for w in sorted(page.extract_words(keep_blank_chars=False), key=lambda w: (w["top"] + w["bottom"]) / 2):
        mid = (w["top"] + w["bottom"]) / 2
        if out and abs(mid - out[-1]["mid"]) < 3:
            out[-1]["words"].append(w)
        else:
            out.append({"mid": mid, "height": w["bottom"] - w["top"], "words": [w]})
    for l in out:
        l["words"].sort(key=lambda w: w["x0"])
        l["text"] = " ".join(w["text"] for w in l["words"])
    return out


def has_number(line):
    """True if the line has a number that isn't part of a written-out date, which headings often have."""
    return any(number(w) is not None or DATE.match(w) for w in MONTH_DATE.sub(" ", line["text"]).split())


def header(lines, i):
    """Columns [(role, x0, x1)] if line i is the heading of a holdings table, [] if it heads another table, None if it's no heading."""
    if not re.search(r"quantity|\bqty\b|\bshares\b|\bunits\b", lines[i]["text"], re.I) or has_number(lines[i]):
        return None
    group = [lines[i]]
    for step in (-1, 1):  # headings often run over several lines
        for k in (1, 2, 3):
            j = i + step * k
            if not 0 <= j < len(lines) or has_number(lines[j]) or abs(lines[j]["mid"] - lines[j - step]["mid"]) > 1.7 * lines[i]["height"]:
                break
            group.append(lines[j])
    phrases = []
    for l in group:
        # Words in one heading sit a space apart. In fonts where every letter is equally wide, a space is a full letter.
        wide = [(w["x1"] - w["x0"]) / len(w["text"]) for w in l["words"]]
        space = 1.5 * max(wide) if len(wide) > 2 and max(wide) < 1.04 * min(wide) else 0.45 * l["height"]
        for n, w in enumerate(l["words"]):
            if n and w["x0"] - l["words"][n - 1]["x1"] < space:
                phrases[-1][1], phrases[-1][3] = w["x1"], phrases[-1][3] + " " + w["text"]
            else:
                phrases.append([w["x0"], w["x1"], l["mid"], w["text"]])
    anchors = [p for p in phrases if p[2] == lines[i]["mid"]]
    columns = [[p] for p in anchors]
    for p in phrases:
        if p in anchors:
            continue
        near = [c for c in columns if min(p[1], c[0][1]) - max(p[0], c[0][0]) > 0]
        if len(near) == 1:
            near[0].append(p)
        elif not near:
            columns.append([p])
    out = []
    for c in columns:
        text = " ".join(p[3] for p in sorted(c, key=lambda p: p[2]))
        out.append((next(r for r, rx in ROLES if re.search(rx, text, re.I)), min(p[0] for p in c), max(p[1] for p in c)))
    if ACTIVITY.search(" ".join(l["text"] for l in group)):
        return []
    roles = {r for r, *_ in out}
    return sorted(out, key=lambda c: c[1]) if "shares" in roles and roles & {"unit", "total", "value", "price"} else None


def cells(line, columns):
    """{role: value} for the numbers and dates on a line, each matched to the nearest heading. "clash" if two wanted the same one."""
    best, clash = {}, False
    for w in line["words"]:
        v = w["text"] if DATE.match(w["text"]) else number(w["text"])
        if v is None:
            continue
        gap = lambda c: min(abs(w["x1"] - c[2]), abs(w["x0"] - c[1]), abs(w["x0"] + w["x1"] - c[1] - c[2]) / 2)
        k = min(range(len(columns)), key=lambda k: gap(columns[k]))
        clash = clash or (k in best and gap(columns[k]) < 45)
        if gap(columns[k]) < 45 and (k not in best or gap(columns[k]) < best[k][0]):
            best[k] = (gap(columns[k]), v)
    out = {}
    for k, (_, v) in best.items():
        role = columns[k][0]
        if role != "skip" and isinstance(v, str) == (role == "date"):
            out.setdefault(role, v)
    if clash:
        out["clash"] = True
    return out


def symbol(line, columns):
    """The ticker in the symbol column, or in brackets after the company's name."""
    for w in line["words"]:
        for role, x0, x1 in columns:
            if role == "symbol" and w["x0"] < x1 + 12 and w["x1"] > x0 - 12:
                t = w["text"].strip("*†").upper()
                if re.fullmatch(r"[A-Z]{1,5}([./-][A-Z])?", t) and w["text"].upper() == w["text"] and t not in NOT_TICKERS:
                    return t.replace("/", "-")
    m = re.findall(r"\(([A-Z]{1,5}(?:[./-][A-Z])?)\)", line["text"])
    return m[-1].replace("/", "-") if m and m[-1] not in NOT_TICKERS else None


def name_of(line, columns):
    """The words in the name column: the first column, or the second when the ticker comes first."""
    first = columns[0][0] == "symbol"
    start = columns[0][2] + 4 if first else 0
    end = columns[2 if first else 1][1] if len(columns) > 2 else 1e9
    return " ".join(w["text"] for w in line["words"] if start <= w["x0"] and w["x1"] <= end + 4 and number(w["text"]) is None
                    and not DATE.match(w["text"]) and w["text"] not in ("$", "-", "--") and "%" not in w["text"]).strip()


def cost(c):
    """(paid per share, how it was worked out)."""
    n, unit, total, price, value = (c.get(k) for k in ("shares", "unit", "total", "price", "value"))
    if unit and unit > 0:
        if total and abs(unit * n - total) > max(0.02 * total, 1):
            return unit, f"Check this: ${unit:,.2f} a share doesn't match the ${total:,.2f} total cost"
        return unit, "Cost per share, as printed"
    if total and total > 0:
        return round(total / n, 4), f"${total:,.2f} total cost ÷ {n:g} shares"
    return None, "The statement doesn't show what you paid. Type it in"


def parse(pages, names=None):
    """Rows found in a list of pages, each a list of lines. names: a function giving {company name: ticker}, used only if needed."""
    rows, columns = [], None
    for lines in pages:
        used = set()
        for i, line in enumerate(lines):
            h = header(lines, i)
            if h is not None:
                columns = h
                continue
            if not columns:
                continue
            c = cells(line, columns) if has_number(line) else {}
            if not c.get("shares") or c["shares"] <= 0 or not set(c) & {"price", "value", "unit", "total"}:
                continue
            t, name = symbol(line, columns), name_of(line, columns)
            # A long name can wrap, leaving part of it, or the ticker, on the line below or above.
            around = []
            for j in (i + 1, i - 1):
                near = 0 <= j < len(lines) and j not in used and not has_number(lines[j]) and abs(lines[j]["mid"] - line["mid"]) < 1.8 * line["height"]
                around.append(j if near and header(lines, j) is None else None)
            for j in around:
                if not t and j is not None:
                    t = symbol(lines[j], columns)
                    if t:
                        used.add(j)
            below, above = (name_of(lines[j], columns) if j is not None else "" for j in around)
            tries = [name, f"{above} {name}", f"{name} {below}", f"{above} {name} {below}"]
            if OPTION.search(line["text"]) or CASH.search(name) or (t and re.fullmatch(r"[A-Z]{3}XX", t)):
                continue
            if c.get("price") and c.get("value") and abs(c["shares"] * c["price"] - c["value"]) > max(0.03 * c["value"], 1):
                note = "Check this: shares × price doesn't match the value printed"
            else:
                note = None
            paid, how = cost(c)
            now = c.get("price") or (c["value"] / c["shares"] if c.get("value") else None)
            if c.get("clash") and not note:
                note = "Check this: the columns were hard to tell apart. " + how
            if paid and now and not 0.2 < paid / now < 5 and not note:
                note = f"Check this: ${paid:,.2f} a share is far from the statement's price of ${now:,.2f}. {how}"
            when = pd.to_datetime(c.get("date"), errors="coerce") if c.get("date") else None
            rows.append({"Ticker": t, "Name": name or above or below, "tries": tries, "Shares": c["shares"], "Paid per share": paid,
                         "Bought": None if when is None or pd.isna(when) else str(when.date()), "How it was read": note or how})
    if names and any(not r["Ticker"] and r["Name"] for r in rows):
        from contracts import norm
        try:
            known = names()
        except Exception:
            known = {}
        for r in rows:
            match = next((x.strip() for x in r["tries"] if norm(x) and norm(x) in known), None) if not r["Ticker"] else None
            if match:
                r["Ticker"], r["Name"] = known[norm(match)], match
                r["How it was read"] = "Ticker matched from the name. " + r["How it was read"]
    rows = [r for r in rows if r["Ticker"] or (r["Name"] and not r["Bought"])]
    out = []
    for r in rows:  # the same holding is often printed again in a summary
        del r["tries"]
        r["Ticker"] = rules.ticker(r["Ticker"]) if r["Ticker"] else None
        twin = next((o for o in out if (o["Ticker"], o["Shares"], o["Bought"]) == (r["Ticker"], r["Shares"], r["Bought"])
                     and (o["Paid per share"] is None or r["Paid per share"] is None or abs(o["Paid per share"] - r["Paid per share"]) < 0.01)), None)
        if twin and r["Ticker"]:
            if twin["Paid per share"] is None:
                twin.update(r)
            continue
        out.append(r)
    return out


def read(data, password="", names=None):
    """(rows, looks like a retirement account). Raises Unreadable with a plain reason."""
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    if len(data) > MAX_MB * 1e6:
        raise Unreadable(f"That file is over {MAX_MB} MB.")
    try:
        with pdfplumber.open(io.BytesIO(data), password=password) as pdf:
            if len(pdf.pages) > MAX_PAGES:
                raise Unreadable(f"That file has {len(pdf.pages)} pages. The most this can read is {MAX_PAGES}.")
            pages = []
            for p in pdf.pages:
                pages.append(lines_of(p))
                p.close()
    except Unreadable:
        raise
    except Exception as e:
        if isinstance(e, PDFPasswordIncorrect) or any(isinstance(x, PDFPasswordIncorrect) for x in (*e.args, e.__cause__, e.__context__)):
            raise Unreadable("That password didn't work." if password else "This PDF has a password. Type it below.") from None
        raise Unreadable("That file couldn't be read as a PDF.") from None
    if not any(pages):
        raise Unreadable("This PDF is a scan or a picture, so there is no text to read. Download the statement from your broker's website instead.")
    text = " ".join(l["text"] for p in pages for l in p)
    return parse(pages, names), bool(re.search(r"\b(roth|traditional|rollover|sep) ira\b|\b401\(?k\)?|individual retirement", text, re.I))
