"""Dec 5 2026: the Dec 4 7 PM brief never sent because pg_durable restored newsletter.db as bare TEXT tables (sends.id NULL, no UNIQUE),
so no send could be claimed and 4,000+ duplicate sends rows piled up. Offline: temp databases, no network, no send."""
import os, sys, sqlite3, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
TMP = tempfile.mkdtemp(prefix="nlrepair_")
os.environ.update(NEWSLETTER_NO_WORKER="1", NEWSLETTER_DB=os.path.join(TMP, "nl.db"), NEWSLETTER_CONFIG=os.path.join(TMP, "cfg.json"),
                  NEWSLETTER_LOG=os.path.join(TMP, "nl.log"), NEWSLETTER_OUTBOX=os.path.join(TMP, "outbox"), NEWSLETTER_ENV=os.path.join(TMP, "none.env"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import newsletter as NL
UTC = timezone.utc

def stripped_db(path, dupes=50):
    """What the live DB looked like: every column TEXT, no keys, NULL ids, duplicate sends rows."""
    c = sqlite3.connect(path)
    for t, cols in (("subscribers", "id,email,status,frequency,interests,created,confirmed_at,unsubscribed_at,updated,last_sent_at,breaking,loc_lat"),
                    ("slot_runs", "slot_key,slot_time,status,started,finished,n_targets,n_sent,n_failed,n_skipped,note"),
                    ("sends", "id,subscriber_id,slot_key,status,attempts,next_retry,created,sent_at,mode,outbox_file,subject,n_main,n_notable,n_watch,quiet,error"),
                    ("events", "id,ts,kind,detail")):
        c.execute(f"CREATE TABLE {t}({', '.join(x + ' TEXT' for x in cols.split(','))})")
    c.execute("INSERT INTO subscribers(id,email,status,frequency,confirmed_at,breaking,loc_lat) VALUES('6','a@example.org','active','twice','2026-11-01T00:00:00Z','1','28.8')")
    c.execute("INSERT INTO subscribers(id,email,status,frequency,confirmed_at) VALUES('8','b@example.org','active','twice','2026-11-01T00:00:00Z')")
    c.execute("INSERT INTO slot_runs(slot_key,slot_time,status,started,n_targets) VALUES('2026-12-04@evening','2026-12-05T00:00:00Z','running','2026-12-05T00:15:01Z','4071')")
    c.execute("INSERT INTO sends(id,subscriber_id,slot_key,status,sent_at) VALUES('515','6','2026-12-03@evening','sent','2026-12-04T00:00:50Z')")
    for i in range(dupes):
        for sid in ("6", "8"):
            c.execute("INSERT INTO sends(id,subscriber_id,slot_key,status,created) VALUES(NULL,?,?,?,?)", (sid, "2026-12-04@evening", "queued" if i % 2 else "gave_up", "2026-12-05T00:15:03Z"))
    c.execute("INSERT INTO events(id,ts,kind,detail) VALUES(NULL,'2026-12-05T00:15:03Z','slot','x')")
    c.commit(); return c


class SchemaRepair(unittest.TestCase):
    def test_stripped_tables_are_rebuilt_without_losing_rows(self):
        p = os.path.join(TMP, "a.db"); stripped_db(p).close()
        c = sqlite3.connect(p); c.row_factory = sqlite3.Row
        self.assertIn("sends", NL._stripped_tables(c))
        fixed = NL.ensure_schema(c, os.path.join(TMP, "a.bak"))
        self.assertIn("sends", fixed); self.assertEqual(NL._stripped_tables(c), [])
        self.assertTrue(os.path.exists(os.path.join(TMP, "a.bak")))
        self.assertEqual([r["email"] for r in c.execute("SELECT email FROM subscribers ORDER BY id")], ["a@example.org", "b@example.org"])
        self.assertEqual(c.execute("SELECT typeof(id), loc_lat, breaking FROM subscribers WHERE id=6").fetchone()[:], ("integer", 28.8, 1))
        # duplicate sends collapse to one row per (subscriber, slot); the sent row and its id survive
        self.assertEqual(c.execute("SELECT COUNT(*) FROM sends WHERE slot_key='2026-12-04@evening'").fetchone()[0], 2)
        self.assertEqual(c.execute("SELECT id, status FROM sends WHERE slot_key='2026-12-03@evening'").fetchone()[:], (515, "sent"))
        # nothing from an ended slot may stay queued: it would be mailed as a late catch-up
        self.assertEqual(c.execute("SELECT COUNT(*) FROM sends WHERE status IN ('queued','failed')").fetchone()[0], 0)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM events WHERE id IS NULL").fetchone()[0], 0)
        # keys really enforced now
        c.execute("INSERT OR IGNORE INTO sends(subscriber_id,slot_key,status) VALUES(6,'2026-12-04@evening','queued')")
        self.assertEqual(c.execute("SELECT COUNT(*) FROM sends WHERE slot_key='2026-12-04@evening'").fetchone()[0], 2)
        c.execute("INSERT INTO sends(subscriber_id,slot_key,status) VALUES(6,'zz','queued')")
        self.assertIsNotNone(c.execute("SELECT id FROM sends WHERE slot_key='zz'").fetchone()[0])

    def test_healthy_database_is_left_alone(self):
        p = os.path.join(TMP, "b.db"); c = sqlite3.connect(p); c.row_factory = sqlite3.Row
        NL.ensure_schema(c); self.assertEqual(NL.ensure_schema(c), [])

    def test_refuses_to_shrink_subscribers(self):
        p = os.path.join(TMP, "c.db"); c = stripped_db(p, dupes=0)
        c.execute("INSERT INTO subscribers(id,email,status,frequency) VALUES(NULL,'c@example.org','active','twice')"); c.commit()
        c.row_factory = sqlite3.Row
        NL.ensure_schema(c); self.assertEqual(c.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0], 3)

    def test_db_repairs_on_open_and_a_slot_can_claim_sends_again(self):
        for suf in ("", "-wal", "-shm"):
            try: os.remove(NL.P["db"] + suf)
            except OSError: pass
        stripped_db(NL.P["db"]).close(); NL._INIT.clear()
        k = NL.db()
        self.assertEqual(NL._stripped_tables(k), [])
        k.execute("INSERT INTO sends(subscriber_id,slot_key,status,created) VALUES(6,'2026-12-05@morning','queued','x')"); k.commit()
        row = k.execute("SELECT * FROM sends WHERE slot_key='2026-12-05@morning'").fetchone()
        self.assertEqual(k.execute("UPDATE sends SET status='sending' WHERE id=? AND status IN ('queued','failed')", (row["id"],)).rowcount, 1)
        k.close()


class MissedSendAlert(unittest.TestCase):
    def setUp(self):
        for f in (NL.P["db"],):
            for suf in ("", "-wal", "-shm"):
                try: os.remove(f + suf)
                except OSError: pass
        NL._INIT.clear(); NL._MISSED["checked"] = 0.0
        self.sent = []; self._o = NL._owner_alert; NL._owner_alert = lambda s, b, c=None: self.sent.append((s, b)) or True
        k = NL.db(); k.execute("INSERT INTO subscribers(email,status,frequency,confirmed_at) VALUES('a@example.org','active','twice','2026-11-01T00:00:00Z')"); k.commit(); k.close()

    def tearDown(self): NL._owner_alert = self._o

    def at(self, minutes_after_7pm):
        return datetime(2026, 12, 6, 0, 0, tzinfo=UTC) + timedelta(minutes=minutes_after_7pm)   # Dec 5, 7 PM ET + n

    def test_alert_fires_once_when_nothing_was_sent(self):
        c = dict(NL.cfg(), missed_send_alert_ack=["2026-12-05@morning", "2026-12-04@morning", "2026-12-04@evening"])
        self.assertEqual(NL.check_missed_sends(self.at(5), c), [])            # inside the grace period
        NL._MISSED["checked"] = 0.0
        self.assertEqual(NL.check_missed_sends(self.at(11), c)[0][0], "2026-12-05@evening")
        self.assertEqual(len(self.sent), 1); self.assertIn("MISSED SEND 2026-12-05@evening", self.sent[0][1])
        NL._MISSED["checked"] = 0.0
        self.assertEqual(NL.check_missed_sends(self.at(20), c), [])           # once per slot
        self.assertEqual(len(self.sent), 1)

    def test_no_alert_when_the_brief_was_sent(self):
        k = NL.db(); k.execute("INSERT INTO sends(subscriber_id,slot_key,status,created) VALUES(1,'2026-12-05@evening','sent','x')"); k.commit(); k.close()
        c = dict(NL.cfg(), missed_send_alert_ack=["2026-12-05@morning", "2026-12-04@morning", "2026-12-04@evening"])
        self.assertEqual(NL.check_missed_sends(self.at(30), c), [])
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
