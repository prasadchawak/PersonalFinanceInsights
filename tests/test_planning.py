"""Schedules, linked transfers, budget rollover and undo/redo. All data made up."""
from datetime import date, timedelta

import pytest

from test_core import cat_id, client, make_account  # noqa: F401


def ofx(rows):
    body = "".join(f"<STMTTRN><TRNTYPE>X<DTPOSTED>{d.replace('-', '')}<TRNAMT>{a:.2f}<FITID>{d}{i}{abs(a)}<NAME>{n}"
                   f"</STMTTRN>" for i, (d, a, n) in enumerate(rows))
    return f"OFXHEADER:100\n<OFX><BANKTRANLIST>{body}</BANKTRANLIST></OFX>".encode()


def load(client, acct, rows, name="s.ofx"):
    r = client.post("/import", data={"account_id": acct}, files={"file": (name, ofx(rows))})
    assert r.status_code == 200, r.text
    return r


def q(sql, *args):
    from app import db
    with db.connect() as c:
        return c.execute(sql, args).fetchall()


def d(days_from_today: int) -> str:
    return (date.today() + timedelta(days=days_from_today)).isoformat()


# ---------------------------------------------------------------- schedules

def test_due_dates_monthly_semimonthly_weekly():
    from app.schedules import due_dates
    m = due_dates({"start_date": "2026-01-31", "frequency": "monthly", "end_date": None},
                  date(2026, 1, 1), date(2026, 4, 30))
    assert [x.isoformat() for x in m] == ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"]
    s = due_dates({"start_date": "2026-01-15", "frequency": "semimonthly", "end_date": None},
                  date(2026, 1, 1), date(2026, 2, 28))
    assert [x.isoformat() for x in s] == ["2026-01-15", "2026-02-01", "2026-02-15"]
    w = due_dates({"start_date": "2026-01-02", "frequency": "weekly", "end_date": "2026-03-13"},
                  date(2026, 3, 1), date(2026, 3, 31))
    assert [x.isoformat() for x in w] == ["2026-03-06", "2026-03-13"]
    y = due_dates({"start_date": "2024-02-29", "frequency": "yearly", "end_date": None},
                  date(2025, 1, 1), date(2026, 12, 31))
    assert [x.isoformat() for x in y] == ["2025-02-28", "2026-02-28"]


def _sched(client, **kw):
    data = {"name": "Power bill", "account_id": "1", "amount": "100", "direction": "out", "tolerance_pct": "10",
            "frequency": "monthly", "start_date": d(-75), "payee_match": "CITY POWER"}
    data.update(kw)
    r = client.post("/schedules", data=data, follow_redirects=False)
    assert r.status_code == 303 and "error" not in r.headers["location"], r.headers["location"]


def test_schedule_matching_statuses(client):
    from app import db, schedules
    make_account(client, "Checking")
    _sched(client, start_date=d(-60))          # due -60, -30(ish), 0(ish), +30...
    st0 = schedules.compute(db.connect())
    dues = [o.due for o in st0.occurrences]
    first, second = dues[0], dues[1]
    load(client, 1, [((first + timedelta(days=2)).isoformat(), -104.00, "CITY POWER CO"),   # within 10%, 2 days late
                     ((second + timedelta(days=1)).isoformat(), -150.00, "CITY POWER CO"),  # too far off the amount
                     ((second + timedelta(days=1)).isoformat(), -100.00, "SOMETHING ELSE")])  # wrong payee
    st = {o.due: o for o in schedules.compute(db.connect()).occurrences}
    assert st[first].status == "paid" and st[first].tx["amount_cents"] == -10400
    assert st[second].status == "missed"
    assert all(o.status == "upcoming" for o in st.values() if o.due > date.today())
    # skip the missed one
    client.post(f"/schedules/1/skip", data={"due": second.isoformat()})
    assert {o.due: o for o in schedules.compute(db.connect()).occurrences}[second].status == "skipped"
    page = client.get("/schedules").text
    assert "Power bill" in page and "matches “CITY POWER”" in page


def test_schedule_grace_window_and_exact_amount(client):
    from app import db, schedules
    make_account(client, "Checking")
    _sched(client, start_date=d(-3), tolerance_pct="0", name="Gym", payee_match="")
    o = schedules.compute(db.connect()).occurrences[0]
    assert o.status == "due"                     # 3 days late, still within the week's grace
    load(client, 1, [(d(-1), -100.01, "GYM")])
    assert schedules.compute(db.connect()).occurrences[0].status == "due"     # exact amount required
    load(client, 1, [(d(-1), -100.00, "GYM")], name="t.ofx")
    assert schedules.compute(db.connect()).occurrences[0].status == "paid"


def test_schedule_validation_and_edit(client):
    make_account(client, "Checking")
    r = client.post("/schedules", data={"name": "", "account_id": "1", "amount": "5", "frequency": "monthly",
                                        "start_date": d(0)}, follow_redirects=False)
    assert "error=" in r.headers["location"]
    r = client.post("/schedules", data={"name": "X", "account_id": "1", "amount": "abc", "frequency": "monthly",
                                        "start_date": d(0)}, follow_redirects=False)
    assert "error=" in r.headers["location"]
    _sched(client, direction="in", name="Salary", amount="3,000")
    assert q("SELECT amount_cents FROM schedules")[0][0] == 300000
    client.post("/schedules/1", data={"name": "Salary", "account_id": "1", "amount": "-3100", "direction": "in",
                                      "tolerance_pct": "0", "frequency": "semimonthly", "start_date": d(-10)})
    row = q("SELECT amount_cents, frequency FROM schedules")[0]
    assert tuple(row) == (-310000, "semimonthly")   # a typed minus sign means money out
    client.post("/schedules/1", data={"action": "toggle"})
    assert q("SELECT active FROM schedules")[0][0] == 0
    client.post("/schedules/1/delete")
    assert not q("SELECT * FROM schedules")


def test_schedule_suggestions_and_forecast(client):
    from app import db, schedules
    make_account(client, "Checking", opening="500")
    rows = []
    for i in range(5, -1, -1):    # rent on the 1st, about six months; payroll on the 1st and 15th
        m = date.today().replace(day=1) - timedelta(days=31 * i - 15) if i else date.today().replace(day=1)
        rows += [(x, a, n) for x, a, n in [(m.replace(day=1).isoformat(), -1200.00, "RENT"),
                                           (m.replace(day=1).isoformat(), 2000.00, "ACME PAYROLL"),
                                           (m.replace(day=15).isoformat(), 2000.00, "ACME PAYROLL")]
                 if x <= date.today().isoformat()]
    load(client, 1, rows)
    sug = {s["name"]: s for s in schedules.suggestions(db.connect())}
    assert sug["Rent"]["frequency"] == "monthly" and sug["Rent"]["amount_cents"] == -120000
    assert sug["Acme Payroll"]["frequency"] == "semimonthly"
    _sched(client, name="Rent", payee_match="RENT", amount="1200", tolerance_pct="0",
           start_date=sug["Rent"]["start_date"])
    assert "Rent" not in {s["name"] for s in schedules.suggestions(db.connect())}   # now covered
    f = schedules.forecast(db.connect(), days=40)[0]
    bal = q("SELECT 50000 + SUM(amount_cents) FROM transactions")[0][0]
    assert f["now"] == bal and f["end"] == bal + f["out"] and f["out"] <= -120000


# ---------------------------------------------------------------- linked transfers

def test_card_payment_is_linked_on_import(client):
    make_account(client, "Checking")
    make_account(client, "Card", "credit", "0")
    load(client, 1, [(d(-10), -500.00, "ONLINE PAYMENT TO CARD"), (d(-9), -42.00, "COFFEE")])
    r = load(client, 2, [(d(-8), 500.00, "PAYMENT THANK YOU"), (d(-8), -42.00, "COFFEE")])
    assert "Linked 1 transfer" in r.text
    a, b = q("SELECT id, transfer_id, category_id FROM transactions WHERE ABS(amount_cents) = 50000 ORDER BY id")
    assert a["transfer_id"] == b["id"] and b["transfer_id"] == a["id"]
    assert a["category_id"] == b["category_id"] == int(cat_id("Credit Card Payment"))
    assert q("SELECT COUNT(*) FROM transactions WHERE transfer_id IS NOT NULL AND ABS(amount_cents) = 4200")[0][0] == 0
    assert "⇄ to Card" in client.get("/transactions").text
    # deleting one side (undo its import) clears the link on the other
    client.post("/imports/2/undo")
    assert q("SELECT transfer_id FROM transactions WHERE id = ?", a["id"])[0][0] is None


def test_ambiguous_pairs_are_suggested_not_linked(client):
    make_account(client, "Checking")
    make_account(client, "Savings", "savings")
    make_account(client, "Other", "savings")
    load(client, 1, [(d(-5), -100.00, "MOVE MONEY")])
    load(client, 2, [(d(-4), 100.00, "DEPOSIT")])
    load(client, 3, [(d(-3), 100.00, "DEPOSIT")])
    assert not q("SELECT 1 FROM transactions WHERE transfer_id IS NOT NULL")
    page = client.get("/transfers").text
    assert "one of several" in page and "Link all" not in page
    out_id, in_id = q("SELECT id FROM transactions WHERE amount_cents = -10000")[0][0], \
        q("SELECT id FROM transactions WHERE account_id = 3")[0][0]
    r = client.post("/transfers/link", data={"out_id": out_id, "in_id": in_id}, follow_redirects=False)
    assert r.status_code == 303
    assert q("SELECT transfer_id FROM transactions WHERE id = ?", out_id)[0][0] == in_id
    # bad links are refused
    other = q("SELECT id FROM transactions WHERE account_id = 2")[0][0]
    r = client.post("/transfers/link", data={"out_id": other, "in_id": in_id}, follow_redirects=False)
    assert "error=" in r.headers["location"]
    client.post(f"/transactions/{in_id}/unlink")
    assert not q("SELECT 1 FROM transactions WHERE transfer_id IS NOT NULL")


def test_unpaired_transfers_and_not_tracked(client):
    make_account(client, "Checking")
    load(client, 1, [(d(-5), -250.00, "TRANSFER TO BROKERAGE")])
    tid = q("SELECT id FROM transactions")[0][0]
    client.post(f"/transactions/{tid}", data={"category_id": cat_id("Investment Contribution")})
    assert "TRANSFER TO BROKERAGE".title()[:8] in client.get("/transfers").text
    from app import db, transfers
    assert len(transfers.unpaired(db.connect())) == 1
    client.post(f"/transactions/{tid}/external")
    assert transfers.unpaired(db.connect()) == []


def test_hand_set_expense_is_not_suggested_as_transfer(client):
    make_account(client, "Checking")
    make_account(client, "Card", "credit", "0")
    load(client, 1, [(d(-5), -30.00, "LUNCH")])
    tid = q("SELECT id FROM transactions")[0][0]
    client.post(f"/transactions/{tid}", data={"category_id": cat_id("Dining")})
    load(client, 2, [(d(-4), 30.00, "REFUND")])
    from app import db, transfers
    assert transfers.candidates(db.connect()) == []


# ---------------------------------------------------------------- rollover

def test_budget_rollover_carries_forward(client):
    from app import budgets, db
    make_account(client, "Checking")
    g = int(cat_id("Groceries"))
    m1, m2, m3 = "2026-01", "2026-02", "2026-03"
    load(client, 1, [("2026-01-10", -60.00, "SHOP A"), ("2026-02-10", -160.00, "SHOP B"),
                     ("2026-03-10", -10.00, "SHOP C")])
    with db.connect() as c:
        c.execute("UPDATE transactions SET category_id = ?", (g,))
        budgets.set_amount(c, g, "default", 10000)
    # turn rollover on from January using the budgets form
    r = client.post("/budgets", data={"month": m1, "kind": "expense", "show": "all", "scope": "default",
                                      f"ro_shown_{g}": "1", f"ro_{g}": "1"}, follow_redirects=False)
    assert r.status_code == 303
    with db.connect() as c:
        rows = {m: {r["cat"].id: r for r in budgets.overview(c, m)["rows"]} for m in (m1, m2, m3)}
        assert rows[m1][g]["carry"] == 0 and rows[m1][g]["left"] == 4000
        assert rows[m2][g]["carry"] == 4000 and rows[m2][g]["available"] == 14000 and rows[m2][g]["left"] == -2000
        assert rows[m2][g]["over"]
        assert rows[m3][g]["carry"] == -2000 and rows[m3][g]["available"] == 8000
        # the parent without rollover is unaffected
        food = int(cat_id("Food"))
        assert rows[m3][food]["carry"] is None
        assert budgets.rollover_carry(c, "2025-12") == {}       # nothing before it was turned on
    assert "Carried in" in client.get(f"/budgets?month={m3}").text
    # turning it off
    client.post("/budgets", data={"month": m3, "kind": "expense", "show": "all", "scope": "default",
                                  f"ro_shown_{g}": "1"})
    assert q("SELECT rollover_from FROM categories WHERE id = ?", g)[0][0] is None


# ---------------------------------------------------------------- undo / redo

def test_undo_redo_category_bulk_and_split(client):
    make_account(client, "Checking")
    load(client, 1, [(d(-3), -10.00, "A"), (d(-2), -20.00, "B")])
    a, b = [r[0] for r in q("SELECT id FROM transactions ORDER BY id")]
    client.post(f"/transactions/{a}", data={"category_id": cat_id("Coffee")})
    client.post("/transactions/bulk", data={"ids": [a, b], "category_id": cat_id("Dining")})
    assert {r[0] for r in q("SELECT category_id FROM transactions")} == {int(cat_id("Dining"))}
    r = client.post("/undo")
    assert "Undone: Set category: 2 transactions" in r.text
    assert dict(q("SELECT id, category_id FROM transactions")) == {a: int(cat_id("Coffee")), b: None}
    assert "↷ Redo" in r.text
    client.post("/redo")
    assert {r[0] for r in q("SELECT category_id FROM transactions")} == {int(cat_id("Dining"))}
    # split, then undo restores the single category and removes the parts
    client.post(f"/transactions/{b}/split", data={"category_id": [cat_id("Groceries"), cat_id("Household")],
                                                  "amount": ["15", "5"], "memo": ["", ""]})
    assert len(q("SELECT * FROM splits")) == 2
    client.post("/undo")
    assert not q("SELECT * FROM splits") and q("SELECT category_id FROM transactions WHERE id = ?", b)[0][0] == \
        int(cat_id("Dining"))
    # a new change clears what could be redone
    client.post(f"/transactions/{a}", data={"category_id": cat_id("Coffee")})
    from app import db, history
    assert history.peek(db.connect())["redo"] is None
    # an edit that changes nothing isn't recorded
    n = len(history.recent(db.connect()))
    client.post(f"/transactions/{a}", data={"category_id": cat_id("Coffee")})
    assert len(history.recent(db.connect())) == n


def test_undo_transfer_link_and_rules(client):
    make_account(client, "Checking")
    make_account(client, "Card", "credit", "0")
    load(client, 1, [(d(-6), -75.00, "PAY CARD")])
    load(client, 2, [(d(-5), 75.00, "THANKS")])
    o, i = [r[0] for r in q("SELECT id FROM transactions ORDER BY id")]
    assert not q("SELECT 1 FROM transactions WHERE transfer_id IS NOT NULL")   # 'PAY CARD' isn't a known word
    client.post("/transfers/link", data={"out_id": o, "in_id": i})
    assert q("SELECT transfer_id FROM transactions WHERE id = ?", o)[0][0] == i
    client.post("/undo")
    assert q("SELECT transfer_id, category_id FROM transactions WHERE id = ?", o)[0][:] == (None, None)
    client.post("/redo")
    assert q("SELECT transfer_id FROM transactions WHERE id = ?", i)[0][0] == o


# ---------------------------------------------------------------- QIF import

def test_qif_parse_and_import(client):
    from pathlib import Path
    from app.importers import qif
    text = (Path(__file__).parent / "samples" / "sample.qif").read_text()
    txns, errors = qif.parse(text)
    assert [(t.posted_date, t.amount_cents, t.payee_raw) for t in txns] == [
        ("2026-11-03", -450, "CORNER BAKERY"), ("2026-11-03", -450, "CORNER BAKERY"),
        ("2026-11-05", 315000, "ACME PAYROLL"), ("2026-11-07", -12000, "WAREHOUSE CLUB")]
    assert txns[0].memo == "latte" and txns[0].fingerprint != txns[1].fingerprint
    assert any("line" in e for e in errors) and any("Invst" in e for e in errors)
    make_account(client, "Checking")
    data = (Path(__file__).parent / "samples" / "sample.qif").read_bytes()
    r = client.post("/import", data={"account_id": 1}, files={"file": ("export.qif", data)})
    assert r.status_code == 200 and "Import finished" in r.text
    assert q("SELECT COUNT(*) FROM transactions")[0][0] == 4
    client.post("/import", data={"account_id": 1}, files={"file": ("again.qif", data)})
    assert q("SELECT COUNT(*) FROM transactions")[0][0] == 4          # re-import adds nothing


def test_qif_day_first_dates():
    from app.importers import qif
    txns, errors = qif.parse("!Type:CCard\nD25/12/2026\nT-10\nPX\n^\nD03/01/2027\nT-5\nPY\n^\n")
    assert [t.posted_date for t in txns] == ["2026-12-25", "2027-01-03"] and not errors


# ---------------------------------------------------------------- custom reports and the local API

def test_custom_report_and_saving(client):
    make_account(client, "Checking")
    load(client, 1, [("2026-01-05", -10.00, "CAFE"), ("2026-01-06", -30.00, "CAFE"), ("2026-02-03", -5.00, "SHOP"),
                     ("2026-02-04", 100.00, "PAYROLL")])
    from app import db, reports
    with db.connect() as c:
        r = reports.custom(c, "2026-01-01", "2026-02-28", "spending", "merchant", by_month=True)
        assert [(x["label"], x["value"]) for x in r["rows"]] == [("Cafe", 4000), ("Shop", 500)]
        assert r["months"] == ["2026-01", "2026-02"] and r["rows"][0]["months"] == {"2026-01": 4000}
        n = reports.custom(c, "2026-01-01", "2026-02-28", "net", "month")
        assert [(x["key"], x["value"]) for x in n["rows"]] == [("2026-01", -4000), ("2026-02", 9500)]
        k = reports.custom(c, "2026-01-01", "2026-02-28", "count", "weekday")
        assert sum(x["value"] for x in k["rows"]) == 4
    page = client.get("/reports/custom?measure=count&group=merchant&period=custom&start=2026-01-01&end=2026-02-28")
    assert page.status_code == 200 and "Cafe" in page.text
    client.post("/reports/custom/save", data={"name": "Cafe check", "measure": "spending", "group": "merchant",
                                              "period": "12m", "view": "bar"})
    r = client.get("/reports/saved/1", follow_redirects=False)
    assert "group=merchant" in r.headers["location"]


def test_local_api_is_read_only(client):
    import sqlite3
    make_account(client, "Checking")
    load(client, 1, [("2026-03-01", -12.34, "COFFEE"), ("2026-03-02", 500.00, "PAYROLL")])
    from app import db
    from app.api import Book
    with db.connect() as c:
        c.execute("UPDATE transactions SET category_id = ? WHERE amount_cents < 0", (int(cat_id("Coffee")),))
    with Book.open(db.DATA_DIR) as book:
        assert book.name == "Personal"
        tx = book.transactions(category="Food")
        assert len(tx) == 1 and str(tx[0]["amount"]) == "-12.34" and tx[0]["category"].endswith("Coffee")
        assert book.accounts()[0]["balance_cents"] == 100000 - 1234 + 50000
        assert book.spending_by_category("2026-03-01", "2026-03-31")[0]["amount_cents"] == 1234
        with pytest.raises(sqlite3.OperationalError):
            book.conn.execute("DELETE FROM transactions")
        with pytest.raises(KeyError):
            book.transactions(category="No such thing")
    with pytest.raises(KeyError):
        Book.open(db.DATA_DIR, org="Nope")


def test_rollover_total_follows_parent_budget(client):
    from app import budgets, db
    make_account(client, "Checking")
    load(client, 1, [("2026-01-10", -20.00, "LUNCH")])
    dining, food = int(cat_id("Dining")), int(cat_id("Food"))
    with db.connect() as c:
        c.execute("UPDATE transactions SET category_id = ?", (dining,))
        budgets.set_amount(c, dining, "default", 5000)
        budgets.set_rollover(c, dining, "2026-01")
        assert budgets.overview(c, "2026-02")["total_carry"] == 3000      # Dining is counted on its own
        budgets.set_amount(c, food, "default", 50000)
        assert budgets.overview(c, "2026-02")["total_carry"] == 0         # Food's budget covers it now
