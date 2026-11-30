"""Scheduled (recurring) transactions: bills, salary, subscriptions.

A schedule says "about this amount, in this account, this often". Nothing is posted automatically:
real transactions still come from imports. Each due date is *matched* to an imported transaction
(same account, same direction, amount within the tolerance, payee text if given, date within a
window around the due date). Matching is recomputed whenever it's needed, like rewards, so editing a
schedule instantly updates its history.

Statuses of one due date, as of today:
  paid      a transaction matched it
  skipped   you marked this one date as skipped
  missed    no match and the late window has passed
  due       no match yet, due date passed but still within the late window
  upcoming  in the future
"""
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median

FREQUENCIES = [("weekly", "Weekly"), ("biweekly", "Every 2 weeks"), ("semimonthly", "Twice a month"),
               ("monthly", "Monthly"),
               ("quarterly", "Every 3 months"), ("yearly", "Yearly")]
FREQ_NAMES = dict(FREQUENCIES)
# Matching window around a due date: (days early, days late).
WINDOWS = {"weekly": (2, 3), "biweekly": (3, 4), "semimonthly": (3, 4), "monthly": (4, 7), "quarterly": (5, 10), "yearly": (7, 14)}
HISTORY_DAYS = 180     # how far back statuses are shown
SOON_DAYS = 7


class ScheduleError(ValueError):
    pass


def _add_months(d: date, months: int, day: int) -> date:
    idx = d.year * 12 + d.month - 1 + months
    y, m = divmod(idx, 12)
    m += 1
    last = (date(y + (m == 12), 1 if m == 12 else m + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(day, last))


def semimonthly_days(first: date) -> tuple[int, int]:
    """Twice a month: the first date's day and the day 14 later (1st & 15th, 5th & 19th, 15th & 29th...)."""
    lo = first.day if first.day <= 14 else first.day - 14
    return lo, lo + 14


def due_dates(s: dict, start: date, end: date) -> list[date]:
    """Every due date of schedule s between start and end (inclusive)."""
    first = date.fromisoformat(s["start_date"])
    stop = min(end, date.fromisoformat(s["end_date"])) if s.get("end_date") else end
    if s["frequency"] == "semimonthly":
        lo, hi = semimonthly_days(first)
        out, n = [], 0
        while True:
            m0 = _add_months(first.replace(day=1), n, 1)
            if m0 > stop:
                return out
            for day in (lo, hi):
                d = _add_months(m0, 0, day)
                if first <= d <= stop and d >= start:
                    out.append(d)
            n += 1
    out, d, n = [], first, 0
    step_days = {"weekly": 7, "biweekly": 14}.get(s["frequency"])
    step_months = {"monthly": 1, "quarterly": 3, "yearly": 12}.get(s["frequency"])
    if step_days and start > first:   # jump close to start instead of walking from the beginning
        n = max(0, (start - first).days // step_days - 1)
    while True:
        d = first + timedelta(days=step_days * n) if step_days else _add_months(first, step_months * n, first.day)
        if d > stop:
            break
        if d >= start:
            out.append(d)
        n += 1
    return out


def load(conn, active_only: bool = False) -> list[dict]:
    sql = ("SELECT s.*, a.name AS account_name, a.type AS account_type FROM schedules s"
           " JOIN accounts a ON a.id = s.account_id")
    if active_only:
        sql += " WHERE s.active = 1"
    return [dict(r) for r in conn.execute(sql + " ORDER BY s.name COLLATE NOCASE")]


def _amount_ok(s: dict, amount: int) -> bool:
    exp = s["amount_cents"]
    if (exp < 0) != (amount < 0):
        return False
    tol = abs(exp) * s["tolerance_pct"] / 100
    return abs(abs(amount) - abs(exp)) <= tol


def _payee_ok(s: dict, tx) -> bool:
    p = (s.get("payee_match") or "").strip().lower()
    return not p or p in (tx["payee_raw"] or "").lower() or p in (tx["payee"] or "").lower()


@dataclass
class Occurrence:
    schedule: dict
    due: date
    status: str
    tx: dict | None = None
    days: int = 0                     # days until due (negative = days ago)

    @property
    def amount(self) -> int:
        return self.tx["amount_cents"] if self.tx else self.schedule["amount_cents"]


@dataclass
class Status:
    occurrences: list[Occurrence] = field(default_factory=list)

    def by(self, *statuses) -> list[Occurrence]:
        return [o for o in self.occurrences if o.status in statuses]


def compute(conn, today: date | None = None, horizon_days: int = 60, schedule_id: int | None = None,
            history_days: int = HISTORY_DAYS) -> Status:
    """Match every due date from history_days ago to horizon_days ahead."""
    today = today or date.today()
    start, end = today - timedelta(days=history_days), today + timedelta(days=horizon_days)
    scheds = [s for s in load(conn, active_only=schedule_id is None) if schedule_id in (None, s["id"])]
    skips = {(r[0], r[1]) for r in conn.execute("SELECT schedule_id, due_date FROM schedule_skips")}
    occ: list[Occurrence] = []
    for s in scheds:
        early, late = WINDOWS[s["frequency"]]
        dues = due_dates(s, start, end)
        if not dues:
            continue
        txs = [dict(r) for r in conn.execute(
            "SELECT id, posted_date, amount_cents, payee_raw, payee FROM transactions"
            " WHERE account_id = ? AND posted_date BETWEEN ? AND ? ORDER BY posted_date",
            (s["account_id"], (dues[0] - timedelta(days=early)).isoformat(),
             (dues[-1] + timedelta(days=late)).isoformat()))]
        txs = [t for t in txs if _amount_ok(s, t["amount_cents"]) and _payee_ok(s, t)]
        used: set[int] = set()
        for d in dues:
            lo, hi = d - timedelta(days=early), d + timedelta(days=late)
            cands = [t for t in txs if t["id"] not in used and lo <= date.fromisoformat(t["posted_date"]) <= hi]
            o = Occurrence(s, d, "upcoming", days=(d - today).days)
            if cands:
                t = min(cands, key=lambda t: (abs((date.fromisoformat(t["posted_date"]) - d).days), t["id"]))
                used.add(t["id"])
                o.status, o.tx = "paid", t
            elif (s["id"], d.isoformat()) in skips:
                o.status = "skipped"
            elif d <= today:
                o.status = "missed" if hi < today else "due"
            occ.append(o)
    occ.sort(key=lambda o: (o.due, o.schedule["name"].lower()))
    return Status(occ)


def summary(conn, today: date | None = None) -> list[dict]:
    """One row per schedule: next due date, last paid, and anything missed recently."""
    today = today or date.today()
    st = compute(conn, today, horizon_days=400)
    rows = []
    for s in load(conn):
        mine = [o for o in st.occurrences if o.schedule["id"] == s["id"]]
        nxt = next((o for o in mine if o.status in ("upcoming", "due")), None)
        last = next((o for o in reversed(mine) if o.status == "paid"), None)
        rows.append({"s": s, "next": nxt, "last": last,
                     "missed": [o for o in mine if o.status == "missed"],
                     "monthly_cents": monthly_equivalent(s)})
    return rows


def monthly_equivalent(s: dict) -> int:
    per_year = {"weekly": 52, "biweekly": 26, "semimonthly": 24, "monthly": 12, "quarterly": 4, "yearly": 1}[s["frequency"]]
    return round(s["amount_cents"] * per_year / 12)


def forecast(conn, days: int = 30, today: date | None = None) -> list[dict]:
    """Projected balance of each account: today's balance plus scheduled amounts not yet paid."""
    from .services import account_balances
    today = today or date.today()
    st = compute(conn, today, horizon_days=days, history_days=40)
    pending = [o for o in st.occurrences if o.status in ("due", "upcoming") and o.due <= today + timedelta(days=days)]
    out = []
    for a in account_balances(conn):
        mine = sorted((o for o in pending if o.schedule["account_id"] == a["id"]), key=lambda o: o.due)
        if not mine:
            continue
        bal = low = a["balance_cents"]
        low_date = today
        for o in mine:
            bal += o.schedule["amount_cents"]
            if bal < low:
                low, low_date = bal, max(o.due, today)
        out.append({"account": a, "now": a["balance_cents"], "in": sum(o.schedule["amount_cents"] for o in mine
                                                                       if o.schedule["amount_cents"] > 0),
                    "out": sum(o.schedule["amount_cents"] for o in mine if o.schedule["amount_cents"] < 0),
                    "end": bal, "low": low, "low_date": low_date, "items": mine})
    return out


# ---------- create / edit ----------

def validate(f: dict) -> dict:
    name = (f.get("name") or "").strip()
    if not name:
        raise ScheduleError("Give the schedule a name.")
    if f.get("frequency") not in FREQ_NAMES:
        raise ScheduleError("Choose how often it happens.")
    try:
        start = date.fromisoformat(f.get("start_date") or "")
    except ValueError:
        raise ScheduleError("Enter the next (or first) due date.")
    end = f.get("end_date") or None
    if end:
        try:
            if date.fromisoformat(end) < start:
                raise ScheduleError("The end date is before the first due date.")
        except ValueError:
            raise ScheduleError("The end date isn't a valid date.")
    amt = f.get("amount_cents")
    if not amt:
        raise ScheduleError("Enter the expected amount.")
    amt = -abs(amt) if f.get("direction", "out") == "out" else abs(amt)
    tol = int(f.get("tolerance_pct") or 0)
    if not 0 <= tol <= 100:
        raise ScheduleError("Tolerance must be between 0 and 100%.")
    if not f.get("account_id"):
        raise ScheduleError("Choose the account it's paid from or into.")
    return {"name": name, "account_id": f["account_id"], "payee_match": (f.get("payee_match") or "").strip() or None,
            "amount_cents": amt, "tolerance_pct": tol, "category_id": f.get("category_id"),
            "frequency": f["frequency"], "start_date": start.isoformat(), "end_date": end,
            "notes": (f.get("notes") or "").strip() or None}


COLS = ["name", "account_id", "payee_match", "amount_cents", "tolerance_pct", "category_id", "frequency",
        "start_date", "end_date", "notes"]


def create(conn, f: dict) -> int:
    v = validate(f)
    cur = conn.execute(f"INSERT INTO schedules({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))})",
                       [v[c] for c in COLS])
    return cur.lastrowid


def update(conn, sid: int, f: dict) -> None:
    v = validate(f)
    conn.execute(f"UPDATE schedules SET {', '.join(c + ' = ?' for c in COLS)} WHERE id = ?",
                 [v[c] for c in COLS] + [sid])


def skip(conn, sid: int, due: str, undo: bool = False) -> None:
    if undo:
        conn.execute("DELETE FROM schedule_skips WHERE schedule_id = ? AND due_date = ?", (sid, due))
    else:
        conn.execute("INSERT OR IGNORE INTO schedule_skips(schedule_id, due_date) VALUES (?,?)", (sid, due))


# ---------- suggestions from history ----------

def _classify(gaps: list[int], days: list[date] | None = None) -> str | None:
    g = median(gaps)
    if days and 12 <= g <= 17 and all(10 <= x <= 19 for x in gaps):
        # same two days of the month every month = twice a month, not every 2 weeks
        dom = sorted({d.day for d in days})
        clusters = [dom[0]]
        for x in dom[1:]:
            if x - clusters[-1] > 3:
                clusters.append(x)
        if len(clusters) == 2:
            return "semimonthly"
    for freq, lo, hi in (("weekly", 6, 8), ("biweekly", 13, 15), ("monthly", 27, 34),
                         ("quarterly", 85, 97), ("yearly", 355, 375)):
        if lo <= g <= hi and all(lo - 4 <= x <= hi + 4 for x in gaps):
            return freq
    return None


def suggestions(conn, today: date | None = None, limit: int = 12) -> list[dict]:
    """Payments that repeat at a steady interval with a similar amount and aren't covered by a schedule yet."""
    today = today or date.today()
    since = (today - timedelta(days=400)).isoformat()
    groups: dict[tuple, list] = {}
    for r in conn.execute(
            "SELECT t.id, t.account_id, a.name AS account_name, t.payee, t.payee_raw, t.posted_date, t.amount_cents,"
            " t.category_id FROM transactions t JOIN accounts a ON a.id = t.account_id"
            " LEFT JOIN categories c ON c.id = t.category_id"
            " WHERE t.posted_date >= ? AND (c.kind IS NULL OR c.kind != 'transfer') ORDER BY t.posted_date", (since,)):
        groups.setdefault((r["account_id"], r["payee"].lower(), r["amount_cents"] < 0), []).append(dict(r))
    covered = load(conn)
    out = []
    for (acct, payee, _), txs in groups.items():
        if len(txs) < 3:
            continue
        txs = txs[-8:]
        amounts = [abs(t["amount_cents"]) for t in txs]
        mid = median(amounts)
        if not mid or any(abs(a - mid) > mid * 0.2 for a in amounts):
            continue
        ds = [date.fromisoformat(t["posted_date"]) for t in txs]
        freq = _classify([(b - a).days for a, b in zip(ds, ds[1:])], ds)
        if not freq:
            continue
        last = txs[-1]
        if (today - ds[-1]).days > {"weekly": 21, "biweekly": 35, "semimonthly": 35, "monthly": 60, "quarterly": 130,
                                    "yearly": 400}[freq]:
            continue   # stopped
        if any(s["account_id"] == acct and _payee_ok(s, last) and _amount_ok(s, last["amount_cents"])
               for s in covered):
            continue
        varies = max(amounts) != min(amounts)
        sign = -1 if last["amount_cents"] < 0 else 1
        nxt = {"name": last["payee"], "account_id": acct, "payee_match": last["payee"]}
        # Start from the first payment seen, so the history already shows as paid. Twice a month: the
        # earlier day of the month, so both days are kept.
        anchor = min(ds[0], ds[1]) if freq == "semimonthly" else ds[0]
        anchor = anchor if freq != "semimonthly" or anchor.day <= 14 else ds[1] if ds[1].day <= 14 else anchor
        probe = {"start_date": anchor.isoformat(), "frequency": freq, "end_date": None}
        future = due_dates(probe, ds[-1] + timedelta(days=1), ds[-1] + timedelta(days=400))
        out.append({**nxt, "account_name": last["account_name"], "frequency": freq,
                    "amount_cents": sign * round(mid), "tolerance_pct": 15 if varies else 0,
                    "category_id": last["category_id"], "count": len(txs), "last_date": last["posted_date"],
                    "start_date": anchor.isoformat(),
                    "next_date": future[0].isoformat() if future else None})
    out.sort(key=lambda x: -abs(x["amount_cents"]) * {"weekly": 52, "biweekly": 26, "semimonthly": 24, "monthly": 12,
                                                     "quarterly": 4, "yearly": 1}[x["frequency"]])
    return out[:limit]
