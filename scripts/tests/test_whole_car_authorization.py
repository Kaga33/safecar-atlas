"""Whole-car review tests against the actual gate with synthetic Git objects and a disposable test key."""
import base64
import copy
from datetime import datetime, timedelta, timezone
from functools import cache
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parent))
import test_version_protection as protection
from test_catalog_guard import SyntheticApprovalSigner, ordinary_fixture_policy

g = protection.guard
POLICY, KEYS = g.APPROVAL_POLICY_PATH, g.APPROVAL_PUBKEYS_PATH
OWNER = "review-fixture"
REPO = "example/synthetic"
CID = "sample-review"
SCOPE = "国内合成样车，当前年款两种汽油配置"


def wire(raw):
    return base64.b64encode(raw).decode("ascii")


def timestamp(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class WholeCarAuthorization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Fixture(protection.VersionProtection):
            pass

        cls.fx = Fixture
        cls.addClassCleanup(Fixture.doClassCleanups)
        Fixture.setUpClass()
        cls.now = datetime.now(timezone.utc).replace(microsecond=0)
        cls.day = cls.now.date().isoformat()
        cls.issued = timestamp(cls.now)
        cls.expires = timestamp(cls.now + timedelta(hours=1))
        cls.legacy = dict(ordinary_fixture_policy(), approvers={OWNER: [g.CORRECTION]})
        signer = SyntheticApprovalSigner()
        signer.base_policy = cls.legacy
        cls.key, cls.ordinary_key = signer._make_key_and_signer(Fixture.folder, OWNER)
        cls.whole_key = cls.ordinary_key.replace(b'" ssh-', b',' + g.WHOLE_NAMESPACE.encode() + b'" ssh-')
        cls.slot = dict(ownerId=OWNER, scope=g.WHOLE_SCOPE, signatureNamespace=g.WHOLE_NAMESPACE, repository=REPO)
        cls.policy = dict(cls.legacy, wholeCarVerification=cls.slot)
        cls.registration = {POLICY: g.encoded(cls.policy), KEYS: cls.whole_key}
        template = copy.deepcopy(Fixture.data["cars"][0])
        template.update(id=CID, verificationSource="community-submission", crashTests=[],
                        referenceLinks=[dict(type="official-spec", url="https://example.invalid/spec", label="合成依据")],
                        evidenceImages=[], verificationStatus="unverified")
        template.pop("verifiedAt", None)
        template.pop("safetyProfile", None)
        template["groupAdvice"].update(consensusLevel="pending-review", oneLiner="合成样本仅供测试。")
        template["hardware"]["airbags"]["baseCount"] = 6
        for row in ("front", "rear"):
            template["hardware"]["seatbelts"][row]["type"] = "仅限力式"
        # Verify a real single-car transition without triggering the independent 5% bulk gate.
        others = [dict(template, id=f"other-{i}", imageUrl=None) for i in range(20)]
        cls.catalog = g.encoded(dict(Fixture.data, cars=[template, *others]))
        Fixture.files.update({POLICY: g.encoded(cls.legacy), KEYS: cls.ordinary_key, g.CATALOG: cls.catalog})
        cls.before = Fixture.fixture(None, {})
        Fixture.files.update(cls.registration)
        cls.base = Fixture.fixture(cls.before, {})
        cls.candidate = g.whole_car_candidate(cls.catalog, CID, cls.day)
        cls.head = Fixture.fixture(cls.base, {g.CATALOG: cls.candidate})
        cls.env = patch.dict(os.environ, GIT_DIR=str(Fixture.repo))
        cls.env.start()
        cls.addClassCleanup(cls.env.stop)
        git = patch.object(g, "git", cache(g.git))
        git.start()
        cls.addClassCleanup(git.stop)
        cls.old = g.read_snapshot(cls.base)
        cls.new = g.read_snapshot(cls.head)
        key = g.whole_review_key(cls.old, cls.old, CID, SCOPE)
        cls.notes = dict(editor=dict(key=key, result="whole"), assistant=dict(key=key, result="whole"), openIssues=0)
        cls.review = dict(carId=CID, domesticScope=SCOPE, date=cls.day, notes=cls.notes)
        cls.payload = g.whole_car_payload(cls.base, cls.head, REPO, cls.review, cls.issued, cls.expires)
        cls.bundle = cls.sign(cls.payload)

    @classmethod
    def sign(cls, payload, namespace=g.WHOLE_NAMESPACE):
        raw = g.encoded(payload)
        result = subprocess.run([g.find_ssh_keygen(), "-Y", "sign", "-f", str(cls.key), "-n", namespace],
                                input=raw, capture_output=True, check=True, timeout=30, env=g._minimal_subprocess_env())
        return g.encoded(dict(bundleVersion=1, payloadBase64=wire(raw), signatureBase64=wire(result.stdout)))

    def gate(self, base, head, bundle=b"", **overrides):
        env = dict(self.fx.env, BASE_SHA=base, TARGET_SHA=head, GITHUB_EVENT_NAME="pull_request",
                   GITHUB_BASE_REF="main", GITHUB_REPOSITORY=REPO, CATALOG_APPROVAL_BUNDLE=wire(bundle))
        env.update(overrides)
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-"], cwd=self.fx.repo,
                                env=env, input=self.fx.program, capture_output=True, timeout=90)
        log = result.stdout + result.stderr
        if bundle:
            self.assertNotIn(wire(bundle).encode(), log)
            self.assertNotIn(SCOPE.encode(), log)
        return result.returncode, log

    def test_cover_and_template_text_alone_cannot_support_a_whole_review(self):
        for change in (dict(referenceLinks=[]), dict(referenceLinks=[{"url": ""}]),
                       dict(verificationSource="script-sync"), dict(verifiedAt=None)):
            obj = g.loads_strict(self.catalog)
            obj["cars"][0].update(change)
            with self.assertRaises(g.ApprovalError):
                g.whole_car_candidate(g.encoded(obj), CID, self.day)
        for row in ("front", "rear"):
            obj = g.loads_strict(self.catalog)
            obj["cars"][0]["hardware"]["seatbelts"][row]["type"] = "待核实"
            with self.assertRaises(g.ApprovalError):
                g.whole_car_candidate(g.encoded(obj), CID, self.day)

    def test_only_a_crash_report_unknown_curtain_or_price_cannot_support_registration(self):
        for source in ("iihs", "official-spec"):
            obj = g.loads_strict(self.catalog)
            car = obj["cars"][0]
            car["referenceLinks"] = [
                {"type": source, "url": "https://www.iihs.org/ratings/vehicle/example/synthetic/2026", "label": "海外报告"}
            ]
            with self.assertRaises(g.ApprovalError):
                g.whole_car_candidate(g.encoded(obj), CID, self.day)
        empty = g.loads_strict(self.catalog)
        del empty["cars"][0]["referenceLinks"][0]["label"]
        with self.assertRaises(g.ApprovalError):
            g.whole_car_candidate(g.encoded(empty), CID, self.day)
        obj = g.loads_strict(self.catalog)
        car = obj["cars"][0]
        car["price"].update(msrpMin=0, note="")
        with self.assertRaises(g.ApprovalError):
            g.whole_car_candidate(g.encoded(obj), CID, self.day)
        car["price"]["note"] = "合成样车未定价"
        car["hardware"]["airbags"].update(baseCount=8, testedCount=8, curtainStandard=False,
                                            curtainType="unknown")
        with self.assertRaises(g.ApprovalError):
            g.whole_car_candidate(g.encoded(obj), CID, self.day)
        car["hardware"]["airbags"]["curtainType"] = "short"
        self.assertTrue(g.whole_car_candidate(g.encoded(obj), CID, self.day))

    def test_real_owner_signature_and_trusted_gate_both_events(self):
        receipt = g.verify_whole_car(self.base, self.head, REPO, self.bundle)
        self.assertEqual(receipt["status"], "PASS_WHOLE_CAR_AUTHORIZED")
        self.assertEqual(receipt["targetCommit"], self.head)
        self.assertEqual(receipt["proposedSha256"], g.digest(self.candidate))
        for env in ({}, {"GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main"}):
            code, log = self.gate(self.base, self.head, self.bundle, **env)
            self.assertEqual(code, 0, log[-400:])
            self.assertIn(g.encoded(receipt), log)

    def test_explicit_second_namespace_keeps_ordinary_signatures_separate(self):
        namespace = self.legacy["signatureNamespace"]
        sample = {"example": "test-only"}
        sig = base64.b64decode(g.loads_strict(self.sign(sample, namespace))["signatureBase64"])
        signer = self.whole_key.decode().strip()
        g._verify_ssh_signature(g.encoded(sample), sig, signer, OWNER, namespace)
        with self.assertRaises(g.ApprovalError):
            g._verify_ssh_signature(g.encoded(sample), sig, signer, OWNER, g.WHOLE_NAMESPACE)
        self.assertEqual(g.validate_registry(self.registration[POLICY], self.whole_key)[0]["approvers"],
                         self.legacy["approvers"])

    def test_no_grant_or_ordinary_approval_can_advance_whole_car(self):
        self.assertNotIn(g.WHOLE_SCOPE, g.ACTIVE_SCOPES)
        self.assertIn("VERIFICATION", g.CORE_NEVER_APPROVABLE)
        original = self.fx.fixture(self.before, {g.CATALOG: self.candidate,
                                                 POLICY: g.encoded(self.legacy), KEYS: self.ordinary_key})
        with self.assertRaises(g.ApprovalError):
            g.verify_whole_car(self.before, original, REPO, self.bundle)
        with self.assertRaises(g.ApprovalError):
            g.verify_whole_car(self.base, self.head, REPO, self.sign(self.payload, self.legacy["signatureNamespace"]))
        with self.assertRaises(g.ApprovalError):
            g._canonical_payload(g.encoded(self.payload))
        changes = g.compare(self.old, self.new)
        with patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(g.display(self.old, self.new, changes, True, {"verified": True}), 1)
        modes = g.git_file_modes(self.base, *g.DATA_PATHS)
        with self.assertRaises(g.ApprovalError):
            g.build_approval_payload(self.old, self.new, modes, modes, self.registration[POLICY], approver_id=OWNER,
                                     scope_name=g.CORRECTION, reason="fixture", ttl_hours=1,
                                     evidence_refs=[dict(type="community-evidence", ref="fixture", summary="fixture")])

    def test_registry_requires_explicit_namespace_and_isolated_owner_amendment(self):
        g.validate_registration_commit(self.before, self.base)
        revoke = self.fx.fixture(self.base, {POLICY: g.encoded(self.legacy), KEYS: self.ordinary_key})
        g.validate_registration_commit(self.base, revoke)
        self.assertEqual(self.gate(self.before, self.base)[0], 0)
        for policy, keys in ((self.policy, self.ordinary_key), (self.legacy, self.whole_key)):
            with self.assertRaises(g.ApprovalError):
                g.validate_registry(g.encoded(policy), keys)
        for change in (dict(ownerId="unlisted"), dict(signatureNamespace=self.legacy["signatureNamespace"]),
                       dict(scope=g.CORRECTION), dict(extra=True), dict(repository="bad")):
            with self.assertRaises(g.ApprovalError):
                g.parse_approval_policy(g.encoded(dict(self.policy, wholeCarVerification=dict(self.slot, **change))))
        mixed = self.fx.fixture(self.before, {POLICY: g.encoded(dict(self.policy, approvers={OWNER: [g.MIGRATION]}))})
        with self.assertRaises(g.ApprovalError):
            g.validate_registration_commit(self.before, mixed)
        other = b" ".join(self.whole_key.split()[:3]) + b" " + wire(g.ED25519_WIRE_PREFIX + b"x"*32).encode()
        with self.assertRaises(g.ApprovalError):
            g.validate_registration_commit(self.base, self.fx.fixture(self.base, {KEYS: other}))

    def test_refuse_partial_mixed_scope_unresolved_future_or_malformed_review(self):
        notes = self.notes
        variants = [
            dict(self.review, domesticScope="新年款"), dict(self.review, carId="other-0"), dict(self.review, extra=None),
            dict(self.review, date="9999-01-01"), dict(self.review, date="2026-02-29"),
            dict(self.review, notes=dict(notes, editor=dict(notes["editor"], result="partial"))),
            dict(self.review, notes=dict(notes, assistant=dict(notes["assistant"], result="pending"))),
            dict(self.review, notes=dict(notes, editor=dict(notes["editor"], key="a"*64))),
            *(dict(self.review, notes=dict(notes, openIssues=x)) for x in (True, False, 0.0, 1, -1)),
        ]
        for review in variants:
            with self.assertRaises(g.ApprovalError):
                g.whole_car_payload(self.base, self.head, REPO, review, self.issued, self.expires)

    def test_git_scope_unchanged_data_modes_and_full_byte_binding(self):
        for change in ({"README.md": b"test"}, {self.fx.image: b"new contents"},
                       {g.CATALOG: ("100755", self.candidate)}, {g.CATALOG: self.candidate + b" "},
                       {g.VERSIONS: self.fx.payload}):
            head = self.fx.fixture(self.base, {g.CATALOG: self.candidate, **change})
            with self.assertRaises(g.ApprovalError):
                g.verify_whole_car(self.base, head, REPO, self.bundle)
        for path, value in ((["groupAdvice", "consensusLevel"], "reliable"), (["price", "msrpMin"], 88),
                            (["verificationSource"], "script-sync"), (["contributors"], [{"name": "new"}]),
                            (["verifiedAt"], None)):
            obj = g.loads_strict(self.candidate)
            car = obj["cars"][0]
            target = car[path[0]] if len(path) == 2 else car
            target[path[-1]] = value
            content = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
            with self.assertRaises(g.ApprovalError):
                g.verify_whole_car(self.base, self.fx.fixture(self.base, {g.CATALOG: content}), REPO, self.bundle)

    def test_bad_receipt_fields_and_invalid_window(self):
        for change in (dict(ownerId="another"), dict(branch="dev"), dict(extra=0), dict(baseCommit=self.before),
                       dict(imagesSha256="0"*64), dict(reviewerApproved=True), dict(issuedAt=self.expires),
                       dict(expiresAt=timestamp(self.now + timedelta(days=9)))):
            with self.assertRaises(g.ApprovalError):
                g.verify_whole_car(self.base, self.head, REPO, self.sign(dict(self.payload, **change)))
        for time in (self.now - timedelta(hours=1), self.now + timedelta(hours=1)):
            with self.assertRaises(g.ApprovalError):
                g.verify_whole_car(self.base, self.head, REPO, self.bundle, now=time)

    def test_private_cli_files_only_after_current_base_and_signature_checks(self):
        cli = [sys.executable, "-I", "-B", "-X", "utf8", g.__file__]
        material = self.fx.folder / "review.json"
        target = self.fx.folder / "review.bundle"
        command = [*cli, "prepare-whole-car", self.base, self.head, "--repository", REPO, "--out", str(material)]
        result = subprocess.run(command, input=g.encoded(self.review), capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[:256])
        self.assertNotIn(SCOPE.encode(), result.stdout)
        statement = g.loads_strict(material.read_bytes())
        self.assertEqual(statement["review"], self.review)
        if os.name == "posix":
            self.assertEqual(material.stat().st_mode & 0o077, 0)
        again = subprocess.run(command, input=g.encoded(self.review), capture_output=True, timeout=60)
        self.assertNotEqual(again.returncode, 0)
        signer = self.fx.folder / "review.sig"
        command = [*cli, "bundle-whole-car", self.base, self.head, "--repository", REPO, "--payload",
                   str(material), "--sig", str(signer), "--out", str(target)]
        for namespace in (self.legacy["signatureNamespace"], g.WHOLE_NAMESPACE):
            bundle = g.loads_strict(self.sign(statement, namespace))
            signer.write_bytes(base64.b64decode(bundle["signatureBase64"]))
            result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            if namespace == g.WHOLE_NAMESPACE:
                self.assertEqual(result.returncode, 0, result.stderr[:256])
                self.assertEqual(target.read_bytes(), g.encoded(bundle))
                self.assertEqual(Path(str(target) + ".b64").read_bytes(), g.encode_transport(g.encoded(bundle)))
            else:
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(target.exists())
                self.assertFalse(Path(str(target) + ".b64").exists())

    def test_no_inherited_notes_after_new_base_or_modified_evidence(self):
        for extra in ({"README.md": b"modified base"}, {self.fx.image: b"new image bytes"}):
            base = self.fx.fixture(self.base, extra)
            head = self.fx.fixture(base, {**extra, g.CATALOG: self.candidate})
            with self.assertRaises(g.ApprovalError):
                g.whole_car_payload(base, head, REPO, self.review, self.issued, self.expires)
            with self.assertRaises(g.ApprovalError):
                g.verify_whole_car(base, head, REPO, self.bundle)

    def test_wrong_ci_destination_missing_signature_and_non_catalog_pr(self):
        for env in (dict(GITHUB_EVENT_NAME="other"), dict(GITHUB_BASE_REF="dev"),
                    dict(GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/dev"),
                    dict(GITHUB_REPOSITORY="another/repo")):
            self.assertNotEqual(self.gate(self.base, self.head, self.bundle, **env)[0], 0)
        self.assertNotEqual(self.gate(self.base, self.head)[0], 0)
        self.assertNotEqual(self.gate(self.base, self.head, b"{}")[0], 0)
        doc = self.fx.fixture(self.base, {"README.md": b"example"})
        self.assertEqual(self.gate(self.base, doc, self.bundle)[0], 0)


if __name__ == "__main__":
    unittest.main()
