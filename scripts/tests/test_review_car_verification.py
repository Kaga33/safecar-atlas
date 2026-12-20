import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "scripts"))
import catalog_guard as guard
import review_car_verification as review


class WholeReviewTest(unittest.TestCase):
    scope = "国内合成样车 · 指定两款，不含后续年款"

    def setUp(self):
        template = guard.loads_strict((ROOT / guard.CATALOG).read_bytes())["cars"][0]
        car = dict(template, id="sample", verificationStatus="unverified", crashTests=[],
                   referenceLinks=[], contributors=[], imageUrl=None, evidenceImages=[])
        for key in ("verifiedAt", "safetyProfile"):
            car.pop(key, None)
        car["groupAdvice"]["consensusLevel"] = "pending-review"
        self.data = {"cars": [car]}
        self.before = self.snapshot()
        self.key = review.review_key(self.before, self.snapshot(), "sample", self.scope)
        self.notes = {r: {"key": self.key, "result": "whole"} for r in ("editor", "assistant")}
        self.notes["openIssues"] = 0

    def snapshot(self):
        return guard.snapshot({guard.CATALOG: guard.encoded(self.data)}, "a" * 40)

    def test_only_a_consistent_whole_review_advances_and_does_not_change_data(self):
        previous = copy.deepcopy(self.before)
        self.assertEqual(review.assess(self.key, self.notes), [])
        self.assertEqual(previous, self.before)
        self.assertEqual(self.before, self.snapshot())

    def test_partial_acceptance_cannot_complete_a_car(self):
        for role in ("editor", "assistant"):
            for result in ("partial", "pending", "changes"):
                notes = copy.deepcopy(self.notes)
                notes[role]["result"] = result
                self.assertTrue(review.assess(self.key, notes))
        self.assertTrue(review.assess(self.key, dict(self.notes, openIssues=1)))

    def test_changed_scope_material_or_vehicle_cannot_inherit_the_review(self):
        shifted = review.review_key(self.before, self.snapshot(), "sample", "另一年款")
        self.assertTrue(review.assess(shifted, self.notes))
        self.data["cars"][0]["price"]["note"] = "合成更正"
        changed = review.review_key(self.before, self.snapshot(), "sample", self.scope)
        self.assertTrue(review.assess(changed, self.notes))
        with self.assertRaises(ValueError):
            review.review_key(self.before, self.snapshot(), "different", self.scope)

    def test_an_apparent_pass_does_not_bypass_the_verification_gate(self):
        self.data["cars"][0].update(verificationStatus="community-verified", verifiedAt="2026-12-20")
        self.data["cars"][0]["groupAdvice"]["consensusLevel"] = "unrated"
        after = self.snapshot()
        self.assertTrue(any(row["code"] == "VERIFICATION" and row["block"]
                            for row in guard.compare(self.before, after)))
        with self.assertRaises(ValueError):
            review.review_key(self.before, after, "sample", self.scope)

    def test_no_zero_by_coercion_or_extra_approval_inputs(self):
        for count in (False, True, None, -1, 0.0, "0", float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                review.assess(self.key, dict(self.notes, openIssues=count))
        for override in (dict(allow=True), dict(editor=None), dict(assistant={"result": "whole"}),
                         dict(editor={"key": self.key, "result": "accepted"})):
            with self.assertRaises(ValueError):
                review.assess(self.key, dict(self.notes, **override))


if __name__ == "__main__":
    unittest.main()
