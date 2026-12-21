"""No permissions or catalog files are changed by the whole-car preview."""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "scripts"))
import catalog_guard as guard
import preview_car_verification as preview
import review_car_verification as review


class WholeCarPreviewTest(unittest.TestCase):
    car_id = "sample"
    scope = "国内合成样车，仅本年款两种配置"
    day = "2024-02-29"

    def setUp(self):
        template = guard.loads_strict((ROOT / guard.CATALOG).read_bytes())["cars"][0]
        car = dict(template, id=self.car_id, verificationStatus="unverified",
                   verificationSource="community-submission", crashTests=[],
                   referenceLinks=[dict(type="official-spec", url="https://example.invalid/spec", label="合成依据")],
                   imageUrl="/images/cars/sample.webp", evidenceImages=[])
        for key in ("verifiedAt", "safetyProfile"):
            car.pop(key, None)
        car["groupAdvice"]["consensusLevel"] = "pending-review"
        self.image = "public/images/cars/sample.webp"
        # One changed car among 21 is below the real bulk-safety threshold.
        others = [dict(car, id=f"other-{i}", imageUrl=None) for i in range(20)]
        self.files = {guard.CATALOG: guard.encoded({"cars": [car, *others]}), self.image: b"test"}
        self.modes = {p: "100644" for p in self.files}
        self.engine = Mock(repo_root=Path.cwd(), base_commit="a" * 40)
        self.engine._guard = guard
        self.engine._run_trusted_validate_cars.return_value = (True, [], ["sample"])
        self.policy = {"requiredFileMode": "100644", "neverApprovableBlockCodes": ["VERIFICATION"]}
        registration = patch.object(guard, "_registration", return_value=(self.policy, None))
        registration.start()
        self.addCleanup(registration.stop)
        self.bind_files()
        key = review.review_key(self.old, self.old, self.car_id, self.scope)
        self.notes = {r: {"key": key, "result": "whole"} for r in ("editor", "assistant")}
        self.notes["openIssues"] = 0

    def bind_files(self):
        self.old = guard.snapshot(self.files, self.engine.base_commit)
        self.engine.read_base_snapshot.return_value = self.old, self.files, self.modes

    def inspect(self, raw=None, scope=None):
        return preview.inspect_car(self.engine, self.car_id, scope or self.scope, self.day,
                                   guard.encoded(self.notes) if raw is None else raw)

    def test_full_preview_checks_only_three_changes_and_retains_the_block(self):
        files = copy.deepcopy(self.files)
        before = copy.deepcopy(self.old)
        result = self.inspect()
        self.assertEqual(result["status"], "REVIEW_ONLY")
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["blockedByPolicy"], ["verificationStatus", "verifiedAt"])
        self.assertEqual(result["validationWarnings"], 1)
        self.engine.verify_rules_unmodified.assert_called_once()
        candidate = self.engine._run_trusted_validate_cars.call_args.args[0]
        new = guard.snapshot(candidate, None)
        expected = copy.deepcopy(before["cars"][self.car_id]["record"])
        expected.update(verificationStatus="community-verified", verifiedAt=self.day)
        expected["groupAdvice"]["consensusLevel"] = "unrated"
        self.assertEqual(new["cars"][self.car_id]["record"], expected)
        self.assertEqual(new["images"], before["images"])
        self.assertEqual(self.old, before)
        self.assertEqual(self.files, files)
        self.assertEqual(new["rawSha256"], result["previewCatalogSha256"])
        self.assertNotIn("cars", result)

    def test_different_evidence_scope_revision_or_partial_review_cannot_carry_over(self):
        self.assertTrue(self.inspect(scope="不同年款")["issues"])
        for role in ("editor", "assistant"):
            self.notes[role]["result"] = "partial"
            self.assertTrue(self.inspect()["issues"])
            self.notes[role]["result"] = "whole"
        self.notes["openIssues"] = 1
        self.assertTrue(self.inspect()["issues"])
        self.notes["openIssues"] = 0
        self.engine.base_commit = "b" * 40
        self.bind_files()
        self.assertTrue(self.inspect()["issues"])
        self.engine.base_commit = "a" * 40
        self.files[self.image] += b"changed"
        self.bind_files()
        self.assertTrue(self.inspect()["issues"])
        self.engine._run_trusted_validate_cars.assert_not_called()

    def test_small_fixture_cannot_bypass_bulk_protection(self):
        sample = self.old["cars"][self.car_id]["record"]
        self.files[guard.CATALOG] = guard.encoded({"cars": [sample]})
        self.bind_files()
        with self.assertRaisesRegex(ValueError, "同一车"):
            self.inspect()
        self.engine._run_trusted_validate_cars.assert_not_called()

    def test_only_real_past_or_current_calendar_dates(self):
        for day in ("", "2024-2-2", "2025-02-29", "9999-12-31", "20240229", True, None, 0):
            with self.subTest(day=day), self.assertRaises(ValueError):
                preview.verify_day(day)
        preview.verify_day(self.day)

    def test_failed_validation_or_changed_policy_stops_preview(self):
        self.engine._run_trusted_validate_cars.return_value = False, ["sample"], []
        with self.assertRaises(ValueError):
            self.inspect()
        self.engine._run_trusted_validate_cars.reset_mock()
        self.policy["neverApprovableBlockCodes"] = []
        with self.assertRaises(ValueError):
            self.inspect()
        self.engine._run_trusted_validate_cars.assert_not_called()

    def test_no_credentials_duplicate_keys_or_coerced_zero(self):
        for raw in (b"", b"x" * 4097, b'{"x":0,"x":0}',
                    guard.encoded(dict(self.notes, approved=True)),
                    guard.encoded(dict(self.notes, openIssues=False))):
            with self.assertRaises(ValueError):
                self.inspect(raw=raw)
        self.engine._run_trusted_validate_cars.assert_not_called()

    def test_reject_extra_path_reassignment_duplicate_value_type_and_unblocked_status(self):
        fields = guard.whole_car_fields(self.car_id, self.day)
        structural = [dict(d, kind="car_field") for d in fields]
        changes = [dict(d, path=".".join(d["path"]), code="SAFETY" if i == 0 else "VERIFICATION",
                        block=i > 0) for i, d in enumerate(fields)]

        def check(s, c):
            guard.check_whole_car_changes(self.car_id, self.day, s, c)

        check(structural, changes)
        for edit in (dict(target="other"), dict(path=["price"]), dict(after="reliable")):
            with self.assertRaises(ValueError):
                check([dict(structural[0], **edit), *structural[1:]], changes)
        for altered in (structural[:2], structural + structural[:1]):
            with self.assertRaises(ValueError):
                check(altered, changes)
        for flag in (False, 1, None):
            with self.assertRaises(ValueError):
                check(structural, [*changes[:2], dict(changes[2], block=flag)])

    def test_wrong_head_fails_before_validation(self):
        with self.assertRaises(ValueError):
            preview.preview("0" * 40, self.car_id, self.scope, self.day, guard.encoded(self.notes))


if __name__ == "__main__":
    unittest.main()
