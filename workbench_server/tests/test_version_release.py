"""Owner-only rehearsal in disposable synthetic workbench runtimes."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from workbench_server import version_release as trial
from workbench_server.audit import verify_audit_chain
from workbench_server.db import read_conn, write_tx
from workbench_server.errors import WorkbenchError
from workbench_server.service import WorkbenchService
from workbench_server.tests import test_versions as tests


class ReleaseControls(unittest.TestCase):
    tearDown = tests.VersionWorkflow.tearDown
    _client = tests.VersionWorkflow._client
    catalog = tests.VersionWorkflow.catalog
    change = tests.VersionWorkflow.change
    approve = tests.VersionWorkflow.approve
    car = tests.VersionWorkflow.car
    path = tests.VersionWorkflow.path

    def setUp(self):
        tests.VersionWorkflow.setUp(self)
        self.proposal["sourceUrl"] = "https://www.miit.gov.cn/synthetic"
        self.owner = self.admin.session_cookie

    def freeze(self):
        self.mapping = self.approve()[0]
        self.request = "vr_" + self.mapping["versionId"][2:]
        self.frozen = trial.rehearse(self.service, self.owner, "freeze", self.request)
        self.run_id = self.frozen["frozen"]["runId"]
        return self.frozen

    def proof(self, current, action):
        frozen = current["frozen"]
        result = {k: frozen[k] for k in ("runId", "baseCommit", "reviewSha256",
                                        "reviewEvidenceSha256", "proposedSha256")}
        result.update(simulated=True, state=action)
        if action == "confirmed":
            result["confirmed"] = True
        else:
            result["deliverySha256"] = current["deliverySha256"]
        if action in ("pr_checked", "main_checked"):
            result.update(passed=True, targetCommit=("1" if action == "pr_checked" else "2")*40)
            if action == "main_checked":
                result["prTargetCommit"] = current["pr_checked"]
        return result

    def send(self, action, proof=None):
        return trial.rehearse(self.service, self.owner, action, self.run_id, proof)

    def advance(self, current, action):
        return self.send(action, self.proof(current, action))

    def verify_log(self):
        audit = verify_audit_chain(self.config.db_path, self.config.anchor_path,
                                   hmac_secret=self.service.hmac_secret)
        self.assertTrue(audit["ok"], audit)
        with read_conn(self.config.db_path) as conn:
            return [r[0] for r in conn.execute(
                "SELECT to_status FROM review_events WHERE action=? ORDER BY seq", (trial._EVENT,))]

    def test_exact_review_and_two_delivery_events(self):
        first = self.freeze()
        self.assertFalse(first["releaseAuthorized"])
        replay = trial.rehearse(self.service, self.owner, "freeze", self.request)
        self.assertEqual(replay, dict(first, changed=False))
        with self.assertRaises(WorkbenchError):
            self.send("queued", {})
        wrong = (("simulated", 1), ("reviewEvidenceSha256", "1"*64), ("runId", "0"*32),
                 ("extra", True), ("proposedSha256", "2"*64))
        for action in ("confirmed", "queued", "pr_checked", "main_checked"):
            proof = self.proof(first, action)
            for key, value in wrong if action in ("confirmed", "queued") else ():
                with self.subTest(state=action, field=key), self.assertRaises(WorkbenchError):
                    self.send(action, dict(proof, **{key: value}))
            first = self.send(action, proof)
            self.assertTrue(first["changed"])
            self.assertFalse(first["releaseAuthorized"])
            self.assertEqual(self.send(action, proof), dict(first, changed=False))
        with self.assertRaises(WorkbenchError):
            self.send("main_checked", dict(proof, targetCommit="3"*40))
        with self.assertRaises(WorkbenchError):
            self.advance(first, "queued")
        with self.assertRaises(WorkbenchError):
            self.send("revoke")
        self.assertEqual(self.verify_log(), ["frozen", "confirmed", "queued", "pr_checked", "main_checked"])

    def test_failed_pr_receipt_permanently_stops_run(self):
        queued = self.advance(self.advance(self.freeze(), "confirmed"), "queued")
        good = self.proof(queued, "pr_checked")
        with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_STOPPED"):
            self.send("pr_checked", dict(good, passed=False))
        restarted = WorkbenchService(self.config)
        try:
            with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_CLOSED"):
                trial.rehearse(restarted, self.owner, "pr_checked", self.run_id, good)
        finally:
            restarted.close()
        self.assertEqual(self.verify_log(), ["frozen", "confirmed", "queued", "stopped"])

    def test_stale_main_receipt_stops_after_pr(self):
        queued = self.advance(self.advance(self.freeze(), "confirmed"), "queued")
        checked = self.advance(queued, "pr_checked")
        with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_STOPPED"):
            self.send("main_checked", dict(self.proof(checked, "main_checked"), prTargetCommit="3"*40))
        with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_CLOSED"):
            self.advance(checked, "main_checked")

    def test_concurrent_queue_and_revocation_survive_restart(self):
        confirmed = self.advance(self.freeze(), "confirmed")
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: self.advance(confirmed, "queued"), range(2)))
        self.assertEqual(sorted(r["changed"] for r in outcomes), [False, True])
        self.assertTrue(self.send("revoke")["changed"])
        self.assertFalse(self.send("revoke")["changed"])
        restarted = WorkbenchService(self.config)
        try:
            for action, key, proof in (("queued", self.run_id, self.proof(confirmed, "queued")),
                                       ("freeze", self.request, None),
                                       ("pr_checked", self.run_id, self.proof(confirmed, "pr_checked"))):
                with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_CLOSED"):
                    trial.rehearse(restarted, self.owner, action, key, proof)
        finally:
            restarted.close()
        self.assertEqual(self.verify_log(), ["frozen", "confirmed", "queued", "revoked"])

    def test_strict_confirmation_and_early_revocation(self):
        first = self.freeze()
        with self.assertRaises(WorkbenchError):
            self.send("confirmed", dict(self.proof(first, "confirmed"), confirmed=1))
        self.send("revoke")
        with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_CLOSED"):
            self.advance(first, "confirmed")

    def test_receipt_missing_required_fields(self):
        self.advance(self.advance(self.freeze(), "confirmed"), "queued")
        with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_STOPPED"):
            self.send("pr_checked", {})
        self.assertEqual(self.verify_log()[-1], "stopped")

    def test_owner_only_and_revoked_session(self):
        first = self.freeze()
        for client in (self.admin2, self.author):
            with self.assertRaises(WorkbenchError) as denied:
                trial.rehearse(self.service, client.session_cookie, "revoke", self.run_id)
            self.assertEqual(denied.exception.status_code, 403)
        self.service.auth.revoke_session(self.owner)
        with self.assertRaises(WorkbenchError):
            self.advance(first, "confirmed")
        self.assertEqual(self.verify_log(), ["frozen"])

    def test_local_approval_by_another_admin_is_insufficient(self):
        row = self.change("submit", self.change("create"))
        row = self.change("start", row, client=self.admin2)
        row = self.change("approve", row, client=self.admin2)
        with self.assertRaises(WorkbenchError):
            trial.rehearse(self.service, self.owner, "freeze", row["id"])
        self.assertEqual(self.verify_log(), [])

    def test_source_correction_does_not_hide_owner_edit(self):
        row = self.change("create", client=self.admin)
        row = self.change("submit", row, client=self.admin)
        row = self.change("start", row, client=self.admin2)
        original = self.change("approve", row, client=self.admin2)
        self.rev = 1
        self.proposal.update(kind="correction", versionId="v_" + original["id"][3:],
                             sourceUrl="https://www.miit.gov.cn/synthetic-update")
        row = self.change("submit", self.change("create"))
        row = self.change("approve", self.change("start", row))
        with self.assertRaisesRegex(WorkbenchError, "VERSION_REVIEW_CONFLICT"):
            trial.rehearse(self.service, self.owner, "freeze", row["id"])
        self.assertEqual(self.verify_log(), [])

    def test_audit_record_changed_before_freeze(self):
        vid = self.approve()[0]["versionId"]
        with write_tx(self.config.db_path) as conn:
            conn.execute("UPDATE version_requests SET reason='altered'")
        with self.assertRaisesRegex(WorkbenchError, "VERSION_REVIEW_DRIFT"):
            trial.rehearse(self.service, self.owner, "freeze", "vr_" + vid[2:])
        self.assertEqual(self.verify_log(), [])

    def test_changed_evidence_stops_even_after_restoration(self):
        first = self.freeze()
        with write_tx(self.config.db_path) as conn:
            previous = conn.execute("SELECT proposal FROM version_requests").fetchone()[0]
            conn.execute("UPDATE version_requests SET proposal=?", (previous + " ",))
        with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_STOPPED"):
            self.advance(first, "confirmed")
        with write_tx(self.config.db_path) as conn:
            conn.execute("UPDATE version_requests SET proposal=?", (previous,))
        with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_CLOSED"):
            self.advance(first, "confirmed")
        self.assertEqual(self.verify_log(), ["frozen", "stopped"])

    def test_newer_mapping_prevents_delivery(self):
        confirmed = self.advance(self.freeze(), "confirmed")
        self.proposal.update(kind="year", modelYear=2026)
        self.approve()
        with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_STOPPED"):
            self.advance(confirmed, "queued")
        self.assertEqual(self.verify_log(), ["frozen", "confirmed", "stopped"])

    def test_expiry_stays_closed_after_clock_rollback(self):
        first = self.freeze()
        expiry = datetime.strptime(first["frozen"]["expiresAt"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        with patch.object(trial, "_now", return_value=expiry), self.assertRaises(WorkbenchError):
            self.advance(first, "confirmed")
        with self.assertRaisesRegex(WorkbenchError, "VERSION_RUN_CLOSED"):
            self.advance(first, "confirmed")
        self.assertEqual(self.verify_log(), ["frozen", "stopped"])

    def test_anchor_interruption_cannot_duplicate_delivery(self):
        confirmed = self.advance(self.freeze(), "confirmed")
        with patch.object(self.service, "_sync_anchor_under_lock", side_effect=OSError("interruption")):
            with self.assertRaises(OSError):
                self.advance(confirmed, "queued")
        self.assertFalse(self.advance(confirmed, "queued")["changed"])
        self.assertEqual(self.verify_log(), ["frozen", "confirmed", "queued"])

    def test_disabled_workbench_blocks_delivery_but_allows_stop(self):
        first = self.freeze()
        self.service.set_enabled(self.service.auth.get_session(self.owner), False, "simulation")
        with self.assertRaises(WorkbenchError):
            self.advance(first, "confirmed")
        self.assertEqual(self.send("revoke")["state"], "revoked")
        self.assertEqual(self.verify_log(), ["frozen", "revoked"])

    def test_anchor_corruption_blocks_replay(self):
        first = self.freeze()
        self.assertTrue(self.config.anchor_path.is_relative_to(self.root))
        self.config.anchor_path.chmod(0o600)
        self.config.anchor_path.write_bytes(b"{}")
        with self.assertRaises(WorkbenchError):
            self.advance(first, "confirmed")
