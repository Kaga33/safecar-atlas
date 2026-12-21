import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parents[1]))
import validate_cars as validator


def profile_car():
    sale = {"versionId": "v-1", "scope": {"kind": "all"}}
    url = "https://www.miit.gov.cn/synthetic/spec.pdf"
    source = {"kind": "spec", "ref": {"type": "link", "linkType": "official-spec", "url": url},
              "subject": {"kind": "sale", **sale}, "credit": "official", "review": {"status": "pending"},
              "locator": {"page": 2, "section": "合成配置表 · 甲乙两列", "excerpt": "图例 ● 标配，— 无。示例行"}}
    claim = {"target": {"fieldKey": "hardware.airbags.center"}, "appliesTo": copy.deepcopy(sale),
             "sourceIds": ["s-a"], "review": {"status": "pending"},
             "result": {"kind": "availability", "value": "unknown"}}
    version = {"market": "CN", "modelYear": 2026, "generationId": "g-a", "revisionId": "rev-a",
               "trims": {"t-a": "甲", "t-b": "乙"}, "basisSourceIds": ["s-a"],
               "packages": {"pkg-a": {"name": "合成包", "trimIds": ["t-b"]}}}
    return {"id": "test-car", "referenceLinks": [{"type": "official-spec", "url": url, "label": "合成资料"}],
            "crashTests": [], "safetyTags": [], "verificationStatus": "unverified",
            "hardware": {"airbags": {"center": True, "baseCount": 6, "testedCount": 7, "curtainStandard": False},
                         "activeSafety": {}},
            "safetyProfile": {"schemaVersion": 1, "currentVersionId": "v-1", "seriesId": "series-a",
                              "versions": {"v-1": version}, "sources": {"s-a": source}, "claims": {"c-a": claim}}}


def add_sample(car):
    p = car["safetyProfile"]
    key = "Euro-NCAP:42"
    car["crashTests"].append({"agency": "Euro-NCAP", "testYear": 2025, "testedTrim": "样车",
                              "protocolVersion": "合成规程", "domesticDiffNote": "合成差异说明",
                              "ncapScores": {"stars": 4, "occupantRate": 1, "pedestrianRate": 1, "activeSafetyRate": 1},
                              "reportUrl": "https://www.euroncap.com/assessments/test/car/42/"})
    p["reports"] = {"r-a": {"reportKey": key, "testMarket": "EU", "sampleModelYear": 2025,
                            "sampleTrim": "样车", "comparedTo": copy.deepcopy(p["claims"]["c-a"]["appliesTo"]),
                            "relation": "unknown", "comparedFields": [], "sourceIds": ["s-test", "s-a"]}}
    p["sources"]["s-test"] = {"kind": "crash", "credit": "agency", "review": {"status": "pending"},
                              "ref": {"type": "report", "reportKey": key}, "locator": {"page": 2},
                              "subject": {"kind": "sample", "reportKey": key}}
    return key


def add_photo(car, content):
    url = f"/images/evidence/{car['id']}/test.webp"
    car["evidenceImages"] = [{"url": url, "caption": "合成图片", "category": "other"}]
    car["safetyProfile"]["sources"]["s-img"] = {
        "kind": "photo", "credit": "anonymous", "review": {"status": "pending"},
        "subject": {"kind": "sale", "versionId": "v-1", "scope": {"kind": "all"}},
        "ref": {"type": "image", "url": url, "sha256": hashlib.sha256(content).hexdigest()},
        "locator": {"region": "右下角"}}
    return url


class ProfileContract(unittest.TestCase):
    def setUp(self):
        self.car = profile_car()
        self.p = self.car["safetyProfile"]
        self.claim = self.p["claims"]["c-a"]
        self.src = self.p["sources"]["s-a"]
        self.v = self.p["versions"]["v-1"]

    def checked(self, value="standard"):
        for item in [self.claim, *self.p["sources"].values()]:
            item["review"] = {"status": "checked", "checkedAt": "2024-02-29"}
        self.claim["result"]["value"] = value

    def valid(self):
        validator.validate_safety_profile(self.car)

    def reject(self):
        with self.assertRaises(ValueError):
            self.valid()

    def invalid_values(self, obj, key, values):
        for value in values:
            with self.subTest(key=key, value=value), patch.dict(obj, {key: value}):
                self.reject()

    def test_existing_four_groups_and_omission(self):
        validator.validate_safety_profile({})
        errors, _, stats = validator.validate()
        self.assertEqual(errors, [])
        # Pin the historical population independently of any newly appended cars.
        cars = json.loads(validator.CARS_JSON.read_text(encoding="utf-8"))["cars"]
        ids = [car["id"] for car in cars]
        cohort = "\n".join(sorted(ids[:161])).encode("utf-8")
        self.assertEqual(len(ids[:161]), 161)
        self.assertEqual(hashlib.sha256(cohort).hexdigest(),
                         "cdc0ee2457151ce389e2a9ef81cbdb0f7264b4581972df6292fe4ab7daa06e47")
        self.assertEqual(len(set(ids)), len(ids))
        self.assertEqual(stats["total"], len(cars))
        self.assertEqual(stats["verified"], sum(c["verificationStatus"] == "community-verified" for c in cars))
        self.assertEqual(stats["unverified"], sum(c["verificationStatus"] == "unverified" for c in cars))
        self.assertEqual(stats["verified"] + stats["unverified"], stats["total"])
        self.valid()

    def test_closed_maps_id_and_duplicate_json(self):
        self.invalid_values(self.car, "safetyProfile", [None, [], {}])
        self.invalid_values(self.p, "schemaVersion", [2, True, 1.0, "1"])
        for k in ("versions", "sources", "claims", "reports"):
            self.invalid_values(self.p, k, [[], None, {}, {"__proto__": {}}])
        for node in [self.p, self.claim, self.src, self.v, self.src["ref"], self.claim["target"],
                     self.src["subject"], self.claim["result"], self.claim["appliesTo"]["scope"]]:
            self.invalid_values(node, "extra", [True])
        self.invalid_values(self.p, "seriesId", ["", "Series-a", "__proto__", "series-constructor",
                                                 "series-a.b", "series-Ａ", "series- a", "series-a\n"])
        with self.assertRaises(ValueError):
            json.loads('{"v-a":1,"v-\\u0061":2}', object_pairs_hook=validator._unique_pairs)

    def test_version_package_and_scope(self):
        self.invalid_values(self.p, "currentVersionId", ["v-missing", "constructor", []])
        self.invalid_values(self.v, "market", ["EU", None])
        self.invalid_values(self.v, "modelYear", [True, 123, 12345, "2024", None])
        self.invalid_values(self.v, "basisSourceIds", [[], ["s-z"], ["s-a", "s-a"], ["c-a"]])
        self.invalid_values(self.v, "trims", [{}, {"t-b": " "}, {"t-b": "<img>"}])
        self.invalid_values(self.v["packages"]["pkg-a"], "trimIds", [[], ["t-x"], ["t-a", "t-a"]])
        self.checked("partial")
        self.car["hardware"]["airbags"]["center"] = False
        self.claim["result"]["mode"] = "package"
        scope = {"kind": "package", "packageId": "pkg-a", "trimIds": ["t-b"]}
        self.claim["appliesTo"]["scope"] = scope
        self.valid()
        self.invalid_values(scope, "trimIds", [["t-a"], []])
        self.invalid_values(scope, "packageId", ["pkg-else"])
        self.invalid_values(self.claim["result"], "mode", ["high_trim", "option"])

    def test_review_dates_and_locator(self):
        self.invalid_values(self.src, "review", [{"status": "checked", "checkedAt": d} for d in
                            ["2026-02-29", "2024-13-01", "2026-1-2", True, "0000-01-01"]]
                            + [{"status": "pending", "checkedAt": "2024-05-01"}, {"status": "checked"}])
        self.invalid_values(self.src, "locator", [{}, {"page": 0}, {"page": True}, {"section": "见手册"},
                            {"section": " "}, {"region": "图"}, {"excerpt": "a"*161}, {"section": "a"*121},
                            {"excerpt": "x\nb"}, {"section": "<em>注"}, {"excerpt": "C:\\private"}])

    def test_public_text_spaced_slash_and_path_boundaries(self):
        allowed = [
            "Side chest / pelvis airbag",
            "Side head airbag Side chest / pelvis airbag Centre airbag",
            "Isofix / i-Size",
            "标配 / 选装",
            "标配/选装",
            "前排 / 后排",
            "2024 / 2025",
            "标配\u3000/\u3000选装",
            "Side\u00a0/\u00a0pelvis",
        ]
        for text in allowed:
            with self.subTest(allowed=text):
                validator._public_text(text)
                with patch.dict(self.src["locator"], {"excerpt": text}):
                    self.valid()
        blocked = [
            "/",
            "/ a",
            "a /",
            "a / /",
            "/etc/passwd",
            "see /etc/passwd",
            " /Users/alice/report.pdf",
            "see /Users/alice/report.pdf",
            " /private/secret",
            "see /private/a",
            "//server/share",
            "see //server/share",
            "../secret",
            "see ../a",
            " ./local.json",
            "./local.json",
            "see ./local.json",
            "C:\\Users\\alice\\doc.pdf",
            "file:///C:/a",
        ]
        for text in blocked:
            with self.subTest(blocked=text), self.assertRaises(ValueError):
                validator._public_text(text)
        self.invalid_values(self.src["locator"], "excerpt", blocked)

    def test_same_car_public_only(self):
        self.invalid_values(self.src["ref"], "linkType", ["other", "x"])
        self.invalid_values(self.src["ref"], "url", ["https://www.miit.gov.cn/else"])
        for url in ["http://www.miit.gov.cn/a", "https://127.0.0.1/a", "https://localhost/", "https://wj.qq.com/a",
                    "https://user@www.miit.gov.cn/", "https://www.miit.gov.cn/a?token=x", "https://www.miit.gov.cn.evil.com/",
                    "https://www.miit.gov.cn/%2e%2e/", "https://www.miit.gov.cn/workbench/a"]:
            self.car["referenceLinks"][0]["url"] = self.src["ref"]["url"] = url
            self.reject()

    def test_photo_binding_digest_and_independent_basis(self):
        url = add_photo(self.car, b"photo")
        with tempfile.TemporaryDirectory() as tmp, patch.object(validator, "PUBLIC_DIR", Path(tmp)):
            file = Path(tmp) / url[1:]
            file.parent.mkdir(parents=True)
            file.write_bytes(b"photo")
            self.valid()
            self.invalid_values(self.v, "basisSourceIds", [["s-img"]])
            self.invalid_values(self.p["sources"]["s-img"]["ref"], "url", [url.replace("test-car", "other")])
            self.invalid_values(self.car, "evidenceImages", [[]])
            file.write_bytes(b"replacement")
            self.reject()

    def test_strength_and_legacy(self):
        self.invalid_values(self.claim["result"], "value", ["na", "standard", "absent", True])
        self.invalid_values(self.claim, "sourceIds", [[], ["s-a", "s-a"], ["s-else"], ["c-a"]])
        self.checked()
        self.valid()
        self.invalid_values(self.src, "review", [{"status": "pending"}])
        self.invalid_values(self.src, "kind", ["manual", "crash", "photo"])
        self.invalid_values(self.src, "credit", ["anonymous", "agency"])
        self.invalid_values(self.src["locator"], "excerpt", ["如配备", "标配", "合成注释"])
        self.invalid_values(self.src, "locator", [{"page": 2}])
        self.invalid_values(self.v, "modelYear", ["unknown"])
        self.invalid_values(self.claim["appliesTo"], "scope", [{"kind": "specific", "trimIds": ["t-a"]}])
        self.invalid_values(self.car["hardware"]["airbags"], "center", [False, 1])
        self.checked("absent")
        self.car["hardware"]["airbags"]["center"] = False
        self.valid()
        self.invalid_values(self.car, "safetyTags", [["standard-center-airbag"]])
        self.invalid_values(self.src, "kind", ["notice"])
        self.invalid_values(self.src["locator"], "excerpt", ["没有图例"])

    def test_shape_and_count(self):
        self.checked()
        self.claim["target"]["fieldKey"] = "hardware.airbags.curtainType"
        self.claim["result"] = {"kind": "shape", "value": "short"}
        self.car["hardware"]["airbags"]["curtainType"] = "short"
        self.valid()
        self.invalid_values(self.car["hardware"]["airbags"], "curtainType", ["full", "none"])
        self.claim["target"]["fieldKey"] = "hardware.airbags.baseCount"
        self.claim["result"] = {"kind": "count", "value": "known", "count": 6}
        self.reject()
        self.claim["appliesTo"]["scope"] = {"kind": "entry", "trimIds": ["t-a"]}
        self.valid()
        self.invalid_values(self.claim["result"], "count", [True, 0, 7, 6.0])
        self.invalid_values(self.claim["target"], "fieldKey", ["hardware.airbags.testedCount", "hardware.airbags.note",
                                                              "crashTests", "hardware.airbags.knee"])

    def test_sample_reports_and_bilateral_difference(self):
        key = add_sample(self.car)
        link = self.p["reports"]["r-a"]
        self.valid()
        self.invalid_values(self.p["reports"], "r-b", [copy.deepcopy(link)])
        self.invalid_values(link, "reportKey", ["Euro-NCAP:43"])
        self.invalid_values(link, "comparedFields", [["hardware"], ["crashTests"]])
        self.invalid_values(self.car, "crashTests", [[]])
        self.invalid_values(self.v, "basisSourceIds", [["s-test"]])
        self.checked()
        self.claim.update(target={"fieldKey": "hardware.airbags.testedCount", "reportKey": key},
                          sourceIds=["s-test"], result={"kind": "count", "value": "known", "count": 7})
        self.valid()
        self.invalid_values(self.claim, "sourceIds", [["s-a"]])
        self.invalid_values(self.claim["target"], "reportKey", ["Euro-NCAP:77"])
        self.claim.update(target={"fieldKey": "crashTests.domesticDiffNote", "reportKey": key},
                          result={"kind": "report", "value": "confirmed"})
        link["relation"] = "different"
        self.reject()
        self.claim["sourceIds"].append("s-a")
        self.valid()
        self.invalid_values(link, "testMarket", ["unknown", "CN"])
        self.invalid_values(self.car["crashTests"][0], "domesticDiffNote", [""])

    def test_duplicate_canonical_scope_and_overlap(self):
        self.claim["appliesTo"]["scope"] = {"kind": "specific", "trimIds": ["t-a", "t-b"]}
        other = self.p["claims"]["c-b"] = copy.deepcopy(self.claim)
        other["appliesTo"]["scope"]["trimIds"].reverse()
        self.reject()
        other["appliesTo"]["scope"]["trimIds"].pop()
        self.valid()
        self.checked("absent")
        self.car["hardware"]["airbags"]["center"] = False
        self.reject()

    def test_curtain_standard_and_type_decoupled_profile(self):
        self.checked("standard")
        self.claim["target"]["fieldKey"] = "hardware.airbags.curtainStandard"
        self.car["hardware"]["airbags"]["curtainStandard"] = True

        # curtainStandard=standard allows full / short / unknown / omitted
        for shape in (None, "full", "short", "unknown"):
            with self.subTest(standard_shape=shape):
                airbags = dict(self.car["hardware"]["airbags"])
                if shape is None:
                    airbags.pop("curtainType", None)
                else:
                    airbags["curtainType"] = shape
                with patch.dict(self.car["hardware"], {"airbags": airbags}):
                    self.valid()

        # curtainStandard=standard rejects contradictory none / high-trim-only
        self.invalid_values(self.car["hardware"]["airbags"], "curtainType", ["none", "high-trim-only"])

        # standard-curtain-airbag tag is allowed for full/unknown/omitted, forbidden for short
        for shape in (None, "full", "unknown"):
            airbags = dict(self.car["hardware"]["airbags"])
            if shape is None:
                airbags.pop("curtainType", None)
            else:
                airbags["curtainType"] = shape
            with patch.dict(self.car, {"safetyTags": ["standard-curtain-airbag"]}), \
                    patch.dict(self.car["hardware"], {"airbags": airbags}):
                self.valid()
        with patch.dict(self.car, {"safetyTags": ["standard-curtain-airbag"]}), \
                patch.dict(self.car["hardware"]["airbags"], {"curtainType": "short"}):
            self.reject()

        # curtainStandard=absent allows none / unknown / omitted; rejects full / short / high-trim-only
        self.checked("absent")
        self.car["hardware"]["airbags"]["curtainStandard"] = False
        for shape in (None, "none", "unknown"):
            airbags = dict(self.car["hardware"]["airbags"])
            if shape is None:
                airbags.pop("curtainType", None)
            else:
                airbags["curtainType"] = shape
            with patch.dict(self.car["hardware"], {"airbags": airbags}):
                self.valid()
        self.invalid_values(self.car["hardware"]["airbags"], "curtainType", ["full", "short", "high-trim-only"])

        # curtainStandard=partial allows short / high-trim-only / unknown / omitted; rejects full / none
        self.checked("partial")
        self.claim["result"]["mode"] = "high_trim"
        self.claim["appliesTo"]["scope"] = {"kind": "mid_high", "trimIds": ["t-b"]}
        for shape in (None, "short", "high-trim-only", "unknown"):
            airbags = dict(self.car["hardware"]["airbags"])
            if shape is None:
                airbags.pop("curtainType", None)
            else:
                airbags["curtainType"] = shape
            with patch.dict(self.car["hardware"], {"airbags": airbags}):
                self.valid()
        self.invalid_values(self.car["hardware"]["airbags"], "curtainType", ["full", "none"])

        # curtainType=short allows both curtainStandard=True and curtainStandard=False (without tag)
        self.claim["appliesTo"]["scope"] = {"kind": "all"}
        self.claim["target"]["fieldKey"] = "hardware.airbags.curtainType"
        self.claim["result"] = {"kind": "shape", "value": "short"}
        for std in (True, False):
            for legacy_shape in (None, "unknown", "short"):
                airbags = dict(self.car["hardware"]["airbags"], curtainStandard=std)
                if legacy_shape is None:
                    airbags.pop("curtainType", None)
                else:
                    airbags["curtainType"] = legacy_shape
                with patch.dict(self.car["hardware"], {"airbags": airbags}):
                    self.valid()
            with patch.dict(self.car, {"safetyTags": ["standard-curtain-airbag"]}), \
                    patch.dict(self.car["hardware"]["airbags"], {"curtainStandard": std, "curtainType": "short"}):
                self.reject()
        with patch.dict(self.car["hardware"]["airbags"], {"curtainStandard": True}):
            self.invalid_values(self.car["hardware"]["airbags"], "curtainType", ["full", "none", "high-trim-only"])

        # curtainType=full requires curtainStandard=True
        self.claim["result"] = {"kind": "shape", "value": "full"}
        with patch.dict(self.car["hardware"]["airbags"], {"curtainStandard": True, "curtainType": "full"}):
            self.valid()
        with patch.dict(self.car["hardware"]["airbags"], {"curtainStandard": False, "curtainType": "full"}):
            self.reject()

        # Overlapping (curtainStandard, curtainType) claims:
        # (standard, short) and (standard, full) PASS; (partial, full) and (absent, short/full) FAIL.
        self.car["hardware"]["airbags"]["curtainStandard"] = True
        self.car["hardware"]["airbags"]["curtainType"] = "short"
        self.claim["target"]["fieldKey"] = "hardware.airbags.curtainStandard"
        self.claim["result"] = {"kind": "availability", "value": "standard"}
        self.p["claims"]["c-shape"] = {
            "target": {"fieldKey": "hardware.airbags.curtainType"},
            "appliesTo": {"versionId": "v-1", "scope": {"kind": "all"}},
            "sourceIds": ["s-a"],
            "review": {"status": "checked", "checkedAt": "2024-02-29"},
            "result": {"kind": "shape", "value": "short"},
        }
        self.valid()
        with patch.dict(self.car, {"safetyTags": ["standard-curtain-airbag"]}):
            self.reject()

        self.car["hardware"]["airbags"]["curtainStandard"] = False
        self.car["hardware"]["airbags"]["curtainType"] = "short"
        self.claim["result"] = {"kind": "availability", "value": "partial", "mode": "high_trim"}
        self.claim["appliesTo"]["scope"] = {"kind": "mid_high", "trimIds": ["t-b"]}
        self.valid()
        self.p["claims"]["c-shape"]["result"] = {"kind": "shape", "value": "full"}
        self.reject()
        self.claim["result"] = {"kind": "availability", "value": "absent"}
        self.claim["appliesTo"]["scope"] = {"kind": "all"}
        self.p["claims"]["c-shape"]["result"] = {"kind": "shape", "value": "short"}
        self.reject()


class SyntheticCarFixture:
    def _base_car(self, *, curtain_std: bool, curtain_type: str | None = None,
                  tags: list[str] | None = None, verified: bool = False) -> dict:
        airbags: dict = {
            "baseCount": 6,
            "testedCount": 6,
            "curtainStandard": curtain_std,
            "knee": False,
            "center": False,
            "rearSide": False,
        }
        if curtain_type is not None:
            airbags["curtainType"] = curtain_type
        car: dict = {
            "id": "synth-curtain-2027",
            "brand": "合成品牌",
            "model": "合成车型",
            "code": "SYN-01",
            "imageUrl": None,
            "energyType": "ev",
            "bodyType": "sedan",
            "dataSourceType": "community-untested",
            "verificationStatus": "community-verified" if verified else "unverified",
            "price": {"msrpMin": 12.0, "msrpMax": 15.0, "note": "合成报价"},
            "safetyTags": list(tags or []),
            "keywords": ["合成"],
            "crashTests": [],
            "hardware": {
                "airbags": airbags,
                "seatbelts": {
                    "front": {"type": "火药预紧限力" if verified else "待核实", "dlt": "yes" if verified else "unknown"},
                    "rear": {"type": "仅限力式" if verified else "待核实", "dlt": "no" if verified else "unknown"},
                },
                "bodyStructure": {
                    "highStrengthSteelRatio": None,
                    "hotFormedSteelRatio": None,
                    "frontBumperMaterial": "铝合金" if verified else "待核实",
                },
                "activeSafety": {"aebStandard": True, "l2Standard": False},
                "batterySafety": None,
            },
            "groupAdvice": {
                "oneLiner": "合成一句话安全摘要",
                "consensusLevel": "reliable" if verified else "pending-review",
                "recommendedTrim": "入门版",
                "highlights": [],
                "pitfalls": [],
            },
            "referenceLinks": [],
        }
        if verified:
            car["verifiedAt"] = "2026-12-01"
        return car

    def _run_validate(self, car: dict) -> list[str]:
        payload = {"version": "2.0.0", "updatedAt": "2026-12-15", "cars": [car]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cars_file = root / "cars.json"
            cars_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            with patch.object(validator, "CARS_JSON", cars_file), \
                    patch.object(validator, "PUBLIC_DIR", root), \
                    patch.object(validator, "EVIDENCE_DIR", root / "evidence"):
                errors, _, _ = validator.validate()
                return errors

class GeneralPretensionerTests(SyntheticCarFixture, unittest.TestCase):
    general = "预紧限力式（机构未细分）"

    def test_types_and_dynamic_latch_are_independent_and_exact(self):
        for verified in (False, True):
            car = self._base_car(curtain_std=True, verified=verified, tags=["rear-pretensioner"])
            for row in car["hardware"]["seatbelts"].values():
                row.update(type=self.general, dlt="unknown")
            car["hardware"]["seatbelts"]["rear"]["note"] = "中间座位另查"
            original = copy.deepcopy(car)
            self.assertEqual(self._run_validate(car), [])
            self.assertEqual(car, original)
            for side in ("front", "rear"):
                for field, invalid in (("type", ("预紧限力", self.general + " ", None, False, {}, [])),
                                       ("dlt", ("待核实", None, False, {}, []))):
                    for value in invalid:
                        with self.subTest(side=side, field=field, value=value):
                            bad = copy.deepcopy(car)
                            bad["hardware"]["seatbelts"][side][field] = value
                            errors = self._run_validate(bad)
                            self.assertTrue(any(f"invalid {side} seatbelt {field}" in e for e in errors), errors)

    def test_rear_tag_and_contradiction_rules_still_apply(self):
        car = self._base_car(curtain_std=True, verified=True)
        car["hardware"]["seatbelts"]["front"]["type"] = self.general
        self.assertEqual(self._run_validate(car), [])
        car["hardware"]["seatbelts"]["rear"]["type"] = self.general
        self.assertTrue(any("rear-pretensioner" in e for e in self._run_validate(car)))
        car["safetyTags"].append("rear-pretensioner")
        self.assertEqual(self._run_validate(car), [])
        car["groupAdvice"]["pitfalls"] = ["后排无预紧"]
        self.assertTrue(any("无预紧" in e for e in self._run_validate(car)))
        car["groupAdvice"]["pitfalls"] = []
        car["hardware"]["seatbelts"]["rear"]["type"] = "待核实"
        errors = self._run_validate(car)
        self.assertTrue(any("rear-pretensioner" in e for e in errors))
        self.assertTrue(any("[Group2]" in e for e in errors))

    def test_default_sort_only_uses_confirmed_pretension(self):
        def sample(cid, front, rear="仅限力式"):
            car = self._base_car(curtain_std=True, verified=True)
            car["id"] = cid
            car["hardware"]["seatbelts"]["front"]["type"] = front
            car["hardware"]["seatbelts"]["rear"]["type"] = rear
            if "预紧" in rear:
                car["safetyTags"].append("rear-pretensioner")
            return car

        cars = [sample("basic", "普通锁止式"), sample("general", self.general),
                sample("specific", "火药预紧限力"), sample("rear", "仅限力式", self.general),
                sample("dual", "火药双预紧限力")]
        self.assertEqual([c["id"] for c in validator.sort_like_frontend(cars)],
                         ["dual", "general", "specific", "rear", "basic"])


class VerificationAndSort(SyntheticCarFixture, unittest.TestCase):
    def test_unrated_only_after_whole_car_review(self):
        for verified in (False, True):
            for level in ("benchmark", "reliable", "caution-low-trim", "warning", "unrated",
                          "pending-review", "unknown", None, True, [], {}):
                with self.subTest(verified=verified, level=level):
                    car = self._base_car(curtain_std=True, verified=verified)
                    car["groupAdvice"]["consensusLevel"] = level
                    allowed = level in ("benchmark", "reliable", "caution-low-trim", "warning", "unrated") \
                        if verified else level == "pending-review"
                    self.assertEqual(self._run_validate(car) == [], allowed)

    def test_no_grade_does_not_relax_date_equipment_or_advice_checks(self):
        car = self._base_car(curtain_std=True, verified=True)
        car["groupAdvice"]["consensusLevel"] = "unrated"
        for path, value in (
            ("verifiedAt", ""), ("verifiedAt", "2026-02-29"), ("verifiedAt", "2026-12-01\n"),
            ("verifiedAt", None), ("verifiedAt", 1), ("hardware.airbags.baseCount", 0),
            ("hardware.seatbelts.front.type", "待核实"), ("hardware.seatbelts.rear.type", "待核实"),
            ("groupAdvice.oneLiner", "待群友补充"), ("groupAdvice.consensusLevel", "pending-review"),
        ):
            with self.subTest(path=path, value=value):
                edited = copy.deepcopy(car)
                node = edited
                *parts, last = path.split(".")
                for part in parts:
                    node = node[part]
                node[last] = value
                self.assertTrue(self._run_validate(edited))
        del car["verifiedAt"]
        self.assertTrue(self._run_validate(car))
        pending = self._base_car(curtain_std=True)
        pending["verifiedAt"] = ""
        self.assertTrue(self._run_validate(pending))

    def test_default_sort_ignores_recommendation_but_keeps_review_origin_pin_and_date(self):
        def sample(cid, level="reliable", **values):
            car = self._base_car(curtain_std=True, verified=level != "pending-review")
            car["groupAdvice"]["consensusLevel"] = level
            return dict(car, id=cid, **values)

        same = [sample(grade, grade) for grade in ("warning", "unrated", "caution-low-trim",
                                                  "reliable", "benchmark")]
        self.assertEqual(validator.sort_like_frontend(same), same)
        cars = [sample("original"), sample("tie"), sample("recent", "unrated", verifiedAt="2026-12-02"),
                sample("pinned", pinPriority=0.5), sample("source", verificationSource="community-submission"),
                sample("credit", contributors=[{"name": "合成示例", "items": ["配置"]}]),
                sample("pending", "pending-review", pinPriority=10)]
        self.assertEqual([c["id"] for c in validator.sort_like_frontend(cars)],
                         ["source", "credit", "pinned", "recent", "original", "tie", "pending"])
        for pin in (True, False, "2", float("nan"), float("inf"), float("-inf")):
            with self.subTest(pin=pin):
                neutral = [sample("first"), sample("invalid", pinPriority=pin), sample("last")]
                self.assertEqual(validator.sort_like_frontend(neutral), neutral)


class CurtainGroup3Semantics(SyntheticCarFixture, unittest.TestCase):
    def test_group3_curtain_standard_true_combinations(self):
        # Allowed curtainType values when curtainStandard=True
        for ctype in (None, "full", "short", "unknown"):
            with self.subTest(curtain_type=ctype, tagged=False):
                self.assertEqual(self._run_validate(self._base_car(curtain_std=True, curtain_type=ctype)), [])

        # standard-curtain-airbag allowed for full / unknown / omitted, forbidden for short
        for ctype in (None, "full", "unknown"):
            with self.subTest(curtain_type=ctype, tagged=True):
                errs = self._run_validate(
                    self._base_car(curtain_std=True, curtain_type=ctype, tags=["standard-curtain-airbag"])
                )
                self.assertEqual(errs, [])

        short_tagged = self._run_validate(
            self._base_car(curtain_std=True, curtain_type="short", tags=["standard-curtain-airbag"])
        )
        self.assertTrue(any("curtainType='short' forbids 'standard-curtain-airbag'" in e for e in short_tagged), short_tagged)

        # Forbidden contradictory curtainType values when curtainStandard=True
        for ctype in ("none", "high-trim-only"):
            with self.subTest(bad_curtain_type=ctype):
                errs = self._run_validate(self._base_car(curtain_std=True, curtain_type=ctype))
                self.assertTrue(any(f"curtainType='{ctype}' contradicts curtainStandard=true" in e for e in errs), errs)

    def test_group3_curtain_standard_false_combinations_and_verified_rule(self):
        for ctype in (None, "high-trim-only", "none", "short", "unknown"):
            with self.subTest(curtain_type=ctype):
                self.assertEqual(self._run_validate(self._base_car(curtain_std=False, curtain_type=ctype)), [])

        full_false = self._run_validate(self._base_car(curtain_std=False, curtain_type="full"))
        self.assertTrue(any("curtainType='full' requires curtainStandard=true" in e for e in full_false), full_false)

        tag_false = self._run_validate(
            self._base_car(curtain_std=False, curtain_type="unknown", tags=["standard-curtain-airbag"])
        )
        self.assertTrue(any("curtainStandard=false forbids 'standard-curtain-airbag'" in e for e in tag_false), tag_false)

        # Preserved rule: verified 6+ airbags with curtainStandard=False must explicitly declare short/high-trim-only/none
        for ctype in ("short", "high-trim-only", "none"):
            self.assertEqual(self._run_validate(self._base_car(curtain_std=False, curtain_type=ctype, verified=True)), [])
        for ctype in (None, "unknown"):
            errs = self._run_validate(self._base_car(curtain_std=False, curtain_type=ctype, verified=True))
            self.assertTrue(any("must set curtainType" in e for e in errs), errs)
