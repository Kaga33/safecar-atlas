"""Tests for scripts/apply_team_patch.py using isolated temporary Git repositories."""
from __future__ import annotations

from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import apply_team_patch as patcher
import backup_catalog as backup
import prepare_team_gallery as gallery


def _make_temp_repo(base_dir: Path) -> tuple[Path, str]:
    repo = base_dir / "repo"
    repo.mkdir()
    for rel in (
        "scripts/catalog_guard.py",
        "scripts/shared_rules.py",
        "scripts/shared_rules.json",
        "scripts/validate_cars.py",
        "scripts/external_paths.py",
        "scripts/apply_team_patch.py",
        "scripts/team_catalog.py",
        "scripts/discontinued_blacklist.json",
        "src/data/cars.json",
    ):
        dest = repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dest)
    shutil.copytree(ROOT / "public" / "images", repo / "public" / "images")

    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.invalid",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.invalid",
    )
    subprocess.run(["git", "init", "--quiet"], cwd=repo, env=env, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, env=env, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "init"], cwd=repo, env=env, check=True)
    raw = (repo / "src" / "data" / "cars.json").read_bytes()
    norm_sha = sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
    return repo, norm_sha


class EuroProtocolTests(unittest.TestCase):
    def test_release_year_is_independent_and_corrections_cannot_relabel_scores(self):
        url = "https://www.euroncap.com/assessments/test/car/42/"
        report = {"agency": "Euro-NCAP", "reportUrl": url, "testYear": 2026,
                  "protocolVersion": "2026版欧规五星规程", "ncapScores": {"stars": 4, "occupantRate": 72},
                  "details": {"additionalNotes": "2026 新四维规程 碰撞防护 撞后救援 碰撞预防 安全驾驶"}}

        def corrected(changes):
            catalog = {"cars": [{"id": "example", "crashTests": [report]}]}
            fields = {"agency": "Euro-NCAP", "reportIndex": 0, "reportUrl": url, **changes}
            result, _, _ = patcher.apply_patch_to_catalog(
                catalog, {"kind": "report", "target": "example", "fields": fields})
            return result["cars"][0]["crashTests"][0]

        revised = corrected({"fix.testYear": 2027, "fix.ncapScores.occupantRate": 82})
        self.assertEqual(revised["testYear"], 2027)
        self.assertEqual(patcher._euro_protocol(revised), "new")
        self.assertEqual(report["testYear"], 2026)
        for changes in ({"fix.protocolVersion": "2027版欧规五星规程"},
                        {"fix.details.additionalNotes": "删除四维说明"},
                        {"fix.ncapScores.occupantRate": 82, "fix.protocolVersion": "2027版欧规五星规程"}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "人工核对"):
                corrected(changes)
        report["protocolVersion"] = "2027版欧规五星规程"
        self.assertEqual(patcher._euro_protocol(report), "unknown")
        self.assertFalse(any(key.startswith("fix.ncapScores.") for key in patcher._allowed_report_fields(report)))
        with self.assertRaisesRegex(ValueError, "人工核对"):
            corrected({"fix.protocolVersion": "2026版欧规五星规程"})
        with self.assertRaisesRegex(ValueError, "不允许修正"):
            corrected({"fix.ncapScores.stars": 5})


class ApplyTeamPatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="safecar-apply-patch-")
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.tmp = Path(cls._tmp.name)
        cls.repo, cls.catalog_sha = _make_temp_repo(cls.tmp)
        cls.cars_path = cls.repo / "src" / "data" / "cars.json"
        cls.orig_cars_bytes = cls.cars_path.read_bytes()
        cls.catalog = json.loads(cls.orig_cars_bytes.decode("utf-8"))
        cls.unverified = next(c for c in cls.catalog["cars"] if c["verificationStatus"] == "unverified")
        cls.verified = next(c for c in cls.catalog["cars"] if c["verificationStatus"] == "community-verified")
        cls.vectors = json.loads((ROOT / "scripts" / "tests" / "team_patch_vectors.json").read_text(encoding="utf-8"))

    def setUp(self):
        self.cars_path.write_bytes(self.orig_cars_bytes)

    def tearDown(self):
        self.cars_path.write_bytes(self.orig_cars_bytes)
        bad = self.repo / "bad_patch.json"
        if bad.exists():
            bad.unlink()

    def _write_patch(self, name: str, payload: dict) -> Path:
        out = self.tmp / name
        out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return out

    def _run(self, patch_file: Path, **kwargs) -> tuple[int, str, str]:
        buf_out, buf_err = io.StringIO(), io.StringIO()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        with patch.dict(os.environ, env, clear=True), patch("sys.stdout", buf_out), patch("sys.stderr", buf_err):
            rc = patcher.run_apply(patch_file, repo_root=self.repo, **kwargs)
        return rc, buf_out.getvalue(), buf_err.getvalue()

    def test_backup_allowlist_covers_apply_script_test_and_vectors(self):
        self.assertTrue(backup.allowed("scripts/apply_team_patch.py"))
        self.assertTrue(backup.allowed("scripts/team_catalog.py"))
        self.assertTrue(backup.allowed("scripts/tests/test_apply_team_patch.py"))
        self.assertTrue(backup.allowed("scripts/tests/team_patch_vectors.json"))

    def test_dry_run_and_apply_unverified_ordinary_and_safety_edit(self):
        patch_file = self._write_patch("edit_unverified.json", {
            "schema": "SafeCarTeamReviewV1",
            "catalogSha256": self.catalog_sha,
            "kind": "edit_car",
            "target": self.unverified["id"],
            "fields": {
                "price.note": "合成价格说明更新",
                "hardware.airbags.note": "合成气囊核对说明",
            },
        })
        before_bytes = self.cars_path.read_bytes()
        rc, out, err = self._run(patch_file, dry_run=True)
        self.assertEqual(rc, 0, err)
        self.assertIn("[DRY-RUN]", out)
        self.assertIn("price.note", out)
        self.assertEqual(self.cars_path.read_bytes(), before_bytes)

        rc2, out2, err2 = self._run(patch_file, dry_run=False)
        self.assertEqual(rc2, 0, err2)
        self.assertIn("[WRITTEN]", out2)
        after = json.loads(self.cars_path.read_text(encoding="utf-8"))
        edited = next(c for c in after["cars"] if c["id"] == self.unverified["id"])
        self.assertEqual(edited["price"]["note"], "合成价格说明更新")
        self.assertEqual(edited["hardware"]["airbags"]["note"], "合成气囊核对说明")
        self.assertEqual(edited["verificationStatus"], "unverified")

    def test_pitfall_preview_and_apply_touch_only_the_selected_item(self):
        car = next(c for c in self.catalog["cars"] if patcher._is_active_car(c)
                   and c["verificationStatus"] == "unverified" and len(c["groupAdvice"]["pitfalls"]) >= 2)
        path, value = "groupAdvice.pitfalls.1", "合成第二条提醒"
        patch_file = self._write_patch("pitfall.json", {
            "schema": "SafeCarTeamReviewV1", "catalogSha256": self.catalog_sha,
            "kind": "edit_car", "target": car["id"], "fields": {path: value},
        })
        rc, out, err = self._run(patch_file, dry_run=True)
        self.assertEqual(rc, 0, err)
        before = json.dumps(car["groupAdvice"]["pitfalls"][1], ensure_ascii=False)
        self.assertIn(f'  - {path}: {before} -> "{value}"', out)
        self.assertEqual(self.cars_path.read_bytes(), self.orig_cars_bytes)

        private = dict(json.loads(patch_file.read_bytes()), title="仅供团队核对", note="合成审核依据")
        with self.assertRaisesRegex(ValueError, "变更单格式无效"):
            self._run(self._write_patch("private.json", private), dry_run=True)
        rc, _, err = self._run(patch_file, dry_run=False)
        self.assertEqual(rc, 0, err)
        expected = json.loads(self.orig_cars_bytes)
        expected["cars"][self.catalog["cars"].index(car)]["groupAdvice"]["pitfalls"][1] = value
        self.assertEqual(json.loads(self.cars_path.read_bytes()), expected)

    def test_pitfalls_use_existing_slots_and_clean_distinct_text(self):
        car = dict(self.unverified, groupAdvice={"pitfalls": ["甲", "乙", "丙"]})
        catalog = {"cars": [car]}
        first, second, third = (f"groupAdvice.pitfalls.{i}" for i in range(3))

        def apply(fields):
            return patcher.apply_patch_to_catalog(catalog, {"kind": "edit_car", "target": car["id"], "fields": fields})

        full = "😀" * 250
        updated, _, diffs = apply({third: full, first: "合成\n提醒"})
        self.assertEqual(updated["cars"][0]["groupAdvice"]["pitfalls"], ["合成\n提醒", "乙", full])
        self.assertEqual(diffs, [(third, "丙", full), (first, "甲", "合成\n提醒")])
        for key in ("groupAdvice.pitfalls", "groupAdvice.pitfalls[0]", "groupAdvice.highlights.0",
                    *(f"groupAdvice.pitfalls.{i}" for i in ("3", "-1", "00", "０", "0.extra", "length"))):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "受限字段"):
                apply({key: "合成提醒"})
        for value in (None, False, 0, [], {}, "", " \ufeff　", "\u2060", "\u00ad", "\ufe0f",
                      "甲\t乙", "甲\r乙", "\ud800", full + "字"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "买前留意"):
                apply({first: value})
        for fields in ({first: " 乙 "}, {first: "乙", second: "甲"}, {first: "新", second: "甲"},
                       {first: "新", second: "\ufeff新 "}, {first: "\u2060乙"},
                       {first: "甲 乙", second: "甲\n 乙"}):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "买前留意"):
                apply(fields)
        with self.assertRaisesRegex(ValueError, "没有实际字段变化"):
            apply({first: "甲"})
        with self.assertRaisesRegex(ValueError, "受限字段"):
            patcher.apply_patch_to_catalog(catalog, {
                "kind": "new_car", "target": patcher.NEW_CAR_EXPORT_TARGET,
                "fields": {"brand": "合成", "model": "新车", "energyType": "ev", "bodyType": "suv", first: "提醒"},
            }, public_id="synth-car-2026")
        self.assertEqual(car["groupAdvice"]["pitfalls"], ["甲", "乙", "丙"])

    def test_team_catalog_accepts_only_unchanged_car_from_matching_ancestor(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            repo, original = _make_temp_repo(folder)
            def git(*args):
                return subprocess.check_output(["git", "-c", "user.name=Test", "-c",
                    "user.email=test@example.invalid", *args], cwd=repo).decode().strip()
            ref = git("rev-parse", "HEAD")
            path = repo / "src/data/cars.json"
            data = json.loads(path.read_bytes())
            target = next(c for c in data["cars"] if c.get("evidenceImages") and patcher._is_active_car(c)
                          and c["groupAdvice"]["pitfalls"]
                          and type(c["hardware"]["airbags"]["baseCount"]) is int
                          and type(c["hardware"]["airbags"]["curtainStandard"]) is bool)
            other = next(c for c in data["cars"] if c["id"] != target["id"])
            other["price"]["note"] = "合成其他车型变更"
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            git("commit", "-qam", "unrelated vehicle only")
            current = path.read_bytes()
            common = {"catalogSha256": original, "target": target["id"], "kind": "edit_car"}
            patch_file = self._write_patch("review.json", dict(common, schema="SafeCarTeamReviewV1", fields={
                "price.note": "核对当前车型", "groupAdvice.pitfalls.0": "合成买前留意",
            }))
            self.assertEqual(patcher.run_apply(patch_file, repo_root=repo, dry_run=True, source_ref=ref), 0)
            with patch.dict(target["groupAdvice"], pitfalls=["已变化", *target["groupAdvice"]["pitfalls"][1:]]):
                with self.assertRaisesRegex(ValueError, "原车型资料已变化"):
                    patcher.review_catalog(common, json.dumps(data).encode(), repo, ref)
            airbags = target["hardware"]["airbags"]
            airbags["baseCount"] = float(airbags["baseCount"])
            patcher.review_catalog(common, json.dumps(data).encode(), repo, ref)
            airbags["curtainStandard"] = int(airbags["curtainStandard"])
            with self.assertRaisesRegex(ValueError, "已变化"):
                patcher.review_catalog(common, json.dumps(data).encode(), repo, ref)
            with self.assertRaisesRegex(ValueError, "摘要不匹配"):
                patcher.review_catalog(common, current, repo, git("rev-parse", "HEAD"))
            with self.assertRaisesRegex(ValueError, "已变化"):
                patcher.review_catalog(dict(common, target=other["id"]), current, repo, ref)
            for kind in ("version", "report", "new_car"):
                with self.assertRaisesRegex(ValueError, "仅支持|只支持"):
                    patcher.review_catalog(dict(common, kind=kind), current, repo, ref)

            img = target["evidenceImages"][0]
            doc = dict(common, schema="SafeCarGalleryReviewV1", proposals=[dict(
                original=img["url"], category="other", source=img.get("source", ""), caption="合成图注")])
            source = self._write_patch("review-gallery.json", doc)
            output = folder / "preview"
            self.assertEqual(gallery.prepare(source, output, root=repo, source_ref=ref), (1, 0))
            review = json.loads((output / "REVIEW.json").read_bytes())
            self.assertEqual(review["catalogSha256"], original)
            self.assertNotEqual(review["currentCatalogSha256"], original)
            self.assertEqual(path.read_bytes(), current)
            self.assertEqual(json.loads(source.read_bytes()), doc)
            (repo / ("public" + img["url"])).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "图片已变化"):
                gallery.prepare(source, folder / "blocked", root=repo, source_ref=ref)
            with self.assertRaisesRegex(ValueError, "图片已变化"):
                patcher.review_catalog(common, self.orig_cars_bytes, repo, ref)

    def test_apply_verified_car_correction_surfaces_manual_review_notice(self):
        patch_file = self._write_patch("edit_verified.json", {
            "schema": "SafeCarTeamReviewV1",
            "catalogSha256": self.catalog_sha,
            "kind": "edit_car",
            "target": self.verified["id"],
            "fields": {
                "price.note": "已核验车型价格备注合成更正",
            },
        })
        rc, out, err = self._run(patch_file, dry_run=False)
        self.assertEqual(rc, 0, err)
        self.assertIn("maintainer-approved-high-risk", out)
        self.assertIn("VERIFIED_FIELD", out)
        after = json.loads(self.cars_path.read_text(encoding="utf-8"))
        edited = next(c for c in after["cars"] if c["id"] == self.verified["id"])
        self.assertEqual(edited["price"]["note"], "已核验车型价格备注合成更正")
        self.assertEqual(edited["verificationStatus"], "community-verified")

    def test_b3_b5_new_car_no_uuid_leak_and_active_catalog_visibility(self):
        fake_uuid = "12345678-9abc-4def-8012-3456789abcde"
        stripped_uuid = fake_uuid.replace("-", "")
        derived_code = "SC-" + stripped_uuid[:8].upper()

        # Legacy UUID-derived target MUST be rejected (B3).
        legacy_patch = self._write_patch("legacy_new_car.json", {
            "schema": "SafeCarTeamReviewV1",
            "catalogSha256": self.catalog_sha,
            "kind": "new_car",
            "target": "car-" + stripped_uuid,
            "fields": {
                "brand": "合成品牌",
                "model": "合成新车",
                "energyType": "ev",
                "bodyType": "suv",
            },
        })
        with self.assertRaisesRegex(ValueError, "new-car-proposal"):
            self._run(legacy_patch, dry_run=True, public_id="synth-brand-new-2026")

        # Valid UUID-free placeholder export with partial unverified hardware fields (null/omitted).
        patch_file = self._write_patch("new_car.json", {
            "schema": "SafeCarTeamReviewV1",
            "catalogSha256": self.catalog_sha,
            "kind": "new_car",
            "target": patcher.NEW_CAR_EXPORT_TARGET,
            "fields": {
                "brand": "合成品牌",
                "model": "合成新车",
                "energyType": "ev",
                "bodyType": "suv",
                "price.msrpMin": 15.98,
                "price.msrpMax": 19.98,
                "hardware.airbags.baseCount": 6,
                "hardware.airbags.testedCount": None,
                "hardware.airbags.curtainStandard": True,
                "hardware.airbags.curtainType": "full",
                "hardware.airbags.knee": None,
                "groupAdvice.oneLiner": "合成新车待核验总结",
                "groupAdvice.recommendedTrim": "待核实",
            },
        })
        # Missing --public-id rejected.
        with self.assertRaises(ValueError):
            self._run(patch_file, dry_run=True)

        rc, out, err = self._run(patch_file, dry_run=False, public_id="synth-brand-new-2026")
        self.assertEqual(rc, 0, err)
        self.assertIn("synth-brand-new-2026", out)
        after_text = self.cars_path.read_text(encoding="utf-8")
        # Zero leakage of request UUID, stripped UUID, or UUID-derived code (B3).
        for forbidden in (fake_uuid, stripped_uuid, derived_code):
            self.assertNotIn(forbidden, after_text)

        after = json.loads(after_text)
        created = next(c for c in after["cars"] if c["id"] == "synth-brand-new-2026")
        self.assertEqual(created["verificationStatus"], "unverified")
        self.assertEqual(created["verificationSource"], "community-submission")
        self.assertEqual(created["dataSourceType"], "community-untested")
        self.assertEqual(created["crashTests"], [])
        self.assertEqual(created["code"], "SC-SYNTH-BRAND-NEW-2026")
        # Placeholder semantics preserved so unverified 0/false are never misleading (B5).
        self.assertIn("占位", created["dataSourceNote"])
        self.assertIn("占位", created["hardware"]["airbags"]["note"])
        self.assertTrue(patcher._is_active_car(created))

        # Explicit --code overrides default public-id-derived code.
        self.cars_path.write_bytes(self.orig_cars_bytes)
        rc_c, _, err_c = self._run(patch_file, dry_run=False, public_id="synth-brand-new-2026", code="SYN-EV-26")
        self.assertEqual(rc_c, 0, err_c)
        created_c = next(c for c in json.loads(self.cars_path.read_text(encoding="utf-8"))["cars"]
                         if c["id"] == "synth-brand-new-2026")
        self.assertEqual(created_c["code"], "SYN-EV-26")

    def test_b4_shared_cross_language_vectors_parity(self):
        hosts = frozenset(self.vectors["allowedHosts"])
        targets = self.vectors["targets"]
        by_id = {c["id"]: c for c in self.catalog["cars"]}

        for vec in self.vectors["existingTargets"]:
            car = by_id[vec["carId"]]
            fields = vec.get("fields", {"price.note": "合成价格说明更新"})
            if vec["kind"] == "report":
                report = car["crashTests"][0]
                fields = {
                    "reportIndex": 0, "agency": report["agency"], "reportUrl": report["reportUrl"],
                    "fix.testedTrim": report["testedTrim"] + "（合成修正）",
                }
            doc = {
                "schema": "SafeCarTeamReviewV1", "catalogSha256": self.catalog_sha,
                "kind": vec["kind"], "target": car["id"], "fields": fields,
            }
            with self.subTest(group="existingTargets", name=vec["name"]):
                if vec["expect"] == "accept":
                    _, cid, diffs = patcher.apply_patch_to_catalog(self.catalog, doc, hosts=hosts)
                    self.assertEqual(cid, car["id"])
                    self.assertTrue(diffs)
                else:
                    with self.assertRaisesRegex(ValueError, vec.get("issue", "退出公开目录")):
                        patcher.apply_patch_to_catalog(self.catalog, doc, hosts=hosts)

        identity = {"brand": "合成", "model": "新车", "energyType": "ev", "bodyType": "suv"}
        for vec in self.vectors["newCarCurtains"]:
            doc = {
                "schema": "SafeCarTeamReviewV1", "catalogSha256": self.catalog_sha,
                "kind": "new_car", "target": patcher.NEW_CAR_EXPORT_TARGET, "fields": {**identity, **vec["fields"]},
            }
            with self.subTest(group="newCarCurtains", name=vec["name"]):
                if vec["expect"] == "accept":
                    updated, cid, _ = patcher.apply_patch_to_catalog(
                        self.catalog, doc, public_id="synth-curtain-2026", hosts=hosts,
                    )
                    airbags = next(c for c in updated["cars"] if c["id"] == cid)["hardware"]["airbags"]
                    if vec["fields"].get("hardware.airbags.curtainType") == "full":
                        self.assertIs(airbags["curtainStandard"], True)
                    else:
                        self.assertIn("占位", airbags["note"])
                else:
                    with self.assertRaisesRegex(ValueError, "气帘"):
                        patcher.apply_patch_to_catalog(self.catalog, doc, public_id="synth-curtain-2026", hosts=hosts)

        # 1. Reference link vectors (domain allowlist, path/query/fragment rules, GAC Toyota exceptions)
        link_car = by_id[targets["linkCarId"]]
        for vec in self.vectors["referenceLinks"]:
            doc = {
                "schema": "SafeCarTeamReviewV1",
                "catalogSha256": self.catalog_sha,
                "kind": "edit_car",
                "target": link_car["id"],
                "fields": {"referenceLinks": [*link_car.get("referenceLinks", []), vec["link"]]},
            }
            with self.subTest(group="referenceLinks", name=vec["name"]):
                if vec["expect"] == "accept":
                    updated, cid, diffs = patcher.apply_patch_to_catalog(self.catalog, doc, hosts=hosts)
                    self.assertEqual(cid, link_car["id"])
                    self.assertTrue(diffs)
                    self.assertEqual(len(updated["cars"]), len(self.catalog["cars"]))
                else:
                    with self.assertRaises(ValueError):
                        patcher.apply_patch_to_catalog(self.catalog, doc, hosts=hosts)

        # 2. Safety tag & curtain conflict vectors
        curtain_car = by_id[targets["curtainCarId"]]
        for vec in self.vectors["safetyTags"]:
            fields = dict(vec["extraFields"])
            if vec["removeStandardCurtain"]:
                fields["safetyTags"] = [t for t in curtain_car["safetyTags"] if t != "standard-curtain-airbag"]
            doc = {
                "schema": "SafeCarTeamReviewV1",
                "catalogSha256": self.catalog_sha,
                "kind": "edit_car",
                "target": curtain_car["id"],
                "fields": fields,
            }
            with self.subTest(group="safetyTags", name=vec["name"]):
                if vec["expect"] == "accept":
                    _, _, diffs = patcher.apply_patch_to_catalog(self.catalog, doc, hosts=hosts)
                    self.assertTrue(diffs)
                else:
                    with self.assertRaises(ValueError):
                        patcher.apply_patch_to_catalog(self.catalog, doc, hosts=hosts)

        # 3. Report correction vectors (agency/protocol scope, star/grade/rate ranges, no-op rejection)
        for vec in self.vectors["reportCorrections"]:
            target_info = targets["reports"][vec["agency"]]
            car = by_id[target_info["carId"]]
            idx = target_info["reportIndex"]
            rep = car["crashTests"][idx]
            fields = {
                "reportIndex": idx,
                "agency": rep["agency"],
                "reportUrl": rep["reportUrl"],
                **vec["fix"],
            }
            if vec.get("useOriginalTestedTrim"):
                fields["fix.testedTrim"] = rep["testedTrim"]
            doc = {
                "schema": "SafeCarTeamReviewV1",
                "catalogSha256": self.catalog_sha,
                "kind": "report",
                "target": car["id"],
                "fields": fields,
            }
            with self.subTest(group="reportCorrections", name=vec["name"]):
                if vec["expect"] == "accept":
                    _, _, diffs = patcher.apply_patch_to_catalog(self.catalog, doc, hosts=hosts)
                    self.assertTrue(diffs)
                else:
                    with self.assertRaises(ValueError):
                        patcher.apply_patch_to_catalog(self.catalog, doc, hosts=hosts)

    def test_report_correction_and_non_mutating_lead_and_version(self):
        car_with_report = next(
            c for c in self.catalog["cars"]
            if c["verificationStatus"] == "unverified" and c.get("crashTests")
        )
        rep = car_with_report["crashTests"][0]
        corr = self._write_patch("report_fix.json", {
            "schema": "SafeCarTeamReviewV1",
            "catalogSha256": self.catalog_sha,
            "kind": "report",
            "target": car_with_report["id"],
            "fields": {
                "reportIndex": 0,
                "agency": rep["agency"],
                "reportUrl": rep["reportUrl"],
                "fix.testedTrim": rep["testedTrim"] + "（合成修正）",
            },
        })
        rc, out, err = self._run(corr, dry_run=False)
        self.assertEqual(rc, 0, err)
        self.assertIn("REPORT_CHANGED", out)

        self.cars_path.write_bytes(self.orig_cars_bytes)
        lead = self._write_patch("report_lead.json", {
            "schema": "SafeCarTeamReviewV1",
            "catalogSha256": self.catalog_sha,
            "kind": "report",
            "target": self.unverified["id"],
            "fields": {
                "agency": "C-IASI",
                "reportUrl": "https://www.ciasi.org.cn/products/show-906.html",
            },
        })
        before = self.cars_path.read_bytes()
        rc_l, out_l, _ = self._run(lead, dry_run=False)
        self.assertEqual(rc_l, 0)
        self.assertIn("碰撞报告线索", out_l)
        self.assertEqual(self.cars_path.read_bytes(), before)

        ver = self._write_patch("version.json", {
            "schema": "SafeCarTeamReviewV1",
            "catalogSha256": self.catalog_sha,
            "kind": "version",
            "target": self.unverified["id"],
            "fields": {
                "modelYear": 2026, "generation": "unknown", "power": "BEV",
                "trim": None, "sourceUrl": "https://www.miit.gov.cn/example",
            },
        })
        rc_v, out_v, _ = self._run(ver, dry_run=False)
        self.assertEqual(rc_v, 0)
        self.assertIn("versions.json", out_v)
        self.assertEqual(self.cars_path.read_bytes(), before)

    def _concurrency_patch(self):
        return self._write_patch("edit_b6.json", {
            "schema": "SafeCarTeamReviewV1",
            "catalogSha256": self.catalog_sha,
            "kind": "edit_car",
            "target": self.unverified["id"],
            "fields": {"price.note": "原子写入测试"},
        })

    def test_concurrent_change_during_fsync_survives_write_and_rollback(self):
        patch_file = self._concurrency_patch()
        real_run, real_fsync = subprocess.run, os.fsync
        external = self.orig_cars_bytes + b"\n"

        def fail_validate(cmd, *args, **kwargs):
            if any("validate_cars.py" in str(part) for part in cmd):
                return subprocess.CompletedProcess(cmd, 1)
            return real_run(cmd, *args, **kwargs)

        for step, message in ((1, "外部修改"), (2, "放弃自动回滚")):
            with self.subTest(step=step):
                self.cars_path.write_bytes(self.orig_cars_bytes)
                calls = 0

                def race(fd):
                    nonlocal calls
                    real_fsync(fd)
                    calls += 1
                    if calls == step:
                        self.cars_path.write_bytes(external)

                with patch.object(patcher.os, "fsync", side_effect=race), \
                     patch.object(patcher.subprocess, "run", side_effect=fail_validate):
                    rc, _, err = self._run(patch_file)
                self.assertEqual(calls, step)
                self.assertEqual(rc, 1)
                self.assertIn(message, err)
                self.assertEqual(self.cars_path.read_bytes(), external)
                self.assertFalse(list(self.cars_path.parent.glob(".cars.json.*.tmp")))

    def test_path_rechecked_after_staging_and_failed_sync_is_safe(self):
        synced = False
        real_verify, real_fsync = patcher._verify_regular_catalog_path, os.fsync

        def mark_synced(fd):
            nonlocal synced
            real_fsync(fd)
            synced = True

        def reject_after_sync(root, path):
            if synced:
                raise ValueError("path changed after fsync")
            real_verify(root, path)

        with patch.object(patcher.os, "fsync", side_effect=mark_synced), \
             patch.object(patcher, "_verify_regular_catalog_path", side_effect=reject_after_sync):
            with self.assertRaisesRegex(ValueError, "path changed after fsync"):
                self._run(self._concurrency_patch())
        with patch.object(patcher.os, "fsync", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self._run(self._concurrency_patch())
        self.assertEqual(self.cars_path.read_bytes(), self.orig_cars_bytes)
        self.assertFalse(list(self.cars_path.parent.glob(".cars.json.*.tmp")))

    def test_repository_lock_excludes_other_process_until_rollback_finishes(self):
        patch_file = self._concurrency_patch()
        real_run, real_fsync = subprocess.run, os.fsync
        attempts = []

        def competing_writer(fd):
            real_fsync(fd)
            result = real_run(
                [sys.executable, "-B", "-X", "utf8", "scripts/apply_team_patch.py", str(patch_file)],
                cwd=self.repo, capture_output=True, encoding="utf-8", timeout=30,
            )
            attempts.append((result.returncode, result.stderr))

        def fail_validate(cmd, *args, **kwargs):
            if any("validate_cars.py" in str(part) for part in cmd):
                return subprocess.CompletedProcess(cmd, 1)
            return real_run(cmd, *args, **kwargs)

        with patch.object(patcher.os, "fsync", side_effect=competing_writer), \
             patch.object(patcher.subprocess, "run", side_effect=fail_validate):
            rc, _, err = self._run(patch_file)
        self.assertEqual(rc, 1)
        self.assertIn("[ROLLBACK]", err)
        self.assertEqual(len(attempts), 2)
        for code, message in attempts:
            self.assertNotEqual(code, 0)
            self.assertIn("仓库补丁锁", message)
        self.assertEqual(self.cars_path.read_bytes(), self.orig_cars_bytes)
        # A fresh writer can acquire the lock immediately. Previews are read-only.
        with patcher._patch_lock(self.repo):
            self.assertEqual(self._run(patch_file, dry_run=True)[0], 0)

    def test_b6_toctou_prewrite_check_and_conditional_rollback(self):
        patch_file = self._concurrency_patch()
        # 1. External concurrent modification between initial read and pre-write re-check MUST abort cleanly.
        external_bytes = self.orig_cars_bytes.replace(b'"version": "2.0.0"', b'"version": "2.0.1"', 1)
        orig_display = patcher.guard.display

        def mutate_before_write(*args, **kwargs):
            self.cars_path.write_bytes(external_bytes)
            return orig_display(*args, **kwargs)

        with patch.object(patcher.guard, "display", side_effect=mutate_before_write):
            rc, _, err = self._run(patch_file, dry_run=False)
        self.assertEqual(rc, 1)
        self.assertIn("外部修改", err)
        self.assertEqual(self.cars_path.read_bytes(), external_bytes)

        # 2. Post-write verification failure when target still holds our candidate MUST restore orig_bytes.
        self.cars_path.write_bytes(self.orig_cars_bytes)
        real_run = subprocess.run

        def fail_validate(cmd, *args, **kwargs):
            if any("validate_cars.py" in str(part) for part in cmd):
                return subprocess.CompletedProcess(args=cmd, returncode=1)
            return real_run(cmd, *args, **kwargs)

        with patch.object(patcher.subprocess, "run", side_effect=fail_validate):
            rc2, _, err2 = self._run(patch_file, dry_run=False)
        self.assertEqual(rc2, 1)
        self.assertIn("[ROLLBACK]", err2)
        self.assertEqual(self.cars_path.read_bytes(), self.orig_cars_bytes)

        # 3. Post-write verification failure when another writer modified cars.json MUST NOT overwrite external write.
        self.cars_path.write_bytes(self.orig_cars_bytes)

        def fail_and_modify(cmd, *args, **kwargs):
            if any("validate_cars.py" in str(part) for part in cmd):
                self.cars_path.write_bytes(external_bytes)
                return subprocess.CompletedProcess(args=cmd, returncode=1)
            return real_run(cmd, *args, **kwargs)

        with patch.object(patcher.subprocess, "run", side_effect=fail_and_modify):
            rc3, _, err3 = self._run(patch_file, dry_run=False)
        self.assertEqual(rc3, 1)
        self.assertIn("放弃自动回滚", err3)
        self.assertEqual(self.cars_path.read_bytes(), external_bytes)

        # 4. Path/symlink check failure before write MUST reject and preserve file.
        self.cars_path.write_bytes(self.orig_cars_bytes)
        calls = {"n": 0}
        real_verify = patcher._verify_regular_catalog_path

        def fail_second_verify(root, path):
            calls["n"] += 1
            if calls["n"] >= 2:
                raise ValueError("link/reparse point: cars.json")
            return real_verify(root, path)

        with patch.object(patcher, "_verify_regular_catalog_path", side_effect=fail_second_verify):
            with self.assertRaisesRegex(ValueError, "link/reparse point"):
                self._run(patch_file, dry_run=False)
        self.assertEqual(self.cars_path.read_bytes(), self.orig_cars_bytes)

    def test_security_rejections_size_limit_in_repo_stale_hash_disallowed_fields_and_bool_int(self):
        # 0. Oversized file (> 64 KiB) rejected via bounded read (Minor #2).
        oversized = self.tmp / "oversized.json"
        oversized.write_bytes(b" " * (patcher.MAX_PATCH_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "64 KiB"):
            self._run(oversized, dry_run=True)

        # 1. Patch inside repo rejected
        inside = self.repo / "bad_patch.json"
        inside.write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            self._run(inside, dry_run=True)

        # 2. Stale catalogSha256 rejected without a matching source commit.
        stale = self._write_patch("stale.json", {
            "schema": "SafeCarTeamReviewV1",
            "catalogSha256": "0" * 64,
            "kind": "edit_car",
            "target": self.unverified["id"],
            "fields": {"price.note": "stale"},
        })
        rc_s, _, err_s = self._run(stale, dry_run=True)
        self.assertEqual(rc_s, 1)
        self.assertIn("目录摘要不匹配", err_s)

        # 3. Protected/disallowed fields rejected
        for bad_fields in (
            {"verificationStatus": "community-verified"},
            {"safetyProfile": {}},
            {"id": "renamed"},
            {"hardware.airbags.baseCount": True},
            {"price.msrpMin": False},
        ):
            bad = self._write_patch("bad.json", {
                "schema": "SafeCarTeamReviewV1",
                "catalogSha256": self.catalog_sha,
                "kind": "edit_car",
                "target": self.unverified["id"],
                "fields": bad_fields,
            })
            with self.subTest(bad_fields=bad_fields), self.assertRaises(ValueError):
                self._run(bad, dry_run=True)


if __name__ == "__main__":
    unittest.main()
