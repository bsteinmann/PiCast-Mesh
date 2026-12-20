import sqlite3

import pytest

from picast.core import db
from picast.core.hlc import HybridLogicalClock


def make_node(name: str, start_ms: int) -> tuple[sqlite3.Connection, HybridLogicalClock]:
    clock = {"ms": start_ms}
    return db.connect(":memory:"), HybridLogicalClock(name, lambda: clock["ms"])


def sync(source: sqlite3.Connection, target: sqlite3.Connection) -> int:
    items, _ = db.changes_since(source, 0)
    return db.apply_changes(target, items)


def test_newer_hlc_wins_and_older_is_ignored() -> None:
    conn, hlc = make_node("a", 1_000)
    first, second = str(hlc.now()), str(hlc.now())
    assert db.apply_record(conn, "content", "c1", {"title": "new"}, second, "a")
    assert not db.apply_record(conn, "content", "c1", {"title": "old"}, first, "a")
    assert not db.apply_record(conn, "content", "c1", {"title": "same"}, second, "a")
    assert db.get_record(conn, "content", "c1") == {"title": "new"}


def test_two_players_converge_to_the_later_change() -> None:
    conn_a, hlc_a = make_node("aaaa", 1_000)
    conn_b, hlc_b = make_node("bbbb", 2_000)
    db.apply_record(conn_a, "content", "c1", {"title": "from a"}, str(hlc_a.now()), "aaaa")
    db.apply_record(conn_b, "content", "c1", {"title": "from b"}, str(hlc_b.now()), "bbbb")

    sync(conn_a, conn_b)
    sync(conn_b, conn_a)

    assert db.get_record(conn_a, "content", "c1") == {"title": "from b"}
    assert db.get_record(conn_b, "content", "c1") == {"title": "from b"}


def test_tombstone_wins_over_older_edit_and_hides_the_record() -> None:
    conn_a, hlc_a = make_node("aaaa", 1_000)
    conn_b, hlc_b = make_node("bbbb", 3_000)
    db.apply_record(conn_a, "content", "c1", {"title": "x"}, str(hlc_a.now()), "aaaa")
    sync(conn_a, conn_b)
    db.apply_record(conn_b, "content", "c1", {}, str(hlc_b.now()), "bbbb", deleted=True)
    sync(conn_b, conn_a)
    assert db.get_record(conn_a, "content", "c1") is None


def test_config_fields_merge_per_setting() -> None:
    conn_a, hlc_a = make_node("aaaa", 1_000)
    conn_b, hlc_b = make_node("bbbb", 1_000)
    db.apply_config_field(conn_a, "p1", "volume", 40, str(hlc_a.now()), "aaaa")
    db.apply_config_field(conn_b, "p1", "name", "Lobby", str(hlc_b.now()), "bbbb")

    sync(conn_a, conn_b)
    sync(conn_b, conn_a)

    expected = {"volume": 40, "name": "Lobby"}
    assert db.get_config(conn_a, "p1") == expected
    assert db.get_config(conn_b, "p1") == expected


def test_cursor_does_not_miss_changes_relayed_from_a_third_player() -> None:
    """B learns a record from C that is older than what A already pulled from B."""
    conn_a, _ = make_node("aaaa", 1_000)
    conn_b, hlc_b = make_node("bbbb", 5_000)
    conn_c, hlc_c = make_node("cccc", 1_000)

    db.apply_record(conn_b, "content", "from-b", {"n": 1}, str(hlc_b.now()), "bbbb")
    items, cursor = db.changes_since(conn_b, 0)
    assert db.apply_changes(conn_a, items) == 1

    db.apply_record(conn_c, "content", "from-c", {"n": 2}, str(hlc_c.now()), "cccc")
    sync(conn_c, conn_b)  # older HLC than everything A has seen from B

    items, cursor = db.changes_since(conn_b, cursor)
    assert db.apply_changes(conn_a, items) == 1
    assert db.get_record(conn_a, "content", "from-c") == {"n": 2}


def test_changes_since_returns_only_the_newest_state_per_entity() -> None:
    conn, hlc = make_node("a", 1_000)
    for title in ("one", "two", "three"):
        db.apply_record(conn, "content", "c1", {"title": title}, str(hlc.now()), "a")
    items, cursor = db.changes_since(conn, 0)
    assert [item["data"] for item in items] == [{"title": "three"}]
    assert db.changes_since(conn, cursor) == ([], cursor)


def test_unknown_kind_is_rejected() -> None:
    conn, hlc = make_node("a", 1_000)
    with pytest.raises(ValueError):
        db.apply_record(conn, "nonsense", "x", {}, str(hlc.now()), "a")


def test_migrations_are_idempotent() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS)
