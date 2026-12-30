"""Audit recovery tests use one isolated synthetic catalog and a fresh runtime per case."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import stat
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from workbench_server import audit
from workbench_server.config import WorkbenchConfig
from workbench_server.db import read_conn, write_tx
from workbench_server.errors import WorkbenchError
from workbench_server.exporter import compute_bundle_dir_manifest_sha256
from workbench_server.service import WorkbenchService
from workbench_server.tests.fixtures import build_new_unverified_car_payload, create_synthetic_repo, make_webp_bytes


class AnchorRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        project = tempfile.TemporaryDirectory(prefix="wb-audit-fixture-")
        cls.addClassCleanup(project.cleanup)
        cls.repo, cls.base = create_synthetic_repo(Path(project.name))

    def setUp(self):
        runtime = tempfile.TemporaryDirectory(prefix="wb-audit-runtime-")
        self.addCleanup(runtime.cleanup)
        self.config = WorkbenchConfig(
            repo_root=self.repo, runtime_dir=Path(runtime.name), base_commit=self.base,
            default_enabled=True, synthetic_demo_mode=True, extra_allowed_reference_domains=("www.example.com",),
        )
        self.service = WorkbenchService(self.config)
        self.addCleanup(lambda: self.service.close())
        self.author = self.service.auth.login_local("contrib_a")
        self.reviewer = self.service.auth.login_local("reviewer_a")
        self.cars = {c["id"]: c for c in self.service.list_base_catalog(self.author)["cars"]}
        self.car_id = "synth-unverified-sedan-2026"
        self.cars[self.car_id]["keywords"].append("合成修订")

    def create(self, key="create", *, car_id=None):
        cid = car_id or self.car_id
        return self.service.create_submission(
            self.author, kind="edit_car", target_car_id=cid, title="合成草稿", summary_note="",
            car_payload=self.cars[cid], idempotency_key=key,
        )

    def submit(self, draft):
        return self.service.submit_submission(
            self.author, submission_id=draft["id"], expected_version=draft["version"], idempotency_key="submit",
        )

    def review(self, submitted, action="approve_human"):
        return self.service.review_submission(
            self.reviewer, submission_id=submitted["id"], expected_version=submitted["version"],
            action=action, reason="合成复核意见", idempotency_key="review",
        )

    def counts(self):
        with read_conn(self.config.db_path) as db:
            return tuple(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] for table in (
                "review_events", "pending_anchor_syncs", "idempotency_keys",
            ))

    def verify(self):
        return audit.verify_audit_chain(self.config.db_path, self.config.anchor_path,
                                        hmac_secret=self.service.hmac_secret)

    def restart(self):
        self.service.close()
        self.service = WorkbenchService(self.config)

    def interrupt_before_receipt(self, send, *, after_file=False):
        before, pending, cached = self.counts()
        self.assertEqual(pending, 0)
        original = self.service._sync_anchor_under_lock

        def stop(*args):
            if after_file:
                original(*args)
            raise OSError("Interrupted between database commit and receipt")

        with patch.object(self.service, "_sync_anchor_under_lock", side_effect=stop):
            with self.assertRaises(OSError):
                send()
        self.assertEqual(self.counts(), (before + 1, 1, cached))

    def assert_recovery_frozen(self, code="AUDIT_ANCHOR_FROZEN"):
        counts = self.counts()
        self.assertEqual(counts[1], 1)
        anchor = self.config.anchor_path.read_bytes()
        self.restart()
        with self.assertRaises(WorkbenchError) as err:
            self.create("next")
        self.assertEqual(err.exception.code, code)
        self.assertEqual(self.config.anchor_path.read_bytes(), anchor)
        self.assertEqual(self.counts(), counts)

    def interrupted(self, operation, send, *, after_file=False, wrong_result=None):
        before, _, cached = self.counts()
        self.interrupt_before_receipt(send, after_file=after_file)
        with read_conn(self.config.db_path) as db:
            intent = db.execute("SELECT * FROM pending_anchor_syncs").fetchone()
            self.assertEqual(intent["action"], operation)
            self.assertEqual(intent["target_seq"], before + 1)
        if wrong_result:
            original = intent["idempotency_response_json"]
            original_anchor = self.config.anchor_path.read_bytes()
            with write_tx(self.config.db_path) as db:
                db.execute("UPDATE pending_anchor_syncs SET idempotency_response_json=?",
                           (json.dumps(wrong_result(json.loads(original))),))
            with self.assertRaises(WorkbenchError) as err:
                send()
            self.assertEqual(err.exception.code, "AUDIT_ANCHOR_FROZEN")
            self.assertEqual(self.counts(), (before + 1, 1, cached))
            self.assertEqual(self.config.anchor_path.read_bytes(), original_anchor)
            with write_tx(self.config.db_path) as db:
                db.execute("UPDATE pending_anchor_syncs SET idempotency_response_json=?", (original,))
        if after_file:
            with patch.object(WorkbenchService, "_sync_anchor_under_lock") as sync:
                self.restart()
                sync.assert_not_called()
        else:
            self.restart()
        self.assertTrue(self.verify()["ok"])
        if intent["idempotency_key"] is None:
            self.assertEqual(self.counts(), (before + 1, 0, cached))
            return None
        self.assertEqual(self.counts(), (before + 1, 0, cached + 1))
        replay = send()
        self.assertEqual(replay, json.loads(intent["idempotency_response_json"]))
        self.assertEqual(self.counts(), (before + 1, 0, cached + 1))
        return replay

    def test_create_update_submit_open_and_approve_replay_exact_receipts(self):
        draft = self.interrupted("create_submission", self.create)
        saved = self.interrupted("update_draft", lambda: self.service.update_draft(
            self.author, submission_id=draft["id"], expected_version=draft["version"],
            title="合成新标题", idempotency_key="save",
        ), after_file=True, wrong_result=lambda _: draft)
        sent = self.interrupted("submit", lambda: self.submit(saved))
        self.assertEqual(sent["status"], "submitted")
        opened = self.interrupted("open-review", lambda: self.service.transition_review(
            self.reviewer, sent["id"], "open-review", {"expectedVersion": sent["version"]}, "open",
        ))
        approved = self.interrupted("review:approve_human", lambda: self.review(opened))
        self.assertEqual(approved["status"], "human_approved_low_risk_ready")
        with read_conn(self.config.db_path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM submissions").fetchone()[0], 1)

    def test_request_changes(self):
        sent = self.submit(self.create())
        result = self.interrupted("review:request_changes", lambda: self.review(sent, "request_changes"))
        self.assertEqual(result["status"], "changes_requested")
        saved = self.interrupted("update_draft", lambda: self.service.update_draft(
            self.author, submission_id=result["id"], expected_version=result["version"],
            title="按意见修订", idempotency_key="edit-returned",
        ))
        self.assertEqual(saved["status"], "changes_requested")
        self.assertEqual(saved["lastReviewReason"], result["lastReviewReason"])
        self.assertIsNone(saved["frozenCandidateJsonSha256"])
        self.assertIsNone(saved["diff"])
        self.assertIsNone(saved["riskClass"])
        self.assertEqual(saved["reviewHistory"][:-1], result["reviewHistory"])

    def test_evidence_respects_same_account_lease_without_extending_rejected_attempts(self):
        other = self.service.auth.login_local(self.author.user_id)
        with patch("workbench_server.versions.time") as clock:
            clock.time.return_value = 10000
            draft = self.create()
            upload = dict(submission_id=draft["id"], expected_version=1, raw_bytes=make_webp_bytes(),
                          caption="合成图", category="spec-sheet", idempotency_key="upload")
            clock.time.return_value = 10060
            with self.assertRaises(WorkbenchError) as busy:
                self.service.upload_evidence(other, **upload)
            self.assertEqual(busy.exception.code, "DEVICE_BUSY")
            self.assertEqual(self.counts(), (1, 0, 1))
            self.assertFalse(list(self.config.staging_dir.glob("*.webp")))
            clock.time.return_value = 10120
            image = self.service.upload_evidence(other, **upload)
            self.assertEqual(self.service.upload_evidence(self.author, **upload), image)
            delete = dict(submission_id=draft["id"], asset_id=image["assetId"],
                          expected_version=image["submissionVersion"], idempotency_key="delete")
            with self.assertRaises(WorkbenchError) as busy:
                self.service.delete_evidence(self.author, **delete)
            self.assertEqual(busy.exception.code, "DEVICE_BUSY")
            self.assertEqual(self.counts(), (2, 0, 2))
            self.assertEqual(len(list(self.config.staging_dir.glob("*.webp"))), 1)
            clock.time.return_value = 10240
            self.assertTrue(self.service.delete_evidence(self.author, **delete)["deleted"])
            self.assertTrue(self.verify()["ok"])

    def test_evidence_edits_invalidate_only_the_previous_evaluation(self):
        self.cars[self.car_id]["price"].update(msrpMin=30, msrpMax=10)
        failed = self.submit(self.create())
        self.assertEqual(failed["status"], "validation_failed")
        self.assertTrue(failed["validationErrors"])
        sid = failed["id"]
        raw = make_webp_bytes()
        image = self.interrupted("upload_evidence", lambda: self.service.upload_evidence(
            self.author, submission_id=sid, expected_version=failed["version"], raw_bytes=raw,
            caption="合成图", category="spec-sheet", idempotency_key="upload",
        ))
        def assert_unrated(previous):
            current = self.service.get_submission(self.author, sid)
            self.assertEqual(current["status"], "draft")
            self.assertEqual(current["reviewHistory"][:-1], previous["reviewHistory"])
            self.assertEqual(current["validationErrors"], [])
            self.assertEqual(current["validationWarnings"], [])
            self.assertIsNone(current["riskClass"])
            self.assertIsNone(current["diff"])
            with read_conn(self.config.db_path) as db:
                row = db.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone()
                self.assertFalse([k for k in row.keys() if k.startswith("frozen_") and row[k] is not None])
        assert_unrated(failed)
        again = self.service.submit_submission(self.author, submission_id=sid,
            expected_version=image["submissionVersion"], idempotency_key="resubmit")
        self.assertEqual(again["status"], "validation_failed")
        self.interrupted("delete_evidence", lambda: self.service.delete_evidence(
            self.author, submission_id=sid, expected_version=again["version"], asset_id=image["assetId"],
            idempotency_key="delete",
        ))
        assert_unrated(again)

    def test_reject(self):
        sent = self.submit(self.create())
        result = self.interrupted("review:reject", lambda: self.review(sent, "reject"))
        self.assertEqual(result["status"], "human_rejected")

    def test_existing_evidence_receipts_match_asset_and_version(self):
        draft = self.create()
        raw = make_webp_bytes()
        image = self.interrupted("upload_evidence", lambda: self.service.upload_evidence(
            self.author, submission_id=draft["id"], raw_bytes=raw, caption="合成图",
            category="spec-sheet", expected_version=draft["version"], bound_field_path="price.note",
            idempotency_key="upload",
        ), wrong_result=lambda r: dict(r, assetId="other"))
        deleted = self.interrupted("delete_evidence", lambda: self.service.delete_evidence(
            self.author, submission_id=draft["id"], asset_id=image["assetId"],
            expected_version=image["submissionVersion"], idempotency_key="delete",
        ), wrong_result=lambda r: dict(r, submissionVersion=image["submissionVersion"]))
        self.assertEqual(deleted, dict(deleted=True, assetId=image["assetId"], submissionVersion=3))

    def test_receipt_binding_does_not_expose_the_request_key(self):
        private_key = "private-replay-key-7fea"
        draft = self.create(private_key)
        metadata = draft["reviewHistory"][-1]["metadata"]
        self.assertRegex(metadata["replayRequestSha256"], r"^[a-f0-9]{64}$")
        self.assertNotIn(private_key, json.dumps(draft))
        self.assertEqual(self.create(private_key), draft)

    def test_legacy_evidence_receipts_without_request_binding(self):
        # Generate the previous on-disk event shape before hashing, leaving history immutable.
        def append_legacy_event(*args, **kwargs):
            kwargs.pop("replay_request")
            return audit.append_review_event_in_tx(*args, **kwargs)

        draft = self.create()
        sid = draft["id"]
        raw = make_webp_bytes()
        with patch("workbench_server.service.append_review_event_in_tx", side_effect=append_legacy_event):
            image = self.interrupted("upload_evidence", lambda: self.service.upload_evidence(
                self.author, submission_id=sid, raw_bytes=raw, caption="旧版合成图",
                category="spec-sheet", expected_version=1, idempotency_key="upload"))
            self.interrupted("delete_evidence", lambda: self.service.delete_evidence(
                self.author, submission_id=sid, asset_id=image["assetId"], expected_version=2,
                idempotency_key="delete"), after_file=True)
        current = self.service.get_submission(self.author, sid)
        self.assertEqual(current["version"], 3)
        self.assertEqual(current["evidenceAssets"], [])
        self.assertEqual(self.counts(), (3, 0, 3))

    def test_pending_export_request_must_match_before_sync(self):
        approved = self.review(self.submit(self.create()))
        request = dict(submission_id=approved["id"], expected_version=approved["version"], idempotency_key="export")
        self.interrupt_before_receipt(lambda: self.service.export_submission(self.reviewer, **request))
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET idempotency_key='other'")
        self.assert_recovery_frozen()
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET idempotency_key='export'")
        self.restart()
        result = self.service.export_submission(self.reviewer, **request)
        self.assertEqual(result["ledgerSnapshot"]["exportCount"], 1)
        self.assertEqual(self.counts(), (4, 0, 4))
        self.assertTrue(self.verify()["ok"])

    def approved_export_request(self):
        approved = self.review(self.submit(self.create()))
        return dict(submission_id=approved["id"], expected_version=approved["version"], idempotency_key="export")

    def pause_export(self, hook):
        request = self.approved_export_request()
        with patch.object(self.service, hook, side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.service.export_submission(self.reviewer, **request)
        with read_conn(self.config.db_path) as db:
            return request, db.execute("SELECT * FROM export_jobs").fetchone()

    def pending_export(self, *, after_file=False):
        request = self.approved_export_request()
        self.interrupt_before_receipt(lambda: self.service.export_submission(self.reviewer, **request),
                                      after_file=after_file)
        with read_conn(self.config.db_path) as db:
            job = db.execute("SELECT * FROM export_jobs").fetchone()
        return request, job

    def assert_export_unconfirmed(self, request):
        counts = self.counts()
        sid = request["submission_id"]
        for user in (self.author, self.reviewer):
            detail = self.service.get_submission(user, sid)
            self.assertEqual(detail["status"], "exporting_manual_pr")
            self.assertEqual(detail["version"], request["expected_version"])
            self.assertEqual(detail["reviewHistory"][-1]["action"], "approve_human")
            filters = dict(car_id=detail["targetCarId"], risk="low_risk_ready", page_size=1)
            for status in (None, "exporting_manual_pr", "exported_for_manual_pr"):
                page = self.service.list_submissions(user, status=status, **filters)
                expected = [] if status == "exported_for_manual_pr" else [sid]
                self.assertEqual(page["total"], len(expected))
                self.assertEqual([item["id"] for item in page["items"]], expected)
                if expected:
                    summary = page["items"][0]
                    self.assertEqual(summary, {key: detail[key] for key in summary})
        # Audit queries still expose the actual stored event, even before its anchor catches up.
        history = self.service.get_audit_history(self.reviewer, submission_id=sid)
        self.assertEqual(history["events"][-1]["action"], "exported_for_manual_pr")
        self.assertEqual(self.counts(), counts)

    def test_only_confirmed_exports_appear_in_completed_queue(self):
        other = "synth-unverified-suv-2026"
        self.cars[other]["keywords"].append("合成修订")
        approved = self.review(self.submit(self.create(car_id=other)))
        first = self.service.export_submission(self.reviewer, submission_id=approved["id"],
                                               expected_version=approved["version"], idempotency_key="first")
        request = self.approved_export_request()
        self.interrupt_before_receipt(lambda: self.service.export_submission(self.reviewer, **request))
        self.assert_export_unconfirmed(request)
        completed = self.service.list_submissions(self.reviewer, status="exported_for_manual_pr", page_size=1)
        self.assertEqual(completed["total"], 1)
        self.assertEqual(completed["items"][0]["id"], approved["id"])
        self.assertEqual(self.service.get_submission(self.author, approved["id"]), first["submission"])
        # Older completed exports may predate job tracking. Do not mask them
        # merely because a different submission has an unresolved receipt.
        with write_tx(self.config.db_path) as db:
            db.execute("DELETE FROM export_jobs WHERE submission_id=? AND state='completed'", (approved["id"],))
        self.assertEqual(self.service.get_submission(self.author, approved["id"]), first["submission"])
        self.restart()
        replay = self.service.export_submission(self.reviewer, **request)
        self.assertEqual(self.service.get_submission(self.author, request["submission_id"]), replay["submission"])
        self.assertEqual(replay["submission"]["version"], request["expected_version"] + 1)
        self.assertEqual(replay["ledgerSnapshot"]["exportCount"], 2)
        self.assertEqual(self.service.list_submissions(self.reviewer, status="exported_for_manual_pr")["total"], 2)
        self.assertEqual(self.service.list_submissions(self.reviewer, status="exporting_manual_pr")["total"], 0)
        self.assertEqual(self.counts(), (8, 0, 8))

    def test_partial_recovery_records_cannot_report_a_completed_export(self):
        request, job = self.pending_export()
        # Test each surviving indication independently in this synthetic runtime.
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET state='completed' WHERE job_id=?", (job["job_id"],))
        self.assert_export_unconfirmed(request)
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET state='published' WHERE job_id=?", (job["job_id"],))
            db.execute("DELETE FROM pending_anchor_syncs WHERE action='export_submission'")
        self.assert_export_unconfirmed(request)

    def test_export_recovery_checks_both_summaries_and_approved_submission_before_sync(self):
        request, job = self.pending_export()
        summary = json.loads(job["manual_pr_summary_json"])
        with read_conn(self.config.db_path) as db:
            submission = db.execute("SELECT * FROM submissions").fetchone()
        for table, column, value in (
            ("export_jobs", "manual_pr_summary_json", "{"),
            ("export_jobs", "manual_pr_summary_json", "{}"),
            ("export_jobs", "manual_pr_summary_json", json.dumps(dict(summary, syntheticDemoOnly=1))),
            ("export_jobs", "manual_pr_summary_json", '{"schemaVersion":2,' + job["manual_pr_summary_json"][1:]),
            ("submissions", "version", submission["version"] + 1),
            ("submissions", "status", "exporting_manual_pr"),
            ("submissions", "human_approved_by", "reviewer_b"),
            ("submissions", "author_id", self.reviewer.user_id),
            ("submissions", "participant_user_ids_json", json.dumps([self.author.user_id, self.reviewer.user_id])),
            ("submissions", "participant_user_ids_json", "{}"),
            ("export_jobs", "expected_manifest_sha256", "摘要损坏"),
            ("submissions", "human_approved_at", None),
            ("submissions", "export_bundle_name", "other"),
            ("submissions", "frozen_candidate_raw_sha256", "a" * 64),
            ("submissions", "target_car_id", "other"),
        ):
            with self.subTest(table=table, column=column, value=value):
                original = job if table == "export_jobs" else submission
                with write_tx(self.config.db_path) as db:
                    db.execute(f"UPDATE {table} SET {column}=?", (value,))
                self.assert_recovery_frozen("EXPORT_RECOVERY_CONFLICT")
                with write_tx(self.config.db_path) as db:
                    db.execute(f"UPDATE {table} SET {column}=?", (original[column],))
        self.restart()
        result = self.service.export_submission(self.reviewer, **request)
        self.assertEqual(result["manualPrSummary"], summary)
        self.assertEqual(result["submission"]["version"], request["expected_version"] + 1)
        self.assertEqual(self.counts(), (4, 0, 4))
        self.assertTrue(self.verify()["ok"])

    def test_unavailable_export_bundle_freezes_before_anchor_and_retry(self):
        request, job = self.pending_export()
        directory = Path(job["final_path"])
        offline = directory.rename(directory.with_name("offline"))
        self.assert_recovery_frozen("UNSAFE_PATH")
        self.assert_export_unconfirmed(request)
        # Even a valid bundle in a different directory cannot confirm this job.
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET final_path=?", (str(offline),))
        self.assert_recovery_frozen("EXPORT_RECOVERY_CONFLICT")
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET final_path=?", (str(directory),))
        offline.rename(directory)
        summary = directory / "MANUAL_PR_SUMMARY.json"
        original = summary.read_bytes()
        summary.write_bytes(b"{}")
        self.assert_recovery_frozen("EXPORT_RECOVERY_CONFLICT")
        summary.write_bytes(original)
        self.restart()
        self.assertEqual(self.service.export_submission(self.reviewer, **request)["exportPath"], str(directory))
        self.assertEqual(self.counts(), (4, 0, 4))

    def test_legacy_export_resumes_after_anchor_write_without_recording_a_second_receipt(self):
        def legacy(*args, **kwargs):
            if kwargs["action"] == "exported_for_manual_pr":
                kwargs.pop("replay_request")
            return audit.append_review_event_in_tx(*args, **kwargs)

        with patch("workbench_server.service.append_review_event_in_tx", side_effect=legacy):
            request, job = self.pending_export(after_file=True)
        self.assert_export_unconfirmed(request)
        anchor = self.config.anchor_path.read_bytes()
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET manual_pr_summary_json='{'")
        self.assert_recovery_frozen("EXPORT_RECOVERY_CONFLICT")
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET manual_pr_summary_json=?", (job["manual_pr_summary_json"],))
        with patch.object(WorkbenchService, "_sync_anchor_under_lock") as sync:
            self.restart()
            sync.assert_not_called()
        first = self.service.export_submission(self.reviewer, **request)
        self.assertEqual(first, self.service.export_submission(self.reviewer, **request))
        self.assertEqual(first["ledgerSnapshot"]["exportCount"], 1)
        self.assertEqual(self.config.anchor_path.read_bytes(), anchor)
        self.assertEqual(self.counts(), (4, 0, 4))

    def test_new_export_requires_intact_history_before_reserving(self):
        request = self.approved_export_request()
        ledger = self.config.ledger_path.read_bytes()
        anchor = self.config.anchor_path
        offline = anchor.rename(anchor.with_suffix(".offline"))
        with self.assertRaises(WorkbenchError) as err:
            self.service.export_submission(self.reviewer, **request)
        self.assertEqual(err.exception.code, "AUDIT_ANCHOR_FROZEN")
        self.assertFalse(anchor.exists())
        offline.rename(anchor)
        stored_hash = audit._stored_event_hash
        with patch.object(audit, "_stored_event_hash",
                          side_effect=lambda row: "0" * 64 if row["seq"] == 1 else stored_hash(row)):
            with self.assertRaises(WorkbenchError) as err:
                self.service.export_submission(self.reviewer, **request)
            self.assertEqual(err.exception.code, "AUDIT_ANCHOR_FROZEN")
        self.assertEqual(self.config.ledger_path.read_bytes(), ledger)
        self.assertEqual(list(self.config.export_dir.iterdir()), [])
        self.assertEqual(self.counts(), (3, 0, 3))
        with read_conn(self.config.db_path) as db:
            self.assertIsNone(db.execute("SELECT * FROM export_jobs").fetchone())
            self.assertEqual(db.execute("SELECT status FROM submissions").fetchone()[0],
                             "human_approved_low_risk_ready")
        self.assertEqual(self.service.export_submission(self.reviewer, **request)["ledgerSnapshot"]["exportCount"], 1)

    def test_recovery_requires_anchor_before_publishing_committed_job(self):
        request, job = self.pause_export("_test_hook_before_export_publish")
        ledger = self.config.ledger_path.read_bytes()
        anchor = self.config.anchor_path
        offline = anchor.rename(anchor.with_suffix(".offline"))
        self.restart()
        with self.assertRaises(WorkbenchError) as err:
            self.service.export_submission(self.reviewer, **request)
        self.assertEqual(err.exception.code, "AUDIT_ANCHOR_FROZEN")
        self.assertEqual(self.config.ledger_path.read_bytes(), ledger)
        self.assertEqual(self.counts(), (3, 0, 3))
        self.assertFalse(anchor.exists())
        self.assertTrue(Path(job["staging_path"]).is_dir())
        self.assertFalse(Path(job["final_path"]).exists())
        with read_conn(self.config.db_path) as db:
            self.assertEqual(db.execute("SELECT state FROM export_jobs").fetchone()[0], "ledger_committed")
        offline.rename(anchor)
        self.restart()
        self.assertEqual(self.service.export_submission(self.reviewer, **request)["ledgerSnapshot"]["exportCount"], 1)
        self.assertEqual(self.counts(), (4, 0, 4))

    def test_staged_recovery_checks_files_and_approval_before_charging_ledger(self):
        request, job = self.pause_export("_test_hook_before_export_ledger_write")
        ledger = self.config.ledger_path.read_bytes()
        anchor = self.config.anchor_path.read_bytes()
        stage = Path(job["staging_path"])
        with read_conn(self.config.db_path) as db:
            mirror = tuple(db.execute("SELECT * FROM release_ledger_mirror").fetchone())
        for fault in ("summary", "catalog", "approval", "missing_anchor"):
            with self.subTest(fault=fault):
                if fault == "approval":
                    with write_tx(self.config.db_path) as db:
                        db.execute("UPDATE submissions SET human_approved_by='reviewer_b'")
                else:
                    file = {"summary": stage / "MANUAL_PR_SUMMARY.json", "catalog": stage / "src/data/cars.json",
                            "missing_anchor": self.config.anchor_path}[fault]
                    offline = file.rename(file.with_suffix(".offline"))
                self.restart()
                with self.assertRaises(WorkbenchError):
                    self.service.export_submission(self.reviewer, **request)
                self.assertEqual(self.config.ledger_path.read_bytes(), ledger)
                self.assertEqual(self.counts(), (3, 0, 3))
                self.assertFalse(Path(job["final_path"]).exists())
                with read_conn(self.config.db_path) as db:
                    self.assertEqual(db.execute("SELECT state FROM export_jobs").fetchone()[0], "staged")
                    self.assertEqual(tuple(db.execute("SELECT * FROM release_ledger_mirror").fetchone()), mirror)
                if fault == "approval":
                    with write_tx(self.config.db_path) as db:
                        db.execute("UPDATE submissions SET human_approved_by=?", (self.reviewer.user_id,))
                else:
                    offline.rename(file)
                self.assertEqual(self.config.anchor_path.read_bytes(), anchor)
        self.restart()
        result = self.service.export_submission(self.reviewer, **request)
        self.assertEqual(result["ledgerSnapshot"]["exportCount"], 1)
        self.assertEqual(self.counts(), (4, 0, 4))
        self.assertTrue(self.verify()["ok"])

    def test_recovery_rejects_an_inconsistent_job_before_charging_or_publishing(self):
        request, job = self.pause_export("_test_hook_before_export_ledger_write")
        ledger = self.config.ledger_path.read_bytes()
        for field, invalid in (("request_hash", "0" * 64), ("idempotency_key", " "),
                               ("actor_id", self.author.user_id), ("actor_id", ""), ("actor_id", "missing"),
                               ("actor_role", "contributor"), ("expected_manifest_sha256", "摘要损坏"),
                               ("audit_event_seq", 99), ("expected_version", "bad")):
            with self.subTest(field=field):
                with write_tx(self.config.db_path) as db:
                    db.execute(f"UPDATE export_jobs SET {field}=?", (invalid,))
                self.restart()
                with self.assertRaises(WorkbenchError) as err:
                    self.service.export_submission(self.reviewer, **request)
                self.assertEqual(err.exception.code, "EXPORT_RECOVERY_CONFLICT")
                self.assertEqual(self.config.ledger_path.read_bytes(), ledger)
                self.assertEqual(self.counts(), (3, 0, 3))
                self.assertTrue(Path(job["staging_path"]).is_dir())
                self.assertFalse(Path(job["final_path"]).exists())
                with write_tx(self.config.db_path) as db:
                    db.execute(f"UPDATE export_jobs SET {field}=?", (job[field],))
        self.restart()
        result = self.service.export_submission(self.reviewer, **request)
        self.assertEqual(result["ledgerSnapshot"]["exportCount"], 1)
        self.assertEqual(self.counts(), (4, 0, 4))

    def test_recovery_checks_reviewed_files_even_if_the_job_manifest_matches(self):
        draft = self.create()
        receipt = self.service.upload_evidence(
            self.author, submission_id=draft["id"], raw_bytes=make_webp_bytes(), caption="合成附件",
            category="spec-sheet", bound_field_path="price.note", expected_version=1, idempotency_key="upload")
        approved = self.review(self.submit(dict(draft, version=receipt["submissionVersion"])))
        request = dict(submission_id=approved["id"], expected_version=approved["version"], idempotency_key="export")
        with patch.object(self.service, "_test_hook_before_export_ledger_write", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.service.export_submission(self.reviewer, **request)
        with read_conn(self.config.db_path) as db:
            job = db.execute("SELECT * FROM export_jobs").fetchone()
        stage = Path(job["staging_path"])
        image, = stage.rglob("*.webp")
        catalog = stage / "src/data/cars.json"
        ledger = self.config.ledger_path.read_bytes()
        for file in (catalog, image, stage / "unexpected.txt"):
            with self.subTest(path=file.name):
                original = file.read_bytes() if file.exists() else None
                file.write_bytes(b"{}")
                with write_tx(self.config.db_path) as db:
                    db.execute("UPDATE export_jobs SET expected_manifest_sha256=?",
                               (compute_bundle_dir_manifest_sha256(stage),))
                self.restart()
                with self.assertRaises(WorkbenchError) as err:
                    self.service.reconcile_incomplete_exports()
                self.assertEqual(err.exception.code, "EXPORT_RECOVERY_CONFLICT")
                self.assertEqual(self.config.ledger_path.read_bytes(), ledger)
                self.assertFalse(Path(job["final_path"]).exists())
                self.assertEqual(self.counts(), (4, 0, 4))
                if original is None:
                    file.unlink()
                else:
                    file.write_bytes(original)
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET expected_manifest_sha256=?", (job["expected_manifest_sha256"],))
        self.restart()
        result = self.service.export_submission(self.reviewer, **request)
        self.assertEqual(result["ledgerSnapshot"]["exportCount"], 1)
        self.assertEqual(self.counts(), (5, 0, 5))
        self.assertTrue(self.verify()["ok"])

    def test_interrupted_draft_receipt_precedes_interrupted_export_on_restart(self):
        request, job = self.pause_export("_test_hook_before_export_publish")
        self.interrupt_before_receipt(lambda: self.create("other"), after_file=True)
        self.restart()
        self.assertTrue(self.verify()["ok"])
        self.assertEqual(self.counts(), (5, 0, 5))
        self.assertEqual(self.create("other")["status"], "draft")
        result = self.service.export_submission(self.reviewer, **request)
        self.assertEqual(result["exportPath"], job["final_path"])
        self.assertEqual(result["ledgerSnapshot"]["exportCount"], 1)
        self.assertEqual(self.counts(), (5, 0, 5))

    def test_export_summary_mismatch_keeps_staged_bundle_unpublished(self):
        request, job = self.pause_export("_test_hook_before_export_publish")
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET manual_pr_summary_json='{}'")
        self.restart()
        with self.assertRaises(WorkbenchError) as err:
            self.service.export_submission(self.reviewer, **request)
        self.assertEqual(err.exception.code, "EXPORT_RECOVERY_CONFLICT")
        self.assertTrue(Path(job["staging_path"]).is_dir())
        self.assertFalse(Path(job["final_path"]).exists())
        self.assertEqual(self.counts(), (3, 0, 3))
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE export_jobs SET manual_pr_summary_json=?", (job["manual_pr_summary_json"],))
        self.restart()
        self.assertEqual(self.service.export_submission(self.reviewer, **request)["ledgerSnapshot"]["exportCount"], 1)
        self.assertEqual(self.counts(), (4, 0, 4))

    def lead_body(self):
        cid = "synth-unverified-suv-2026"
        return dict(baseCommit=self.base, carId=cid, versionId=cid, agency="C-IASI", kind="historical",
                    note="合成线索", reportUrl="https://www.ciasi.org.cn/products/show-990001.html")

    def test_lead_and_receipt(self):
        body = self.lead_body()
        lead = self.interrupted("report_lead_created",
                                lambda: self.service.save_report_lead(self.author, body, "lead"))
        receipt = self.interrupted("report_lead_received", lambda: self.service.save_report_lead(
            self.reviewer, {}, "receive", receive_id=lead["id"],
        ), wrong_result=lambda _: lead)
        self.assertEqual(receipt["status"], "received")

    def test_missing_lead_cannot_get_a_success_receipt(self):
        self.interrupt_before_receipt(lambda: self.service.save_report_lead(self.author, self.lead_body(), "lead"))
        with write_tx(self.config.db_path) as db:
            db.execute("DELETE FROM report_lead_versions")
            db.execute("DELETE FROM report_leads")
        self.assert_recovery_frozen()

    def test_lead_and_receipt_must_match_their_committed_target(self):
        body = dict(self.lead_body(), mappingRevision=0)
        self.interrupt_before_receipt(lambda: self.service.save_report_lead(self.author, body, "lead"))
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE report_lead_versions SET mapping_revision=1")
        self.assert_recovery_frozen()
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE report_lead_versions SET mapping_revision=0")
        self.restart()
        lead = self.service.save_report_lead(self.author, body, "lead")
        self.interrupt_before_receipt(lambda: self.service.save_report_lead(
            self.reviewer, {}, "receive", receive_id=lead["id"]), after_file=True)
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE report_leads SET received_by='reviewer_b'")
        self.assert_recovery_frozen()
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE report_leads SET received_by=?", (self.reviewer.user_id,))
        self.restart()
        self.assertEqual(self.counts(), (2, 0, 2))
        self.assertTrue(self.verify()["ok"])

    def test_missing_or_changed_upload_cannot_get_a_success_receipt(self):
        draft = self.create()
        raw = make_webp_bytes()

        def send():
            return self.service.upload_evidence(
                self.author, submission_id=draft["id"], raw_bytes=raw, caption="合成图",
                category="spec-sheet", expected_version=1, idempotency_key="upload")

        self.interrupt_before_receipt(send)
        staged, = self.config.staging_dir.glob("*.webp")
        original = staged.read_bytes()
        parked = staged.rename(staged.with_suffix(".offline"))
        self.assert_recovery_frozen()
        self.assertFalse(staged.exists())
        self.assertEqual(parked.read_bytes(), original)
        parked.rename(staged)
        changed = original[:-1] + bytes([original[-1] ^ 1])
        staged.write_bytes(changed)
        self.assert_recovery_frozen()
        self.assertEqual(staged.read_bytes(), changed)
        staged.write_bytes(original)
        self.restart()
        image = send()
        self.assertEqual(self.service.get_evidence_preview_bytes(self.author, image["assetId"])[0], original)
        self.assertEqual(self.counts(), (2, 0, 2))
        self.assertTrue(self.verify()["ok"])

    def test_anchor_lock_rejects_nested_acquisition_and_releases_cleanly(self):
        path = self.config.anchor_lock_path

        def try_lock():
            with audit.acquire_file_lock(path, timeout_seconds=0):
                return True

        with ThreadPoolExecutor(max_workers=1) as pool:
            with audit.acquire_file_lock(path):
                for attempt in (try_lock, lambda: pool.submit(try_lock).result(timeout=5)):
                    with self.assertRaises(WorkbenchError) as timeout:
                        attempt()
                    self.assertEqual(timeout.exception.code, "LOCK_TIMEOUT")
            self.assertTrue(pool.submit(try_lock).result(timeout=5))
            self.assertTrue(try_lock())

    def test_upload_retry_while_first_caller_commits_then_loses_anchor(self):
        draft = self.create()
        raw = make_webp_bytes()
        before_commit, retry_started = Event(), Event()
        check = self.service._check_idempotency

        def send():
            return self.service.upload_evidence(
                self.author, submission_id=draft["id"], raw_bytes=raw, caption="合成图",
                category="spec-sheet", expected_version=1, idempotency_key="upload")

        def pause_before_commit():
            before_commit.set()
            self.assertTrue(retry_started.wait(10))

        def start_retry(*args, **kwargs):
            retry_started.set()
            return audit.acquire_file_lock(*args, **kwargs)

        def read_after_commit(*args, **kwargs):
            # If the retry reads without first locking, make it see the just-committed
            # version before the receipt exists. A valid retry must recover that receipt.
            retry_started.set()
            self.assertIsInstance(first.exception(timeout=10), OSError)
            return check(*args, **kwargs)

        with ThreadPoolExecutor(max_workers=1) as pool, \
                patch.object(self.service, "_test_hook_before_upload_commit", side_effect=pause_before_commit), \
                patch.object(self.service, "_test_hook_before_upload_anchor_sync", side_effect=OSError("interrupted")):
            first = pool.submit(send)
            self.assertTrue(before_commit.wait(10))
            with patch("workbench_server.service.acquire_file_lock", side_effect=start_retry), \
                    patch.object(self.service, "_check_idempotency", side_effect=read_after_commit):
                reply = send()
        self.assertEqual(reply, send())
        self.assertEqual(self.counts(), (2, 0, 2))
        self.assertEqual(len(list(self.config.staging_dir.glob("*.webp"))), 1)
        self.assertTrue(self.verify()["ok"])

    def test_audit_reader_waits_for_committed_writer_to_sync_anchor(self):
        committed, reader_started = Event(), Event()
        sync = self.service._sync_anchor_under_lock

        def pause_at_anchor(*args):
            committed.set()
            self.assertTrue(reader_started.wait(10))
            return sync(*args)

        def start_read(path):
            self.assertEqual(path, self.config.anchor_lock_path)
            reader_started.set()
            return audit.acquire_file_lock(path)

        with ThreadPoolExecutor(max_workers=1) as pool, \
                patch.object(self.service, "_sync_anchor_under_lock", side_effect=pause_at_anchor):
            writer = pool.submit(self.create)
            try:
                self.assertTrue(committed.wait(10))
                self.assertEqual(self.counts(), (1, 1, 0))
                with patch("workbench_server.service.acquire_file_lock", side_effect=start_read):
                    history = self.service.get_audit_history(self.reviewer)
            finally:
                reader_started.set()
            writer.result(timeout=10)
        self.assertEqual(len(history["events"]), 1)
        self.assertTrue(history["chainVerification"]["ok"], history["chainVerification"]["errors"])
        self.assertEqual(history["chainVerification"]["eventCount"], 1)
        self.assertEqual(self.counts(), (1, 0, 1))

    def test_audit_read_does_not_repair_a_persistently_pending_anchor(self):
        self.interrupt_before_receipt(self.create)
        before = self.config.anchor_path.read_bytes()
        history = self.service.get_audit_history(self.reviewer)
        self.assertFalse(history["chainVerification"]["ok"])
        self.assertEqual(len(history["events"]), 1)
        self.assertEqual(self.config.anchor_path.read_bytes(), before)
        self.assertEqual(self.counts(), (1, 1, 0))

    def test_recovery_rechecks_history_before_advancing_the_anchor(self):
        self.create("first")
        self.create("second")
        self.interrupt_before_receipt(lambda: self.create("third"))
        stored_hash = audit._stored_event_hash

        def inconsistent_early_event(row):
            return "0" * 64 if row["seq"] == 1 else stored_hash(row)

        with patch.object(audit, "_stored_event_hash", side_effect=inconsistent_early_event):
            self.assert_recovery_frozen()
        self.restart()
        self.assertEqual(self.counts(), (3, 0, 3))
        self.assertTrue(self.verify()["ok"])

    def test_version_request_and_package(self):
        proposal = dict(kind="initial", versionId=None, seriesId=self.car_id, seriesName="合成轿车",
                        power="EREV", modelYear=2025, generation=1, trim="标准版",
                        sourceUrl="https://www.example.com/manual", note="第 8 页")
        previous = None
        for action in ("create", "submit", "start", "approve"):
            body = dict(action=action, carId=self.car_id, baseCommit=self.base, mappingRevision=0,
                        expectedRevision=previous["revision"] if previous else 0)
            if previous:
                body["id"] = previous["id"]
            if action in ("create", "submit"):
                body.update(proposal=proposal, device="mobile")
                actor = self.author
            else:
                actor = self.reviewer
                if action == "approve":
                    body["reason"] = "合成复核"
            previous = self.interrupted("version_request", lambda: self.service.change_version(actor, body, action),
                                        wrong_result=lambda r: dict(r, state="obsolete"))
        row = self.service.list_base_catalog(self.author)["versionMappings"][self.car_id][0]
        scope = dict(baseCommit=self.base, submissionId=None, versionId=row["versionId"],
                     carId=self.car_id, mappingRevision=1)
        package = self.interrupted("version_package",
                                   lambda: self.service.version_exchange(self.reviewer, "package", scope, "package"),
                                   wrong_result=lambda r: dict(r, contents="{}"))
        self.assertEqual(json.loads(package["contents"])["mapping"]["versionId"], row["versionId"])

    def test_disabled_switch_recovers_but_stays_disabled(self):
        self.interrupted("kill_switch_updated", lambda: self.service.set_enabled(self.reviewer, False, "合成暂停"))
        self.assertFalse(self.service.is_enabled())
        with self.assertRaises(WorkbenchError) as err:
            self.create()
        self.assertEqual(err.exception.code, "WORKBENCH_DISABLED")

    def test_pending_shutdown_needs_its_original_switch_value(self):
        self.interrupt_before_receipt(lambda: self.service.set_enabled(self.reviewer, False, "合成暂停"))
        with write_tx(self.config.db_path) as db:
            original = db.execute("SELECT * FROM workbench_settings WHERE key='WORKBENCH_ENABLED'").fetchone()
            db.execute("UPDATE workbench_settings SET value='true' WHERE key='WORKBENCH_ENABLED'")
        self.assert_recovery_frozen()
        self.assertFalse(self.service.is_enabled())
        with write_tx(self.config.db_path) as db:
            db.execute("DELETE FROM workbench_settings WHERE key='WORKBENCH_ENABLED'")
        self.assert_recovery_frozen()
        self.assertFalse(self.service.is_enabled())
        with write_tx(self.config.db_path) as db:
            db.execute("INSERT INTO workbench_settings VALUES (?,?,?)", tuple(original))
        self.restart()
        self.assertEqual(self.counts(), (1, 0, 0))
        self.assertFalse(self.service.is_enabled())
        self.interrupted("kill_switch_updated", lambda: self.service.set_enabled(self.reviewer, True, "合成恢复"),
                         after_file=True)
        self.assertTrue(self.service.is_enabled())

    def test_existing_runtime_never_backfills_missing_switch_from_startup_default(self):
        self.service.set_enabled(self.reviewer, False, "合成暂停")
        with write_tx(self.config.db_path) as db:
            db.execute("DELETE FROM workbench_settings WHERE key='WORKBENCH_ENABLED'")
        self.restart()
        self.assertFalse(self.service.is_enabled())
        with self.assertRaises(WorkbenchError) as err:
            self.create()
        self.assertEqual(err.exception.code, "WORKBENCH_DISABLED")
        with read_conn(self.config.db_path) as db:
            self.assertIsNone(db.execute("SELECT * FROM workbench_settings WHERE key='WORKBENCH_ENABLED'").fetchone())

    def test_blocked_export_stays_blocked_without_success_receipt(self):
        cid = "synth-verified-sedan-2026"
        self.cars[cid]["price"]["note"] = "合成修订"
        item = self.review(self.submit(self.create(car_id=cid)))
        self.assertEqual(item["status"], "human_approved_blocked_policy_redline")
        self.interrupted("export_blocked_high_risk", lambda: self.service.export_submission(
            self.reviewer, submission_id=item["id"], expected_version=item["version"], idempotency_key="blocked",
        ))
        with read_conn(self.config.db_path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM export_jobs").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT status FROM submissions").fetchone()[0], item["status"])

    def test_stale_review_cannot_grant_approval_on_restart(self):
        sent = self.submit(self.create())
        with patch.object(self.service, "_verify_frozen_snapshot_no_drift", return_value=(False, "drift", None, None)):
            self.interrupted("stale_conflict_detected", lambda: self.review(sent))
        current = self.service.get_submission(self.author, sent["id"])
        self.assertEqual(current["status"], "stale_conflict")
        self.assertIsNone(current["humanApprovedBy"])
        asset = self.service.upload_evidence(
            self.author, submission_id=sent["id"], expected_version=current["version"], raw_bytes=make_webp_bytes(),
            caption="合成图", category="spec-sheet", idempotency_key="stale-upload",
        )
        changed = self.service.get_submission(self.author, sent["id"])
        self.assertEqual(changed["status"], "stale_conflict")
        self.assertEqual(changed["lastReviewReason"], current["lastReviewReason"])
        self.assertIsNone(changed["frozenCandidateJsonSha256"])
        with self.assertRaises(WorkbenchError) as blocked:
            self.service.submit_submission(self.author, submission_id=sent["id"],
                expected_version=asset["submissionVersion"], idempotency_key="stale-submit")
        self.assertEqual(blocked.exception.code, "INVALID_STATE")
        edited = self.service.update_draft(self.author, submission_id=sent["id"],
            expected_version=asset["submissionVersion"], title="复核后保存", idempotency_key="stale-edit")
        self.assertEqual(edited["status"], "draft")
        self.assertIsNone(edited["lastReviewReason"])
        self.assertTrue(self.verify()["ok"])

    def test_same_process_retry_finishes_previous_write_and_keeps_payload_binding(self):
        with patch.object(self.service, "_sync_anchor_under_lock", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.create()
        self.cars[self.car_id]["keywords"].append("不同的内容")
        with self.assertRaises(WorkbenchError) as err:
            self.create()
        self.assertEqual(err.exception.code, "IDEMPOTENCY_CONFLICT")
        self.cars[self.car_id]["keywords"].pop()
        self.assertEqual(self.create()["version"], 1)
        self.assertEqual(self.counts(), (1, 0, 1))
        self.assertTrue(self.verify()["ok"])

    def test_record_failure_rolls_back_draft_and_audit(self):
        with patch.object(self.service, "_record_pending_anchor_in_tx", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.create()
        with read_conn(self.config.db_path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM submissions").fetchone()[0], 0)
        self.assertEqual(self.counts(), (0, 0, 0))
        self.assertTrue(self.verify()["ok"])

    def test_unrelated_or_malformed_receipt_stays_frozen(self):
        previous = self.create("completed")
        self.interrupt_before_receipt(self.create)
        with read_conn(self.config.db_path) as db:
            row = db.execute("SELECT * FROM pending_anchor_syncs").fetchone()
        detail = json.loads(row["idempotency_response_json"])
        for field, altered in (
            ("action", "update_draft"), ("idempotency_target_id", "other"), ("idempotency_user_id", "contrib_b"),
            ("idempotency_status_code", 200), ("idempotency_key", "completed"), ("idempotency_response_json", "{"),
            ("idempotency_key", " "), ("idempotency_request_hash", "incomplete"),
            ("idempotency_key", "unused-but-valid"), ("idempotency_request_hash", "a" * 64),
            ("idempotency_response_json", "{}"), ("idempotency_response_json", json.dumps(previous)),
            ("idempotency_response_json", json.dumps(dict(detail, version=True))),
            ("idempotency_response_json", json.dumps(dict(detail, status="submitted"))),
            ("idempotency_response_json", json.dumps(dict(detail, carPayload={}))),
        ):
            with self.subTest(field=field):
                with write_tx(self.config.db_path) as db:
                    db.execute(f"UPDATE pending_anchor_syncs SET {field}=?", (altered,))
                self.assert_recovery_frozen()
                with write_tx(self.config.db_path) as db:
                    db.execute(f"UPDATE pending_anchor_syncs SET {field}=?", (row[field],))
        self.restart()
        self.assertEqual(self.create(), detail)
        self.assertEqual(self.counts(), (2, 0, 2))
        self.assertTrue(self.verify()["ok"])

    def test_invalid_anchor_fields_stop_both_verifiers_and_the_first_write(self):
        path = self.config.anchor_path
        genesis = json.loads(path.read_bytes())
        for patch_fields in ({"latestSeq": False}, {"eventCount": 0.0}, {"schemaVersion": True},
                             {"latestSeq": []}, {"anchorMac": "合成异常"}):
            with self.subTest(fields=patch_fields):
                record = {**genesis, **patch_fields}
                if "anchorMac" not in patch_fields:
                    del record["anchorMac"]
                    record["anchorMac"] = audit._sign_anchor(record, self.service.hmac_secret)
                path.chmod(stat.S_IWRITE | stat.S_IREAD)
                path.write_text(json.dumps(record), encoding="utf-8")
                self.assertFalse(audit.read_and_verify_anchor(path, self.service.hmac_secret)[0])
                self.assertFalse(self.verify()["ok"])
                with self.assertRaises(WorkbenchError) as err:
                    self.create()
                self.assertEqual(err.exception.code, "AUDIT_ANCHOR_FROZEN")
                self.assertEqual(self.counts(), (0, 0, 0))

    def test_invalid_revision_or_nonfinite_input_never_enters_history(self):
        car = build_new_unverified_car_payload()
        for revision in (False, 0.0):
            with self.assertRaises(WorkbenchError) as err:
                self.service.create_submission(
                    self.author, kind="new_car", target_car_id=car["id"], title="合成新车",
                    summary_note="", car_payload=car, mapping_revision=revision, idempotency_key="new",
                )
            self.assertEqual(err.exception.status_code, 400)
        self.cars[self.car_id]["price"]["msrpMin"] = float("nan")
        with self.assertRaises(WorkbenchError) as err:
            self.create()
        self.assertEqual(err.exception.code, "INVALID_JSON")
        self.assertEqual(self.counts(), (0, 0, 0))
