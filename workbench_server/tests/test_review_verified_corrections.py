"""Regression tests using only a disposable catalog and the existing trusted rules."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parents[2] / "scripts"))
import catalog_guard as guard
import review_verified_corrections as review
from workbench_server.tests.fixtures import create_synthetic_repo


class VerifiedCorrectionReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.repo, cls.rev = create_synthetic_repo(cls.root)
        cls.blob = (cls.repo / guard.CATALOG).read_bytes()
        cls.snapshot = guard.snapshot({guard.CATALOG: cls.blob}, cls.rev)
        cls.policy = guard.parse_approval_policy((cls.repo / guard.APPROVAL_POLICY_PATH).read_bytes())
        cls.cid = next(iter(cls.snapshot["verified"]))

    def setUp(self):
        self.row = dict(carId=self.cid, field="hardware.seatbelts.rear.note",
                        after="仅适用于合成车型", evidence=[1])
        self.request = {
            "schema": review.SCHEMA, "baseCatalogSha256": guard.digest(self.blob),
            "changes": [self.row], "evidenceRefs": [
                dict(type="official-source", ref="https://example.invalid/test", summary="合成依据")
            ],
        }

    def propose(self, **extra):
        return review.propose(guard, self.snapshot, self.blob, self.policy, {**self.request, **extra})

    def inspect_file(self, content):
        path = self.root / "review.json"
        path.write_bytes(content)
        with contextlib.chdir(self.repo):
            return review.review(path, self.rev, self.repo)

    def test_read_only_complete_review(self):
        self.request["changes"].append(dict(self.row, field="hardware.airbags.note",
                                            before="全系标配7气囊", after="合成资料记录"))
        payload = guard.encoded(self.request)
        result = self.inspect_file(payload)
        self.assertEqual(result["status"], "REVIEW_ONLY")
        self.assertEqual(result["requestSha256"], guard.digest(payload))
        self.assertEqual(result["fixedReview"]["scope"], guard.CONFIG_20261219)
        self.assertFalse(result["fixedReview"]["matches"])
        self.assertEqual(result["camryReview"]["scope"], guard.CAMRY_20261220)
        self.assertFalse(result["camryReview"]["matches"])
        self.assertEqual(result["camryReview"]["registeredApprovers"],
                         sum(guard.CAMRY_20261220 in scopes for scopes in self.policy["approvers"].values()))
        self.assertNotEqual(result["previewRawCatalogSha256"], result["baseCatalogSha256"])
        self.assertNotEqual(result["previewRawCatalogSha256"], result["candidateCanonicalCatalogSha256"])
        self.assertEqual(result["fields"], {self.cid: ["hardware.airbags.note", self.row["field"]]})
        self.assertEqual(result["blockingCodeCounts"], {"VERIFIED_FIELD": 2})
        public = json.dumps(result, ensure_ascii=False)
        for private in ("example.invalid", "合成", "signature", "approverId"):
            self.assertNotIn(private, public)
        self.assertEqual((self.root / "review.json").read_bytes(), payload)
        self.assertEqual((self.repo / guard.CATALOG).read_bytes(), self.blob)
        self.assertEqual(subprocess.check_output(["git", "status", "--porcelain"], cwd=self.repo), b"")

    def test_camry_preflight_requires_both_evidence_mapping_and_exact_transition(self):
        self.request["evidenceRefs"].append(
            dict(type="official-source", ref="https://example.invalid/other", summary="另一条合成依据"))
        self.request["changes"].append(dict(self.row, field="hardware.airbags.note",
                                            before="全系标配7气囊", after="合成资料记录", evidence=[2]))
        payload = guard.encoded(self.request)
        with contextlib.chdir(self.repo), tempfile.TemporaryDirectory() as tmp:
            engine = review.TrustedRulesEngine(self.repo, self.rev, Path(tmp))
            # The guard tests exercise the exact three-field transition separately.
            with patch.object(engine._guard, "CAMRY_20261220_REVIEW", guard.digest(payload)), \
                    patch.object(engine._guard, "matches_camry_20261220", return_value=True) as match:
                result = review.inspect_request(engine, payload)
                self.assertTrue(result["camryReview"]["matches"])
                self.assertFalse(result["fixedReview"]["matches"])
                self.assertEqual(result["status"], "REVIEW_ONLY")
                self.assertEqual(match.call_args.kwargs["evidence_refs"], self.request["evidenceRefs"])
                # Same catalog and ordered sources, different links between edits and sources.
                first, second = self.request["changes"]
                first["evidence"], second["evidence"] = second["evidence"], first["evidence"]
                other = review.inspect_request(engine, guard.encoded(self.request))
                self.assertEqual(other["previewRawCatalogSha256"], result["previewRawCatalogSha256"])
                self.assertFalse(other["camryReview"]["matches"])
                match.return_value = False
                self.assertFalse(review.inspect_request(engine, payload)["camryReview"]["matches"])

    def test_stale_or_ambiguous_requests(self):
        for update in (dict(schema=1), dict(baseCatalogSha256="f" * 64), dict(approved=True),
                       dict(changes=[]), dict(changes=[self.row, self.row])):
            with self.subTest(update=update), self.assertRaises(review.ReviewError):
                self.propose(**update)
        for row in (dict(self.row, before=None), dict(self.row, signature="x"),
                    dict(self.row, carId=self.snapshot["order"][1]), dict(self.row, carId="absent")):
            with self.subTest(row=row), self.assertRaises(review.ReviewError):
                self.propose(changes=[row])

    def test_no_other_fields_or_overlapping_edits(self):
        for field in ("price.msrpMin", "keywords", "code", "crashTests.0.testYear", "verificationStatus",
                      "contributors", "evidenceImages", "referenceLinks", "safetyProfile", "hardware"):
            with self.subTest(field=field), self.assertRaises(review.ReviewError):
                self.propose(changes=[dict(self.row, field=field)])
        value = self.snapshot["cars"][self.cid]["record"]["hardware"]["batterySafety"]
        rows = [dict(self.row, field="hardware.batterySafety.note"),
                dict(self.row, field="hardware.batterySafety", before=value, after=dict(value, note="新增"))]
        for changes in (rows, rows[::-1]):
            with self.assertRaisesRegex(review.ReviewError, "交叉"):
                self.propose(changes=changes)

    def test_originals_and_no_op_use_strict_types(self):
        for field, wrong in (("baseCount", True), ("curtainStandard", 1), ("knee", 0)):
            with self.subTest(field=field), self.assertRaisesRegex(review.ReviewError, "原值"):
                self.propose(changes=[dict(self.row, field="hardware.airbags." + field, before=wrong)])
        self.row.update(field="hardware.airbags.baseCount", after=8)
        with self.assertRaises(review.ReviewError):
            self.propose()
        self.row.update(before=7.0, after=7)
        with self.assertRaisesRegex(review.ReviewError, "实际变化"):
            self.propose()
        self.row["after"] = 8
        self.assertEqual(self.propose()[0]["cars"][0]["hardware"]["airbags"]["baseCount"], 8)

    def test_all_references_must_be_valid_and_used(self):
        for indices in ([], [True], [1.0], [0], [2], [1, 1], ["1"]):
            with self.subTest(indices=indices), self.assertRaises(review.ReviewError):
                self.propose(changes=[dict(self.row, evidence=indices)])
        with self.assertRaises(review.ReviewError):
            self.propose(evidenceRefs=self.request["evidenceRefs"] * 2)
        with self.assertRaises(guard.ApprovalError):
            self.propose(evidenceRefs=[dict(self.request["evidenceRefs"][0], summary="")])

    def test_reject_invalid_json_and_bad_candidate(self):
        for payload in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e999}'):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.inspect_file(payload)
        self.row.update(field="hardware.airbags.curtainType", before="full", after="short")
        with self.assertRaises(review.ReviewError):
            self.inspect_file(guard.encoded(self.request))

    def test_require_external_regular_input_and_matching_commit(self):
        for path in (Path("review.json"), self.repo / guard.CATALOG, self.root / ".." / "other"):
            with self.subTest(path=path), self.assertRaises((review.ReviewError, review.WorkbenchError)):
                review.review(path, self.rev, self.repo)
        with self.assertRaises(review.ReviewError):
            self.inspect_file(b"x" * (review.LIMIT + 1))
        path = self.root / "other.json"
        path.write_bytes(b"{}")
        with self.assertRaisesRegex(review.ReviewError, "HEAD"):
            review.review(path, "0" * 40, self.repo)
        linked = self.root / "linked.json"
        os.link(path, linked)
        with self.assertRaises(review.ReviewError):
            review.review(linked, self.rev, self.repo)

    def test_failure_does_not_echo_private_errors(self):
        err = io.StringIO()
        with patch.object(sys, "argv", ["review", self.rev, "test"]), patch.dict(os.environ), \
                patch.object(review, "review", side_effect=ValueError("private info")), \
                contextlib.redirect_stderr(err), contextlib.chdir(Path.cwd()):
            self.assertEqual(review.main(), 1)
        self.assertNotIn("private info", err.getvalue())
