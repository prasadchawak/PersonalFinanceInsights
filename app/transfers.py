"""Linked transfers: the two sides of one movement of your own money.

Paying a card from checking appears twice: money out of checking, money in on the card. Linking the
pair (transactions.transfer_id, set on both) records that they're the same money. Linked pairs get a
transfer category, so they're never counted as spending or income, and a transfer with no other side
shows up as something to check (a payment that never arrived, or an account you don't track here).

A pair must be: different accounts, exactly opposite amounts, dates at most WINDOW_DAYS apart, neither
split nor already linked. Pairs are linked automatically on import only when they're unambiguous
(each side has exactly one possible partner) and look like a transfer (a transfer category already,
or payment/transfer words in the description); others are suggested.
"""
import re
import sqlite3

WINDOW_DAYS = 5
_WORDS = re.compile(r"PAYMENT|PAYMNT|PMT|TRANSFER|XFER|AUTOPAY|AUTO PAY|E-?PAY|BILL ?PAY|MOBILE DEPOSIT|ONLINE BANKING|"
                    r"\bTO (CHK|SAV|CHECKING|SAVINGS)|\bFROM (CHK|SAV|CHECKING|SAVINGS)", re.I)

_PAIR_SQL = f"""
SELECT o.id AS out_id, i.id AS in_id, ABS(julianday(o.posted_date) - julianday(i.posted_date)) AS gap
FROM transactions o JOIN transactions i
  ON i.amount_cents = -o.amount_cents AND i.account_id != o.account_id
 AND ABS(julianday(o.posted_date) - julianday(i.posted_date)) <= {WINDOW_DAYS}
WHERE o.amount_cents < 0
  AND o.transfer_id IS NULL AND i.transfer_id IS NULL
  AND o.transfer_external = 0 AND i.transfer_external = 0
  AND NOT EXISTS (SELECT 1 FROM splits s WHERE s.transaction_id IN (o.id, i.id))
"""


def _tx(conn, ids):
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    return {r["id"]: dict(r) for r in conn.execute(
        f"SELECT t.*, a.name AS account_name, a.type AS account_type, c.kind AS cat_kind,"
        f" c.name AS cat_name FROM transactions t JOIN accounts a ON a.id = t.account_id"
        f" LEFT JOIN categories c ON c.id = t.category_id WHERE t.id IN ({q})", list(ids))}


def candidates(conn: sqlite3.Connection, only_ids: set[int] | None = None) -> list[dict]:
    """Possible pairs, best first. 'unique' = neither side has any other possible partner."""
    rows = conn.execute(_PAIR_SQL).fetchall()
    n_out, n_in = {}, {}
    for r in rows:
        n_out[r["out_id"]] = n_out.get(r["out_id"], 0) + 1
        n_in[r["in_id"]] = n_in.get(r["in_id"], 0) + 1
    if only_ids is not None:
        rows = [r for r in rows if r["out_id"] in only_ids or r["in_id"] in only_ids]
    tx = _tx(conn, {r["out_id"] for r in rows} | {r["in_id"] for r in rows})
    out = []
    for r in rows:
        o, i = tx[r["out_id"]], tx[r["in_id"]]
        looks = any(t["cat_kind"] == "transfer" for t in (o, i)) or any(
            _WORDS.search(f"{t['payee_raw']} {t['memo'] or ''}") for t in (o, i))
        # Don't suggest pairs where a side is firmly something else (a hand-set expense or income).
        firm_other = any(t["category_locked"] and t["cat_kind"] in ("expense", "income") for t in (o, i))
        if firm_other:
            continue
        out.append({"out": o, "in": i, "gap": int(r["gap"]), "looks": looks,
                    "unique": n_out[r["out_id"]] == 1 and n_in[r["in_id"]] == 1})
    out.sort(key=lambda p: (not p["unique"], not p["looks"], p["gap"], p["out"]["posted_date"]))
    return out


def _transfer_category(conn, a: dict, b: dict) -> int | None:
    for t in (a, b):
        if t["cat_kind"] == "transfer":
            return t["category_id"]
    card = any(t["account_type"] in ("credit", "loan") for t in (a, b))
    names = ["Credit Card Payment", "Between My Accounts"] if card else ["Between My Accounts", "Credit Card Payment"]
    for n in names:
        r = conn.execute("SELECT id FROM categories WHERE kind = 'transfer' AND name = ? COLLATE NOCASE "
                         "ORDER BY parent_id IS NULL LIMIT 1", (n,)).fetchone()
        if r:
            return r[0]
    r = conn.execute("SELECT id FROM categories WHERE kind = 'transfer' ORDER BY parent_id IS NOT NULL, id LIMIT 1"
                     ).fetchone()
    return r[0] if r else None


def link(conn, a_id: int, b_id: int) -> None:
    tx = _tx(conn, {a_id, b_id})
    if len(tx) != 2:
        raise ValueError("Transaction not found.")
    a, b = tx[a_id], tx[b_id]
    if a["account_id"] == b["account_id"]:
        raise ValueError("Both sides of a transfer can't be in the same account.")
    if a["amount_cents"] != -b["amount_cents"]:
        raise ValueError("The two amounts must be opposite (one out, one in, same size).")
    if conn.execute("SELECT 1 FROM splits WHERE transaction_id IN (?,?)", (a_id, b_id)).fetchone():
        raise ValueError("A split transaction can't be linked as a transfer.")
    for t in (a, b):   # undo any previous links first
        if t["transfer_id"]:
            unlink(conn, t["id"])
    cat = _transfer_category(conn, a, b)
    for t, other in ((a, b_id), (b, a_id)):
        set_cat = cat is not None and (t["category_id"] is None or not t["category_locked"])
        conn.execute("UPDATE transactions SET transfer_id = ?, transfer_external = 0"
                     + (", category_id = ?" if set_cat else "") + " WHERE id = ?",
                     (other, cat, t["id"]) if set_cat else (other, t["id"]))


def unlink(conn, tx_id: int) -> None:
    r = conn.execute("SELECT transfer_id FROM transactions WHERE id = ?", (tx_id,)).fetchone()
    ids = [tx_id] + ([r[0]] if r and r[0] else [])
    conn.execute(f"UPDATE transactions SET transfer_id = NULL WHERE id IN ({','.join('?' * len(ids))})", ids)


def set_external(conn, tx_id: int, external: bool = True) -> None:
    if external:
        unlink(conn, tx_id)
    conn.execute("UPDATE transactions SET transfer_external = ? WHERE id = ?", (1 if external else 0, tx_id))


def auto_link(conn, only_ids: set[int] | None = None) -> int:
    """Link every unambiguous pair that looks like a transfer. Returns the number of pairs linked."""
    n = 0
    for p in candidates(conn, only_ids):
        if p["unique"] and p["looks"]:
            link(conn, p["out"]["id"], p["in"]["id"])
            n += 1
    return n


def unpaired(conn, limit: int = 200) -> list[dict]:
    """Transactions in a transfer category with no linked other side (and not marked 'not tracked here')."""
    return [dict(r) for r in conn.execute(
        "SELECT t.*, a.name AS account_name, c.name AS cat_name FROM transactions t"
        " JOIN accounts a ON a.id = t.account_id JOIN categories c ON c.id = t.category_id"
        " WHERE c.kind = 'transfer' AND t.transfer_id IS NULL AND t.transfer_external = 0"
        " AND NOT EXISTS (SELECT 1 FROM splits s WHERE s.transaction_id = t.id)"
        " ORDER BY t.posted_date DESC LIMIT ?", (limit,))]


def linked(conn, limit: int = 50) -> list[dict]:
    """Recently linked pairs (each pair once, money-out side first)."""
    rows = conn.execute(
        "SELECT o.id AS out_id, i.id AS in_id FROM transactions o JOIN transactions i ON i.id = o.transfer_id"
        " WHERE o.amount_cents < 0 ORDER BY o.posted_date DESC LIMIT ?", (limit,)).fetchall()
    tx = _tx(conn, {r[0] for r in rows} | {r[1] for r in rows})
    return [{"out": tx[r[0]], "in": tx[r[1]]} for r in rows]
