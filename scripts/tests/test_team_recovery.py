"""Rehearse the team recovery guide with real migrations and synthetic records only."""
import base64
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "scripts"))
import check_team_recovery as recovery

PHOTO = "00000000-0000-4000-8000-000000000033"
PAYLOAD = {"title": "合成修订", "note": "仅供离线演练", "fields": {"price.note": "合成资料"}}


def migrations():
    # These are literal SQL exports. Refuse to guess if the builder starts generating SQL.
    workbench = ROOT / "src" / "workbench"
    builder = (workbench / "teamBuild.ts").read_text(encoding="utf-8")
    imports = re.findall(r"""import\s*\{\s*([\w,\s]+)\s*\}\s*from\s*['"]\./(\w+Schema)['"]""", builder)
    modules = {member.strip(): module for names, module in imports for member in names.split(",")}
    files = re.findall(r"""['"]migrations/([^'"]+\.sql)['"]\s*\)\s*,\s*(\w+)\s*,""", builder)
    current = ["0001_team.sql", "0002_survey.sql", "0003_gallery.sql"]
    if [name for name, _ in files] != current + ["0004_review.sql", "0005_confirmations.sql"]:
        raise AssertionError("Check the team restore plan against the current migrations")
    for _, export in files:
        script = (workbench / (modules[export] + ".ts")).read_text(encoding="utf-8")
        match = re.search(r"export\s+const\s+" + export + r"\s*=\s*\x60([^\x60$\\]+)\x60", script)
        if not match:
            raise AssertionError("Expected a literal SQL migration")
        yield match[1]


def migrated(db, limit=None):
    db.execute("PRAGMA foreign_keys=ON")
    for script in list(migrations())[:limit]:
        db.executescript(script)


def seed(db):
    db.execute("INSERT INTO members VALUES ('owner',?,'合成甲','admin',1,1),('two',?,'合成乙','contributor',1,3)",
               (hashlib.sha256(b"test-a").hexdigest(), hashlib.sha256(b"test-b").hexdigest()))
    db.executescript("""
        INSERT INTO sessions VALUES ('temporary','two',3,'unused',10);
        INSERT INTO revisions (id,rev,base,target,kind,author,actor,action,status,payload,reason,operation,fingerprint,updated) VALUES
          ('draft',1,'old','example','edit_car','two','two','save','draft','{}','','op1','fp1',1),
          ('draft',2,'old','example','edit_car','two','two','submit','submitted','{}','','op2','fp2',2);
        INSERT INTO survey_briefs VALUES (1,'old','{"points":[{"scope":"limited"}]}');
        INSERT INTO survey_readers VALUES (1,'two',3,1);
        INSERT INTO survey_reviews VALUES
          (1,1,'test','two',3,'suggest_yes','["use"]','',0,'op3','fp3',3),
          (1,2,'test','owner',1,'approve','["use"]','',1,'op4','fp4',4);
        INSERT INTO team_publications (snapshot,kind,source,ref,rev,car_id,outcome) VALUES ('new','survey','old','1',2,'example','listed');
        INSERT INTO gallery_readers VALUES ('two',3);
    """)
    db.execute("UPDATE revisions SET payload=?", (json.dumps(PAYLOAD),))
    # Synthetic bytes (not photographs). A literal INSERT would exceed D1's 100,000-byte limit.
    large = b"ABC" * (368640 // 3)
    db.execute("INSERT INTO gallery_files VALUES (?,'two','draft','example','edit_car','old',?,?,32,16,?,5)",
               (PHOTO, hashlib.sha256(large).hexdigest(), len(large), base64.b64encode(large).decode()))
    db.execute("INSERT INTO survey_views VALUES (1,1,'合成',?,6,32,16,'YWJj')",
               (hashlib.sha256(b"abcdef").hexdigest(),))
    db.execute("INSERT INTO survey_view_parts VALUES (1,1,1,'ZGVm'),(1,1,0,'YWJj')")
    db.commit()


def transfer(db, target, tables):
    with target:
        for name in tables:
            rows = db.execute(f"SELECT * FROM {name}")
            slots = ",".join("?" for _ in rows.description)
            target.executemany(f"INSERT INTO {name} VALUES ({slots})", rows)


def append_step(db, action, status, actor="two", generation=None, reason=None):
    step_reason = ("合成审核意见" if action in ("return", "accept", "reject", "archive") else "") if reason is None else reason
    db.execute("""INSERT INTO revisions
        (id,rev,base,target,kind,author,actor,action,status,payload,reason,operation,fingerprint,updated)
        SELECT id,rev+1,base,target,kind,author,?,?,?,payload,?,'step-'||rev,'fp',updated+1
        FROM revisions WHERE id='draft' ORDER BY rev DESC LIMIT 1""", (actor, action, status, step_reason))
    if generation is not None:
        db.execute("""UPDATE revisions SET review_generation=? WHERE id='draft'
                      AND rev=(SELECT max(rev) FROM revisions WHERE id='draft')""", (generation,))


def add_reviewer(db):
    db.execute("INSERT INTO members VALUES ('peer',?,'合成丙','contributor',1,3)",
               (hashlib.sha256(b"test-c").hexdigest(),))


class TestTeamRecovery(unittest.TestCase):
    def setUp(self):
        self.source = self.empty()
        self.restored = self.empty()
        seed(self.source)

    def empty(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        migrated(db)
        return db

    def restore(self):
        transfer(self.source, self.restored, recovery.PERSISTENT)

    def test_export_list_covers_every_migrated_table_once(self):
        run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                              str(ROOT / "scripts/check_team_recovery.py"), "--tables"],
                             capture_output=True, encoding="utf-8", timeout=15, check=True)
        self.assertEqual(run.stdout.splitlines(), list(recovery.PERSISTENT))
        self.assertFalse(run.stderr)
        self.assertEqual(recovery.TRANSIENT, ("sessions", "gallery_staging"))
        tables = [r[0] for r in self.source.execute("SELECT name FROM sqlite_schema WHERE type='table'")]
        self.assertCountEqual(tables, recovery.PERSISTENT + recovery.TRANSIENT)

    def test_catalog_check_uses_only_latest_open_revisions_before_and_after_migration_four(self):
        target = "b" * 64
        for limit in (3, 4, 5):
            with self.subTest(limit=limit), closing(sqlite3.connect(":memory:")) as db:
                migrated(db, limit)
                seed(db)
                def check_counts(status):
                    counts, matching, uploads, surveys = recovery.catalog_impact(db, target)
                    self.assertEqual(set(counts), {"draft", "submitted", "returned", "reviewing"})
                    self.assertEqual(sum(counts.values()), int(status in counts))
                    self.assertEqual(counts.get(status, 1), 1)
                    self.assertEqual((matching, uploads, surveys), (0, 0, 1))
                check_counts("submitted")
                for action, status, actor in [
                    ("withdraw", "draft", "two"), ("save", "draft", "two"),
                    ("submit", "submitted", "two"), ("start", "reviewing", "owner"),
                    ("return", "returned", "owner"),
                ]:
                    append_step(db, action, status, actor)
                    check_counts(status)
                db.commit()
                for action in ("cancel", "archive", "accept", "reject"):
                    if action in ("accept", "reject"):
                        append_step(db, "submit", "submitted")
                        append_step(db, "start", "reviewing", "owner")
                    status = "cancelled" if action in ("cancel", "archive") else action + "ed"
                    append_step(db, action, status, "two" if action == "cancel" else "owner")
                    check_counts(status)
                    db.rollback()
                db.execute("UPDATE revisions SET base=?", (target,))
                db.execute("UPDATE gallery_files SET base=?", (target,))
                db.execute("UPDATE survey_briefs SET base=?", (target,))
                counts, matching, uploads, surveys = recovery.catalog_impact(db, target)
                self.assertEqual((sum(counts.values()), matching, uploads, surveys), (0, 1, 0, 0))

    def assert_recovery_stops(self, pattern):
        with self.assertRaisesRegex(recovery.Mismatch, pattern):
            recovery.verify(self.source, self.restored)
        with self.assertRaisesRegex(recovery.Mismatch, pattern):
            recovery.catalog_impact(self.source, "b" * 64)

    def test_equal_snapshots_cannot_hide_false_closure_or_a_changed_proposal(self):
        self.restore()
        for change in (
            "status='accepted' WHERE rev=2",  # A submitted draft would disappear from frozen counts.
            "actor='owner' WHERE rev=2",
            "action='withdraw',status='draft' WHERE rev=1",
            "action='accept',status='accepted',actor='owner' WHERE rev=2",
            "action='start',status='reviewing' WHERE rev=2",
            "action='unknown' WHERE rev=1",
            "payload='null'", "payload='{}'", """payload='{"title":"t","note":"","fields":false}'""",
            """payload='{"title":"t","note":"n","fields":{},"fields":{}}'""",
            """payload='{"title":"t","note":"n","fields":{"x":1e999}}'""",
            """payload=json_set(payload,'$.note','changed') WHERE rev=2""",
            """payload=json_set(payload,'$.fields.x',json(CASE rev WHEN 1 THEN 'true' ELSE '1' END))""",
        ):
            with self.subTest(change=change):
                for db in (self.source, self.restored):
                    db.execute("UPDATE revisions SET " + change)
                self.assert_recovery_stops("稿件修订")
                for db in (self.source, self.restored):
                    db.rollback()

    def test_blank_note_is_allowed_only_until_submission(self):
        self.restore()
        for db in (self.source, self.restored):
            db.execute("DELETE FROM revisions WHERE rev=2")
            db.execute("UPDATE revisions SET payload=json_set(payload,'$.note','  ')")
        self.assertEqual(recovery.verify(self.source, self.restored)["revisions"], 1)
        for db in (self.source, self.restored):
            append_step(db, "submit", "submitted")
            append_step(db, "start", "reviewing", "owner")
            append_step(db, "accept", "accepted", "owner")
        self.assert_recovery_stops("稿件修订")

    def test_report_save_cannot_switch_between_clues_or_corrections_or_change_report(self):
        self.restore()
        for db in (self.source, self.restored):
            db.execute("DELETE FROM gallery_files")
            db.execute("DELETE FROM revisions WHERE rev=2")
            db.execute("UPDATE revisions SET kind='report'")
            append_step(db, "save", "draft")
            append_step(db, "submit", "submitted")
            append_step(db, "start", "reviewing", "owner")
            append_step(db, "accept", "accepted", "owner")
            db.commit()
        for first, later, valid in (
            ({}, {}, True), ({"reportIndex": 0}, {"reportIndex": 0}, True),
            ({}, {"reportIndex": 0}, False), ({"reportIndex": 0}, {}, False),
            ({"reportIndex": 0}, {"reportIndex": False}, False),
            ({"reportIndex": 1}, {"reportIndex": 2}, False),
            ({"reportIndex": None}, {"reportIndex": None}, False),
            ({"reportIndex": -1}, {"reportIndex": -1}, False),
        ):
            with self.subTest(first=first, later=later):
                for db in (self.source, self.restored):
                    for selector, fields in (("rev=1", first), ("rev>1", later)):
                        data = {**PAYLOAD, "fields": {"agency": "IIHS", "reportUrl": "source", **fields}}
                        db.execute("UPDATE revisions SET payload=? WHERE " + selector, (json.dumps(data),))
                if valid:
                    self.assertEqual(recovery.verify(self.source, self.restored)["revisions"], 5)
                else:
                    self.assert_recovery_stops("稿件修订")

    def test_unknown_point_scope_cannot_support_a_survey_decision(self):
        self.restore()
        for scope in (None, "", "unknown", [], 0):
            with self.subTest(scope=scope):
                for db in (self.source, self.restored):
                    db.execute("UPDATE survey_briefs SET brief=?", (json.dumps({"points": [{"scope": scope}]}),))
                self.assert_recovery_stops("问卷")

    def test_author_cannot_accept_and_only_saving_can_change_payload(self):
        self.restore()
        for db in (self.source, self.restored):
            append_step(db, "start", "reviewing", "owner")
            append_step(db, "accept", "accepted", "two")
        self.assert_recovery_stops("稿件修订")
        for db in (self.source, self.restored):
            db.rollback()
            append_step(db, "withdraw", "draft")
            append_step(db, "save", "draft")
            db.execute("UPDATE revisions SET payload=? WHERE rev=4",
                       (json.dumps({**PAYLOAD, "fields": {"price.msrpMin": 12}}),))
            append_step(db, "submit", "submitted")
            db.execute("UPDATE revisions SET payload=? WHERE rev=5",
                       (json.dumps({**PAYLOAD, "fields": {"price.msrpMin": 12.0}}, ensure_ascii=False),))
        self.assertEqual(recovery.verify(self.source, self.restored)["revisions"], 5)
        self.assertEqual(recovery.catalog_impact(self.source, "b" * 64)[0]["submitted"], 1)

    def test_editor_cannot_archive_or_take_an_owner_review_in_either_schema(self):
        for limit in (3, 4, 5):
            with closing(sqlite3.connect(":memory:")) as src, closing(sqlite3.connect(":memory:")) as dst:
                for db in (src, dst):
                    migrated(db, limit)
                seed(src)
                add_reviewer(src)
                src.commit()
                transfer(src, dst, recovery.persistent_tables(src))
                generation = 1 if limit >= 4 else None
                for steps in (
                    [("withdraw", "draft"), ("archive", "cancelled", "peer")],
                    [("start", "reviewing", "peer")],
                    [("start", "reviewing", "owner"), ("accept", "accepted", "peer", generation)],
                    [("start", "reviewing", "owner"), ("takeover", "reviewing", "peer", generation)],
                    [("start", "reviewing", "owner"), ("takeover", "reviewing", "owner")],
                ):
                    with self.subTest(limit=limit, steps=steps):
                        for db in (src, dst):
                            for step in steps:
                                append_step(db, *step)
                        with self.assertRaisesRegex(recovery.Mismatch, "稿件修订"):
                            recovery.verify(src, dst)
                        with self.assertRaisesRegex(recovery.Mismatch, "稿件修订"):
                            recovery.catalog_impact(src, "b" * 64)
                    src.rollback()
                    dst.rollback()

    def test_peer_decision_requires_matching_reviewer_and_generation_or_valid_takeover(self):
        add_reviewer(self.source)
        append_step(self.source, "start", "reviewing", "peer", 1)
        self.source.commit()
        self.restore()
        for step in (("accept", "accepted", "peer", 3), ("reject", "rejected", "peer"),
                     ("return", "returned", "peer", 2), ("takeover", "reviewing", "peer", 1)):
            with self.subTest(step=step):
                for db in (self.source, self.restored):
                    append_step(db, *step)
                self.assert_recovery_stops("稿件修订")
            self.source.rollback()
            self.restored.rollback()
        for change in ("kind='report'", "review_generation=9007199254740992 WHERE rev=3",
                       """payload=json_set(payload,'$.images',json('[{"index":0}]'))"""):
            with self.subTest(change=change):
                for db in (self.source, self.restored):
                    db.execute("UPDATE revisions SET " + change)
                self.assert_recovery_stops("稿件修订")
            self.source.rollback()
            self.restored.rollback()
        for db in (self.source, self.restored):
            append_step(db, "reject", "rejected", "owner")
        self.assertEqual(recovery.verify(self.source, self.restored)["revisions"], 4)
        for db in (self.source, self.restored):
            db.rollback()
            append_step(db, "takeover", "reviewing", "peer", 3)
            append_step(db, "accept", "accepted", "peer", 3)
            db.execute("UPDATE members SET generation=4,active=0 WHERE id='peer'")
        self.assertEqual(recovery.verify(self.source, self.restored)["revisions"], 5)

    def test_i7_peer_review_forbids_one_liner_and_review_decisions_require_reason(self):
        # 1. Peer review MUST reject payloads touching groupAdvice.oneLiner (or other non-peer fields).
        add_reviewer(self.source)
        one_liner_payload = json.dumps({
            **PAYLOAD,
            "fields": {"price.note": "合成资料", "groupAdvice.oneLiner": "编辑互审不可改动一句话总结"},
        }, ensure_ascii=False)
        self.source.execute("UPDATE revisions SET payload=?", (one_liner_payload,))
        append_step(self.source, "start", "reviewing", "peer", 1)
        append_step(self.source, "accept", "accepted", "peer", 1)
        self.source.commit()
        self.restore()
        self.assert_recovery_stops("编辑互审范围")

        # Owner reviewing the exact same groupAdvice.oneLiner payload IS allowed when reason is non-empty.
        owner_src = self.empty()
        owner_dst = self.empty()
        seed(owner_src)
        owner_src.execute("UPDATE revisions SET payload=?", (one_liner_payload,))
        append_step(owner_src, "start", "reviewing", "owner")
        append_step(owner_src, "accept", "accepted", "owner", reason="站长复核通过")
        owner_src.commit()
        transfer(owner_src, owner_dst, recovery.PERSISTENT)
        self.assertEqual(recovery.verify(owner_src, owner_dst)["revisions"], 4)

        # 2. Blank / whitespace reason on accept (and return/reject/archive) MUST fail even in identical copies.
        for bad_reason in ("", "   ", "\t\n"):
            for action, status in (("accept", "accepted"), ("reject", "rejected"), ("return", "returned")):
                with self.subTest(action=action, bad_reason=bad_reason):
                    s_db, d_db = self.empty(), self.empty()
                    seed(s_db)
                    append_step(s_db, "start", "reviewing", "owner")
                    append_step(s_db, action, status, "owner", reason=bad_reason)
                    s_db.commit()
                    transfer(s_db, d_db, recovery.PERSISTENT)
                    with self.assertRaisesRegex(recovery.Mismatch, "审核意见"):
                        recovery.verify(s_db, d_db)
                    with self.assertRaisesRegex(recovery.Mismatch, "审核意见"):
                        recovery.catalog_impact(s_db, "b" * 64)

    def test_peer_review_cannot_close_a_draft_with_a_future_generation_in_both_copies(self):
        add_reviewer(self.source)
        append_step(self.source, "start", "reviewing", "peer", 5)
        append_step(self.source, "accept", "accepted", "peer", 5)
        self.restore()
        self.assert_recovery_stops("稿件修订")
        for db in (self.source, self.restored):
            db.execute("UPDATE members SET generation=6,active=0 WHERE id='peer'")
        self.assertEqual(recovery.verify(self.source, self.restored)["revisions"], 4)

    def test_generations_are_bounded_by_each_member_even_in_identical_copies(self):
        self.restore()
        for table, where, value in (
            ("members", "id='two'", 0), ("members", "id='two'", 2**53), ("members", "id='two'", 3.5),
            ("survey_reviews", "rev=1", 5), ("survey_reviews", "rev=2", 2),
            ("survey_reviews", "rev=1", -1), ("survey_reviews", "rev=1", 1.5),
            ("survey_readers", "number=1", 4), ("gallery_readers", "member='two'", 5),
        ):
            with self.subTest(table=table, where=where, value=value):
                for db in (self.source, self.restored):
                    db.execute(f"UPDATE {table} SET generation=? WHERE {where}", (value,))
                self.assert_recovery_stops("代次")
                for db in (self.source, self.restored):
                    db.rollback()

    def test_other_peer_must_take_over_before_accepting_owner_draft(self):
        add_reviewer(self.source)
        self.source.execute("UPDATE revisions SET author='owner',actor='owner'")
        self.source.execute("UPDATE gallery_files SET actor='owner'")
        append_step(self.source, "start", "reviewing", "peer", 1)
        self.source.commit()
        self.restore()
        for db in (self.source, self.restored):
            append_step(db, "accept", "accepted", "two", 3)
        self.assert_recovery_stops("稿件修订")
        for db in (self.source, self.restored):
            db.rollback()
            append_step(db, "takeover", "reviewing", "two", 3)
            append_step(db, "accept", "accepted", "two", 3)
        self.assertEqual(recovery.verify(self.source, self.restored)["revisions"], 5)

    def test_survey_approval_cannot_reference_the_wrong_opinion_or_round(self):
        self.restore()
        for change in (
            "based_on=42 WHERE rev=2", "based_on=2 WHERE rev=2", "based_on=1 WHERE rev=1",
            "actor='two' WHERE rev=2", "actor='owner' WHERE rev=1", "context='other' WHERE rev=1",
            """picks='["skip"]' WHERE rev=2""", "picks='{}' WHERE rev=1",
            """action='suggest_no',picks='["hold"]' WHERE rev=1""",
            """action='reopen',picks='[]',actor='owner' WHERE rev=1""",
            """action='reject',based_on=0 WHERE rev=2""",
        ):
            with self.subTest(change=change):
                for db in (self.source, self.restored):
                    db.execute("UPDATE survey_reviews SET " + change)
                self.assert_recovery_stops("问卷")
                for db in (self.source, self.restored):
                    db.rollback()

    def test_reopened_survey_requires_a_fresh_suggestion_or_an_independent_decision(self):
        self.restore()
        for db in (self.source, self.restored):
            db.execute("""INSERT INTO survey_reviews VALUES
                (1,3,'test','owner',1,'reopen','[]','',0,'op5','fp5',5),
                (1,4,'test','two',3,'suggest_yes','["use"]','',0,'op6','fp6',6),
                (1,5,'test','two',3,'suggest_yes','["use"]','',0,'op7','fp7',7),
                (1,6,'test','owner',1,'approve','["use"]','',0,'op8','fp8',8)""")
            # Existing decisions survive later revocation. Do not infer prior authorization.
            db.execute("UPDATE members SET generation=4,active=0 WHERE id='two'")
        for ref in (0, 5, 1, 4):
            with self.subTest(ref=ref):
                for db in (self.source, self.restored):
                    db.execute("UPDATE survey_reviews SET based_on=? WHERE rev=6", (ref,))
                if ref in (0, 5):
                    self.assertEqual(recovery.verify(self.source, self.restored)["survey_reviews"], 6)
                else:
                    self.assert_recovery_stops("问卷")
        for db in (self.source, self.restored):
            db.execute("UPDATE survey_reviews SET based_on=0 WHERE rev=6")
            db.execute("UPDATE survey_reviews SET action='reject' WHERE rev=3")
        self.assert_recovery_stops("问卷")

    def test_catalog_check_rejects_bad_digests_discontinuous_history_and_mixed_bases(self):
        self.restore()
        for value in ("", "b" * 63, "G" * 64):
            with self.assertRaisesRegex(recovery.Mismatch, "摘要"):
                recovery.catalog_impact(self.source, value)
        for update in ("DELETE FROM revisions WHERE rev=1", "UPDATE revisions SET rev=3 WHERE rev=2",
                       "UPDATE revisions SET base='other' WHERE rev=2", "UPDATE revisions SET author='owner' WHERE rev=2",
                       "UPDATE revisions SET kind='report' WHERE rev=2", "UPDATE revisions SET target='other' WHERE rev=2",
                       "DELETE FROM survey_reviews WHERE rev=1"):
            with self.subTest(update=update):
                self.source.execute(update)
                self.restored.execute(update)
                with self.assertRaisesRegex(recovery.Mismatch, "修订"):
                    recovery.catalog_impact(self.source, "b" * 64)
                with self.assertRaisesRegex(recovery.Mismatch, "修订"):
                    recovery.verify(self.source, self.restored)
                self.source.rollback()
                self.restored.rollback()

    def test_catalog_history_counts_receipts_by_snapshot_not_source_or_outcome(self):
        target, other = "b" * 64, "c" * 64
        for limit in (3, 4, 5):
            with self.subTest(limit=limit), closing(sqlite3.connect(":memory:")) as db:
                migrated(db, limit)
                seed(db)
                db.execute("UPDATE team_publications SET snapshot=?", (target,))
                db.executemany("""INSERT INTO team_publications
                    (snapshot,kind,source,ref,rev,car_id,outcome) VALUES (?,?,?,?,?,?,?)""", [
                    (other, "survey", "old", "1", 2, "example", "year"),
                    (target, "draft", "old", "x", 3, "example", "protected"),
                    (target, "draft", "old", "y", 2, "example", "listed"),
                    (other, "draft", target, "z", 4, "example", "listed"),
                ])
                db.execute("PRAGMA query_only=ON")
                self.assertEqual(recovery.catalog_history(db, target),
                                 ({"draft": (2, 1), "survey": (1, 1)}, 1))
                self.assertEqual(recovery.catalog_history(db, "a" * 64),
                                 ({"draft": (0, 3), "survey": (0, 2)}, 1))

    def test_catalog_history_keeps_photo_references_in_earlier_revisions(self):
        db = self.source
        target = "a" * 64
        db.execute("DELETE FROM team_publications")
        db.execute("UPDATE revisions SET payload=?", (json.dumps({**PAYLOAD, "images": [{"photo": PHOTO}]}),))
        append_step(db, "withdraw", "draft")
        append_step(db, "save", "draft")
        db.execute("UPDATE revisions SET payload=? WHERE rev=4", (json.dumps(PAYLOAD),))
        recovery.catalog_impact(db, target)
        self.assertEqual(recovery.catalog_history(db, target), ({"draft": (0, 0), "survey": (0, 0)}, 0))
        db.execute("UPDATE revisions SET payload=?",
                   (json.dumps({**PAYLOAD, "images": [{"index": 0, "caption": PHOTO}]}),))
        recovery.catalog_impact(db, target)
        self.assertEqual(recovery.catalog_history(db, target)[1], 1)

    def test_catalog_cli_reports_only_counts_and_stops_for_old_drafts_or_unfinished_uploads(self):
        target = "b" * 64
        self.source.execute("UPDATE revisions SET base=?", (target,))
        self.source.execute("UPDATE gallery_files SET base=?", (target,))
        self.source.commit()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "private.sqlite"
            command = [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "scripts/check_team_recovery.py"),
                       "--check-catalog"]
            for candidate, change, code, message in [
                ("a" * 64, "", 1, "待审 1"), (target, "", 0, "同目录未结 1"),
                (target, "INSERT INTO gallery_staging VALUES ('two',3,'draft','new',0,'YWJj',10)", 1, "临时上传分段 1"),
            ]:
                with self.subTest(candidate=candidate, change=change):
                    if change:
                        self.source.execute(change)
                        self.source.commit()
                    with closing(sqlite3.connect(path)) as db:
                        self.source.backup(db)
                    before = path.read_bytes()
                    result = subprocess.run([*command, candidate, str(path)], capture_output=True, encoding="utf-8", timeout=15)
                    self.assertEqual(result.returncode, code)
                    self.assertIn(message, result.stdout)
                    self.assertIn("TEAM_CATALOG_RECEIPTS 摘要相符 稿件 0 问卷 0 摘要不符 稿件 0 问卷 1", result.stdout)
                    self.assertIn("TEAM_CATALOG_IMAGES 从未挂稿的已上传图片 1", result.stdout)
                    self.assertEqual("TEAM_CATALOG_STOP" in result.stderr, bool(code))
                    for private in ("合成甲", "private", PHOTO, hashlib.sha256(b"test-b").hexdigest(),
                                    "temporary", "draft", "example", target, candidate):
                        self.assertNotIn(private, result.stdout + result.stderr)
                    self.assertEqual(before, path.read_bytes())
                    self.assertEqual(list(path.parent.iterdir()), [path])

    def test_private_confirmation_keeps_original_author_reply_and_photo(self):
        append_step(self.source, "start", "reviewing", "owner")
        append_step(self.source, "accept", "accepted", "owner")
        photo = b'\xff\xd8' + b'X' * 140 + b'\xff\xd9'
        self.source.execute("""INSERT INTO team_confirmations
            VALUES ('sample','draft',4,'two',3,'owner','price.note','合成问题','',10,11,
              'add','合成依据',12,?,?,'retain',14)""",
            (hashlib.sha256(photo).hexdigest(),base64.b64encode(photo).decode()))
        self.source.commit()
        self.restore()
        self.assertEqual(recovery.verify(self.source, self.restored)["team_confirmations"], 1)
        for change in ("recipient='owner'", "generation=4", "topic='unknown'", "photo='YQ=='",
                       "rev=1", "asked=1"):
            with self.subTest(change=change):
                for db in (self.source,self.restored):
                    db.execute("UPDATE team_confirmations SET " + change)
                with self.assertRaises(recovery.Mismatch):
                    recovery.verify(self.source, self.restored)
                for db in (self.source,self.restored):
                    db.rollback()
        self.restored.execute("UPDATE team_confirmations SET note='missing'")
        with self.assertRaises(recovery.Mismatch):
            recovery.verify(self.source,self.restored)

    def test_full_restore_including_large_value_and_multi_part_image(self):
        self.restore()
        counts = recovery.verify(self.source, self.restored)
        self.assertEqual(len(counts), 11)
        self.assertEqual(sum(counts.values()), 14)
        self.assertEqual(counts.pop("team_confirmations"), 0)
        self.assertGreater(min(counts.values()), 0)
        self.assertEqual(self.source.execute("SELECT count(*) FROM sessions").fetchone(), (1,))
        self.assertEqual(self.restored.execute("SELECT length(content) FROM gallery_files").fetchone(), (491520,))

    def test_team_review_upgrade_preserves_history_and_recovery_checks_new_values(self):
        # The recovery package can be applied to the current three migrations
        # first. Once the optional fourth migration ships, exercise the upgrade.
        sql = list(migrations())
        with closing(sqlite3.connect(":memory:")) as old:
            migrated(old, 3)
            seed(old)
            self.assertEqual(old.execute("SELECT count(*) FROM team_publications").fetchone(), (1,))
            if len(sql) == 3:
                self.assertEqual(recovery.schema(old), recovery.schema(self.source))
                return
            with self.assertRaises(recovery.Mismatch):
                recovery.verify(old, self.restored)
            old.executescript(sql[3])
            self.assertEqual(old.execute("SELECT outcome,details FROM team_publications").fetchone(),
                             ("listed", None))
            self.assertEqual(old.execute("SELECT rev,review_generation FROM revisions ORDER BY rev").fetchall(),
                             [(1, None), (2, None)])
            # A last-generation database can still be checked, but never mixed with the new one.
            with closing(sqlite3.connect(":memory:")) as other:
                migrated(other, 4)
                transfer(old, other, recovery.PERSISTENT[:-1])
                self.assertEqual(len(recovery.verify(old, other)), 10)
                with self.assertRaises(recovery.Mismatch):
                    recovery.verify(other, self.restored)
            old.executescript(sql[4])
            add_reviewer(old)
            append_step(old, "start", "reviewing", "peer", 1)
            details = '{"marks":[{"key":"price.note","decision":"edited"}],"recordedAt":10}'
            old.execute("""INSERT INTO team_publications
                VALUES ('now','draft','previous','sample',4,'example','listed',?)""", (details,))
            old.commit()
            transfer(old, self.restored, recovery.PERSISTENT)
            self.assertEqual(sum(recovery.verify(old, self.restored).values()), 17)
            for change in ("UPDATE team_publications SET details=NULL",
                           "UPDATE revisions SET review_generation=NULL"):
                with self.subTest(change=change):
                    self.restored.execute(change)
                    with self.assertRaises(recovery.Mismatch):
                        recovery.verify(old, self.restored)
                    self.restored.rollback()

    def test_two_empty_copies_are_not_a_restored_team(self):
        with self.assertRaisesRegex(recovery.Mismatch, "站长"):
            recovery.verify(self.empty(), self.restored)

    def test_matching_unusable_owner_cannot_pass_either_check(self):
        self.restore()
        for assignment in ("id='other'", "generation=0", "identity='bad'"):
            with self.subTest(assignment=assignment):
                for db in (self.source, self.restored):
                    db.execute("PRAGMA defer_foreign_keys=ON")
                    db.execute("UPDATE members SET " + assignment + " WHERE role='admin'")
                    if assignment.startswith("id="):
                        db.execute("UPDATE survey_reviews SET actor='other' WHERE actor='owner'")
                with self.assertRaisesRegex(recovery.Mismatch, "站长"):
                    recovery.verify(self.source, self.restored)
                with self.assertRaisesRegex(recovery.Mismatch, "站长"):
                    recovery.catalog_impact(self.source, "b" * 64)
                for db in (self.source, self.restored):
                    db.rollback()

    def test_keep_worker_list_order_without_requiring_identical_row_numbers(self):
        self.restore()
        for table in ("members", "revisions"):
            with self.subTest(table=table):
                self.restored.execute(f"UPDATE {table} SET rowid=rowid+5")
                self.assertEqual(sum(recovery.verify(self.source, self.restored).values()), 14)
                self.restored.execute(f"UPDATE {table} SET rowid=-rowid")
                with self.assertRaisesRegex(recovery.Mismatch, "记录不一致"):
                    recovery.verify(self.source, self.restored)
                self.restored.rollback()

    def test_unreadable_survey_image_groups_fail_even_on_identical_copies(self):
        self.restore()
        for positions in ([0], [2**53], range(2, 22)):
            with self.subTest(positions=positions):
                for db in (self.source, self.restored):
                    for pos in positions:
                        db.execute("""INSERT INTO survey_views SELECT number,?,caption,sha,bytes,width,height,preview
                                    FROM survey_views WHERE position=1""", (pos,))
                        db.execute("""INSERT INTO survey_view_parts SELECT number,?,part,chunk
                                    FROM survey_view_parts WHERE position=1""", (pos,))
                with self.assertRaisesRegex(recovery.Mismatch, "图片"):
                    recovery.verify(self.source, self.restored)
                for db in (self.source, self.restored):
                    db.rollback()

    def test_revision_image_must_belong_to_original_author_draft_and_base(self):
        self.restore()
        for db in (self.source, self.restored):
            db.execute("UPDATE revisions SET payload=?",
                       (json.dumps({**PAYLOAD, "images": [{"index": 0}, {"photo": PHOTO}]}),))
            db.commit()
        self.assertEqual(sum(recovery.verify(self.source, self.restored).values()), 14)
        for query in ["DELETE FROM gallery_files", "UPDATE gallery_files SET actor='owner'",
                      "UPDATE gallery_files SET draft='other'", "UPDATE gallery_files SET target='other'",
                      "UPDATE gallery_files SET base='other'", "UPDATE gallery_files SET kind='report'",
                      """UPDATE revisions SET payload=json_set(payload,'$.images[1].index',1)"""]:
            with self.subTest(query=query):
                for db in (self.source, self.restored):
                    db.execute(query)
                with self.assertRaisesRegex(recovery.Mismatch, "稿件图片"):
                    recovery.verify(self.source, self.restored)
                with self.assertRaisesRegex(recovery.Mismatch, "稿件图片"):
                    recovery.catalog_impact(self.source, "b" * 64)
                for db in (self.source, self.restored):
                    db.rollback()

    def test_completed_upload_needs_its_original_draft_even_before_attachment(self):
        self.restore()
        # The fixture has a completed upload, but neither revision refers to it yet.
        self.assertEqual(sum(recovery.verify(self.source, self.restored).values()), 14)
        for change in ("DELETE FROM revisions", "UPDATE gallery_files SET draft='other'",
                       "UPDATE gallery_files SET target='other'", "UPDATE gallery_files SET kind='report'",
                       "UPDATE gallery_files SET actor='owner'", "UPDATE gallery_files SET base='other'"):
            with self.subTest(change=change):
                for db in (self.source, self.restored):
                    db.execute(change)
                with self.assertRaisesRegex(recovery.Mismatch, "稿件图片"):
                    recovery.verify(self.source, self.restored)
                with self.assertRaisesRegex(recovery.Mismatch, "稿件图片"):
                    recovery.catalog_impact(self.source, "b" * 64)
                for db in (self.source, self.restored):
                    db.rollback()

    def test_old_five_table_recipe_passes_sqlite_checks_but_loses_data(self):
        old = ("members", "revisions", "survey_briefs", "survey_readers", "survey_reviews")
        transfer(self.source, self.restored, old)
        self.assertEqual(self.restored.execute("PRAGMA quick_check").fetchall(), [("ok",)])
        self.assertEqual(self.restored.execute("PRAGMA foreign_key_check").fetchall(), [])
        missing = [t for t in recovery.PERSISTENT if not self.restored.execute(f"SELECT 1 FROM {t}").fetchone()]
        self.assertCountEqual(missing, ["team_publications", "gallery_readers", "gallery_files",
                                        "survey_views", "survey_view_parts", "team_confirmations"])
        with self.assertRaisesRegex(recovery.Mismatch, "记录不一致"):
            recovery.verify(self.source, self.restored)

    def test_equal_counts_do_not_hide_changed_receipts_grants_history_or_images(self):
        self.restore()
        for change in [
            "team_publications SET outcome='year'", "gallery_readers SET generation=1",
            "survey_readers SET same_source=0", "revisions SET reason='changed' WHERE rev=1",
            "survey_reviews SET note='changed'", "gallery_files SET content='YQ=='",
            "survey_views SET preview='YQ=='", "survey_view_parts SET chunk='YWJk' WHERE part=1",
        ]:
            with self.subTest(change=change):
                self.restored.execute("UPDATE " + change)
                with self.assertRaisesRegex(recovery.Mismatch, "记录不一致"):
                    recovery.verify(self.source, self.restored)
                self.restored.rollback()

    def test_identically_damaged_sources_are_not_good_backups(self):
        self.restore()
        for sql in ["DELETE FROM survey_view_parts WHERE part=0", "DELETE FROM survey_view_parts WHERE part=1",
                    "UPDATE gallery_files SET sha='broken'", "UPDATE survey_views SET bytes=10",
                    "UPDATE gallery_files SET photo='bad'", "UPDATE gallery_files SET width=0",
                    "UPDATE gallery_files SET width=15", "UPDATE gallery_files SET height=2049",
                    "UPDATE survey_views SET width=0", "UPDATE survey_views SET height='unknown'",
                    "UPDATE survey_views SET preview='!!'", "UPDATE survey_views SET preview=''",
                    "UPDATE gallery_files SET content=CAST(content AS BLOB)"]:
            with self.subTest(sql=sql):
                for db in (self.source, self.restored):
                    db.execute(sql)
                with self.assertRaisesRegex(recovery.Mismatch, "图片"):
                    recovery.verify(self.source, self.restored)
                for db in (self.source, self.restored):
                    db.rollback()

    def test_gallery_matches_the_viewers_size_limits_even_when_digests_match(self):
        self.restore()
        for size in (63, 64):
            with self.subTest(size=size):
                data = b"x" * size
                for db in (self.source, self.restored):
                    db.execute("UPDATE gallery_files SET width=2048,height=16,content=?,bytes=?,sha=?",
                               (base64.b64encode(data).decode(), size, hashlib.sha256(data).hexdigest()))
                if size == 63:
                    with self.assertRaisesRegex(recovery.Mismatch, "图库图片"):
                        recovery.verify(self.source, self.restored)
                else:
                    self.assertEqual(recovery.verify(self.source, self.restored)["gallery_files"], 1)

    def test_matching_hash_is_not_enough_for_an_oversized_survey_part(self):
        self.restore()
        data = b"x" * 60003
        for db in (self.source, self.restored):
            db.execute("DELETE FROM survey_view_parts WHERE part=1")
            db.execute("UPDATE survey_view_parts SET chunk=?", (base64.b64encode(data).decode(),))
            db.execute("UPDATE survey_views SET bytes=?,sha=?", (len(data), hashlib.sha256(data).hexdigest()))
        with self.assertRaisesRegex(recovery.Mismatch, "超出读取范围"):
            recovery.verify(self.source, self.restored)

    def test_nonfinite_number_is_not_a_valid_restored_value(self):
        self.restore()
        for db in (self.source, self.restored):
            db.execute("UPDATE gallery_readers SET generation=?", (float("inf"),))
        with self.assertRaisesRegex(recovery.Mismatch, "数值异常"):
            recovery.verify(self.source, self.restored)

    def test_sessions_and_incomplete_uploads_are_not_restored(self):
        self.restore()
        transfer(self.source, self.restored, ["sessions"])
        with self.assertRaisesRegex(recovery.Mismatch, "sessions"):
            recovery.verify(self.source, self.restored)
        self.restored.execute("DELETE FROM sessions")
        partial = "INSERT INTO gallery_staging VALUES ('two',3,'draft','new',0,'YWJj',10)"
        self.source.execute(partial)
        with self.assertRaisesRegex(recovery.Mismatch, "上传分段"):
            recovery.verify(self.source, self.restored)
        self.source.rollback()
        self.restored.execute(partial)
        with self.assertRaisesRegex(recovery.Mismatch, "gallery_staging"):
            recovery.verify(self.source, self.restored)

    def test_new_missing_or_altered_schema_fails_closed(self):
        self.restore()
        for sql in ["CREATE TABLE future_data (id INTEGER)", "DROP TABLE gallery_staging",
                    "ALTER TABLE team_publications ADD COLUMN extra TEXT", "DROP INDEX gallery_sizes"]:
            with self.subTest(sql=sql):
                self.restored.execute("BEGIN")
                self.restored.execute(sql)
                with self.assertRaises(recovery.Mismatch):
                    recovery.verify(self.source, self.restored)
                self.restored.rollback()

    def test_same_unknown_objects_or_missing_owner_index_are_not_trusted(self):
        self.restore()
        for sql in ["DROP INDEX one_owner", "CREATE VIEW future_view AS SELECT id FROM members",
                    "ALTER TABLE team_publications ADD COLUMN future TEXT",
                    "ALTER TABLE revisions DROP COLUMN review_generation"]:
            with self.subTest(sql=sql):
                for db in (self.source, self.restored):
                    db.execute("BEGIN")
                    db.execute(sql)
                with self.assertRaisesRegex(recovery.Mismatch, "迁移范围"):
                    recovery.verify(self.source, self.restored)
                for db in (self.source, self.restored):
                    db.rollback()

    def test_cli_rejects_links_repo_files_and_bad_snapshots_without_printing_contents(self):
        with self.assertRaisesRegex(recovery.Mismatch, "仓外"):
            recovery.snapshot_path(Path(__file__).resolve())
        with tempfile.TemporaryDirectory() as tmp:
            before, after = Path(tmp) / "source.sqlite", Path(tmp) / "private-test.sqlite"
            with closing(sqlite3.connect(before)) as db:
                self.source.backup(db)
            after.write_bytes(b"fake-private-row")
            command = [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "scripts/check_team_recovery.py"),
                       str(before), str(after)]
            result = subprocess.run(command, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr.startswith(b"TEAM_RECOVERY_STOP"))
            self.assertNotIn(b"private", result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            other = Path(tmp) / "other-worktree"
            other.mkdir()
            (other / ".git").touch()
            (other / "fake.sqlite").touch()
            with self.assertRaisesRegex(recovery.Mismatch, "仓外"):
                recovery.snapshot_path(other / "fake.sqlite")
            alias = Path(tmp) / "linked.sqlite"
            os.link(before, alias)
            with self.assertRaisesRegex(recovery.Mismatch, "独立普通文件"):
                recovery.compare_files(before, alias)

    def test_orphan_rows_rejected_even_if_contents_match(self):
        self.restore()
        for db in (self.source, self.restored):
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("UPDATE survey_view_parts SET number=2")
        with self.assertRaisesRegex(recovery.Mismatch, "外键"):
            recovery.verify(self.source, self.restored)

    def test_only_distinct_closed_copies_and_no_file_changes(self):
        self.restore()
        with tempfile.TemporaryDirectory() as tmp:
            left, right = [Path(tmp) / name for name in ("合成 源.sqlite", "目标.sqlite")]
            for db, path in [(self.source, left), (self.restored, right)]:
                with closing(sqlite3.connect(path)) as snapshot:
                    db.backup(snapshot)
            original = {p.name: p.read_bytes() for p in Path(tmp).iterdir()}
            self.assertEqual(sum(recovery.compare_files(left, right).values()), 14)
            with self.assertRaises(recovery.Mismatch):
                recovery.compare_files(left, left)
            with self.assertRaises(OSError):
                recovery.compare_files(left, Path(tmp) / "absent.sqlite")
            self.assertEqual(original, {p.name: p.read_bytes() for p in Path(tmp).iterdir()})
            Path(str(right) + "-wal").touch()
            with self.assertRaisesRegex(recovery.Mismatch, "旁文件"):
                recovery.compare_files(left, right)
