"""Synthetic version release checks. No signing, generated keys or repository writes."""
import base64
from datetime import datetime, timezone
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

guard = protection.guard
rules = protection.rules
V = guard.VERSIONS
POLICY, KEYS = guard.APPROVAL_POLICY_PATH, guard.APPROVAL_PUBKEYS_PATH
REPO = "example/synthetic"
OWNER = "fixture-owner"
NOW = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)
INVALID = b"-----BEGIN SSH SIGNATURE-----\nAAAA\n-----END SSH SIGNATURE-----\n"


def b64(raw):
    return base64.b64encode(raw).decode("ascii")


def line(principal, namespace, byte):
    wire = guard.ED25519_WIRE_PREFIX + bytes([byte]) * 32
    return f'{principal} namespaces="{namespace}" ssh-ed25519 {b64(wire)}\n'.encode()


def envelope(raw, sig=INVALID):
    return guard.encoded(dict(bundleVersion=1, payloadBase64=b64(raw), signatureBase64=b64(sig)))


class VersionAuthorization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Fixture(protection.VersionProtection):
            pass

        from test_catalog_guard import ordinary_approval_snapshots
        cls.ordinary = ordinary_approval_snapshots()
        cls.fx = Fixture
        cls.addClassCleanup(Fixture.doClassCleanups)
        Fixture.setUpClass()
        cls.legacy = dict(json.loads(Fixture.files[POLICY]), policyVersion=1,
                          approvers={"fixture-other": [guard.CORRECTION]})
        cls.legacy.pop("versionRelease", None)
        cls.legacy.pop("wholeCarVerification", None)
        cls.other = line("fixture-other", cls.legacy["signatureNamespace"], 7)
        cls.owner = line(OWNER, guard.VERSION_NAMESPACE, 8)
        cls.policy = dict(cls.legacy, policyVersion=2, versionRelease=dict(
            scope=guard.VERSION_SCOPE, signatureNamespace=guard.VERSION_NAMESPACE, ownerId=OWNER, repository=REPO))
        cls.registry = {POLICY: guard.encoded(cls.policy), KEYS: cls.other + cls.owner}
        cls.base = Fixture.fixture(None, cls.registry)
        cls.head = Fixture.fixture(cls.base, {**cls.registry, V: Fixture.payload})
        env = patch.dict(os.environ, GIT_DIR=str(Fixture.repo))
        env.start()
        cls.addClassCleanup(env.stop)
        # Re-read each immutable synthetic Git object once across mutation checks.
        git = patch.object(guard, "git", cache(guard.git))
        git.start()
        cls.addClassCleanup(git.stop)
        cls.old, cls.new = guard.read_snapshot(cls.base), guard.read_snapshot(cls.head)
        cls.changes = guard.compare(cls.old, cls.new)
        car = cls.old["cars"][Fixture.row["carId"]]
        mapping = {k: v for k, v in Fixture.row.items() if k != "revision"}
        body = dict(schema="SafeCarVersionV1", baseCommit=cls.base, catalogSha256=cls.old["jsonSha256"],
                    carSha256=car["sha256"], mappingRevision=3, mapping=mapping, changes={})
        package = guard.encoded(dict(body, sha256=guard.digest(guard.encoded(body))))
        review = rules.review_binding(cls.old, None, Fixture.payload, package, rules.SOURCE_HOSTS)
        cls.payload = dict(
            schema="SafeCarVersionReleaseV1", scope="version-initial-add",
            signatureNamespace="safecar-atlas-version-release", repository=REPO, branch="main",
            baseCommit=cls.base, policyVersion=2, policySha256=guard.digest(cls.registry[POLICY]),
            pubkeysSha256=guard.digest(cls.registry[KEYS]), path=V, mode="100644",
            diffSha256=guard.digest(guard.encoded(cls.changes)), catalogJsonSha256=guard.digest(Fixture.payload),
            review=review, reviewSha256=guard.digest(guard.encoded(review)), reviewerId=OWNER, approverId=OWNER,
            decision="approved", ownerParticipatedInEditing=False, runId="a"*12 + "4abc8" + "b"*15,
            reviewAuditSha256="e"*64, reviewedAt="2026-12-18T10:00:00Z",
            issuedAt="2026-12-18T11:00:00Z", expiresAt="2026-12-18T13:00:00Z")
        cls.payload["reviewEvidenceSha256"] = guard.digest(guard.encoded(dict(
            schema="SafeCarVersionEvidenceV1", runId=cls.payload["runId"], reviewerId=OWNER,
            reviewedAt=cls.payload["reviewedAt"], reviewAuditSha256="e"*64, reviewSha256=cls.payload["reviewSha256"],
            decision="approved", ownerParticipatedInEditing=False)))
        cls.bundle = envelope(guard.encoded(cls.payload))
        cls.receipt = dict(status="PASS_VERSION_AUTHORIZED", baseCommit=cls.base, targetCommit=cls.head,
                           repository=REPO, path=V, mode="100644", proposedSha256=guard.digest(Fixture.payload),
                           bundleSha256=guard.digest(cls.bundle))

    def setUp(self):
        if self._testMethodName != "test_invalid_signature_rejected_by_real_verifier":
            verifier = patch.object(guard, "_verify_ssh_signature", side_effect=AssertionError("unexpected verifier"))
            verifier.start()
            self.addCleanup(verifier.stop)

    def verify(self, bundle=None):
        return guard.verify_version_release(self.base, self.head, REPO,
                                            self.bundle if bundle is None else bundle, now=NOW)

    def test_exact_bytes_and_dedicated_signer_only(self):
        with patch.object(guard, "_verify_ssh_signature") as verifier:
            self.assertEqual(self.verify(), self.receipt)
            verifier.assert_called_once_with(guard.encoded(self.payload), INVALID, self.owner.decode().strip(),
                                             OWNER, guard.VERSION_NAMESPACE)

    def test_invalid_signature_rejected_by_real_verifier(self):
        with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_SIGNATURE_INVALID"):
            self.verify()

    def test_registry_exact_schema_and_isolation(self):
        release = self.policy["versionRelease"]
        for change in (dict(ownerId="fixture-other"), dict(ownerId="*"), dict(repository="*"),
                       dict(scope=guard.CORRECTION), dict(signatureNamespace=self.policy["signatureNamespace"]),
                       dict(delegate="other")):
            with self.subTest(change=change), self.assertRaises(guard.ApprovalError):
                guard.parse_approval_policy(guard.encoded(dict(self.policy, versionRelease=dict(release, **change))))
        for bad in (dict(self.policy, policyVersion=1), dict(self.legacy, policyVersion=2),
                    dict(self.policy, policyVersion=2.0), dict(self.policy, neverApprovableBlockCodes=[
                        *self.policy["neverApprovableBlockCodes"], "VERSION_RELEASE_PENDING"])):
            with self.assertRaises(guard.ApprovalError):
                guard.parse_approval_policy(guard.encoded(bad))
        for keys in (self.other, self.owner, self.other + line(OWNER, guard.VERSION_NAMESPACE, 7),
                     self.other + line(OWNER, self.policy["signatureNamespace"], 8)):
            with self.assertRaises(guard.ApprovalError):
                guard.validate_registry(self.registry[POLICY], keys)

    def test_legacy_and_version_scopes_cannot_cross(self):
        with self.assertRaisesRegex(guard.ApprovalError, "SCOPE_DENIED"):
            guard.verify_approval(self.old, self.new, {}, {}, self.changes, policy_bytes=self.registry[POLICY],
                                  pubkeys_bytes=self.registry[KEYS], bundle_raw=self.bundle)
        with self.assertRaisesRegex(guard.ApprovalError, "SCOPE_DENIED"):
            guard._canonical_payload(guard.encoded(self.payload))
        base = self.fx.fixture(None, {POLICY: guard.encoded(self.legacy), KEYS: self.other})
        head = self.fx.fixture(base, {POLICY: guard.encoded(self.legacy), KEYS: self.other, V: self.fx.payload})
        with self.assertRaisesRegex(guard.ApprovalError, "VERSION_RELEASE_PENDING"):
            guard.verify_version_release(base, head, REPO, self.bundle, now=NOW)

    def test_review_and_full_diff_cannot_drift(self):
        for key in self.payload:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                self.verify(envelope(guard.encoded({k: v for k, v in self.payload.items() if k != key})))
        for key in self.payload["review"]:
            review = dict(self.payload["review"])
            review[key] = True if review[key] == 1 else False
            with self.subTest(review=key), self.assertRaises(ValueError):
                self.verify(envelope(guard.encoded(dict(self.payload, review=review,
                                                        reviewSha256=guard.digest(guard.encoded(review))))))

    def test_reject_wrong_authority_time_and_evidence(self):
        for change in (dict(branch="other"), dict(repository="other/test"), dict(approverId="fixture-other"),
                       dict(reviewerId="fixture-other"), dict(ownerParticipatedInEditing=True),
                       dict(ownerParticipatedInEditing=0), dict(decision="pending"), dict(scope=guard.CORRECTION),
                       dict(runId="0"*32), dict(reviewEvidenceSha256="0"*64), dict(extra=True),
                       dict(reviewedAt="2026-12-18T11:00:01Z"), dict(issuedAt="2026-12-18T12:10:01Z"),
                       dict(expiresAt="2026-12-18T12:00:00Z"), dict(expiresAt="2026-12-28T13:00:00Z"),
                       dict(issuedAt="2026-12-18"), dict(mode="100755"), dict(policyVersion=2.0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.verify(envelope(guard.encoded(dict(self.payload, **change))))

    def test_evidence_cannot_be_substituted_between_runs_or_records(self):
        for change in (dict(runId="f" + self.payload["runId"][1:]), dict(reviewAuditSha256="a"*64),
                       dict(reviewedAt="2026-12-18T10:00:01Z"), dict(reviewEvidenceSha256="a"*64)):
            with self.subTest(change=change), self.assertRaisesRegex(guard.ApprovalError, "VERSION_REVIEW_MISMATCH"):
                self.verify(envelope(guard.encoded(dict(self.payload, **change))))

    def test_ordinary_approval_round_trip_and_policy_isolation(self):
        old, new, modes, changes = self.ordinary
        registries = ((guard.encoded(self.legacy), self.other), (self.registry[POLICY], self.registry[KEYS]))
        for policy, keys in registries:
            payload, _ = guard.build_approval_payload(
                old, new, modes, modes, policy, approver_id="fixture-other", scope_name=guard.CORRECTION,
                reason="Synthetic scope test", ttl_hours=1, now=NOW,
                evidence_refs=[dict(type="official-source", ref="https://example.com/spec", summary="fixture")])
            raw = guard.encoded(payload)
            with patch.object(guard, "_verify_ssh_signature") as verifier:
                for candidate, signers in registries:
                    def check():
                        return guard.verify_approval(old, new, modes, modes, changes, policy_bytes=candidate,
                                                     pubkeys_bytes=signers, bundle_raw=envelope(raw), now=NOW)
                    if candidate == policy:
                        self.assertTrue(check()["verified"])
                        verifier.assert_called_with(raw, INVALID, self.other.decode().strip(),
                                                    "fixture-other", self.legacy["signatureNamespace"])
                    else:
                        with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_POLICY_MISMATCH"):
                            check()
        with self.assertRaisesRegex(guard.ApprovalError, "APPROVAL_UNTRUSTED_APPROVER"):
            guard.verify_approval(old, new, modes, modes, changes, policy_bytes=self.registry[POLICY],
                                  pubkeys_bytes=self.registry[KEYS], now=NOW,
                                  bundle_raw=envelope(guard.encoded(dict(payload, approverId=OWNER))))

    def test_canonical_wire_required(self):
        raw = guard.encoded(self.payload)
        for bundle in (b"", b"x"*32769, self.bundle + b"\n", envelope(b" " + raw), envelope(raw, b"bad"),
                       envelope(b'{"mode":"100644",' + raw[1:]), envelope(b'{"value":NaN}')):
            with self.assertRaises(guard.ApprovalError):
                self.verify(bundle)

    def test_git_only_initial_single_row(self):
        def target(**extra):
            return self.fx.fixture(self.base, {**self.registry, V: self.fx.payload, **extra})

        second = dict(self.fx.row, versionId="v_" + "2"*24, trim="另一合成版本")
        rows = guard.encoded(dict(schema=rules.SCHEMA, revision=2, mappings=[self.fx.row, second]))
        for base, head, repo in ((self.base, self.head, "another/repo"), ("WORKTREE", self.head, REPO),
                                 (self.base, target(**{"note": b"x"}), REPO),
                                 (self.base, target(**{V: b" " + self.fx.payload}), REPO),
                                 (self.base, target(**{V: rows}), REPO),
                                 (self.head, self.fx.fixture(self.head, {**self.registry, V: rows}), REPO)):
            with self.subTest(base=base, head=head), self.assertRaises(ValueError):
                guard.verify_version_release(base, head, repo, self.bundle, now=NOW)

    def test_registration_preserves_existing_grants(self):
        legacy = self.fx.fixture(None, {POLICY: guard.encoded(self.legacy), KEYS: self.other})
        guard.validate_registration_commit(legacy, self.base)
        guard.validate_registration_commit(self.base, legacy)
        for policy, keys in ((dict(self.policy, approvers={}), line(OWNER, guard.VERSION_NAMESPACE, 7)),
                             (dict(self.policy, maxTtlHours=1), self.other + self.owner),
                             (self.policy, line("fixture-other", self.policy["signatureNamespace"], 9) + self.owner)):
            changed = self.fx.fixture(legacy, {POLICY: guard.encoded(policy), KEYS: keys})
            with self.assertRaisesRegex(guard.ApprovalError, "must preserve"):
                guard.validate_registration_commit(legacy, changed)

    def test_rotation_and_revocation_cannot_change_ordinary_grants(self):
        rotated = self.other + line(OWNER, guard.VERSION_NAMESPACE, 9)
        valid = self.fx.fixture(self.base, {POLICY: self.registry[POLICY], KEYS: rotated})
        guard.validate_registration_commit(self.base, valid)
        for policy, keys in ((self.policy, rotated), (self.legacy, self.other)):
            with self.subTest(version=policy["policyVersion"]):
                altered = dict(policy, approvers={"fixture-other": [guard.MIGRATION]})
                mixed = self.fx.fixture(self.base, {POLICY: guard.encoded(altered), KEYS: keys})
                with self.assertRaisesRegex(guard.ApprovalError, "must preserve"):
                    guard.validate_registration_commit(self.base, mixed)

    def test_removed_ordinary_key_cannot_be_reassigned_later(self):
        prior = self.fx.fixture(None, {POLICY: guard.encoded(self.legacy),
                                       KEYS: line("fixture-other", self.legacy["signatureNamespace"], 8)})
        rotated = self.fx.fixture(prior, {POLICY: guard.encoded(self.legacy), KEYS: self.other})
        candidate = self.fx.fixture(rotated, self.registry)
        with self.assertRaisesRegex(guard.ApprovalError, "previously registered ordinary key"):
            guard.validate_registration_commit(rotated, candidate)

    def test_ci_requires_verified_receipt_for_this_comparison(self):
        ns = {}
        exec(self.fx.program.decode().split("\ntry:\n    gate(os.environ", 1)[0], ns)
        env = dict(GITHUB_REPOSITORY=REPO, GITHUB_EVENT_NAME="pull_request", GITHUB_BASE_REF="main",
                   CATALOG_APPROVAL_BUNDLE=b64(self.bundle))
        real_run = subprocess.run
        good = guard.encoded(self.receipt) + b"\n"

        def run(cmd, **kwargs):
            if "verify-version" not in cmd:
                return real_run(cmd, **kwargs)
            self.assertNotIn("CATALOG_APPROVAL_BUNDLE", kwargs["env"])
            self.assertEqual(Path(cmd[5]).read_bytes(), self.fx.files[protection.GUARD])
            self.assertEqual(Path(cmd[5]).with_name("version_catalog.py").read_bytes(),
                             self.fx.files[protection.RULE])
            self.assertEqual(Path(cmd[-1]).read_bytes(), self.bundle)
            self.assertTrue(kwargs["capture_output"])
            return subprocess.CompletedProcess(cmd, rc, stdout=output)

        with patch.object(subprocess, "run", side_effect=run):
            for rc, output in ((0, b""), (0, b"PASS\n"), (1, good), (0, good + b"extra"),
                               (0, good.replace(self.head.encode(), self.base.encode())),
                               (0, good.replace(guard.digest(self.bundle).encode(), b"0"*64))):
                with patch.dict(os.environ, env), self.assertRaisesRegex(SystemExit, "VERSION_RELEASE_PENDING"):
                    ns["gate"](self.base, self.head)
            rc, output = 0, good
            for event in (env, dict(env, GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main")):
                with patch.dict(os.environ, event), patch("builtins.print") as log:
                    ns["gate"](self.base, self.head)
                    log.assert_called_once_with("PASS_VERSION_AUTHORIZED")
            for bad in (dict(env, GITHUB_BASE_REF="other"), dict(env, CATALOG_APPROVAL_BUNDLE="bad"),
                        dict(env, GITHUB_EVENT_NAME="workflow_dispatch"), dict(env, GITHUB_REPOSITORY="")):
                with patch.dict(os.environ, bad), self.assertRaisesRegex(SystemExit, "VERSION_RELEASE_PENDING"):
                    ns["gate"](self.base, self.head)

    def test_cli_writes_exact_receipt_after_verification(self):
        bundle = self.fx.folder / "synthetic-envelope"
        bundle.write_bytes(self.bundle)
        args = ["catalog_guard.py", "verify-version", self.base, self.head, "--repository", REPO,
                "--approval-bundle-file", str(bundle)]
        # argparse checks whether stdout is a terminal on Python 3.14.
        stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        self.addCleanup(stdout.close)
        with patch.object(sys, "argv", args), patch.object(sys, "stdout", stdout), patch.object(
                guard, "datetime", wraps=datetime) as clock, patch.object(guard, "_verify_ssh_signature") as verifier:
            clock.now.return_value = NOW
            self.assertEqual(guard.main(), 0)
            verifier.assert_called_once()
            self.assertEqual(stdout.buffer.getvalue(), guard.encoded(self.receipt) + b"\n")

    def test_actual_ci_rejects_dummy_bundle_without_leaking_it(self):
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-"], cwd=self.fx.repo,
                                env=dict(self.fx.env, BASE_SHA=self.base, TARGET_SHA=self.head,
                                         GITHUB_EVENT_NAME="pull_request", GITHUB_BASE_REF="main",
                                         GITHUB_REPOSITORY=REPO, CATALOG_APPROVAL_BUNDLE=b64(self.bundle)),
                                input=self.fx.program, capture_output=True, timeout=360)
        log = result.stderr + result.stdout
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"VERSION_RELEASE_PENDING", log)
        for private in (OWNER.encode(), self.bundle, b64(self.bundle).encode(), self.payload["runId"].encode()):
            self.assertNotIn(private, log)
