import threading

import pytest

from skoda_mate import recorder, schema, store


def test_one_connection_survives_concurrent_threads():
    """Regression: the poller and FastAPI worker threads share one connection; plain sqlite3 raised
    'bad parameter or other API misuse' when they overlapped (seen as a 500 on /api/settings)."""
    conn = schema.connect(":memory:")
    vid = recorder.upsert_vehicle(conn, "TMBJB9NY5RF999999", "Enyaq", None, 77.0)
    errors = []

    def reader():
        try:
            for _ in range(300):
                conn.execute("SELECT value FROM settings WHERE key=?", ("x",)).fetchone()
                list(conn.execute("SELECT * FROM snapshots WHERE vehicle_id=?", (vid,)))
                conn.execute("SELECT COUNT(*) FROM trips").fetchone()[0]
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    def writer():
        try:
            for i in range(150):
                recorder.ingest(conn, vid, {"ts": f"2027-01-01T{i // 60:02d}:{i % 60:02d}:00+00:00", "soc": 50, "charging": False,
                                            "mileage_km": 1000 + i, "in_motion": False})
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=reader) for _ in range(6)] + [threading.Thread(target=writer) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] >= 150


def test_results_are_fully_fetched_and_support_the_row_api():
    conn = schema.connect(":memory:")
    conn.execute("INSERT INTO settings(key,value) VALUES('a','1'),('b','2')")
    cur = conn.execute("SELECT key, value FROM settings ORDER BY key")
    assert [d[0] for d in cur.description] == ["key", "value"]
    first = cur.fetchone()
    assert first["key"] == "a" and [r["key"] for r in cur.fetchall()] == ["b"] and cur.fetchone() is None
    assert [r["value"] for r in conn.execute("SELECT value FROM settings ORDER BY key")] == ["1", "2"]
    assert conn.execute("INSERT INTO settings(key,value) VALUES('c','3')").lastrowid
    assert conn.execute("SELECT 1 WHERE 0").fetchone() is None


def test_transaction_commits_together_or_not_at_all():
    conn = schema.connect(":memory:")
    with store.transaction(conn):
        conn.execute("INSERT INTO settings(key,value) VALUES('a','1')")
        conn.execute("INSERT INTO settings(key,value) VALUES('b','2')")
    with pytest.raises(RuntimeError), store.transaction(conn):
        conn.execute("INSERT INTO settings(key,value) VALUES('c','3')")
        raise RuntimeError("half way")
    assert [r["key"] for r in conn.execute("SELECT key FROM settings ORDER BY key")] == ["a", "b"]


def test_transaction_keeps_other_threads_out_until_it_is_done():
    """Regression: another thread's rollback (a refused place, a failed import) threw away the poller's unsaved
    reading, and the poller's commit saved half an import. Nothing from another thread may run in between."""
    conn = schema.connect(":memory:")
    inside, seen = threading.Event(), []

    def other():
        if not inside.wait(timeout=5):
            return
        conn.execute("INSERT INTO settings(key,value) VALUES('other','x')")
        conn.rollback()  # e.g. places.create refusing a second Home
        seen.append("other done")

    t = threading.Thread(target=other, daemon=True)
    t.start()
    try:
        with store.transaction(conn):
            conn.execute("INSERT INTO settings(key,value) VALUES('mine','1')")
            inside.set()
            t.join(timeout=0.2)
            assert t.is_alive() and seen == []  # the other thread waits for the lock
    finally:
        inside.set()
    t.join(timeout=5)
    assert seen == ["other done"]
    assert [r["key"] for r in conn.execute("SELECT key FROM settings")] == ["mine"]


def test_a_commit_inside_a_transaction_waits_for_its_end():
    """recorder.ingest and friends commit on their own; inside a transaction that must not save half of it."""
    conn = schema.connect(":memory:")
    with pytest.raises(RuntimeError), store.transaction(conn):
        conn.execute("INSERT INTO settings(key,value) VALUES('a','1')")
        store.set_setting(conn, "b", "2")  # commits by itself outside a transaction
        with store.transaction(conn):  # nested blocks join the outer one
            conn.execute("INSERT INTO settings(key,value) VALUES('c','3')")
        raise RuntimeError("the reading could not be saved")
    assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0
    store.set_setting(conn, "d", "4")  # outside again: commits at once
    conn.rollback()
    assert [r["key"] for r in conn.execute("SELECT key FROM settings")] == ["d"]
