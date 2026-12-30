import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from workbench_server.tests import test_workbench_e2e as suite
from workbench_server.audit import verify_audit_chain
from workbench_server.db import read_conn
from workbench_server import versions, rules_engine
from workbench_server.errors import WorkbenchError
from workbench_server.service import _approved_mappings_digest


class VersionWorkflow(unittest.TestCase):
    tearDown = suite.WorkbenchE2ETests.tearDown
    _client = suite.WorkbenchE2ETests._client
    path = "/api/workbench/versions"
    car = "synth-unverified-sedan-2026"

    def setUp(self):
        suite.WorkbenchE2ETests.setUp(self)
        self.author, self.other, self.admin, self.admin2 = [self._client(uid) for uid in
            ("contrib_a", "contrib_b", "reviewer_a", "reviewer_b")]
        self.initial = self.catalog()
        self.proposal = dict(kind="initial", versionId=None, seriesId=self.car, seriesName="合成轿车",
                             power="EREV", modelYear=2025, generation=1, trim="标准版",
                             sourceUrl="https://www.example.com/manual", note="第 8 页")
        self.rev = 0

    def catalog(self):
        return self.author.json("GET", "/api/workbench/catalog")[1]

    def change(self, action, row=None, *, client=None, expected=200, key=None, **extra):
        data = dict(action=action, carId=self.car, baseCommit=self.base_commit,
                    expectedRevision=row["revision"] if row else 0, mappingRevision=self.rev)
        if row:
            data["id"] = row["id"]
        if action in ("create", "save", "submit"):
            data["proposal"] = self.proposal
        if action in ("start", "approve", "return", "reject", "release"):
            client = client or self.admin
            if action not in ("start", "release"):
                data["reason"] = "已核对合成示例"
        else:
            data["device"] = "mobile"
        status, result, _ = (client or self.author).json("POST", self.path, json_body={**data, **extra},
                                                       idempotency_key=key or secrets.token_hex(8))
        if expected is None:
            return status
        self.assertEqual(status, expected, result)
        return result

    def approve(self):
        row = self.change("create")
        row = self.change("submit", row)
        row = self.change("start", row)
        row = self.change("approve", row)
        self.assertEqual(row["state"], "approved")
        self.rev += 1
        return self.catalog()["versionMappings"][self.car]

    def test_queue_tracks_approved_mapping_changes_at_the_same_count(self):
        def queue_digest():
            status, queue, _ = self.author.json("GET", "/api/workbench/submissions?page=1")
            self.assertEqual(status, 200)
            self.assertEqual(queue["baseCommit"], self.base_commit)
            return queue["approvedMappingsSha256"]

        self.assertEqual(queue_digest(), self.initial["approvedMappingsSha256"])
        first = self.approve()[0]
        before = queue_digest()
        self.assertNotEqual(before, self.initial["approvedMappingsSha256"])
        self.assertEqual(before, self.catalog()["approvedMappingsSha256"])
        self.proposal.update(kind="correction", versionId=first["versionId"],
                             sourceUrl="https://www.example.com/details")
        self.assertEqual(len(self.approve()), 1)
        after = queue_digest()
        self.assertNotEqual(before, after)
        self.assertEqual(after, self.catalog()["approvedMappingsSha256"])
        # Simulate the same row count and revision with different source content.
        # Roll back the synthetic fixture before any service request.
        with read_conn(self.config.db_path) as db:
            db.execute("BEGIN")
            db.execute("UPDATE approved_versions SET mapping=replace(mapping, 'details', 'revised') "
                       "WHERE base_commit=? AND mapping_revision=2", (self.base_commit,))
            self.assertNotEqual(_approved_mappings_digest(db, self.base_commit), after)
            db.rollback()
        self.assertEqual(queue_digest(), after)

    def test_pinned_public_snapshot_and_legacy_history(self):
        engine = self.service.rules
        self.assertIn(rules_engine.VERSION_RULE, engine.pinned_rules_digests)
        _, files, modes = engine.read_base_snapshot()
        self.assertNotIn(rules_engine.VERSIONS, files)
        mapping = self.approve()[0]
        row = dict(mapping, revision=1, sourceIds=["https://www.miit.gov.cn/synthetic"])
        raw = engine._guard.encoded(dict(schema="SafeCarVersionCatalogV1", revision=1, mappings=[row]))
        files[rules_engine.VERSIONS] = raw
        modes[rules_engine.VERSIONS] = "100644"
        with patch.object(engine, "read_git_files_and_modes", return_value=(files, modes)):
            snap, _, _ = engine.read_base_snapshot()
            self.assertEqual(snap["versions"]["catalog"]["mappings"], [row])
            files[rules_engine.VERSIONS] = b"{}"
            with self.assertRaises(ValueError):
                engine.read_base_snapshot()
        for git_results in ([b"", b"true"], [b"", b"false", b"earlier"]):
            with patch.object(rules_engine, "_git_in_repo", side_effect=git_results), self.assertRaises(WorkbenchError) as ctx:
                engine.read_git_files_and_modes("f" * 40)
            self.assertEqual(ctx.exception.code, "BASE_RECHECK_FAILED")
        with patch.object(rules_engine, "_git_in_repo", return_value=b"100755 blob a\tsrc/data/versions.json\0"):
            with self.assertRaises(WorkbenchError):
                engine.read_git_files_and_modes("f" * 40)

    def test_combination_and_source_only_correction(self):
        first = self.approve()[0]
        self.proposal.update(kind="year", modelYear=2026, power="BEV")
        second = self.approve()[1]
        self.proposal.update(kind="power", power="EREV")
        third = self.approve()[2]
        self.assertEqual((third["modelYear"], third["power"]), (2026, "REEV"))
        for kind in ("year", "power", "generation", "trim"):
            duplicate = dict(self.proposal, kind=kind, power="REEV")
            self.assertEqual(self.change("create", proposal=duplicate, expected=400)["error"]["code"],
                             "VERSION_DUPLICATE")
        self.proposal.update(kind="correction", versionId=third["versionId"],
                             sourceUrl="https://www.example.com/details")
        changed = self.approve()
        self.assertEqual(changed, [first, second, dict(third, sourceIds=[self.proposal["sourceUrl"]])])
        self.assertEqual(self.change("create", expected=400)["error"]["code"], "VERSION_UNCHANGED")
        for patch in (dict(modelYear=2027), dict(power="unknown"), dict(trim=None), dict(trim="高配"),
                      dict(generation=2), dict(generation=2, power="ICE", modelYear=2027, trim="高配")):
            result = self.change("create", proposal={**self.proposal, **patch}, expected=400)
            self.assertEqual(result["error"]["code"], "VERSION_IDENTITY_CHANGED")

    def test_correction_cannot_collide_with_sibling(self):
        self.proposal.update(trim=None)
        first = self.approve()[0]
        self.proposal.update(kind="trim", trim="A  版")
        self.approve()
        self.proposal.update(kind="correction", versionId=first["versionId"], trim="ａ 版")
        self.assertEqual(self.change("create", expected=400)["error"]["code"], "VERSION_DUPLICATE")

    def test_append_correct_preserve_source_and_bind_reports(self):
        self.proposal.update(trim=None)
        first = self.approve()[0]
        self.assertEqual(first["power"], "REEV")
        self.assertNotIn("crashTests", first)
        self.proposal.update(kind="year", modelYear=2026, power="BEV")
        second = self.approve()[1]
        self.proposal.update(kind="correction", versionId=first["versionId"], trim="修订版", modelYear=2025, power="REEV")
        mappings = self.approve()
        self.assertEqual(mappings[0]["versionId"], first["versionId"])
        self.assertEqual(mappings[0]["trim"], "修订版")
        self.assertEqual(mappings[1], second)
        self.assertEqual(self.catalog()["cars"], self.initial["cars"])
        with read_conn(self.config.db_path) as db:
            self.assertEqual(versions.revision(db, self.base_commit, self.car), 3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM submissions").fetchone()[0], 0)
        lead = dict(baseCommit=self.base_commit, carId=self.car, versionId=first["versionId"],
                    agency="C-IASI", reportUrl="https://www.ciasi.org.cn/products/show-990001.html",
                    note="需另行核实", kind="new")
        for rev, expected in [(0, 409), (2, 409), (3, 201)]:
            st, res, _ = self.author.json("POST", "/api/workbench/report-leads",
                json_body=dict(lead, mappingRevision=rev), idempotency_key=str(rev))
            self.assertEqual(st, expected, res)
        self.assertTrue(verify_audit_chain(self.config.db_path, self.config.anchor_path,
                                         hmac_secret=self.service.hmac_secret)["ok"])

    def test_owner_lease_expiry_stale_write_and_retry(self):
        draft = self.change("create", key="same")
        self.assertEqual(self.change("create", key="same"), draft)
        self.assertEqual(self.other.json("GET", self.path)[1]["items"], [])
        self.assertEqual(self.admin.json("GET", self.path)[1]["items"], [])
        self.change("save", draft, client=self.other, expected=403)
        self.assertEqual(self.change("save", draft, device="tablet", expected=409)["error"]["code"], "DEVICE_BUSY")
        with patch.object(versions, "LEASE_SECONDS", -1):
            saved = self.change("save", draft)
        next_row = self.change("save", saved, device="tablet")
        self.change("save", saved, device="tablet", expected=409)
        self.change("cancel", next_row, device="tablet")
        self.change("create", client=self.other)

    def test_device_busy_wait_is_scoped_to_the_draft_and_expires_without_a_retry_reset(self):
        device = self._client("contrib_a")
        path = "/api/workbench/submissions"
        car = next(c for c in self.initial["cars"] if c["id"] == self.car)
        body = dict(kind="edit_car", targetCarId=self.car, title="合成修订", carPayload=car)

        def ordinary(draft, expected=409):
            status, response, _ = device.json("PUT", path + "/" + draft["id"],
                json_body={"expectedVersion": 1, "title": "合成修改"}, idempotency_key=secrets.token_hex(8))
            self.assertEqual(status, expected, response)
            return response

        def busy(response, seconds):
            self.assertEqual(response["error"]["code"], "DEVICE_BUSY")
            self.assertEqual(response["error"]["details"], {"retryAfterSeconds": seconds})

        with patch.object(versions, "time") as clock:
            clock.time.return_value = 10000
            version = self.change("create")
            busy(self.change("save", version, device="other-tab", expected=409), 120)
            forbidden = self.change("save", version, client=self.other, expected=403)
            self.assertNotIn("details", forbidden["error"])
            clock.time.return_value = 10030
            first = self.author.json("POST", path, json_body=body, idempotency_key="first")[1]
            clock.time.return_value = 10070
            second = self.author.json("POST", path, json_body=body, idempotency_key="second")[1]
            busy(self.change("save", version, client=device, expected=409), 50)
            busy(ordinary(first), 80)
            busy(ordinary(second), 120)
            clock.time.return_value = 10119
            busy(self.change("save", version, client=device, expected=409), 1)
            clock.time.return_value = 10120
            self.assertEqual(self.change("save", version, client=device)["revision"], 2)
            clock.time.return_value = 10150
            self.assertEqual(ordinary(first, expected=200)["version"], 2)
            busy(ordinary(second), 40)

    def test_return_resubmit_withdraw_reviewer_and_self_review(self):
        draft = self.change("create", client=self.admin)
        sent = self.change("submit", draft, client=self.admin)
        self.change("start", sent, expected=403)
        withdrawn = self.change("withdraw", sent, client=self.admin)
        opened = self.change("start", self.change("submit", withdrawn, client=self.admin), client=self.admin2)
        self.change("withdraw", opened, client=self.admin, expected=409)
        returned = self.change("return", opened, client=self.admin2)
        self.assertTrue(returned["reason"])
        self.assertEqual(self.catalog()["versionMappings"], {})
        sent = self.change("submit", returned, client=self.admin)
        opened = self.change("start", sent, client=self.admin2)
        self.change("reject", opened, client=self.admin2)
        self.assertEqual(self.catalog()["versionMappings"], {})

    def test_concurrent_create_review_and_withdraw(self):
        def race(*tasks):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda f: f(), tasks))
            self.assertEqual(sorted(results), [200, 409])
        race(lambda: self.change("create", expected=None), lambda: self.change("create", expected=None))
        draft = self.author.json("GET", self.path)[1]["items"][0]
        sent = self.change("submit", draft)
        race(lambda: self.change("withdraw", sent, expected=None), lambda: self.change("start", sent, expected=None))
        row = self.author.json("GET", self.path)[1]["items"][0]
        self.assertIn(row["state"], ("draft", "reviewing"))
        self.assertEqual(row["revision"], 3)

    def test_closed_fields_invalid_source_and_duplicate(self):
        for extra in [dict(hardware={}), dict(verificationStatus="verified"), dict(contributors=[]),
                      dict(crashTests=[]), dict(safetyProfile={}), dict(modelYear=True), dict(generation=0),
                      dict(seriesId="another"), dict(versionId="x"), dict(kind="correction"),
                      dict(sourceUrl="https://www.example.com/manual?"), dict(sourceUrl="https://www.example.com/manual#"),
                      dict(sourceUrl="https://www.example.com/spec?token=redacted")]:
            self.change("create", proposal={**self.proposal, **extra}, expected=400)
        self.change("create", mappingRevision=True, expected=409)
        first = self.approve()[0]
        self.change("create", expected=400)
        self.change("create", proposal=dict(self.proposal, kind="correction", versionId=first["versionId"]), expected=400)

    def test_release_and_reassign(self):
        opened = self.change("start", self.change("submit", self.change("create")))
        self.change("approve", opened, client=self.admin2, expected=403)
        released = self.change("release", opened)
        self.assertEqual(released["state"], "submitted")
        new = self.change("start", released, client=self.admin2)
        self.change("approve", new, client=self.admin2)
        self.assertEqual(self.catalog()["mappingRevisions"][self.car], 1)

    def test_ordinary_device_lease_review_and_withdraw(self):
        path = "/api/workbench/submissions"
        car = next(c for c in self.initial["cars"] if c["id"] == self.car)
        car["keywords"].append("普通草稿")
        body = dict(kind="edit_car", targetCarId=self.car, title="合成修订", carPayload=car)
        def create(client):
            return client.json("POST", path, json_body=body, idempotency_key="ordinary")[1]
        one = create(self.author)
        two = create(self.other)
        target = path + "/" + one["id"]
        device = self._client("contrib_a")
        def update(client, key="update"):
            return client.json("PUT", target, json_body={"expectedVersion": 1, "title": "另一设备"},
                               idempotency_key=key)[:2]
        self.assertEqual(update(device)[1]["error"]["code"], "DEVICE_BUSY")
        self.assertEqual(update(self.author)[0], 200)
        self.assertEqual(update(device)[1]["version"], 2)  # same account and key replay the saved result
        self.assertEqual(update(device, "new-attempt")[1]["error"]["code"], "VERSION_CONFLICT")
        def act(client, action, version, url=target):
            return client.json("POST", url+"/"+action, json_body=dict(expectedVersion=version),
                               idempotency_key=secrets.token_hex(8))[:2]
        status, sent = act(self.author, "submit", 2)
        self.assertEqual(status, 200, sent)
        self.assertEqual(act(self.other, "submit", 1, path+"/"+two["id"])[1]["error"]["code"], "APPLICATION_BUSY")
        self.assertEqual(act(self.other, "withdraw", 3)[0], 403)
        self.assertEqual(act(self.author, "open-review", 3)[0], 403)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(act, self.author, "withdraw", 3), pool.submit(act, self.admin, "open-review", 3)]
        self.assertEqual(sorted(job.result()[0] for job in jobs), [200, 409])
        current = self.author.json("GET", target)[1]
        if current["status"] == "draft":
            self.assertIsNone(current["frozenCandidateJsonSha256"])
            sent = act(self.author, "submit", current["version"])[1]
            current = act(self.admin, "open-review", sent["version"])[1]
        self.assertEqual(current["assignedReviewerId"], "reviewer_a")
        self.assertEqual(act(self.author, "withdraw", current["version"])[0], 409)
        self.assertEqual(act(self.admin2, "release-review", current["version"])[0], 403)
        released = act(self.admin, "release-review", current["version"])[1]
        withdrawn = act(self.author, "withdraw", released["version"])[1]
        self.assertEqual(withdrawn["status"], "draft")
        self.assertIsNone(withdrawn["frozenCandidateJsonSha256"])
        self.assertEqual(act(self.other, "submit", 1, path+"/"+two["id"])[0], 200)

    def test_ordinary_draft_binding_and_conflict(self):
        path = "/api/workbench/submissions"
        car = next(c for c in self.initial["cars"] if c["id"] == self.car)
        car["keywords"].append("合成版本")
        body = dict(kind="edit_car", targetCarId=self.car, title="合成修订", carPayload=car)
        def post(data):
            return self.author.json("POST", path, json_body=data, idempotency_key=secrets.token_hex(8))[:2]
        _, old = post(body)
        first = self.approve()[0]
        self.assertEqual(post(body)[0], 409)
        self.assertEqual(post(dict(body, mappingRevision=1, versionId="other"))[0], 400)
        self.assertEqual(self.author.json("PUT", path+"/"+old["id"], json_body=dict(expectedVersion=1),
                                          idempotency_key="stale")[0], 409)
        status, stale, _ = self.author.json("POST", path+"/"+old["id"]+"/evidence",
            json_body=dict(expectedVersion=1, imageBase64=base64.b64encode(suite.make_webp_bytes()).decode(),
                           caption="旧绑定", category="other"), idempotency_key="old-image")
        self.assertEqual(status, 409)
        self.assertEqual(stale["error"]["code"], "VERSION_CONFLICT")
        status, draft = post(dict(body, mappingRevision=1, versionId=first["versionId"]))
        self.assertEqual(status, 201, draft)
        self.assertEqual(draft["versionId"], first["versionId"])
        self.proposal.update(kind="year", modelYear=2027)
        active = self.change("submit", self.change("create"))
        def submit():
            return self.author.json("POST", path+"/"+draft["id"]+"/submit",
                json_body=dict(expectedVersion=1), idempotency_key="submit")[:2]
        self.assertEqual(submit()[0], 409)
        self.change("withdraw", active)
        status, sent = submit()
        self.assertEqual(status, 200, sent)
        self.assertEqual(sent["status"], "submitted")
        status, reviewed, _ = self.admin.json("POST", path+"/"+draft["id"]+"/review", idempotency_key="review",
            json_body=dict(action="approve_human", expectedVersion=sent["version"], reason="合成复核",
                           expectedCandidateSha256=sent["frozenCandidateJsonSha256"]))
        self.assertEqual(status, 200, reviewed)
        self.assertEqual(reviewed["status"], "human_approved_blocked_v1_paused")
