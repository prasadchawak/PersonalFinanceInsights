"""Monthly budgets per category. A parent's 'spent' includes all of its subcategories.

Rollover (per category, optional): what's left of a month's budget carries into the next month, and
overspending carries forward as a negative amount. It starts from the month it was turned on
(categories.rollover_from), so turning it on never pulls in old history. Available this month =
budget + carried over.
"""
import sqlite3
from datetime import date, timedelta

from . import categories as cats


def month_bounds(month: str) -> tuple[str, str]:
    y, m = int(month[:4]), int(month[5:])
    nxt = date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return f"{month}-01", (nxt - timedelta(days=1)).isoformat()


def amounts_for(conn: sqlite3.Connection, month: str) -> dict[int, dict]:
    """{category_id: {amount, source: 'month'|'default'}} — a month-specific row overrides the default."""
    out: dict[int, dict] = {}
    for r in conn.execute("SELECT category_id, month, amount_cents FROM budgets WHERE month IN ('default', ?)"
                          " ORDER BY month = 'default' DESC", (month,)):
        out[r["category_id"]] = {"amount": r["amount_cents"], "source": "default" if r["month"] == "default" else "month",
                                 "default": out.get(r["category_id"], {}).get("amount") if r["month"] != "default"
                                 else r["amount_cents"]}
    return out


def spent_by_category(conn, month: str) -> dict[int | None, int]:
    """Raw spending per category for the month (expenses positive, refunds reduce it). Uses split lines."""
    start, end = month_bounds(month)
    return {r[0]: -r[1] for r in conn.execute(
        "SELECT category_id, SUM(amount_cents) FROM report_lines WHERE posted_date BETWEEN ? AND ? GROUP BY category_id",
        (start, end))}


def _prev_months(first: str, month: str) -> list[str]:
    """Months from first up to (not including) month."""
    out, y, m = [], int(first[:4]), int(first[5:])
    while f"{y:04d}-{m:02d}" < month:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def rollover_carry(conn, month: str, tree=None) -> dict[int, int]:
    """{category_id: amount carried into `month`} for every category with rollover on (from <= month)."""
    on = {r[0]: r[1] for r in conn.execute(
        "SELECT id, rollover_from FROM categories WHERE rollover_from IS NOT NULL AND rollover_from <= ?", (month,))}
    if not on:
        return {}
    tree = tree or cats.load(conn)
    months = _prev_months(min(on.values()), month)
    spent: dict[tuple[str, int | None], int] = {}
    if months:
        for r in conn.execute("SELECT substr(posted_date, 1, 7), category_id, -SUM(amount_cents) FROM report_lines"
                              " WHERE posted_date >= ? AND posted_date < ? GROUP BY 1, 2",
                              (months[0] + "-01", month + "-01")):
            spent[(r[0], r[1])] = r[2]
    budgets = {m: amounts_for(conn, m) for m in months}
    out = {}
    for cid, first in on.items():
        if cid not in tree.by_id:
            continue
        desc = tree.descendants(cid)
        carry = 0
        for m in months:
            if m < first:
                continue
            b = budgets[m].get(cid)
            carry += (b["amount"] if b else 0) - sum(spent.get((m, d), 0) for d in desc)
        out[cid] = carry
    return out


def set_rollover(conn, category_id: int, from_month: str | None) -> None:
    conn.execute("UPDATE categories SET rollover_from = ? WHERE id = ?", (from_month, category_id))


def overview(conn, month: str, kind: str = "expense") -> dict:
    tree = cats.load(conn)
    budgets = amounts_for(conn, month)
    raw = spent_by_category(conn, month)
    carries = rollover_carry(conn, month, tree) if kind == "expense" else {}
    sign = 1 if kind == "expense" else -1   # income shows as positive "received"
    rows = []
    for c in tree.ordered():
        if c.kind != kind:
            continue
        spent = sign * sum(raw.get(i, 0) for i in tree.descendants(c.id))
        b = budgets.get(c.id)
        carry = carries.get(c.id)
        budget = b["amount"] if b else None
        rows.append({"cat": c, "spent": spent, "budget": budget,
                     "source": b["source"] if b else None, "default": b.get("default") if b else None,
                     "has_activity": spent != 0 or bool(carry), "carry": carry,
                     "rollover": c.id in carries,
                     "available": (budget or 0) + carry if carry is not None else budget})
    # Totals: count a budget only if no ancestor also has one (avoids double counting parent + children).
    budgeted = {r["cat"].id for r in rows if r["budget"] is not None}
    top_budgets = [r for r in rows if r["budget"] is not None and not (set(r["cat"].ancestors) & budgeted)]
    total_budget = sum(r["budget"] for r in top_budgets)
    total_spent_in_budgeted = sum(r["spent"] for r in top_budgets)
    start, end = month_bounds(month)
    uncat = conn.execute("SELECT COALESCE(-SUM(amount_cents), 0) FROM report_lines WHERE category_id IS NULL"
                         " AND amount_cents < 0 AND posted_date BETWEEN ? AND ?", (start, end)).fetchone()[0]
    total_spent = sum(r["spent"] for r in rows if r["cat"].depth == 1)
    for r in rows:
        lim = r["available"]
        r["pct"] = (r["spent"] / lim) if lim and lim > 0 else (None if lim is None else (1.0 if r["spent"] > 0 else 0))
        r["over"] = lim is not None and r["spent"] > lim
        r["left"] = lim - r["spent"] if lim is not None else None
    # Carried amounts count in the totals by the same rule as budgets: only where no parent's budget
    # (or carry) already covers this category.
    covering = budgeted | {x["cat"].id for x in rows if x["carry"] is not None}
    total_carry = sum(r["carry"] for r in rows if r["carry"] is not None
                      and not (set(r["cat"].ancestors) & covering))
    return {"rows": rows, "total_budget": total_budget, "total_spent_budgeted": total_spent_in_budgeted,
            "total_carry": total_carry,
            "total_spent": total_spent, "uncategorised": uncat if kind == "expense" else 0}


def set_amount(conn, category_id: int, month: str, amount_cents: int | None) -> None:
    """month: 'default' or 'yyyy-mm'. None removes the row (a month override then falls back to the default)."""
    if amount_cents is None:
        conn.execute("DELETE FROM budgets WHERE category_id = ? AND month = ?", (category_id, month))
    else:
        conn.execute("INSERT INTO budgets(category_id, month, amount_cents) VALUES (?,?,?) "
                     "ON CONFLICT(category_id, month) DO UPDATE SET amount_cents = excluded.amount_cents",
                     (category_id, month, abs(amount_cents)))
