import copy
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parents[1]))
import backup_catalog as backup
import catalog_guard as guard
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
        cars = json.loads(validator.CARS_JSON.read_text(encoding="utf-8"))["cars"]
        self.assertGreater(len(cars), 0)
        ids = [car["id"] for car in cars]
        self.assertTrue(all(isinstance(cid, str) and cid.strip() for cid in ids))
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
        vectors = json.loads(
            (Path(__file__).resolve().parent / "public_text_vectors.json").read_text(encoding="utf-8")
        )
        allowed = vectors["allowed"]
        blocked = vectors["blocked"]
        for must_block in ("token信息", "preview版", "assetId编号", "toKen编号", "aſsetId编号",
                           "accessToken=DEMO", "clientSecret=DEMO"):
            self.assertIn(must_block, blocked)
        for text in allowed:
            with self.subTest(allowed=text):
                validator._public_text(text)
                with patch.dict(self.src["locator"], {"excerpt": text}):
                    self.valid()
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

    def test_photo_reference_needs_a_valid_car_id_and_unversioned_path(self):
        for cid, name in (("tests", "a.webp"), ("test_car", "a.webp"), ("a", "a.webp"),
                          ("a" * 82, "a.webp"), ("test-car", "a.webp?v=1"), ("test-car", "a.v2.webp")):
            car = profile_car()
            car["id"] = cid
            add_photo(car, b"photo")
            url = f"/images/evidence/{cid}/{name}"
            car["evidenceImages"][0]["url"] = car["safetyProfile"]["sources"]["s-img"]["ref"]["url"] = url
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "invalid same-car photo"):
                guard._profile_structure(car, None)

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

    def _run_validate(self, car: dict, files=()) -> list[str]:
        payload = {"version": "2.0.0", "updatedAt": "2026-12-15", "cars": [car]}
        return self._validate_raw(json.dumps(payload, ensure_ascii=False), files)

    def _validate_raw(self, raw: str, files=()) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cars_file = root / "cars.json"
            cars_file.write_text(raw, encoding="utf-8")
            for name in files:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"synthetic test asset")
            with patch.object(validator, "CARS_JSON", cars_file), \
                    patch.object(validator, "PUBLIC_DIR", root), \
                    patch.object(validator, "EVIDENCE_DIR", root / "images/evidence"):
                errors, _, _ = validator.validate()
                return errors


class CatalogValidationTests(SyntheticCarFixture, unittest.TestCase):
    def setUp(self):
        self.car = self._base_car(curtain_std=True, verified=True)
        self.ciasi = {
            "agency": "C-IASI", "testYear": 2025, "protocolVersion": "合成规程", "testedTrim": "样车",
            "reportUrl": "https://www.ciasi.org.cn/products/show-990001.html",
            "summary": {"crashworthinessAndRepair": "P", "occupantSafety": "G+", "pedestrianSafety": "G+",
                        "safetyAssist": "G+"},
        }
        self.cncap = {
            "agency": "C-NCAP", "testYear": 2026, "protocolVersion": "合成规程", "testedTrim": "样车",
            "reportUrl": "https://www.c-ncap.org.cn/evaluation/synthetic",
            "ncapScores": {"stars": 5, "occupantRate": 95, "pedestrianRate": 85, "activeSafetyRate": 92},
        }

    def rejects(self, text):
        errors = self._run_validate(self.car)
        self.assertTrue(any(text in e for e in errors), errors)

    def test_strict_json_numbers_including_exponent_overflow(self):
        ordinary = json.dumps({"cars": [self.car]})
        for token in ("NaN", "Infinity", "-Infinity", "1e999", "-1e999", "1" + "0" * 400):
            with self.subTest(token=token):
                errors = self._validate_raw(ordinary.replace('"msrpMin": 12.0', '"msrpMin": ' + token))
                self.assertIn("non-finite", errors[0])
        for value in (True, False, float("nan"), float("inf"), float("-inf"), 10 ** 400):
            self.assertFalse(validator._is_num(value))
        self.assertEqual(self._validate_raw(ordinary), [])

    def test_invalid_shapes_and_numeric_types_report_errors_without_sorting(self):
        for document in ("null", "[]", "{}", '{"cars":true}', '{"cars":[null]}'):
            with self.subTest(document=document):
                self.assertIn("[Group1]", self._validate_raw(document)[0])
        self.car["crashTests"] = [self.cncap]
        for target, key, values in (
            (self.car, "energyType", [[], {}]), (self.car, "price", [[], False]),
            (self.car, "safetyTags", [[{}], "not an array"]), (self.car, "contributors", [[None]]),
            (self.car, "pinPriority", [True, "1"]), (self.car["price"], "msrpMin", [False, "1"]),
            (self.car["price"], "referenceOtdMin", [True, -1]),
            (self.car["hardware"]["airbags"], "baseCount", ["six", None, True, []]),
            (self.car["hardware"]["airbags"], "testedCount", ["six", False]),
            (self.car["hardware"]["bodyStructure"], "hotFormedSteelRatio", ["20", False, -1, 101]),
            (self.cncap, "testYear", ["year", True, 0]), (self.cncap, "ncapScores", [[1]]),
            (self.cncap["ncapScores"], "stars", [True, "five", 6]),
            (self.cncap["ncapScores"], "occupantRate", [None, "ninety", 101]),
        ):
            for value in values:
                with self.subTest(key=key, value=value), patch.dict(target, {key: value}):
                    self.rejects("[Group1]")

    def test_model_hash_route_is_an_official_spec_not_a_homepage_or_report(self):
        url = "https://vw.faw-vw.com/#/CarParamDetails?vsid=27"
        link = {"type": "official-spec", "label": "配置总览", "url": url}
        self.car.update(referenceLinks=[link])
        self.assertEqual(self._run_validate(self.car), [])
        for change in ({"type": "other"}, {"url": url + "&token=x"},
                       {"url": url.replace("CarParamDetails", "Other")}, {"url": url.split("#")[0]}):
            with self.subTest(change=change), patch.dict(link, change):
                self.rejects("referenceLink")
        self.car.update(crashTests=[dict(self.ciasi, reportUrl=url)])
        self.rejects("reportUrl")

    def test_links_need_a_host_and_report_ids_are_unique_per_vehicle(self):
        link = {"type": "official-spec", "label": "示例", "url": "https://www.gac-toyota.com.cn/specs?car=威兰达"}
        self.car.update(referenceLinks=[link], crashTests=[self.ciasi, self.cncap])
        self.assertEqual(self._run_validate(self.car), [])
        for url in (None, "https:///spec", "https://www.example.org/", "https://[/example",
                    "https://www.example.org:bad/spec", "https://www.example.org/spec\n"):
            with self.subTest(url=url), patch.dict(link, url=url):
                self.rejects("referenceLink")
        for url in ("", None, "https:///report", "https://[/report", self.cncap["reportUrl"]):
            with self.subTest(url=url), patch.dict(self.ciasi, reportUrl=url):
                self.rejects("reportUrl")
        self.car["crashTests"].append(dict(self.cncap, reportUrl=self.cncap["reportUrl"] + "/"))
        self.rejects("duplicate report")
        self.car["crashTests"].pop()
        second = dict(self.car, id="sample-two")
        self.assertEqual(self._validate_raw(json.dumps({"cars": [self.car, second]})), [])

    def test_catalog_footer_text_is_optional_but_must_be_a_string_when_present(self):
        for fields in ({}, {"version": "2.0.0", "disclaimer": "合成说明"}):
            raw = guard.encoded({"cars": [self.car], **fields})
            self.assertEqual(self._validate_raw(raw.decode("utf-8")), [])
            guard.snapshot({guard.CATALOG: raw}, None)
        for key in ("version", "disclaimer"):
            for value in (True, 1, None, [], {"text": "合成说明"}):
                with self.subTest(field=key, bad=value):
                    raw = guard.encoded({"cars": [self.car], key: value})
                    self.assertTrue(any(key in e for e in self._validate_raw(raw.decode("utf-8"))))
                    with self.assertRaisesRegex(ValueError, key):
                        guard.snapshot({guard.CATALOG: raw}, None)

    def test_report_display_text_is_checked_for_every_agency(self):
        euro = dict(self.cncap, agency="Euro-NCAP", protocolVersion="2025版欧规五星规程",
                    reportUrl="https://www.euroncap.com/assessments/mock/example/771/",
                    domesticDiffNote="合成差异说明")
        iihs = {"agency": "IIHS", "testYear": 2025, "protocolVersion": "合成规程", "testedTrim": "样车",
                "reportUrl": "https://www.iihs.org/ratings/vehicle/mock/example/2025",
                "domesticDiffNote": "合成差异说明",
                "iihsSummary": {"award": "None", "smallOverlapFront": "G", "moderateOverlapFront": "A",
                                "sideImpact": "G", "crashPrevention": "A"}}

        def snapshot():
            return guard.snapshot({guard.CATALOG: guard.encoded({"cars": [self.car]})}, None)

        for report in (self.ciasi, self.cncap, euro, iihs):
            self.car["crashTests"] = [report]
            with self.subTest(agency=report["agency"]):
                self.assertEqual(self._run_validate(self.car), [])
                snapshot()
                report.update(trimWarning="合成配置差异", details={"additionalNotes": "补充说明"})
                self.assertEqual(self._run_validate(self.car), [])
                snapshot()
                for obj, key, invalid in (
                    (report, "protocolVersion", ("  ", None, True, {})),
                    (report, "testedTrim", ("  ", None, False, {})),
                    (report, "trimWarning", (True, 1, [], {"text": "合成提示"})),
                    (report, "domesticDiffNote", (False, 1, [], {"text": "合成差异"})),
                    (report, "details", (True, 1, [], "文字")),
                    (report["details"], "additionalNotes", (False, 1, [], {"text": "合成说明"})),
                ):
                    for value in invalid:
                        with self.subTest(field=key, bad=value), patch.dict(obj, {key: value}):
                            self.rejects(key)
                            with self.assertRaisesRegex(ValueError, key):
                                snapshot()
                for field in ("protocolVersion", "testedTrim"):
                    with self.subTest(missing=field), patch.dict(report):
                        del report[field]
                        self.rejects(field)
                        with self.assertRaisesRegex(ValueError, field):
                            snapshot()

    def test_ciasi_identity_uses_a_positive_id_without_leading_zeros(self):
        self.car["crashTests"] = [self.ciasi]
        for token in ("0", "0725", "%30", "%30725", "0%37%32%35"):
            url = f"https://www.ciasi.org.cn/products/show-{token}.html"
            with self.subTest(token=token), patch.dict(self.ciasi, reportUrl=url):
                self.rejects("reportUrl")
                for module in (guard, validator):
                    self.assertIn(":url:", module.report_key(self.ciasi))
        with patch.dict(self.ciasi, reportUrl=self.ciasi["reportUrl"].replace("990001", "%3990001")):
            self.assertEqual(self._run_validate(self.car), [])
            for module in (guard, validator):
                self.assertEqual(module.report_key(self.ciasi), "C-IASI:990001")

    def test_model_metadata_credit_dates_and_quotes_match_the_workbench_contract(self):
        credit = {"name": "合成署名", "items": ["配置"], "date": "2024-02-29"}
        quote = {"date": "2026年初", "source": "合成来源", "priceText": "见说明", "conditions": "合成条件"}
        self.car.update(contributors=[credit], silhouette="suv", dataSourceNote="", syncedAt="2026-01-01")
        self.car["price"]["quotes"] = [quote]

        def snapshot():
            return guard.snapshot({guard.CATALOG: guard.encoded({"cars": [self.car]})}, None)

        self.assertEqual(self._run_validate(self.car), [])
        snapshot()
        for obj, key, invalid in (
            (self.car, "code", (" ", False, {}, None)),
            (self.car, "keywords", ([" "], [{}], None)),
            (self.car["groupAdvice"], "highlights", ([{}], None)),
            (self.car, "silhouette", ("invalid", [], None)),
            (self.car, "syncedAt", ("2026-02-29", "2026-1-2", {}, None)),
            (self.car, "dataSourceNote", ([], True, {}, None)),
            (credit, "date", ("2025-02-29", "2026-1-2", {}, None)),
            (self.car["price"], "quotes", ({}, [None], None)),
            *((quote, field, (True, " ", {}, None)) for field in quote),
        ):
            for value in invalid:
                with self.subTest(key=key, value=value), patch.dict(obj, {key: value}):
                    self.rejects(key)
                    with self.assertRaisesRegex(ValueError, key):
                        snapshot()
        for obj, key in [(self.car, "code"), *((quote, field) for field in quote)]:
            with self.subTest(missing=key), patch.dict(obj):
                del obj[key]
                self.rejects(key)
                with self.assertRaisesRegex(ValueError, key):
                    snapshot()
        with patch.dict(quote, source=None, conditions=None):
            errors = self._run_validate(self.car)
            self.assertTrue(any("source" in error and "conditions" in error for error in errors))
            with self.assertRaisesRegex(ValueError, "source.*conditions"):
                snapshot()

    def test_cover_is_required_but_null_means_no_cover(self):
        self.assertIsNone(self.car["imageUrl"])
        self.assertEqual(self._run_validate(self.car), [])
        guard.snapshot({guard.CATALOG: guard.encoded({"cars": [self.car]})}, None)
        del self.car["imageUrl"]
        self.rejects("imageUrl")
        with self.assertRaisesRegex(ValueError, "imageUrl"):
            guard.snapshot({guard.CATALOG: guard.encoded({"cars": [self.car]})}, None)

    def test_car_id_format_matches_public_id_and_guard(self):
        def snapshot():
            return guard.snapshot({guard.CATALOG: guard.encoded({"cars": [self.car]})}, None)

        for cid in ("0a", "synth-car-2027", "a" * 81):
            with self.subTest(cid=cid), patch.dict(self.car, id=cid):
                self.assertEqual(self._run_validate(self.car), [])
                self.assertIn(cid, snapshot()["cars"])
        for cid in (None, [], 1, "", "a", "a" * 82, "Upper", "-start", "car_id", "车型", "a/b", "valid\n"):
            with self.subTest(cid=cid), patch.dict(self.car, id=cid):
                self.rejects("invalid car id")
                with self.assertRaisesRegex(ValueError, "invalid car id"):
                    snapshot()
        duplicated = guard.encoded({"cars": [self.car, self.car]})
        self.assertTrue(any("Duplicate id" in error for error in self._validate_raw(duplicated.decode("utf-8"))))
        with self.assertRaisesRegex(ValueError, "duplicate car id"):
            guard.snapshot({guard.CATALOG: duplicated}, None)
        del self.car["id"]
        self.rejects("invalid car id")
        with self.assertRaisesRegex(ValueError, "invalid car id"):
            snapshot()

    def test_energy_type_correction_stays_a_hard_redline_even_with_manual_review(self):
        def snapshot(car):
            return guard.snapshot({guard.CATALOG: guard.encoded({"version": "2.0.0", "cars": [car]})}, None)

        for verified in (False, True):
            with self.subTest(verified=verified):
                car = self._base_car(curtain_std=True, verified=verified)
                correction = dict(car, energyType="hybrid")
                self.assertEqual(self._run_validate(correction), [])
                old, new = snapshot(car), snapshot(correction)
                changes = guard.compare(old, new)
                hard, manual = guard.classify_blocking_changes(changes)
                self.assertEqual([(row["code"], row["path"]) for row in hard], [("IDENTITY", "energyType")])
                self.assertEqual(manual, [])
                with patch("builtins.print"):
                    self.assertEqual(guard.display(old, new, changes, False, allow_manual_review=True), 1)

    def test_battery_nullable_object_and_field_types_match_guard(self):
        def snapshot():
            guard.snapshot({guard.CATALOG: guard.encoded({"cars": [self.car]})}, None)

        hardware = self.car["hardware"]
        required = {"chemistry": "合成材料", "packProtection": "合成说明"}
        for value in (None, required, dict(required, cellSupplier="待核实", note="")):
            with self.subTest(battery=value), patch.dict(hardware, batterySafety=value):
                self.assertEqual(self._run_validate(self.car), [])
                snapshot()
        for value in (False, [], {}, {"chemistry": "合成"}, {"packProtection": "合成"},
                      dict(required, chemistry=False), dict(required, chemistry=" "),
                      dict(required, packProtection=[]), dict(required, packProtection=""),
                      dict(required, cellSupplier=0), dict(required, note=None)):
            with self.subTest(battery=value), patch.dict(hardware, batterySafety=value):
                self.rejects("batterySafety")
                with self.assertRaisesRegex(ValueError, "batterySafety"):
                    snapshot()
        del hardware["batterySafety"]
        self.rejects("batterySafety")
        with self.assertRaisesRegex(ValueError, "batterySafety"):
            snapshot()

    def test_public_text_in_links_images_and_credits_is_not_coerced(self):
        link = {"type": "other", "url": "https://example.org/details", "label": "资料"}
        photo = "images/evidence/shared/example.webp"
        image = {"url": "/" + photo + "?v=2", "caption": "合成图"}
        credit = {"name": "合成署名", "items": ["图注"]}
        self.car.update(referenceLinks=[link], evidenceImages=[image], contributors=[credit])

        def snapshot():
            return guard.snapshot({guard.CATALOG: guard.encoded({"cars": [self.car]}),
                                   "public/" + photo: b"fixture"}, None)

        for source in ({}, {"source": ""}, {"source": "合成来源"}):
            with self.subTest(source=source), patch.dict(image, source):
                self.assertEqual(self._run_validate(self.car, [photo]), [])
                snapshot()
        for obj, key in ((link, "label"), (image, "source"), (credit, "name"), (credit, "items")):
            for value in (True, 1, {"text": "内容"}, ["内容"], None):
                bad = [value] if key == "items" else value
                with self.subTest(key=key, value=value), patch.dict(obj, {key: bad}):
                    errors = self._run_validate(self.car, [photo])
                    self.assertTrue(any(key in e for e in errors), errors)
                    with self.assertRaisesRegex(ValueError, key):
                        snapshot()
        for obj, key in ((link, "label"), (credit, "name"), (credit, "items")):
            for bad in (None, ["  "] if key == "items" else "  "):
                with self.subTest(key=key, value=bad), patch.dict(obj):
                    if bad is None:
                        del obj[key]
                    else:
                        obj[key] = bad
                    self.assertTrue(self._run_validate(self.car, [photo]))
                    with self.assertRaisesRegex(ValueError, key):
                        snapshot()

    def test_discontinued_report_ids_independently_blocked(self):
        raw = {"ciasiShowIds": [990001], "cncapEvalIds": ["synthetic"]}
        with tempfile.TemporaryDirectory() as folder, patch.object(validator, "BLACKLIST_JSON", Path(folder) / "ids.json"):
            validator.BLACKLIST_JSON.write_text(json.dumps(raw), encoding="utf-8")
            for report in (self.ciasi, self.cncap):
                with self.subTest(agency=report["agency"]):
                    self.car["crashTests"] = [report]
                    self.rejects("blacklisted report")
            for malformed in ({"ciasiShowIds": [True]}, {"cncapEvalIds": 1}, {"models": [{"0": "a", "1": "b"}]}):
                with self.subTest(malformed=malformed):
                    validator.BLACKLIST_JSON.write_text(json.dumps(malformed), encoding="utf-8")
                    self.rejects("invalid discontinued blacklist")

    def test_tags_are_unique_and_supported_by_the_record(self):
        self.car["safetyTags"] = ["standard-aeb", "standard-aeb"]
        self.rejects("duplicate safetyTags")
        self.car["safetyTags"] = ["standard-center-airbag"]
        self.rejects("standard-center-airbag")
        self.car["hardware"]["airbags"]["center"] = True
        self.assertEqual(self._run_validate(self.car), [])
        self.car["safetyTags"] = ["high-strength-steel-80"]
        for value in (None, 0, 80, True, "unknown"):
            with self.subTest(ratio=value), patch.dict(self.car["hardware"]["bodyStructure"], highStrengthSteelRatio=value):
                self.rejects("high-strength-steel-80")
        self.car["hardware"]["bodyStructure"]["highStrengthSteelRatio"] = 80.1
        self.assertEqual(self._run_validate(self.car), [])

    def test_ciasi_tags_follow_first_report_and_only_the_three_core_grades(self):
        self.car.update(safetyTags=["ciasi-core-all-g", "ciasi-all-g-plus"], crashTests=[self.cncap])
        self.rejects("ciasi-core-all-g")
        self.car["crashTests"].append(self.ciasi)
        self.assertEqual(self._run_validate(self.car), [])
        self.car["crashTests"].append(dict(copy.deepcopy(self.ciasi), testYear=2026,
                                           reportUrl="https://www.ciasi.org.cn/products/show-990002.html"))
        for key in ("occupantSafety", "pedestrianSafety", "safetyAssist"):
            with self.subTest(key=key), patch.dict(self.ciasi["summary"], {key: "G"}):
                self.rejects("ciasi-all-g-plus")
                with patch.dict(self.car, safetyTags=["ciasi-core-all-g"]):
                    self.assertEqual(self._run_validate(self.car), [])
                self.ciasi["summary"][key] = "A"
                self.rejects("ciasi-core-all-g")

    def test_images_validate_the_same_spelling_at_both_public_boundaries(self):
        car = self._base_car(curtain_std=False)
        cover = "images/cars/synth-curtain-2027.webp"
        photo = "images/evidence/synth-curtain-2027/display.webp"
        files = [cover, photo]
        image = {"url": "/" + photo + "?v=7", "caption": "合成图"}
        car.update(imageUrl="/" + cover + "?v=12", evidenceImages=[image])
        assets = {"public/" + f: b"mock" for f in files}

        def snapshot():
            return guard.snapshot({guard.CATALOG: guard.encoded({"cars": [car]}), **assets}, None)

        self.assertEqual(self._run_validate(car, files), [])
        snap = snapshot()
        for f, url in zip(files, (car["imageUrl"], image["url"])):
            self.assertEqual(snap["images"]["public/" + f]["references"], [[car["id"], url]])
        for target, key, f, other in ((car, "imageUrl", cover, photo), (image, "url", photo, cover)):
            for url in ("https://example.org/" + f, "//example.org/" + f, "/" + other, "/" + f + "#fragment",
                        "/" + f + "?v=a", "/" + f + "?v=1&x=3", "/" + f + "\n", "/images/../sample.webp",
                        "/images/cars/preview-illustration.webp", "/images/cars/nul.webp", "", False):
                with self.subTest(key=key, url=url), patch.dict(target, {key: url}):
                    self.assertTrue(self._run_validate(car, files))
                    with self.assertRaises(ValueError):
                        snapshot()
        with patch.dict(image, url=None):
            self.assertTrue(self._run_validate(car, files))
            with self.assertRaises(ValueError):
                snapshot()
        self.assertTrue(self._run_validate(car, [cover]))
        car["evidenceImages"] = []
        self.assertIn("Orphaned", self._run_validate(car, files)[0])

    def test_image_file_names_match_backup_and_guard_even_without_references(self):
        catalog = {guard.CATALOG: guard.encoded({"cars": [self.car]})}
        for path in ("images/cars/vw-id.4.webp", "images/cars/Upper.webp", "images/cars/合成.webp",
                     "images/evidence/tests/file.webp", "images/evidence/__tests__/file.webp",
                     "images/evidence/Upper/file.webp", "images/evidence/目录/file.webp",
                     "images/evidence/car/detail.v2.webp"):
            with self.subTest(path=path):
                self.assertFalse(backup.allowed("public/" + path))
                with self.assertRaisesRegex(ValueError, "invalid catalog image file"):
                    guard.snapshot({**catalog, "public/" + path: b"mock"}, None)
                evidence = path.startswith("images/evidence/")
                url = "/" + path + "?v=1"
                with self.assertRaisesRegex(ValueError, "invalid catalog image URL"):
                    guard.catalog_image_path(url, evidence=evidence)
                with self.assertRaisesRegex(ValueError, "invalid catalog image URL"):
                    validator._image_file(url, evidence=evidence)
        for path in ("public/images/cars/id-4.webp", "public/images/cars/mock-illustration.webp",
                     "public/images/evidence/tests-1/detail_v2.webp"):
            with self.subTest(path=path):
                self.assertTrue(backup.allowed(path))
                self.assertIn(path, guard.snapshot({**catalog, path: b"mock"}, None)["images"])

    def test_evidence_paths_reserve_only_the_test_directories(self):
        for folder in ("test", "tests-1", "tests", "__tests__"):
            file = f"images/evidence/{folder}/example.webp"
            url = "/" + file + "?v=3"
            self.car["evidenceImages"] = [{"url": url, "caption": "合成图"}]
            with self.subTest(folder=folder):
                errors = self._run_validate(self.car, [file])
                if folder in ("tests", "__tests__"):
                    self.assertTrue(any("evidenceImages[0]" in error for error in errors), errors)
                    with self.assertRaises(ValueError):
                        guard.catalog_image_path(url, evidence=True)
                else:
                    self.assertEqual(errors, [])
                    self.assertEqual(guard.catalog_image_path(url, evidence=True), "public/" + file)

    def test_hardlinked_images_and_catalog_are_rejected_before_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            photo = root / "images/evidence/sample/sample.webp"
            photo.parent.mkdir(parents=True)
            catalog = root / "cars.json"
            catalog.write_bytes(guard.encoded({"cars": [self.car]}))
            os.link(catalog, photo)
            with patch.object(validator, "PUBLIC_DIR", root), patch.object(validator, "CARS_JSON", catalog):
                with self.assertRaisesRegex(ValueError, "link"):
                    validator._image_file("/images/evidence/sample/sample.webp", evidence=True)
                self.assertIn("link", validator.validate()[0][0])
            for path in (catalog, photo):
                with self.assertRaisesRegex(ValueError, "link"):
                    guard.regular(path)

    def test_image_walk_rejects_reparse_points_and_links_before_descending(self):
        original = Path.lstat
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "images/evidence/sample"
            path.mkdir(parents=True)
            (path / "sample.webp").write_bytes(b"synthetic photo")
            with patch.object(validator, "PUBLIC_DIR", root), patch.object(validator, "EVIDENCE_DIR", root / "images/evidence"):
                for bad in (root, root / "images", path, path / "sample.webp"):
                    for mode, attr in ((stat.S_IFLNK, 0), (stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT)):
                        def lstat(item):
                            if item == bad:
                                return SimpleNamespace(st_mode=mode, st_file_attributes=attr)
                            return original(item)
                        with self.subTest(bad=bad, attr=attr), patch.object(Path, "lstat", lstat):
                            with self.assertRaises(ValueError):
                                validator._image_file("/images/evidence/sample/sample.webp", evidence=True)
                            with self.assertRaises(ValueError):
                                list(validator._evidence_files())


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
