"""Undo and redo for edits to transactions.

Before an edit, `record(conn, label, ids)` saves how those transactions look now (category, lock,
payee, notes, excluded, transfer link, splits). Undo puts them back; the state just before the undo
is kept so Redo can re-apply it. A new edit clears anything that could still be redone, like any
editor. Only the last KEEP changes are kept.

Covered: category changes (one, bulk, rules re-applied), renaming and notes, excluding, splits,
linking/unlinking transfers. Not covered (they have their own safeguards): imports (Undo import),
deleting accounts, categories or organisations.
"""
import json
import sqlite3

KEEP = 50
FIELDS = ["category_id", "category_locked", "payee", "notes", "excluded", "transfer_id", "transfer_external"]


def _snapshot(conn, ids) -> list[dict]:
    ids = sorted(set(ids))
    out = []
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        q = ",".join("?" * len(chunk))
        splits: dict[int, list] = {}
        for s in conn.execute(f"SELECT transaction_id, category_id, amount_cents, memo FROM splits"
                              f" WHERE transaction_id IN ({q}) ORDER BY id", chunk):
            splits.setdefault(s[0], []).append([s[1], s[2], s[3]])
        for r in conn.execute(f"SELECT id, {', '.join(FIELDS)} FROM transactions WHERE id IN ({q})", chunk):
            out.append({"id": r["id"], **{f: r[f] for f in FIELDS}, "splits": splits.get(r["id"], [])})
    return out


def _restore(conn, rows: list[dict]) -> None:
    existing = {r[0] for r in conn.execute("SELECT id FROM transactions")} if rows else set()
    rows = [r for r in rows if r["id"] in existing]   # deleted since: nothing to restore
    # transfer links point at each other: clear them first so the foreign key never sees a half state
    conn.executemany("UPDATE transactions SET transfer_id = NULL WHERE id = ?", [(r["id"],) for r in rows])
    for r in rows:
        tid = r["transfer_id"] if r["transfer_id"] in existing else None
        conn.execute(f"UPDATE transactions SET {', '.join(f + ' = ?' for f in FIELDS)} WHERE id = ?",
                     [r[f] if f != "transfer_id" else tid for f in FIELDS] + [r["id"]])
        conn.execute("DELETE FROM splits WHERE transaction_id = ?", (r["id"],))
        conn.executemany("INSERT INTO splits(transaction_id, category_id, amount_cents, memo) VALUES (?,?,?,?)",
                         [(r["id"], *s) for s in r["splits"]])


def record(conn: sqlite3.Connection, label: str, ids) -> int | None:
    """Call BEFORE changing the transactions `ids`. Returns the history id (None if nothing to record)."""
    rows = _snapshot(conn, ids)
    if not rows:
        return None
    conn.execute("DELETE FROM history WHERE undone = 1")
    cur = conn.execute("INSERT INTO history(label, state_json) VALUES (?, ?)", (label, json.dumps(rows)))
    conn.execute("DELETE FROM history WHERE id NOT IN (SELECT id FROM history ORDER BY id DESC LIMIT ?)", (KEEP,))
    return cur.lastrowid


def forget_unchanged(conn, hid: int | None) -> None:
    """After the change: keep only rows that actually changed; drop the entry if none did."""
    if hid is None:
        return
    rows = json.loads(conn.execute("SELECT state_json FROM history WHERE id = ?", (hid,)).fetchone()[0])
    now = {r["id"]: r for r in _snapshot(conn, [r["id"] for r in rows])}
    changed = [r for r in rows if now.get(r["id"]) != r]
    if changed:
        conn.execute("UPDATE history SET state_json = ? WHERE id = ?", (json.dumps(changed), hid))
    else:
        conn.execute("DELETE FROM history WHERE id = ?", (hid,))


def _swap(conn, hid: int, undone: int) -> None:
    rows = json.loads(conn.execute("SELECT state_json FROM history WHERE id = ?", (hid,)).fetchone()[0])
    now = _snapshot(conn, [r["id"] for r in rows])
    _restore(conn, rows)
    conn.execute("UPDATE history SET state_json = ?, undone = ? WHERE id = ?", (json.dumps(now), undone, hid))


def undo(conn) -> str | None:
    r = conn.execute("SELECT id, label FROM history WHERE undone = 0 ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    _swap(conn, r["id"], 1)
    return r["label"]


def redo(conn) -> str | None:
    r = conn.execute("SELECT id, label FROM history WHERE undone = 1 ORDER BY id LIMIT 1").fetchone()
    if not r:
        return None
    _swap(conn, r["id"], 0)
    return r["label"]


def peek(conn) -> dict:
    u = conn.execute("SELECT label FROM history WHERE undone = 0 ORDER BY id DESC LIMIT 1").fetchone()
    r = conn.execute("SELECT label FROM history WHERE undone = 1 ORDER BY id LIMIT 1").fetchone()
    return {"undo": u[0] if u else None, "redo": r[0] if r else None}


def recent(conn, limit: int = 20) -> list[dict]:
    return [{"id": r["id"], "label": r["label"], "undone": bool(r["undone"]), "at": r["created_at"],
             "count": len(json.loads(r["state_json"]))}
            for r in conn.execute("SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,))]
