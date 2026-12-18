"""SQLite storage, written with plain SQL so you can see exactly what is stored.

Lists (steps) and objects (game_state) are kept as JSON text in their columns.
All values go in through `?` placeholders, never pasted into the SQL string,
which is what protects the API from SQL injection.
"""
import json
import sqlite3
from datetime import datetime, timezone
from typing import Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS bugs (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    title              TEXT NOT NULL,
    description        TEXT NOT NULL DEFAULT '',
    steps_to_reproduce TEXT NOT NULL,
    expected_result    TEXT NOT NULL,
    actual_result      TEXT NOT NULL,
    severity           TEXT NOT NULL,
    priority           TEXT NOT NULL,
    status             TEXT NOT NULL DEFAULT 'new',
    game_area          TEXT NOT NULL,
    platform           TEXT NOT NULL,
    build_version      TEXT NOT NULL,
    reporter           TEXT NOT NULL,
    assignee           TEXT,
    game_state         TEXT,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    bug_id     INTEGER NOT NULL REFERENCES bugs(id) ON DELETE CASCADE,
    author     TEXT NOT NULL,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS status_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    bug_id      INTEGER NOT NULL REFERENCES bugs(id) ON DELETE CASCADE,
    from_status TEXT,
    to_status   TEXT NOT NULL,
    note        TEXT,
    changed_at  TEXT NOT NULL
);
"""

JSON_COLUMNS = ("steps_to_reproduce", "game_state")

# Sorting by severity/priority uses their rank, not alphabetical order.
SORT_SQL = {
    "created_at": "created_at",
    "updated_at": "updated_at",
    "title": "title COLLATE NOCASE",
    "severity": "CASE severity WHEN 'critical' THEN 4 WHEN 'major' THEN 3 WHEN 'minor' THEN 2 ELSE 1 END",
    "priority": "CASE priority WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END",
}

FILTER_COLUMNS = ("status", "severity", "priority", "game_area", "platform", "assignee")


# Speed on slow disks (this project lives on a USB hard drive):
# By default SQLite waits for the disk to confirm every save: 100-200 ms per write there,
# and seconds when the drive has gone to sleep. WAL mode + synchronous=NORMAL only waits at
# occasional checkpoints. The database can't be corrupted; a power cut could lose the very
# last save at worst.
# WAL has one catch: when the LAST open connection closes, SQLite does a full checkpoint and
# deletes the WAL file. Each request opens and closes its own connection, so we keep one
# extra "anchor" connection open per database for as long as the API runs.
_anchors: dict[str, sqlite3.Connection] = {}


def _prepare(path: str) -> None:
    """First use of a database file: switch it to WAL, create the tables, keep it open."""
    if path in _anchors:
        return
    anchor = sqlite3.connect(path, check_same_thread=False)
    anchor.execute("PRAGMA journal_mode = WAL")  # stored in the file, applies to every connection
    anchor.executescript(SCHEMA)
    _anchors[path] = anchor


def connect(path: str) -> sqlite3.Connection:
    _prepare(path)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")    # makes ON DELETE CASCADE work (per connection)
    conn.execute("PRAGMA synchronous = NORMAL")  # per connection, see note above
    return conn


def close_all() -> None:
    """Close the anchor connections (used by the tests so temp files can be deleted)."""
    while _anchors:
        _anchors.popitem()[1].close()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _encode(data: dict) -> dict:
    out = dict(data)
    for col in JSON_COLUMNS:
        if col in out and out[col] is not None:
            out[col] = json.dumps(out[col])
    return out


def _row_to_bug(row: sqlite3.Row) -> dict:
    bug = dict(row)
    for col in JSON_COLUMNS:
        if bug[col] is not None:
            bug[col] = json.loads(bug[col])
    return bug


# ---------------------------------------------------------------- bugs

def create_bug(conn: sqlite3.Connection, data: dict) -> dict:
    """`data` uses plain JSON values (enums as strings). Returns the stored bug."""
    stamp = now()
    row = _encode(data)
    row.update(status="new", created_at=stamp, updated_at=stamp)
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    cur = conn.execute(f"INSERT INTO bugs ({columns}) VALUES ({marks})", list(row.values()))
    bug_id = cur.lastrowid
    _add_history(conn, bug_id, None, "new", None, stamp)
    conn.commit()
    return get_bug(conn, bug_id)


def get_bug(conn: sqlite3.Connection, bug_id: int) -> Optional[dict]:
    row = conn.execute("SELECT * FROM bugs WHERE id = ?", (bug_id,)).fetchone()
    return _row_to_bug(row) if row else None


def list_bugs(conn: sqlite3.Connection, filters: dict, search: Optional[str],
              sort: str, order: str, limit: int, offset: int) -> tuple[list[dict], int]:
    where, params = [], []
    for col in FILTER_COLUMNS:
        value = filters.get(col)
        if value is not None:
            where.append(f"{col} = ?")
            params.append(value)
    if search:
        # Escape LIKE wildcards so searching for "100%" means the literal text.
        term = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(title LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')")
        params += [term, term]

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM bugs {where_sql}", params).fetchone()[0]

    direction = "DESC" if order == "desc" else "ASC"
    rows = conn.execute(
        f"SELECT * FROM bugs {where_sql} ORDER BY {SORT_SQL[sort]} {direction}, id {direction} "
        f"LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()
    return [_row_to_bug(r) for r in rows], total


def update_bug(conn: sqlite3.Connection, bug_id: int, changes: dict) -> dict:
    """`changes` only holds fields the client sent (validated by BugUpdate)."""
    row = _encode(changes)
    row["updated_at"] = now()
    assignments = ", ".join(f"{col} = ?" for col in row)
    conn.execute(f"UPDATE bugs SET {assignments} WHERE id = ?", list(row.values()) + [bug_id])
    conn.commit()
    return get_bug(conn, bug_id)


def delete_bug(conn: sqlite3.Connection, bug_id: int) -> bool:
    cur = conn.execute("DELETE FROM bugs WHERE id = ?", (bug_id,))
    conn.commit()
    return cur.rowcount > 0


# ---------------------------------------------------------------- workflow

def _add_history(conn, bug_id, from_status, to_status, note, stamp):
    conn.execute(
        "INSERT INTO status_history (bug_id, from_status, to_status, note, changed_at) VALUES (?, ?, ?, ?, ?)",
        (bug_id, from_status, to_status, note, stamp),
    )


def set_status(conn: sqlite3.Connection, bug_id: int, from_status: str, to_status: str,
               note: Optional[str]) -> dict:
    stamp = now()
    conn.execute("UPDATE bugs SET status = ?, updated_at = ? WHERE id = ?", (to_status, stamp, bug_id))
    _add_history(conn, bug_id, from_status, to_status, note, stamp)
    conn.commit()
    return get_bug(conn, bug_id)


def list_history(conn: sqlite3.Connection, bug_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT from_status, to_status, note, changed_at FROM status_history WHERE bug_id = ? ORDER BY id",
        (bug_id,),
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- comments

def add_comment(conn: sqlite3.Connection, bug_id: int, author: str, text: str) -> dict:
    cur = conn.execute(
        "INSERT INTO comments (bug_id, author, text, created_at) VALUES (?, ?, ?, ?)",
        (bug_id, author, text, now()),
    )
    conn.commit()
    return dict(conn.execute("SELECT * FROM comments WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_comments(conn: sqlite3.Connection, bug_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM comments WHERE bug_id = ? ORDER BY id", (bug_id,)).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- stats

def count_by(conn: sqlite3.Connection, column: str) -> dict[str, int]:
    """`column` comes from code, never from the request."""
    rows = conn.execute(f"SELECT {column}, COUNT(*) FROM bugs GROUP BY {column}").fetchall()
    return {r[0]: r[1] for r in rows}


def count_open(conn: sqlite3.Connection, open_statuses: list[str], severity: Optional[str] = None) -> int:
    marks = ", ".join("?" for _ in open_statuses)
    sql = f"SELECT COUNT(*) FROM bugs WHERE status IN ({marks})"
    params = list(open_statuses)
    if severity:
        sql += " AND severity = ?"
        params.append(severity)
    return conn.execute(sql, params).fetchone()[0]
