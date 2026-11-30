"""QIF (Quicken Interchange Format) parser, for banks and programs that still export it.

A QIF file is a list of records, one field per line, each record ending with '^':
    !Type:Bank
    D11/03'26        date (US month/day; '26 or /26 or /2026 for the year)
    T-42.50          amount (U is an older copy of the same)
    PCORNER CAFE     payee
    Mlatte           memo
    ^
Only cash-type sections are read (Bank, CCard, Cash, Oth A, Oth L). Investment sections are skipped
with a note. Split lines (S/E/$) are ignored: the transaction keeps its total, and you can split it here.
QIF has no transaction IDs, so duplicates are recognised like CSV rows: by date, amount, payee and how
many identical rows came before it in the file.
"""
import re
from datetime import date

from . import ParsedTxn
from ..normalize import fingerprint, parse_amount_cents

CASH_TYPES = {"bank", "ccard", "cash", "oth a", "oth l"}
_DATE = re.compile(r"^\s*(\d{1,4})\s*[/.-]\s*(\d{1,2})\s*(?:['/.-]\s*(\d{1,4}))?\s*$")


def is_qif(text: str, filename: str = "") -> bool:
    head = text.lstrip("﻿ \r\n\t")[:200].lower()
    return head.startswith("!type:") or head.startswith("!account") or (
        filename.lower().endswith(".qif") and "\n^" in text)


def _year(y: str) -> int:
    n = int(y)
    return n if n >= 100 else (2000 + n if n < 70 else 1900 + n)


def _parse_date(raw: str, day_first: bool) -> str:
    raw = raw.replace("' ", "'").strip()
    m = _DATE.match(raw)
    if not m:
        raise ValueError(f"unreadable date “{raw}”")
    a, b, c = m.group(1), m.group(2), m.group(3)
    if len(a) == 4:                              # 2026-11-03
        y, mo, d = int(a), int(b), int(c or 0)
    else:
        if c is None:
            raise ValueError(f"date without a year “{raw}”")
        (d, mo) = (int(a), int(b)) if day_first else (int(b), int(a))
        y = _year(c)
    return date(y, mo, d).isoformat()


def parse(text: str) -> tuple[list[ParsedTxn], list[str]]:
    records, errors = [], []
    section, rec = None, {}
    for n, line in enumerate(text.lstrip("﻿").splitlines(), 1):
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("!"):
            low = line.lower()
            if low.startswith("!type:"):
                section = low[6:].strip()
                if section not in CASH_TYPES and section not in ("cat", "class", "memorized"):
                    errors.append(f"Skipped a “{line[6:].strip()}” section (only bank, card and cash accounts "
                                  f"are imported).")
            elif low.startswith("!account"):
                section = "account"
            rec = {}
            continue
        if line == "^":
            if section in CASH_TYPES and rec:
                records.append((n, rec))
            rec = {}
            continue
        code, val = line[0], line[1:].strip()
        if code in "SE$%":                       # split lines: keep the total only
            continue
        rec.setdefault(code, val)
    if rec and section in CASH_TYPES:            # last record without a closing ^
        records.append((n, rec))

    # US month/day unless more dates only make sense as day/month (e.g. 25/12) than as month/day.
    only_dm = only_md = 0
    for _, r in records:
        m = _DATE.match(r.get("D", "").replace("' ", "'"))
        if m and len(m.group(1)) < 4:
            a, b = int(m.group(1)), int(m.group(2))
            only_dm += a > 12 and 1 <= b <= 12
            only_md += b > 12 and 1 <= a <= 12
    day_first = only_dm > only_md

    out, seen = [], {}
    for line_no, r in records:
        try:
            iso = _parse_date(r.get("D", ""), day_first)
            amt = parse_amount_cents(r.get("T") or r.get("U") or "")
            if amt is None:
                raise ValueError("no amount")
        except ValueError as e:
            errors.append(f"Record ending on line {line_no}: {e}.")
            continue
        payee = r.get("P") or r.get("M") or "(no description)"
        memo = r.get("M") if r.get("P") else None
        key = (iso, amt, payee)
        seen[key] = seen.get(key, 0) + 1
        out.append(ParsedTxn(iso, amt, payee, memo, fingerprint("qif", iso, amt, payee, seen[key]),
                             raw={k: v for k, v in r.items()}))
    return out, errors
