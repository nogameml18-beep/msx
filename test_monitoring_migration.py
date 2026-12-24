"""Upgrade a real pre-sub-device schema, not only a clean database."""
import sqlite3
import unittest

import monitoring


class MonitoringMigrationTests(unittest.TestCase):
    def test_preserves_legacy_presence_and_rebuilds_external_trigger(self):
        for orphan_stage in (False, True):
            with self.subTest(orphan_stage=orphan_stage):
                with sqlite3.connect(":memory:") as db:
                    db.execute("CREATE TABLE devices(code TEXT PRIMARY KEY)")
                    db.execute("""CREATE TABLE player_presence(
                        device TEXT PRIMARY KEY, binding TEXT NOT NULL,
                        session_hash TEXT NOT NULL, state TEXT NOT NULL,
                        profile TEXT, platform TEXT, kind TEXT, title TEXT,
                        series_title TEXT, season INTEGER, episode INTEGER, category TEXT,
                        restricted INTEGER NOT NULL DEFAULT 0, position_seconds REAL,
                        duration_seconds REAL, started_at INTEGER NOT NULL,
                        watching_seconds INTEGER NOT NULL DEFAULT 0,
                        last_heartbeat_at INTEGER NOT NULL, app_version TEXT, surface TEXT
                    )""")
                    db.execute("""CREATE INDEX player_presence_recent
                        ON player_presence(last_heartbeat_at DESC)""")
                    # This trigger is owned by devices; dropping player_presence
                    # does not drop it. SQLite validates it when renaming tables.
                    db.execute("""CREATE TRIGGER wv_player_presence_device_removed
                        AFTER DELETE ON devices BEGIN
                          DELETE FROM player_presence WHERE device=OLD.code;
                        END""")
                    db.execute("INSERT INTO devices(code) VALUES ('FIXTURE')")
                    db.execute("""INSERT INTO player_presence
                        (device,binding,session_hash,state,profile,kind,title,started_at,
                         watching_seconds,last_heartbeat_at,app_version,surface)
                        VALUES ('FIXTURE','binding','session','playing','principal','live',
                                'Canal fictício',100,25,125,'2.0.12','fullscreen')""")
                    if orphan_stage:
                        # SQLite may have committed the CREATE TABLE separately
                        # before the failed migration's INSERT started its txn.
                        db.execute("CREATE TABLE player_presence_new(device TEXT)")
                        db.execute("INSERT INTO player_presence_new VALUES ('ORPHAN')")
                    db.commit()

                    # Simulate a failure after dropping the canonical table.
                    # The savepoint must restore the table, row and trigger.
                    class FailingConnection:
                        def execute(self, sql, *args):
                            result = db.execute(sql, *args)
                            if sql == 'DROP TABLE player_presence':
                                raise RuntimeError("synthetic migration interruption")
                            return result

                    with self.assertRaisesRegex(RuntimeError, "synthetic migration interruption"):
                        monitoring.migrate(FailingConnection())
                    self.assertEqual(db.execute("SELECT device,title FROM player_presence").fetchall(),
                                     [("FIXTURE", "Canal fictício")])
                    self.assertIsNotNone(db.execute("""SELECT name FROM sqlite_master
                        WHERE type='trigger' AND name='wv_player_presence_device_removed'""").fetchone())
                    self.assertNotIn('sub_id', {row[1] for row in db.execute('PRAGMA table_info(player_presence)')})

                    # Both the first upgrade and a later service restart must
                    # preserve the primary row and all historical measurements.
                    for _ in range(2):
                        monitoring.migrate(db)
                        result = db.execute("""SELECT device,sub_id,title,
                            watching_seconds,app_version,surface FROM player_presence""").fetchall()
                        self.assertEqual(result, [
                            ("FIXTURE", "", "Canal fictício", 25, "2.0.12", "fullscreen")])
                    db.execute("""INSERT INTO player_presence
                        (device,sub_id,binding,session_hash,state,started_at,last_heartbeat_at)
                        VALUES ('FIXTURE','SUB','binding','session','playing',100,125)""")
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM player_presence").fetchone()[0], 2)
                    db.execute("DELETE FROM devices WHERE code='FIXTURE'")
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM player_presence").fetchone()[0], 0)
                    self.assertIsNone(db.execute("""SELECT name FROM sqlite_master
                        WHERE type='table' AND name='player_presence_new'""").fetchone())


if __name__ == "__main__":
    unittest.main()
