import base64
import json
from pathlib import Path
import secrets
import sys
import unittest
from dataclasses import replace
from functools import partial
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from workbench_server.tests import test_versions as tests
from workbench_server.tests.fixtures import advance_synthetic_repo_commit, build_synthetic_catalog, make_webp_bytes
from workbench_server.evidence import sanitize_and_reencode_image
from workbench_server.service import WorkbenchService, _detach_image
from workbench_server.version_exchange import digest, project_changes
from workbench_server.errors import WorkbenchError


class Projection(unittest.TestCase):
    def test_legacy_duplicate_detaches_only_the_extra_staged_reference(self):
        url = "/images/evidence/synth-car/ev-0123456789abcdef.webp"
        original = dict(url=url, caption="原图", category="other")
        revised = dict(original, caption="图注修订")
        staged = dict(original, caption="旧暂存", source="测试")
        for images, attachment, remaining in (
            ([original, staged], staged, [original]),
            ([original, original], original, [original]),
            ([original], original, [original]),  # autoAttach was off
            ([revised, staged], staged, [revised]),
            ([original, revised], staged, [original, revised]),  # not a known staged entry
        ):
            with self.subTest(images=images):
                payload = {"evidenceImages": list(images)}
                asset = dict(canonical_url=url, caption=attachment["caption"], category="other",
                             source_note=attachment.get("source", ""))
                _detach_image(payload, asset, {"evidenceImages": [original]})
                self.assertEqual(payload["evidenceImages"], remaining)

    def test_validate_only_exported_terms(self):
        car = {"keywords": ["旧#词", "A 版"]}
        self.assertEqual(project_changes(car, {"keywords": ["旧#词", "ａ 版", "新词"]}), {"keywords": ["新词"]})
        for words in (["旧#词", "新#词"], ["旧#词", False], "新词", ["A 版"]):
            with self.assertRaises(WorkbenchError):
                project_changes(car, {"keywords": words})
        for value in (True, float("inf"), float("nan")):
            with self.assertRaises(WorkbenchError):
                project_changes(car, {"price": {"msrpMin": value}})


class Exchange(unittest.TestCase):
    setUp = tests.VersionWorkflow.setUp
    tearDown = tests.VersionWorkflow.tearDown
    _client = tests.VersionWorkflow._client
    catalog = tests.VersionWorkflow.catalog
    change = tests.VersionWorkflow.change
    approve = tests.VersionWorkflow.approve
    car = tests.VersionWorkflow.car
    path = tests.VersionWorkflow.path

    def post(self, action, body, expected=200, client=None, key=None):
        status, result, _ = (client or self.admin).json("POST", self.path + "/" + action,
            json_body=dict(baseCommit=self.base_commit, **body), idempotency_key=key or secrets.token_hex(8))
        self.assertEqual(status, expected, result)
        return result

    def draft(self, **patch):
        car = next(c for c in self.initial["cars"] if c["id"] == self.car)
        payload = {**car, "keywords": [*car["keywords"], "合成修订"], **patch}
        status, draft, _ = self.author.json("POST", "/api/workbench/submissions", idempotency_key="draft",
            json_body=dict(kind="edit_car", targetCarId=self.car, title="合成草稿", carPayload=payload))
        self.assertEqual(status, 201, draft)
        return draft

    def test_replaced_keywords(self):
        self.check_keywords(["合成修订"])

    def test_inherited_only_blocked(self):
        car = next(c for c in self.initial["cars"] if c["id"] == self.car)
        self.check_keywords([word.lower() for word in car["keywords"]], blocked=True)

    def test_rebind_and_release(self):
        self.check_keywords(None)

    def check_keywords(self, words, blocked=False):
        draft = self.draft(**({"keywords": words} if words is not None else {}))
        vid = self.approve()[0]["versionId"]
        target = dict(submissionId=draft["id"], versionId=vid, mappingRevision=1)
        binding = dict(**target, oldVersionId=self.car, oldRevision=0, expectedVersion=1, confirmed=True)
        self.post("rebind", binding, 403, self.other)
        self.post("rebind", dict(binding, confirmed=1), 400, self.author)
        self.post("rebind", dict(binding, oldVersionId="other"), 409, self.author)
        self.post("rebind", dict(binding, versionId="other"), 400, self.author)
        saved = self.post("rebind", binding, 200, self.author, key="same")
        self.assertEqual(saved, self.post("rebind", binding, 200, self.author, key="same"))
        self.assertEqual(saved["carPayload"], draft["carPayload"])
        self.assertEqual((saved["version"], saved["versionId"], saved["status"]), (2, vid, "draft"))
        self.post("rebind", binding, 409, self.author)
        package = dict(**target, carId=self.car)
        self.post("package", package, 409)
        path = "/api/workbench/submissions/" + draft["id"]
        status, sent, _ = self.author.json("POST", path + "/submit", json_body={"expectedVersion": 2},
                                           idempotency_key="send")
        self.assertEqual(status, 200, sent)
        status, reviewed, _ = self.admin.json("POST", path + "/review", idempotency_key="review",
            json_body=dict(action="approve_human", expectedVersion=sent["version"], reason="已人工复核",
                           expectedCandidateSha256=sent["frozenCandidateJsonSha256"]))
        self.assertEqual(status, 200, reviewed)
        self.post("package", package, 403, self.author)
        if blocked:
            self.assertEqual(self.post("package", package, 409)["error"]["code"], "VERSION_NO_NEW_KEYWORDS")
            return
        result = self.post("package", package)
        data = json.loads(result["contents"])
        self.assertEqual(data.pop("sha256"), digest(data))
        self.assertEqual(data["changes"], {"keywords": ["合成修订"]})
        for forbidden in ("crashTests", "verificationStatus", "contrib_a", "reviewer_a", "已人工复核", draft["id"]):
            self.assertNotIn(forbidden, result["contents"])
        self.assertEqual(data["mapping"]["versionId"], vid)
        self.assertEqual(self.catalog()["cars"], self.initial["cars"])

    def test_rebind_protected(self):
        car = next(c for c in self.initial["cars"] if c["id"] == self.car)
        hardware = json.loads(json.dumps(car["hardware"]))
        hardware["airbags"]["note"] = "不应跨版本转移"
        draft = self.draft(hardware=hardware, evidenceImages=[])
        vid = self.approve()[0]["versionId"]
        result = self.post("rebind", dict(submissionId=draft["id"], versionId=vid, mappingRevision=1,
            oldVersionId=self.car, oldRevision=0, expectedVersion=1, confirmed=True), 409, self.author)
        self.assertEqual(result["error"]["code"], "REBIND_PROTECTED")

    def test_replay_checks_current_mapping(self):
        first = self.approve()[0]
        scope = dict(submissionId=None, versionId=first["versionId"], carId=self.car, mappingRevision=1)
        package = self.post("package", scope, key="same-package")
        self.assertEqual(package, self.post("package", scope, key="same-package"))
        self.proposal.update(kind="correction", versionId=first["versionId"],
                             sourceUrl="https://www.example.com/updated")
        self.approve()
        self.post("package", scope, expected=409, key="same-package")

    def test_changed_record_disclosed_without_importing_old_fields(self):
        self.car = "synth-unverified-suv-2026"
        self.proposal.update(seriesId=self.car, seriesName="合成越野")
        self.test_ancestor_recheck(changed=True)

    def test_ancestor_recheck(self, changed=False):
        mapping = self.approve()[0]
        package = self.post("package", dict(submissionId=None, versionId=mapping["versionId"],
                            carId=self.car, mappingRevision=1))
        self.post("preview", {"raw": package["contents"]}, 400)
        base = advance_synthetic_repo_commit(self.repo_root)
        next_runtime = self.root / "next-baseline"
        new = WorkbenchService(replace(self.config, runtime_dir=next_runtime, base_commit=base))
        try:
            user = new.auth.login_local("contrib_a")
            reviewer = new.auth.login_local("reviewer_a")
            def preview(raw):
                return new.version_exchange(user, "preview", {"baseCommit": base, "raw": raw}, None)
            old = json.loads(package["contents"])
            with self.assertRaises(WorkbenchError):
                preview(package["contents"].replace("2025", "2024"))
            for override in [dict(carSha256="a"*64), dict(baseCommit="b"*40), dict(changes={"crashTests": []}),
                             dict(mapping=dict(mapping, safetyProfile={})), dict(mappingRevision=True)]:
                bad = {**old, **override}
                bad.pop("sha256")
                with self.assertRaises(WorkbenchError):
                    preview(json.dumps(dict(bad, sha256=digest(bad))))
            proposal = preview(package["contents"])["proposal"]
            self.assertEqual(proposal["origin"]["changed"], changed)
            proposal["note"] = "复查新基线及原始依据"
            fields = dict(baseCommit=base, carId=self.car, mappingRevision=0)
            create = dict(**fields, action="create", expectedRevision=0, device="test", proposal=proposal)
            with self.assertRaises(WorkbenchError):
                new.change_version(user, dict(create, proposal=dict(proposal, generation=2)), "alter")
            created = new.change_version(user, create, "create")
            fields["id"] = created["id"]
            new.change_version(user, dict(**fields, action="submit", expectedRevision=1, device="test",
                                           proposal=proposal), "send")
            self.assertEqual(new.list_base_catalog(user)["versionMappings"], {})
            with self.assertRaises(WorkbenchError):
                new.change_version(user, dict(**fields, action="start", expectedRevision=2), "self")
            new.change_version(reviewer, dict(**fields, action="start", expectedRevision=2), "open")
            new.change_version(reviewer, dict(**fields, action="approve", expectedRevision=3, reason="人工核准"), "ok")
            self.assertEqual(new.list_base_catalog(user)["versionMappings"][self.car], [mapping])
        finally:
            new.close()


class EvidenceRebind(unittest.TestCase):
    """A removed staging image must not prevent an otherwise valid version rebind."""

    tearDown = Exchange.tearDown
    _client = Exchange._client
    catalog = Exchange.catalog
    change = Exchange.change
    approve = Exchange.approve
    post = Exchange.post
    draft = Exchange.draft
    car = Exchange.car
    path = Exchange.path
    empty = "synth-unverified-mpv-2026"
    pictured = "synth-unverified-suv-2026"

    @classmethod
    def setUpClass(cls):
        cls.original = make_webp_bytes((100, 10, 30))
        cls.photo = sanitize_and_reencode_image(cls.original, car_id=cls.pictured)

    def setUp(self):
        def with_evidence():
            catalog = build_synthetic_catalog()
            cars = {car["id"]: car for car in catalog["cars"]}
            cars[self.empty]["evidenceImages"] = []
            url = self.photo.canonical_url
            path = self.root / "synthetic_repo" / self.photo.repo_rel_path
            path.parent.mkdir(parents=True)
            path.write_bytes(self.photo.webp_bytes)
            cars[self.pictured]["evidenceImages"] = [dict(url=url, caption="原图", category="other")]
            return catalog

        with patch("workbench_server.tests.fixtures.build_synthetic_catalog", with_evidence):
            Exchange.setUp(self)

    def check_removal(self, cid, *, remove_original=False):
        self.car = self.proposal["seriesId"] = cid
        draft = self.draft(**({"evidenceImages": []} if remove_original else {}))
        path = "/api/workbench/submissions/" + draft["id"]
        status, image, _ = self.author.json("POST", path + "/evidence", idempotency_key="upload", json_body={
            "imageBase64": base64.b64encode(make_webp_bytes()).decode("ascii"),
            "expectedVersion": 1, "caption": "暂存图", "category": "other",
        })
        self.assertEqual(status, 201, image)
        vid = self.approve()[0]["versionId"]
        binding = dict(submissionId=draft["id"], versionId=vid, mappingRevision=1, oldVersionId=cid,
                       oldRevision=0, expectedVersion=2, confirmed=True)
        blocked = self.post("rebind", binding, 409, self.author)
        self.assertEqual(blocked["error"]["code"], "REBIND_PROTECTED")
        status, removed, _ = self.author.json("DELETE", path + "/evidence/" + image["assetId"],
            idempotency_key="delete", json_body={"expectedVersion": 2})
        self.assertEqual(status, 200, removed)
        current = self.author.json("GET", path)[1]
        self.assertEqual(current["evidenceAssets"], [])
        self.assertEqual(current["carPayload"], draft["carPayload"])
        binding["expectedVersion"] = removed["submissionVersion"]
        if remove_original:
            blocked = self.post("rebind", binding, 409, self.author)
            self.assertEqual(blocked["error"]["code"], "REBIND_PROTECTED")
            return
        saved = self.post("rebind", binding, client=self.author)
        self.assertEqual((saved["versionId"], saved["carPayload"]), (vid, draft["carPayload"]))

    def test_restore_omitted_field_after_removal(self):
        self.check_removal(self.car)

    def test_keep_original_empty_array(self):
        self.check_removal(self.empty)

    def test_keep_original_image(self):
        self.check_removal(self.pictured)

    def test_existing_image_cannot_be_staged_again(self):
        self.car = self.pictured
        draft = self.draft()
        path = "/api/workbench/submissions/" + draft["id"]
        for attach in (True, False):
            status, error, _ = self.author.json("POST", path + "/evidence", idempotency_key=f"same-{attach}",
                json_body=dict(imageBase64=base64.b64encode(self.original).decode("ascii"), autoAttach=attach,
                               expectedVersion=1, caption="不替换原图", category="other"))
            self.assertEqual(status, 409)
            self.assertEqual(error["error"]["code"], "IMAGE_COLLISION")
        self.assertEqual(self.author.json("GET", path)[1], draft)
        self.assertFalse(list(self.config.staging_dir.glob("*.webp")))

    def test_removed_original_remains_protected(self):
        self.check_removal(self.pictured, remove_original=True)

    def test_legacy_empty_array_is_repaired_only_on_confirmed_rebind(self):
        draft = self.draft(evidenceImages=[])
        path = "/api/workbench/submissions/" + draft["id"]
        status, image, _ = self.author.json("POST", path + "/evidence", idempotency_key="unbound",
            json_body=dict(imageBase64=base64.b64encode(make_webp_bytes()).decode("ascii"), autoAttach=False,
                           expectedVersion=1, caption="尚未关联", category="other"))
        self.assertEqual(status, 201, image)
        vid = self.approve()[0]["versionId"]
        binding = dict(submissionId=draft["id"], versionId=vid, mappingRevision=1, oldVersionId=self.car,
                       oldRevision=0, expectedVersion=2, confirmed=True)
        blocked = self.post("rebind", binding, 409, self.author)
        self.assertEqual(blocked["error"]["code"], "REBIND_PROTECTED")
        status, removed, _ = self.author.json("DELETE", path + "/evidence/" + image["assetId"],
            idempotency_key="remove-unbound", json_body={"expectedVersion": 2})
        self.assertEqual(status, 200, removed)
        self.assertEqual(self.author.json("GET", path)[1]["carPayload"], draft["carPayload"])
        binding["expectedVersion"] = removed["submissionVersion"]
        saved = self.post("rebind", binding, client=self.author, key="repair")
        self.assertNotIn("evidenceImages", saved["carPayload"])
        self.assertEqual(saved, self.post("rebind", binding, client=self.author, key="repair"))
        self.assertEqual(saved, self.author.json("GET", path)[1])


class PublicReadback(unittest.TestCase):
    """Pinned public rows and a new runtime with no local approvals."""

    tearDown = Exchange.tearDown
    _client = Exchange._client
    catalog = Exchange.catalog
    change = Exchange.change
    approve = Exchange.approve
    post = Exchange.post
    car = Exchange.car
    path = Exchange.path

    def setUp(self):
        self.rows = tuple(dict(carId=self.car, seriesId=self.car, seriesName="合成轿车",
                               versionId="v_" + str(i)*24, generation=1, modelYear=2024+i,
                               market="CN", power="REEV", trim="标准版", revision=i,
                               sourceIds=[f"https://www.miit.gov.cn/synthetic-{i}"]) for i in (1, 2))
        suite = tests.suite
        with patch.object(suite, "create_synthetic_repo", partial(suite.create_synthetic_repo, version_rows=self.rows)):
            Exchange.setUp(self)
        self.first, self.second = [r["versionId"] for r in self.rows]

    def test_correct_published_and_keep_original(self):
        self.assertEqual(self.initial["mappingRevisions"][self.car], 0)
        targets = self.initial["versionsByCar"][self.car]
        self.assertEqual([v["origin"] for v in targets], ["public", "public"])
        self.assertEqual([v["publicRevision"] for v in targets], [1, 2])
        scope = dict(carId=self.car, mappingRevision=0, versionId=self.first, submissionId=None)
        self.post("package", scope, 400)
        self.proposal.update(kind="year")
        self.assertEqual(self.change("create", expected=400)["error"]["code"], "VERSION_DUPLICATE")
        self.proposal.update(kind="correction", versionId=self.first, power="BEV")
        self.assertEqual(self.change("create", expected=400)["error"]["code"], "VERSION_IDENTITY_CHANGED")
        self.proposal.update(power="REEV")
        for host in ("WWW.MIIT.GOV.CN", "www.miit.gov.cn:443"):
            self.proposal["sourceUrl"] = "https://" + host + "/synthetic"
            self.assertEqual(self.change("create", expected=400)["error"]["code"], "VERSION_SOURCE_INVALID")
        self.proposal["sourceUrl"] = "https://www.miit.gov.cn/synthetic-revised"
        approved = self.approve()
        catalog = self.catalog()
        self.assertEqual(catalog["publishedMappings"], {row["versionId"]:row for row in self.rows})
        self.assertEqual(catalog["mappingRevisions"][self.car], 1)
        self.assertEqual([v["origin"] for v in catalog["versionsByCar"][self.car]], ["correction", "public"])
        self.assertEqual(approved[0]["versionId"], self.first)
        self.assertEqual(approved[0]["sourceIds"], [self.proposal["sourceUrl"]])
        self.assertNotIn("revision", approved[0])
        self.post("package", dict(scope, mappingRevision=1, versionId=self.second), 409)
        package = json.loads(self.post("package", dict(scope, mappingRevision=1))["contents"])
        self.assertEqual(package["mapping"], approved[0])
        self.assertEqual(package["changes"], {})

    def test_zero_counter_requires_target_and_blocks_whole_car_export(self):
        path = "/api/workbench/submissions"
        car = next(c for c in self.initial["cars"] if c["id"] == self.car)
        payload = dict(car, keywords=[*car["keywords"], "合成修订"])
        body = dict(kind="edit_car", targetCarId=self.car, title="合成草稿", carPayload=payload, mappingRevision=0)

        def post(client, route, data):
            return client.json("POST", route, json_body=data, idempotency_key=secrets.token_hex(8))[:2]

        for vid in (None, self.car, "other"):
            self.assertEqual(post(self.author, path, dict(body, versionId=vid))[0], 400)
        status, draft = post(self.author, path, dict(body, versionId=self.first))
        self.assertEqual(status, 201, draft)
        target = dict(submissionId=draft["id"], versionId=self.second, mappingRevision=0,
                      oldVersionId=self.first, oldRevision=0, expectedVersion=1, confirmed=True)
        self.post("rebind", dict(target, versionId=self.car), 409, self.author)
        saved = self.post("rebind", target, 200, self.author)
        self.assertEqual(saved["versionId"], self.second)
        path += "/" + draft["id"]
        status, sent = post(self.author, path+"/submit", dict(expectedVersion=saved["version"]))
        self.assertEqual(status, 200, sent)
        status, reviewed = post(self.admin, path+"/review", dict(action="approve_human", expectedVersion=sent["version"],
            reason="合成复核", expectedCandidateSha256=sent["frozenCandidateJsonSha256"]))
        self.assertEqual(status, 200, reviewed)
        self.assertEqual(reviewed["status"], "human_approved_blocked_v1_paused")
        status, error = post(self.admin, path+"/export", dict(expectedVersion=reviewed["version"]))
        self.assertEqual((status, error["error"]["code"]), (409, "VERSION_EXPORT_BLOCKED"))

    def test_returned_legacy_draft_rebinds_once_without_clearing_feedback(self):
        with patch.object(tests.versions, "registry", return_value={}):
            draft = Exchange.draft(self)
            path = "/api/workbench/submissions/" + draft["id"]
            status, sent, _ = self.author.json("POST", path+"/submit", json_body={"expectedVersion": 1},
                                               idempotency_key="send")
            self.assertEqual(status, 200, sent)
        status, returned, _ = self.admin.json("POST", path+"/review", idempotency_key="return",
            json_body=dict(action="request_changes", expectedVersion=sent["version"], reason="请核对适用版本",
                           expectedCandidateSha256=sent["frozenCandidateJsonSha256"]))
        self.assertEqual(status, 200, returned)
        target = dict(submissionId=draft["id"], versionId=self.second, mappingRevision=0, oldVersionId=self.car,
                      oldRevision=0, expectedVersion=returned["version"], confirmed=True)
        self.post("rebind", target, 403, self.other)
        saved = self.post("rebind", target, client=self.author)
        self.assertEqual((saved["status"], saved["lastReviewReason"]), ("changes_requested", "请核对适用版本"))
        self.post("rebind", dict(target, oldVersionId=self.second, versionId=self.first,
                                 expectedVersion=saved["version"]), 409, self.author)
        status, sent, _ = self.author.json("POST", path+"/submit", json_body={"expectedVersion": saved["version"]},
                                           idempotency_key="resubmit")
        self.assertEqual((status, sent["status"], sent["versionId"]), (200, "submitted", self.second))

    def test_pre_readback_whole_car_approval_is_invalidated_before_export(self):
        # Reproduce an older editor that saw no registered versions for this same commit.
        with patch.object(tests.versions, "registry", return_value={}):
            draft = Exchange.draft(self)
            path = "/api/workbench/submissions/" + draft["id"]
            status, sent, _ = self.author.json("POST", path+"/submit", json_body={"expectedVersion": 1},
                                               idempotency_key="send")
            self.assertEqual(status, 200, sent)
            status, approved, _ = self.admin.json("POST", path+"/review", idempotency_key="review",
                json_body=dict(action="approve_human", expectedVersion=sent["version"], reason="旧版合成审核",
                               expectedCandidateSha256=sent["frozenCandidateJsonSha256"]))
            self.assertEqual(status, 200, approved)
            self.assertEqual(approved["status"], "human_approved_low_risk_ready")
        status, error, _ = self.admin.json("POST", path+"/export", idempotency_key="export",
                                           json_body={"expectedVersion": approved["version"]})
        self.assertEqual((status, error["error"]["code"]), (409, "STALE_CONFLICT"))
        stale = self.author.json("GET", path)[1]
        self.assertEqual(stale["status"], "stale_conflict")
        self.assertIsNone(stale.get("humanApprovedBy"))
        rebound = self.post("rebind", dict(submissionId=draft["id"], versionId=self.second, mappingRevision=0,
                            oldVersionId=self.car, oldRevision=0, expectedVersion=stale["version"], confirmed=True),
                            client=self.author)
        self.assertEqual((rebound["status"], rebound["versionId"]), ("draft", self.second))

    def test_public_lead_and_local_addition_stale_counter(self):
        lead = dict(baseCommit=self.base_commit, carId=self.car, agency="C-IASI", kind="new",
                    reportUrl="https://www.ciasi.org.cn/products/show-990001.html", note="合成复核")

        def send(vid, rev):
            return self.author.json("POST", "/api/workbench/report-leads",
                json_body=dict(lead, versionId=vid, mappingRevision=rev), idempotency_key=secrets.token_hex(8))[0]

        self.assertEqual(send(self.car, 0), 400)
        self.assertEqual(send(self.first, 0), 201)
        self.proposal.update(kind="year", modelYear=2027)
        self.assertEqual(len(self.approve()), 3)
        self.assertEqual(send(self.second, 0), 409)
        self.assertEqual(send(self.second, 1), 201)
        self.assertEqual(self.catalog()["versionsByCar"][self.car][-1]["origin"], "local")
