"""SQLite storage and the merge rules of the mesh.

Design (see docs/DECISIONS.md):

* ``records``       one row per synced entity (asset, content, playlist, ...), the
                    payload is JSON. The newest HLC wins per record; deletes are tombstones.
* ``config_fields`` the desired configuration of a player, one row per setting, the newest
                    HLC wins per setting, so two people editing different settings of the
                    same player never overwrite each other.
* ``changes``       local change log. ``seq`` is a counter of *this* database, so a peer
                    can ask "everything since seq N" and never misses changes this player
                    itself received from third players.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

KINDS = ("asset", "content", "playlist", "group", "player", "overlay", "user", "setting")

MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE meta (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    CREATE TABLE records (
        kind    TEXT NOT NULL,
        id      TEXT NOT NULL,
        hlc     TEXT NOT NULL,
        origin  TEXT NOT NULL,
        deleted INTEGER NOT NULL DEFAULT 0,
        data    TEXT NOT NULL,
        PRIMARY KEY (kind, id)
    );
    CREATE INDEX records_live ON records (kind) WHERE deleted = 0;
    CREATE TABLE config_fields (
        player_id TEXT NOT NULL,
        key       TEXT NOT NULL,
        value     TEXT NOT NULL,
        hlc       TEXT NOT NULL,
        origin    TEXT NOT NULL,
        PRIMARY KEY (player_id, key)
    );
    CREATE TABLE changes (
        seq  INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        id   TEXT NOT NULL
    );
    """,
)

CONFIG_KIND = "config"


def connect(path: str | Path) -> sqlite3.Connection:
    """Open the database (``":memory:"`` for tests) and bring the schema up to date."""
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    current = int(conn.execute("PRAGMA user_version").fetchone()[0])
    for version, script in enumerate(MIGRATIONS[current:], start=current + 1):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {version};\nCOMMIT;")


def apply_record(
    conn: sqlite3.Connection,
    kind: str,
    record_id: str,
    data: dict[str, Any],
    hlc: str,
    origin: str,
    deleted: bool = False,
) -> bool:
    """Store a record if its HLC is newer than the stored one. Returns True if applied."""
    if kind not in KINDS:
        raise ValueError(f"unknown record kind: {kind!r}")
    with conn:
        row = conn.execute(
            "SELECT hlc FROM records WHERE kind = ? AND id = ?", (kind, record_id)
        ).fetchone()
        if row is not None and row["hlc"] >= hlc:
            return False
        conn.execute(
            """
            INSERT INTO records (kind, id, hlc, origin, deleted, data)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (kind, id) DO UPDATE SET
                hlc = excluded.hlc, origin = excluded.origin,
                deleted = excluded.deleted, data = excluded.data
            """,
            (kind, record_id, hlc, origin, int(deleted), json.dumps(data, sort_keys=True)),
        )
        conn.execute("INSERT INTO changes (kind, id) VALUES (?, ?)", (kind, record_id))
    return True


def get_record(conn: sqlite3.Connection, kind: str, record_id: str) -> dict[str, Any] | None:
    """Return the live record's data, or None if missing or deleted."""
    row = conn.execute(
        "SELECT data, deleted FROM records WHERE kind = ? AND id = ?", (kind, record_id)
    ).fetchone()
    if row is None or row["deleted"]:
        return None
    data: dict[str, Any] = json.loads(row["data"])
    return data


def apply_config_field(
    conn: sqlite3.Connection, player_id: str, key: str, value: Any, hlc: str, origin: str
) -> bool:
    """Store one desired-configuration setting if its HLC is newer. Returns True if applied."""
    with conn:
        row = conn.execute(
            "SELECT hlc FROM config_fields WHERE player_id = ? AND key = ?", (player_id, key)
        ).fetchone()
        if row is not None and row["hlc"] >= hlc:
            return False
        conn.execute(
            """
            INSERT INTO config_fields (player_id, key, value, hlc, origin)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (player_id, key) DO UPDATE SET
                value = excluded.value, hlc = excluded.hlc, origin = excluded.origin
            """,
            (player_id, key, json.dumps(value), hlc, origin),
        )
        conn.execute(
            "INSERT INTO changes (kind, id) VALUES (?, ?)", (CONFIG_KIND, f"{player_id}:{key}")
        )
    return True


def get_config(conn: sqlite3.Connection, player_id: str) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT key, value FROM config_fields WHERE player_id = ?", (player_id,)
    ).fetchall()
    return {row["key"]: json.loads(row["value"]) for row in rows}


def changes_since(
    conn: sqlite3.Connection, seq: int, limit: int = 500
) -> tuple[list[dict[str, Any]], int]:
    """Changes after local ``seq`` (newest state per entity) and the cursor to continue from."""
    rows = conn.execute(
        """
        SELECT MAX(seq) AS seq, kind, id FROM changes
        WHERE seq > ? GROUP BY kind, id ORDER BY MAX(seq) LIMIT ?
        """,
        (seq, limit),
    ).fetchall()
    items: list[dict[str, Any]] = []
    cursor = seq
    for row in rows:
        cursor = max(cursor, row["seq"])
        if row["kind"] == CONFIG_KIND:
            player_id, key = row["id"].split(":", 1)
            field = conn.execute(
                "SELECT value, hlc, origin FROM config_fields WHERE player_id = ? AND key = ?",
                (player_id, key),
            ).fetchone()
            if field is not None:
                items.append(
                    {
                        "type": "field",
                        "player_id": player_id,
                        "key": key,
                        "value": json.loads(field["value"]),
                        "hlc": field["hlc"],
                        "origin": field["origin"],
                    }
                )
        else:
            rec = conn.execute(
                "SELECT hlc, origin, deleted, data FROM records WHERE kind = ? AND id = ?",
                (row["kind"], row["id"]),
            ).fetchone()
            if rec is not None:
                items.append(
                    {
                        "type": "record",
                        "kind": row["kind"],
                        "id": row["id"],
                        "hlc": rec["hlc"],
                        "origin": rec["origin"],
                        "deleted": bool(rec["deleted"]),
                        "data": json.loads(rec["data"]),
                    }
                )
    return items, cursor


def apply_changes(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> int:
    """Merge changes received from a peer. Returns how many actually changed anything."""
    applied = 0
    for item in items:
        if item["type"] == "record":
            changed = apply_record(
                conn,
                item["kind"],
                item["id"],
                item["data"],
                item["hlc"],
                item["origin"],
                item["deleted"],
            )
        elif item["type"] == "field":
            changed = apply_config_field(
                conn,
                item["player_id"],
                item["key"],
                item["value"],
                item["hlc"],
                item["origin"],
            )
        else:
            raise ValueError(f"unknown change type: {item['type']!r}")
        applied += int(changed)
    return applied
