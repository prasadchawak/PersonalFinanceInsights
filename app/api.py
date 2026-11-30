"""Read your data from your own Python scripts, on your own computer, with no app running.

    from app.api import Book

    book = Book.open()                                  # the app's data folder, first organisation
    book = Book.open("path/to/data", org="Rental Property")

    for t in book.transactions(start="2026-01-01", category="Groceries"):
        print(t["date"], t["payee"], t["amount"])       # amount in dollars (Decimal); amount_cents too

    book.spending_by_category("2026-01-01", "2026-06-30", level=2)
    book.budget("2026-11")                              # budgets with spent, carried over, left
    book.upcoming(days=30)                              # scheduled bills and income
    book.report(measure="spending", group="merchant", start="2026-01-01", end="2026-12-31")

The database is opened READ-ONLY, so a script can never change or damage your data; make changes in
the app. Nothing here uses the network. It works while the app is running (SQLite allows readers
alongside the app). Run scripts with the app's own Python so the imports resolve, for example:
    .venv/bin/python my_script.py        (Windows: .venv\\Scripts\\python my_script.py)
from the app folder.
"""
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

from . import budgets as _budgets, categories as _cats, reports as _reports, schedules as _schedules

__all__ = ["Book"]


def _default_data_dir() -> Path:
    from . import db
    return db.DATA_DIR


def _dollars(cents: int | None) -> Decimal | None:
    return None if cents is None else (Decimal(cents) / 100).quantize(Decimal("0.01"))


class Book:
    """One organisation's books, read-only."""

    def __init__(self, path: Path | str, name: str = ""):
        self.path, self.name = Path(path), name
        if not self.path.exists():
            raise FileNotFoundError(f"No database at {self.path}")
        self.conn = sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro", uri=True)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA query_only = ON")

    # ---------- opening

    @staticmethod
    def organisations(data_dir: Path | str | None = None) -> list[dict]:
        """[{id, name, path}] for every organisation in the data folder."""
        d = Path(data_dir) if data_dir else _default_data_dir()
        reg = d / "orgs.db"
        if not reg.exists():
            return [{"id": 1, "name": "Personal", "path": d / "finance.db"}]
        c = sqlite3.connect(f"{reg.resolve().as_uri()}?mode=ro", uri=True)
        try:
            return [{"id": i, "name": n, "path": (Path(f) if Path(f).is_absolute() else d / f)}
                    for i, n, f in c.execute("SELECT id, name, db_file FROM orgs ORDER BY id")]
        finally:
            c.close()

    @classmethod
    def open(cls, data_dir: Path | str | None = None, org: str | int | None = None) -> "Book":
        orgs = cls.organisations(data_dir)
        if org is None:
            o = orgs[0]
        else:
            o = next((x for x in orgs if x["id"] == org or str(x["name"]).lower() == str(org).lower()), None)
            if not o:
                raise KeyError(f"No organisation {org!r}. Available: {', '.join(x['name'] for x in orgs)}")
        return cls(o["path"], o["name"])

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---------- basics

    def accounts(self) -> list[dict]:
        """Accounts with their current balance."""
        rows = self.conn.execute("""
            SELECT a.id, a.name, a.institution, a.type, a.opening_balance_cents,
                   a.opening_balance_cents + COALESCE(SUM(t.amount_cents), 0) AS balance_cents, COUNT(t.id) AS transactions
            FROM accounts a LEFT JOIN transactions t ON t.account_id = a.id GROUP BY a.id ORDER BY a.name""")
        return [{**dict(r), "balance": _dollars(r["balance_cents"])} for r in rows]

    def categories(self) -> list[dict]:
        tree = _cats.load(self.conn)
        return [{"id": c.id, "name": c.name, "path": c.path, "kind": c.kind, "depth": c.depth,
                 "parent_id": c.parent_id, "excluded": c.excluded} for c in tree.ordered()]

    def _category_ids(self, category: str | int | None) -> list[int] | None:
        if category is None:
            return None
        tree = _cats.load(self.conn)
        if isinstance(category, int):
            cid = category
        else:
            want = category.strip().lower()
            matches = [c for c in tree.ordered() if c.path.lower() == want or c.name.lower() == want]
            if not matches:
                raise KeyError(f"No category {category!r}")
            cid = matches[0].id
        return tree.descendants(cid)

    def transactions(self, start: str | None = None, end: str | None = None, account: str | int | None = None,
                     category: str | int | None = None, search: str | None = None,
                     include_excluded: bool = True) -> list[dict]:
        """One row per transaction line (a split transaction gives one row per part, like reports).
        category: name, full path ('Food › Groceries') or id; includes subcategories."""
        tree = _cats.load(self.conn)
        where, args = ["1 = 1"], []
        if start:
            where.append("l.posted_date >= ?"); args.append(start)
        if end:
            where.append("l.posted_date <= ?"); args.append(end)
        if account is not None:
            where.append("(a.id = ? OR a.name = ? COLLATE NOCASE)"); args += [account, str(account)]
        ids = self._category_ids(category)
        if ids is not None:
            where.append(f"l.category_id IN ({','.join('?' * len(ids))})"); args += ids
        if search:
            where.append("(t.payee LIKE ? OR t.payee_raw LIKE ? OR t.memo LIKE ? OR t.notes LIKE ?)")
            args += [f"%{search}%"] * 4
        if not include_excluded:
            where.append("l.excluded = 0")
        rows = self.conn.execute(f"""
            SELECT l.tx_id AS id, l.posted_date AS date, a.name AS account, t.payee, t.payee_raw, t.memo, t.notes,
                   l.amount_cents, l.category_id, l.is_split AS split, l.excluded, t.transfer_id
            FROM tx_lines l JOIN transactions t ON t.id = l.tx_id JOIN accounts a ON a.id = l.account_id
            WHERE {' AND '.join(where)} ORDER BY l.posted_date, l.tx_id""", args)
        out = []
        for r in rows:
            d = dict(r)
            c = tree.by_id.get(r["category_id"])
            d.update(amount=_dollars(r["amount_cents"]), category=c.path if c else None,
                     kind=c.kind if c else None, split=bool(r["split"]), excluded=bool(r["excluded"]))
            out.append(d)
        return out

    # ---------- the app's own calculations

    def spending_by_category(self, start: str, end: str, level: int = 1, account: int | None = None) -> list[dict]:
        return [{"category": i["label"], "amount_cents": i["value"], "amount": _dollars(i["value"])}
                for i in _reports.category_totals(self.conn, start, end, "expense", level, account)]

    def income_vs_expenses(self, start: str, end: str) -> list[dict]:
        return _reports.income_vs_expense(self.conn, start, end)

    def net_worth(self, start: str, end: str) -> list[dict]:
        return _reports.net_worth(self.conn, start, end)

    def report(self, measure: str = "spending", group: str = "category1", start: str | None = None,
               end: str | None = None, by_month: bool = False, account: int | None = None,
               category: str | int | None = None) -> dict:
        """Same as the custom report builder. measure: spending, income, net, count.
        group: category1/2/3, merchant, account, month, weekday."""
        start = start or date(date.today().year, 1, 1).isoformat()
        end = end or date.today().isoformat()
        cid = self._category_ids(category)[0] if category is not None else None
        return _reports.custom(self.conn, start, end, measure, group, by_month, account, cid)

    def budget(self, month: str | None = None) -> list[dict]:
        """Budgeted categories for a month (yyyy-mm): budget, carried over (rollover), spent, left."""
        month = month or date.today().strftime("%Y-%m")
        ov = _budgets.overview(self.conn, month)
        return [{"category": r["cat"].path, "budget_cents": r["budget"], "carried_cents": r["carry"],
                 "spent_cents": r["spent"], "left_cents": r["left"], "over": r["over"]}
                for r in ov["rows"] if r["budget"] is not None or r["carry"] is not None]

    def schedules(self) -> list[dict]:
        return [{**r["s"], "next_due": r["next"].due if r["next"] else None,
                 "last_paid": r["last"].tx["posted_date"] if r["last"] else None,
                 "missed": [o.due for o in r["missed"]]} for r in _schedules.summary(self.conn)]

    def upcoming(self, days: int = 30) -> list[dict]:
        """Scheduled bills and income due in the next `days`, plus anything missed recently."""
        st = _schedules.compute(self.conn, horizon_days=days, history_days=45)
        return [{"due": o.due, "name": o.schedule["name"], "account": o.schedule["account_name"],
                 "status": o.status, "amount_cents": o.amount, "amount": _dollars(o.amount)}
                for o in st.occurrences if o.status in ("missed", "due", "upcoming")]
