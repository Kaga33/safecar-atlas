"""Standard-library isolation tests and optional real-library tests with offline transports."""
import contextlib
import copy
from importlib.util import find_spec
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.append(str(Path(__file__).resolve().parents[1]))
import candidate_output as output
import catalog_guard as guard

with patch.dict(sys.modules, {k: MagicMock() for k in ("httpx", "PIL", "bs4")}):
    import sync_ciasi as ci
    import sync_cncap as cn
    import sync_overseas as overseas
    import fetch_car_images as images


class Isolated(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.temp = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.root = self.temp / "project"
        self.root.mkdir()
        self.folder = self.temp / "review"
        self.catalog = self.root / "cars.json"
        self.raw = guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG]
        self.catalog.write_bytes(self.raw)
        self.data = json.loads(self.raw)
        self.old_image = self.root / (self.data["cars"][0]["id"] + ".webp")
        self.old_image.write_bytes(b"original")
        stack.enter_context(patch.object(output, "ROOT", self.root))
        stack.enter_context(patch.object(images, "OUT_DIR", self.root))
        stack.enter_context(patch("time.sleep"))
        for module in (ci, cn, overseas, images):
            stack.enter_context(patch.object(module, "CARS_JSON", self.catalog))
            stack.enter_context(patch.object(module, "request_with_retry", return_value=MagicMock(status_code=200)))

    def tearDown(self):
        self.assertEqual(self.raw, self.catalog.read_bytes())
        self.assertEqual(b"original", self.old_image.read_bytes())
        self.assertEqual(set(self.root.iterdir()), {self.old_image, self.catalog})

    def invoke(self, module, *args):
        with patch.object(sys, "argv", ["collector", *args]), contextlib.redirect_stdout(io.StringIO()):
            module.main()

    def test_paths_and_no_overwrite(self):
        for p in (Path("relative"), self.root, self.root / "new", self.temp, self.temp / ".." / "new"):
            with self.assertRaises((OSError, ValueError)):
                output.Candidates(p)
        review = output.Candidates(self.folder)
        content = self.webp_fixture()
        review.write("a.webp", content)
        with self.assertRaises(FileExistsError):
            review.write("a.webp", content)
        self.assertEqual((self.folder / "a.webp").read_bytes(), content)
        with self.assertRaises(FileExistsError):
            output.Candidates(self.folder)
        with self.assertRaises(ValueError):
            review.write("../cars.json", b"x")

    def test_candidates_stay_outside_all_worktrees_at_creation_and_write(self):
        for kind in ("checkout", "linked"):
            other = self.temp / kind
            nested = other / "nested"
            nested.mkdir(parents=True)
            marker = other / ".git"
            marker.mkdir() if kind == "checkout" else marker.touch()
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                output.Candidates(nested / "review")
            self.assertEqual(list(nested.iterdir()), [])
        review = output.Candidates(self.folder)
        (self.folder / ".git").touch()
        with self.assertRaises(ValueError):
            review.write("candidate.json", b"{}")
        self.assertFalse((self.folder / "candidate.json").exists())

    def test_symlink(self):
        link = self.temp / "alias"
        dest = self.temp / "external"
        dest.mkdir()
        with contextlib.ExitStack() as stack:
            try:
                link.symlink_to(dest, target_is_directory=True)
            except OSError as exc:
                if os.name != "nt" or getattr(exc, "winerror", None) != 1314:
                    raise
                # Windows without symlink privileges. Exercise the exact lstat
                # branch here and a real directory junction in test_junction.
                link.mkdir()
                original = Path.lstat

                def lstat(item):
                    if item == link:
                        return os.stat_result((stat.S_IFLNK,) + (0,) * 9)
                    return original(item)

                stack.enter_context(patch.object(Path, "lstat", lstat))
            else:
                self.assertTrue(link.samefile(dest))
            with self.assertRaisesRegex(ValueError, "link/reparse point"):
                output.Candidates(link / "child")
        self.assertEqual(list(link.iterdir()), [])
        self.assertEqual(list(dest.iterdir()), [])

    @unittest.skipUnless(os.name == "nt", "Windows junction")
    def test_junction(self):
        link = self.temp / "junction"
        dest = self.temp / "external"
        dest.mkdir()
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                        "New-Item -ItemType Junction -Path $env:TEST_LINK -Target $env:TEST_DEST -ErrorAction Stop | Out-Null"],
                       env={**os.environ, "TEST_LINK": str(link), "TEST_DEST": str(dest)}, check=True)
        self.assertTrue(link.samefile(dest))
        with self.assertRaisesRegex(ValueError, "link/reparse point"):
            output.Candidates(link / "child")
        self.assertEqual(list(dest.iterdir()), [])

    def test_empty_and_network_failure(self):
        for module, api, empty in ((ci, "parse_list_entries", ([], [])), (cn, "fetch_cncap_list", ([], [])),
                                   (overseas, "fetch_euroncap_index", {})):
            with self.subTest(module=module.__name__), patch.object(module, api, return_value=empty):
                with self.assertRaises(SystemExit):
                    self.invoke(module, *(["--agencies", "euroncap"] if module is overseas else []))
            with patch.object(module, api, side_effect=TimeoutError), self.assertRaises(TimeoutError):
                self.invoke(module, "--dry-run")

    def test_ciasi_preview_and_partial(self):
        record = next(t for c in self.data["cars"] for t in c["crashTests"]
                      if t["reportUrl"].endswith("show-974.html"))
        entry = {
            "show_id": 974,
            "report_url": record["reportUrl"],
            "raw_brand": "理想",
            "raw_model": "理想 L6",
            "year": 2024,
            "summary": record["summary"],
            "list_protocols": ["2023版规程"],
        }
        detail = {
            "trims": [],
            "tested_msrp": None,
            "sub_ratings": {
                k: v for k, v in record.get("details", {}).items() if k != "additionalNotes"
            },
            "protocol_mentions": ["2023版规程"],
        }
        entries = [entry]
        with patch.object(ci, "parse_list_entries", return_value=(entries, [])), \
             patch.object(ci, "parse_detail_page", return_value=detail) as parse:
            self.invoke(ci)
            self.assertFalse(self.folder.exists())
            years = self.temp / "years"
            self.invoke(ci, "--min-year", "2024", "--max-year", "2025", "--candidate-dir", str(years))
            proposal = json.loads((years / "candidate.json").read_bytes())
            self.assertEqual(proposal["scope"]["yearRange"], [2024, 2025])
            self.assertIsNone(proposal["scope"]["limit"])
            self.assertTrue(proposal["limited"] and proposal["incomplete"] and proposal["reviewRequired"])
            self.assertEqual(proposal["counts"]["succeeded"], 1)
            # Safe C-IASI sync preserves all existing reports; missing must now be 0.
            self.assertEqual(proposal["counts"]["missing"], 0)
            self.assertEqual(proposal["missingAssignments"], [])
            self.assertEqual(proposal["proposedCatalog"], self.data)
            entries.append(dict(entry, show_id=975, report_url="https://www.ciasi.org.cn/products/show-975.html"))
            parse.side_effect = [detail, TimeoutError()]
            with self.assertRaisesRegex(SystemExit, "未生成候选"):
                self.invoke(ci, "--candidate-dir", str(self.folder))
            self.assertFalse((self.folder / "candidate.json").exists())

    def test_candidate_finish_still_detects_artificially_removed_report(self):
        damaged = json.loads(self.raw)
        target_car = next(c for c in damaged["cars"] if any(t["agency"] == "C-IASI" for t in c["crashTests"]))
        removed_test = next(t for t in target_car["crashTests"] if t["agency"] == "C-IASI")
        target_car["crashTests"].remove(removed_test)
        review = output.Candidates(self.folder)
        with contextlib.redirect_stdout(io.StringIO()):
            review.finish(
                damaged,
                self.data,
                scope={"agencies": ["C-IASI"], "yearRange": [2021, 2026], "limit": None},
                successes={"C-IASI": 1},
                failed=0,
            )
        manifest = json.loads((self.folder / "candidate.json").read_bytes())
        self.assertTrue(manifest["incomplete"] and manifest["reviewRequired"])
        self.assertEqual(manifest["counts"]["missing"], 1)
        self.assertEqual(manifest["missingAssignments"], [[target_car["id"], guard.report_key(removed_test)]])

    def test_cncap_parse_failure(self):
        cn.request_with_retry.return_value.json.return_value = {"data": {}}
        with patch.object(cn, "fetch_cncap_list", return_value=([{"eid": "fixture", "listCarName": "x"}], [])), \
             patch.object(cn, "parse_detail_record", side_effect=ValueError) as parse:
            with self.assertRaisesRegex(SystemExit, "未生成候选"):
                self.invoke(cn, "--candidate-dir", str(self.folder))
            self.assertFalse((self.folder / "candidate.json").exists())
            parse.assert_called_once()

    def test_overseas_limit_and_candidate(self):
        car = next(c for c in self.data["cars"] if any(t["agency"] == "IIHS" for t in c["crashTests"]))
        test = next(t for t in car["crashTests"] if t["agency"] == "IIHS")
        overseas.request_with_retry.return_value.url = test["reportUrl"]
        with patch.object(overseas, "IIHS_CAR_MAP", {car["id"]: test["reportUrl"].removeprefix(overseas.IIHS_BASE)}), \
             patch.object(overseas, "parse_iihs_page", return_value=(test, {})):
            self.invoke(overseas, "--agencies", "iihs", "--limit", "1", "--candidate-dir", str(self.folder))
            subset = self.temp / "subset"
            self.invoke(overseas, "--agencies", "iihs", "--candidate-dir", str(subset))
            restricted = json.loads((subset / "candidate.json").read_bytes())
            self.assertIsNone(restricted["scope"]["limit"])
            self.assertTrue(restricted["limited"] and restricted["incomplete"])
            self.assertEqual(restricted["proposedCatalog"], self.data)
            self.assertEqual(restricted["missingAssignments"], [])
            self.assertEqual(restricted["counts"]["compared"], 1)
            self.assertTrue(restricted["audit"]["unobservedAssignments"])
        candidate = json.loads((self.folder / "candidate.json").read_bytes())
        self.assertTrue(candidate["limited"] and candidate["reviewRequired"])
        self.assertNotIn("cars", candidate)
        self.assertTrue(candidate["incomplete"])
        self.assertEqual(candidate["scope"]["agencies"], ["IIHS"])
        self.assertEqual(candidate["scope"]["yearRange"], [2023, 2027])
        self.assertEqual(candidate["scope"]["limit"], 1)
        self.assertEqual(candidate["counts"]["succeeded"], 1)
        self.assertEqual(candidate["counts"]["failed"], 0)
        self.assertEqual(candidate["counts"]["missing"], len(candidate["missingAssignments"]))

    def test_limit_rejected_before_output_or_request(self):
        for module in (ci, cn, overseas, images):
            module.request_with_retry.side_effect = AssertionError("request before limit validation")
            for limit in ("-1", "0"):
                dest = self.temp / (module.__name__ + limit)
                with self.subTest(module=module.__name__, limit=limit), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as exc:
                        self.invoke(module, "--candidate-dir", str(dest), "--limit", limit)
                    self.assertEqual(exc.exception.code, 2)
                    self.assertFalse(dest.exists())
                    module.request_with_retry.assert_not_called()

    def test_cncap_incomplete_pages(self):
        first = {"data": {"pages": 2, "current": 1, "records": [{"evaluationId": "fixture"}]}}
        for bad in ({"error": "no data"}, {"code": 500, **first}, {"data": {"records": []}},
                    {"data": {"pages": 2, "records": []}}, first,
                    {"data": {"pages": 1, "records": [{"evaluationId": "next"}]}},
                    {"data": {"pages": 2, "current": 2, "records": [{}]}}):
            with self.subTest(response=bad):
                cn.request_with_retry.return_value.json.side_effect = [first, bad]
                with self.assertRaises(ValueError):
                    cn.fetch_cncap_list(None, ["2024"])

    def test_cncap_empty_and_valid_pagination(self):
        def page(n, eid):
            return {"data": {"pages": 2, "current": n, "total": 2, "records": [{"evaluationId": eid}]}}
        cn.request_with_retry.return_value.json.side_effect = [
            {"data": {"pages": 0, "records": [], "total": 0}}, page(1, "one"), page(2, "two")]
        self.assertEqual(cn.fetch_cncap_list(None, ["2024"]), ([], []))
        self.assertEqual([r["eid"] for r in cn.fetch_cncap_list(None, ["2024"])[0]], ["one", "two"])

    def test_cncap_declared_total_and_business_failure(self):
        for payload in ({"data": {"pages": 1, "total": 2, "records": [{"evaluationId": "one"}]}},
                        {"success": False, "data": {"pages": 0, "records": []}},
                        {"code": 500, "data": {"pages": 1, "records": [{"evaluationId": "one"}]}}):
            cn.request_with_retry.return_value.json.return_value = payload
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                cn.fetch_cncap_list(None, ["2024"])

    def test_euro_list_keeps_distinct_packs(self):
        overseas.request_with_retry.return_value.json.return_value = {
            "items": [{"id": key, "ratingYear": 2024} for key in ("1050", "1050sp", "1050pm")],
            "meta": {"totalCount": 3}}
        self.assertEqual(set(overseas.fetch_euroncap_index(None)), {"1050", "1050sp", "1050pm"})

    def test_overseas_invalid_id_cannot_be_a_report(self):
        for value in (True, -10, "one"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "报告 ID"):
                overseas.request_with_retry.return_value.json.return_value = {
                    "items": [{"id": value, "ratingYear": 2024}], "meta": {"totalCount": 1}}
                overseas.fetch_euroncap_index(None)

    def test_overseas_missing_page(self):
        overseas.request_with_retry.return_value.json.side_effect = [
            {"items": [{"id": "101", "ratingYear": 2024}], "meta": {"totalCount": 2}},
            {"items": [], "meta": {"totalCount": 2}}]
        with self.assertRaisesRegex(ValueError, "分页不完整"):
            self.invoke(overseas, "--agencies", "euroncap", "--candidate-dir", str(self.folder))
        self.assertFalse((self.folder / "candidate.json").exists())

    def test_cncap_rules_and_missing_page_at_entry(self):
        car, report = next((c, t) for c in self.data["cars"] for t in c["crashTests"]
                           if t["agency"] == "C-NCAP" and t["protocolVersion"].startswith("2024")
                           and cn.EVAL_ID_TO_EXISTING_CAR_ID.get(t["reportUrl"].split("/")[-1]) == c["id"])
        row = dict(evaluationId=report["reportUrl"].split("/")[-1], carName=car["model"],
                   testYear=report["testYear"], carKind=car["bodyType"])
        scores = report["ncapScores"]
        level = next(k for k, v in cn.LEVEL_TO_STARS.items() if v == scores["stars"])
        detail = {"data": {"carData": {"id": row["evaluationId"], "level": level, "ruleYear": 2024,
                                       "testYear": row["testYear"], "gradeScoring": scores["overallRate"]},
                           "carInfo": {"carType": report["testedTrim"]},
                           "targetData": [{"targetName": name, "gradeScoring": scores[key]} for name, key in
                                          [("乘员保护", "occupantRate"), ("VRU保护", "pedestrianRate"), ("主动安全", "activeSafetyRate")]]}}
        for pages in (2, 1):
            dest = self.temp / f"pages-{pages}"
            responses = [{"data": {"pages": pages, "records": [row]}}]
            if pages == 2:
                responses.append({"error": "missing"})
            cn.request_with_retry.return_value.json.side_effect = responses + [detail]
            args = ("--rules", "2024", "--candidate-dir", str(dest))
            if pages == 2:
                with self.assertRaisesRegex(ValueError, "C-NCAP"):
                    self.invoke(cn, *args)
                self.assertFalse((dest / "candidate.json").exists())
            else:
                self.invoke(cn, *args)
                candidate = json.loads((dest / "candidate.json").read_bytes())
                self.assertTrue(candidate["limited"] and candidate["incomplete"])
                self.assertEqual(candidate["scope"]["rules"], ["2024"])
                self.assertEqual(candidate["counts"]["succeeded"], 1)

                self.assertEqual(candidate["proposedCatalog"], self.data)
                self.assertEqual(candidate["missingAssignments"], [])
                self.assertEqual(candidate["counts"]["compared"], 1)

    def test_cncap_observes_engine_without_guessing_from_g9_prefix_or_car_name(self):
        row = {"eid": "fixture", "listCarName": "大通G90", "ruleYear": 2024, "listTestYear": "2024"}
        detail = {"carData": {"id": "fixture", "ruleYear": 2024, "testYear": 2024, "level": "6",
                              "gradeScoring": "90%", "priceTestcar": "/"},
                  "carInfo": {"carName": "大通G90", "carType": "2.0T", "fuelKind": "1", "carDisplacement": "1998"},
                  "targetData": [{"targetName": name, "gradeScoring": "85.2%"}
                                 for name in ("乘员保护", "VRU保护", "主动安全")]}
        cn.request_with_retry.return_value.json.return_value = {"data": detail}
        with patch.object(cn, "fetch_cncap_list", return_value=([row], [])):
            self.invoke(cn, "--candidate-dir", str(self.folder))
        result = json.loads((self.folder / "candidate.json").read_bytes())
        self.assertTrue(guard._json_values_equal(result["proposedCatalog"], self.data))
        self.assertEqual(result["missingAssignments"], [])
        observation, = result["audit"]["observations"]
        self.assertIsNone(observation["mappedCarId"])
        self.assertNotIn("energyType", json.dumps(observation))
        self.assertEqual(observation["reviewReasons"], ["new_report"])
        self.assertEqual(observation["sourceEvidence"]["carDisplacement"], "1998")
        self.assertEqual(observation["report"]["ncapScores"]["stars"], 5.5)
        decimal = {**detail, "carData": {**detail["carData"], "level": "5.000"}}
        observed = cn.parse_detail_record("fixture", decimal, row)
        self.assertEqual(observed["report"]["ncapScores"]["stars"], 5)
        self.assertEqual(observed["sourceEvidence"]["level"], "5.000")
        for key, value in (("id", None), ("id", "other"), ("testYear", "2023"), ("ruleYear", 2021),
                           ("level", "5.001"), ("gradeScoring", float("inf")), ("level", True), ("priceTestcar", "NaN")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                cn.parse_detail_record("fixture", {**detail, "carData": {**detail["carData"], key: value}}, row)
        for targets in (detail["targetData"][:-1], detail["targetData"] * 2):
            with self.assertRaises(ValueError):
                cn.parse_detail_record("fixture", {**detail, "targetData": targets}, row)

    def test_engine_displacement_flags_existing_ev_without_changing_it(self):
        report = {"agency": "C-NCAP", "reportUrl": "https://www.c-ncap.org.cn/evaluation/test"}
        catalog = {"cars": [{"id": "model", "energyType": "ev", "crashTests": [report]}]}
        for n, value in enumerate(("1998", "0", "/", None, False)):
            folder = self.temp / f"check-{n}"
            observation = {"report": report, "sourceEvidence": {"carDisplacement": value}}
            with contextlib.redirect_stdout(io.StringIO()):
                output.Candidates(folder).finish_reports(catalog, [observation],
                    scope={"agencies": ["C-NCAP"], "limit": None})
            result = json.loads((folder / "candidate.json").read_bytes())
            self.assertEqual(result["proposedCatalog"]["cars"][0]["energyType"], "ev")
            record, = result["audit"]["observations"]
            self.assertEqual(record["reviewReasons"], ["ev_with_reported_displacement"] if n == 0 else [])

    def test_cncap_rejects_invalid_percentages_and_cross_rule_duplicates(self):
        for invalid in (None, True, False, "NaN", "Inf", -1, 100.001, "8%0", "20%%", "abc"):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                cn.parse_pct(invalid)
        self.assertEqual(cn.parse_pct("0%"), 0)
        cn.request_with_retry.return_value.json.return_value = {
            "data": {"pages": 1, "records": [{"evaluationId": "same"}]}}
        with self.assertRaisesRegex(ValueError, "重复"):
            cn.fetch_cncap_list(None, ["2024", "2021"])

    def test_cncap_blacklist_still_checks_legacy_names_without_creating_cars(self):
        entry = {"mappedCarId": None, "sourceEvidence": {"listCarName": "极越01"}, "report": {"testYear": 2024}}
        brand, model, slug = cn.LEGACY_NAMES["极越01"]
        self.assertTrue(cn.excluded_model(entry, {slug + "-2024"}, set()))
        self.assertTrue(cn.excluded_model(entry, set(), {(brand, model)}))
        self.assertFalse(cn.excluded_model(entry, set(), set()))

    def test_shared_overseas_report_compared_per_owner_and_scope(self):
        test = {"agency": "Euro-NCAP", "reportUrl": "https://www.euroncap.com/assessments/test/car/500/",
                "testYear": 2024, "ncapScores": {"stars": 1}}
        history = {"cars": [{"id": cid, "crashTests": [{**test, "ncapScores": {"stars": value},
                                                        "domesticDiffNote": cid}]} for cid, value in
                            (("a", 1.0), ("b", True))]}
        scope = {"agencies": ["Euro-NCAP"], "limit": None, "mappedCarsOnly": True}
        observations = [{"report": test, "mappedCarId": cid} for cid in ("a", "b", "other")]
        original = copy.deepcopy(history)
        output.Candidates(self.folder).finish_reports(history, observations, scope=scope)
        result = json.loads((self.folder / "candidate.json").read_bytes())
        a, b, other = result["audit"]["observations"]
        self.assertTrue(guard._json_values_equal(result["proposedCatalog"], original))
        self.assertTrue(guard._json_values_equal(history, original))
        self.assertEqual(a["comparisons"], [{"carId": "a", "differentFields": []}])
        self.assertEqual(b["comparisons"], [{"carId": "b", "differentFields": ["ncapScores"]}])
        self.assertIn("shared_report", a["reviewReasons"])
        self.assertIn("mapping_conflict", other["reviewReasons"])
        self.assertEqual(other["comparisons"], [])
        self.assertNotIn("domesticDiffNote", str(result["audit"]))
        subset = self.temp / "one-owner"
        output.Candidates(subset).finish_reports(history, observations[:1], scope={**scope, "limit": 1})
        partial = json.loads((subset / "candidate.json").read_bytes())
        self.assertTrue(partial["incomplete"] and partial["limited"])
        self.assertEqual(partial["missingAssignments"], [])
        self.assertEqual(partial["audit"]["unobservedAssignments"], [["b", "Euro-NCAP:500"]])

    def test_invalid_observations_cannot_produce_an_envelope(self):
        report = {"agency": "C-NCAP", "reportUrl": "https://www.c-ncap.org.cn/evaluation/demo"}
        scope = {"agencies": ["C-NCAP"], "limit": None}
        out = output.Candidates(self.folder)
        for reports in ([report, report], [{**report, "reportUrl": "https://other.example/"}],
                        [{**report, "ncapScores": {"stars": float("nan")}}]):
            with self.assertRaises(ValueError):
                out.finish_reports(self.data, [{"report": item} for item in reports], scope=scope)
            self.assertFalse((self.folder / "candidate.json").exists())

    def test_iihs_empty_html(self):
        dom = MagicMock(title=None)
        dom.select.return_value = []
        dom.select_one.return_value = None
        overseas.request_with_retry.side_effect = lambda client, url: MagicMock(status_code=200, url=url, text="")
        with patch.object(overseas, "BeautifulSoup", return_value=dom), self.assertRaisesRegex(SystemExit, "未生成候选"):
            self.invoke(overseas, "--agencies", "iihs", "--candidate-dir", str(self.folder))
        self.assertFalse((self.folder / "candidate.json").exists())

    def test_no_ratings_in_other_agencies(self):
        with self.assertRaises(ValueError):
            overseas.parse_euroncap_record({"ratingYear": 2024}, "", "")
        dom = MagicMock()
        dom.select.return_value = []
        dom.select_one.return_value = None
        dom.find_all.return_value = []
        with patch.object(ci, "BeautifulSoup", return_value=dom), self.assertRaisesRegex(ValueError, "详情无有效评级"):
            ci.parse_detail_page("")

    def test_ciasi_invalid_payload_before_html(self):
        for payload in (None, [], {}, {"data": {"views": []}}, {"success": False, "data": {"views": "x"}}):
            ci.request_with_retry.return_value.json.return_value = payload
            with self.subTest(payload=payload), self.assertRaisesRegex(ValueError, "列表业务响应异常"):
                ci.parse_list_entries(None, 2021, 2026)

    def test_empty_image_cannot_be_exported(self):
        with patch.object(images, "search_bing_images", return_value=["fixture"]), \
             patch.object(images, "download_and_convert", return_value=(True, "ok")), self.assertRaises(ValueError):
            self.invoke(images, "--source", "bing", "--force", "--limit", "1", "--candidate-dir", str(self.folder))
        self.assertFalse((self.folder / "candidate.json").exists())

    def webp_fixture(self):
        path = self.data["cars"][0]["imageUrl"].split("?")[0]
        return guard.git_files(guard.INITIAL, "public" + path)["public" + path]

    def test_image_conversion_and_candidate(self):
        source = self.webp_fixture()
        images.request_with_retry.return_value.content = source
        def convert(client, urls, buffer, **kwargs):
            buffer.write(source)
            return True, "ok"
        with patch.object(images, "search_bing_images", return_value=["fixture"]), \
             patch.object(images, "download_and_convert", side_effect=convert):
            self.invoke(images, "--source", "bing", "--force", "--limit", "1", "--candidate-dir", str(self.folder))
        result = (self.folder / self.old_image.name).read_bytes()
        self.assertGreater(len(result), 20)
        self.assertEqual(result[:4], b"RIFF")
        self.assertEqual(int.from_bytes(result[4:8], "little"), len(result) - 8)
        self.assertEqual(result[8:12], b"WEBP")
        self.assertIn(result[12:16], (b"VP8 ", b"VP8L", b"VP8X"))
        self.assertEqual(result, source)
        self.assertTrue((self.folder / "candidate.json").is_file())
        manifest = json.loads((self.folder / "candidate.json").read_bytes())
        self.assertEqual(manifest["scope"], {"limit": 1, "force": True, "ids": [], "source": "bing"})
        self.assertTrue(manifest["incomplete"] and manifest["limited"] and manifest["reviewRequired"])
        self.assertEqual(manifest["counts"]["succeeded"], 1)

    def test_force_images_and_partial_checkpoint(self):
        source = self.webp_fixture()
        def convert(client, urls, buffer, **kwargs):
            if download.call_count == 16:
                raise TimeoutError()
            buffer.write(source)
            return True, "ok"
        with patch.object(images, "search_bing_images", return_value=["fixture"]), \
             patch.object(images, "download_and_convert", side_effect=convert) as download:
            self.invoke(images, "--source", "bing", "--force", "--limit", "1")
            download.reset_mock()
            with self.assertRaisesRegex(SystemExit, "未生成候选"):
                self.invoke(images, "--source", "bing", "--force", "--limit", "16",
                            "--candidate-dir", str(self.folder))
            self.assertEqual(len(list(self.folder.glob("*.webp"))), 15)
            for path in self.folder.glob("*.webp"):
                self.assertEqual(path.read_bytes(), source)
            self.assertFalse((self.folder / "candidate.json").exists())


@unittest.skipUnless(find_spec("bs4") and find_spec("httpx"), "requires BeautifulSoup and HTTPX")
class OfflineOverseas(unittest.TestCase):
    def test_observation_window_does_not_infer_a_protocol(self):
        import sync_overseas as real
        rows = [{"id": str(i), "ratingYear": year}
                for i, year in enumerate((2022, 2023, "2027", 2028, "02027"))]
        rows.append({"id": "7", "publicationYear": 2027})
        with patch.object(real, "request_with_retry") as request:
            request.return_value.status_code = 200
            request.return_value.json.return_value = {"items": rows, "meta": {"totalCount": len(rows)}}
            self.assertEqual(set(real.fetch_euroncap_index(None)), {"1", "2", "7"})
            for value in (2027.1, True, False, "2027年"):
                with self.subTest(year=value), self.assertRaisesRegex(ValueError, "人工核对"):
                    rows[2]["ratingYear"] = value
                    real.fetch_euroncap_index(None)

    def test_euro_year_evidence_and_unknown_protocol_stop_output(self):
        import sync_overseas as real
        item = {"id": "42", "ratingYear": 2026, "publicationYear": 2027, "protocol": {"protocolYear": 2025},
                "make": {"name": "test"}, "model": {"name": "car"}, "carSafety": {"safetyRatingStars": 4},
                "pillars": {k: {"normalisedScore": v} for k, v in
                            zip(("adultOccupant", "childOccupant", "vulnerableRoadUsers", "safetyAssist"),
                                (80, 70, 60, 50))}}
        url = real.build_euroncap_url(item)
        page = (f'<link rel="canonical" href="{url}">'
                '<div data-component="vehicle-year-stars" data-rating-type="safety">2026</div>'
                '<script>{"safetyRatingStars":4}</script>'
                '<b>Adult Occupant</b><i>80%</i><b>Child Occupant</b><i>70%</i>'
                '<b>Vulnerable Road Users</b><i>60%</i><b>Safety Assist</b><i>50%</i>')
        catalog = MagicMock()
        catalog.read_text.return_value = '{"cars":[{"id":"sample","crashTests":[]}]}'
        with patch.object(real, "CARS_JSON", catalog), patch.object(real, "load_blacklist_ids", return_value=set()), \
             patch.object(real, "EURONCAP_CAR_MAP", {"sample": "42"}), patch.object(real.httpx, "Client"), \
             patch.object(real, "parse_args", return_value=MagicMock(agencies={"euroncap"}, limit=None)), \
             patch.object(real, "Candidates") as out, patch.object(real, "request_with_retry") as request, \
             contextlib.redirect_stdout(io.StringIO()) as log:
            request.return_value = MagicMock(status_code=200, url=url, text=page)
            request.return_value.json.return_value = {"items": [item], "meta": {"totalCount": 1}}
            real.main()
            finish = out.return_value.finish_reports
            entry, = finish.call_args.args[1]
            self.assertEqual(entry["report"]["testYear"], 2027)
            self.assertEqual(entry["report"]["protocolVersion"], "2025版欧规五星规程")
            self.assertEqual(entry["report"]["ncapScores"]["childOccupantRate"], 70)
            self.assertEqual([entry["sourceEvidence"][k] for k in ("ratingYear", "publicationYear", "protocolYear")],
                             [2026, 2027, 2025])
            with patch.dict(item):
                del item["publicationYear"]
                finish.reset_mock()
                real.main()
                observed, = finish.call_args.args[1]
                self.assertNotIn("testYear", observed["report"])
                self.assertEqual(observed["sourceEvidence"]["ratingYear"], 2026)
                self.assertIsNone(observed["sourceEvidence"]["publicationYear"])
            finish.reset_mock()
            item["protocol"]["protocolYear"] = 2027
            with self.assertRaisesRegex(SystemExit, "未生成候选"):
                real.main()
            self.assertIn("人工核对", log.getvalue())
            finish.assert_not_called()

    def test_euro_protocol_page_and_numeric_checks(self):
        import sync_overseas as real
        item = {"id": "42", "ratingYear": 2026, "protocol": {"protocolYear": 2026},
                "make": {"name": "test"}, "model": {"name": "#3"}, "carSafety": {"safetyRatingStars": 5},
                "pillars": {k: {"normalisedScore": v} for k, v in
                            zip(("crashProtection", "postCrashSafety", "crashAvoidance", "safeDriving"),
                                (91, 82, 73, 64))}}
        url = real.build_euroncap_url(item)
        page = ('<link rel="canonical" href="https://www.euroncap.com/assessments/test/#3/42/">'
                '<div data-component="vehicle-year-stars" data-rating-type="safety">2026</div>'
                '<script>{"safetyRatingStars":5}</script>'
                '<b>Crash Protection</b><i>91%</i><b>Post Crash Safety</b><i>82%</i>'
                '<b>Crash Avoidance</b><i>73%</i><b>Safe Driving</b><i>64%</i>')
        result = real.parse_euroncap_record(item, url, page)
        self.assertNotIn("domesticDiffNote", result)
        self.assertNotIn("testYear", result)
        self.assertEqual(result["ncapScores"], {"stars": 5, "crashProtection": 91, "postCrashSafety": 82,
                                                "crashAvoidance": 73, "safeDriving": 64})
        published = real.parse_euroncap_record(dict(item, publicationYear="2027"), url, page)
        self.assertEqual(published, dict(result, testYear=2027))
        next_page = page.replace("2026", "2027")
        next_item = dict(item, ratingYear=2027)
        self.assertEqual(real.parse_euroncap_record(next_item, url, next_page), result)
        for missing in (None, ""):
            self.assertEqual(real.parse_euroncap_record(dict(next_item, publicationYear=missing), url, next_page), result)
            only_pub = dict(item, ratingYear=missing, publicationYear=2027)
            self.assertEqual(real.parse_euroncap_record(only_pub, url, next_page), published)
        for protocol in (2027, "2027", None, 2025, 2026.0, True):
            with self.subTest(protocol=protocol), self.assertRaisesRegex(ValueError, "人工核对"):
                real.parse_euroncap_record(dict(next_item, protocol={"protocolYear": protocol}), url, next_page)
        for value in (2028, False, 2027.5, "02027"):
            with self.subTest(year=value), self.assertRaisesRegex(ValueError, "人工核对"):
                real.parse_euroncap_record(dict(next_item, publicationYear=value), url, next_page)
        for before, after in [("91%", "89%"), ("2026", "2025"), ("2026", "20260"), ("2026", "2026/2027"),
                              ("42/", "43/"), ('":5', '":2')]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                real.parse_euroncap_record(item, url, page.replace(before, after))
        for value in (True, float("nan"), float("inf"), -1, 101):
            with self.subTest(value=value), self.assertRaises(ValueError):
                item["pillars"]["crashProtection"]["normalisedScore"] = value
                real.parse_euroncap_record(item, url, page)

    def test_iihs_year_and_identity_must_agree(self):
        import sync_overseas as real
        url = "https://www.iihs.org/ratings/vehicle/test/car/2025"
        page = (f'<link rel="canonical" href="{url}"><title>2025 Test Car</title>'
                '<table><tr><td>Small overlap front</td><td>G</td></tr></table>')
        report, evidence = real.parse_iihs_page(url, url, page)
        self.assertNotIn("domesticDiffNote", report)
        self.assertNotIn("testYear", report)
        self.assertEqual(evidence["modelYear"], 2025)
        self.assertEqual(evidence["ratingRows"], [["", "Small overlap front", "G"]])
        other = url.replace("2025", "2024")
        for final, html in ((other, page), (url, page.replace(url, other)), (url, page.replace("2025 Test", "2024 Test")),
                            (url, page.replace(">G<", ">N/A<"))):
            with self.assertRaises(ValueError):
                real.parse_iihs_page(url, final, html)

    def test_iihs_model_year_and_only_report_awards(self):
        import sync_overseas as real
        url = "https://www.iihs.org/ratings/vehicle/test/car/2027"
        page = (f'<link rel="canonical" href="{url}"><title>2027 Test Car</title>'
                '<main><aside><div class="tsp-award">Top Safety Pick +</div></aside>'
                '<div class="sidebar"><img class="tsp-award" src="/tspPlus2027.svg"></div>'
                '<script>let icon = "tspPlus2027.svg"</script>'
                '<img src="tspPlus2027.svg"><div class="notsp">Top Safety Pick +</div>'
                '{}<table><tr><td>Small overlap front</td><td>G</td></tr></table></main>'
                '<footer><img class="tsp-award" src="/badges/tspPlus2027.svg"></footer>')
        for badge, expected in (
                ("", None), ('<div class="tsp-award">Top Safety Pick</div>', "TSP"),
                ('<div class="tsp-award">Top Safety Pick +</div>', "TSP+"),
                ('<div class="tsp-award"><img alt="Top Safety Pick+"></div>', "TSP+"),
                ('<div class="tsp-award"><img src="/badges/tsp2027.svg"></div>', "TSP"),
                ('<h1>Test Car<span style="background:url(/badges/tspPlus2027.svg)"></span></h1>', "TSP+")):
            with self.subTest(badge=badge):
                report, evidence = real.parse_iihs_page(url, url, page.format(badge))
                self.assertEqual(evidence["modelYear"], 2027)
                self.assertNotIn("testYear", report)
                self.assertEqual(report["iihsSummary"].get("award"), expected)
        conflict = '<div class="tsp-award">Top Safety Pick<img src="tspPlus2027.svg"></div>'
        with self.assertRaisesRegex(ValueError, "人工核对"):
            real.parse_iihs_page(url, url, page.format(conflict))
        for year in ("2022", "2028"):
            other = url.replace("2027", year)
            with self.assertRaisesRegex(ValueError, "超出范围"):
                real.parse_iihs_page(other, other, page.format("").replace("2027", year))

    def test_iihs_badges_belong_to_this_report_including_their_wrappers_and_icons(self):
        import sync_overseas as real
        url = "https://www.iihs.org/ratings/vehicle/test/car/2027"
        page = (f'<link rel="canonical" href="{url}"><title>2027 Test Car</title>'
                '{}<table><tr><td>Small overlap front</td><td>G</td></tr></table>')
        for fragment in (
                '<main><aside class="tsp-award">Top Safety Pick+</aside></main>',
                '<main><div class="tsp-award sidebar">Top Safety Pick+</div></main>',
                '<main><div class="tsp-award"><aside><img src="/tspPlus2027.svg"></aside></div></main>',
                '<main><div class="tsp-award"><a href="/ratings/vehicle/other/car/2027">Top Safety Pick+</a></div></main>',
                '<main><a class="tsp-award" href="/ratings/vehicle/other/car/2027">Top Safety Pick+</a></main>',
                '<main><section><h2>Another car</h2><div class="tsp-award">Top Safety Pick+</div></section></main>',
                '<main><h1>Other Car<span class="tsp">Top Safety Pick+</span></h1></main>',
                '<main><h1>Test Car<img hidden src="/tspPlus2027.svg"></h1></main>',
                '<main><h1>Test Car<span style="display: none; background:url(/tspPlus2027.svg)"></span></h1></main>',
                '<header><div class="tsp-award">Top Safety Pick+</div></header>',
                '<footer class="tsp-award">Top Safety Pick+</footer>'):
            with self.subTest(fragment=fragment):
                report, _ = real.parse_iihs_page(url, url, page.format(fragment))
                self.assertNotIn("award", report["iihsSummary"])
        for fragment in (
                '<main><a class="tsp-award" href="#rating">Top Safety Pick+</a></main>',
                f'<main><a href="{url}"><img class="tsp-award" src="/tspPlus2027.svg"></a></main>',
                '<h1>2027 Test Car <span class="tsp">Top\n Safety Pick+</span></h1>',
                '<main><header><h1>Test Car</h1><div class="tsp-award"><img src="/tspPlus2027.svg"></div></header></main>'):
            with self.subTest(fragment=fragment):
                report, _ = real.parse_iihs_page(url, url, page.format(fragment))
                self.assertEqual(report["iihsSummary"]["award"], "TSP+")

    def test_iihs_badge_requires_the_report_heading_and_complete_model_name(self):
        import sync_overseas as real
        url = "https://www.iihs.org/ratings/vehicle/test/car-sport-4-door-suv/2026"
        page = (f'<link rel="canonical" href="{url}"><title>2026 Test Car Sport 4-door SUV</title>'
                '<main>{}<table><tr><td>Small overlap front</td><td>G</td></tr></table></main>')
        badge = '<span class="tsp">Top Safety Pick+</span>'
        for heading, expected in (("Test Car", None), ("Car Sport", None), ("2025 Test Car Sport", None),
                                  ("Test Car Sport 4-door sedan", None), ("Test Car Sport", "TSP+"),
                                  ("2026 Test Car Sport", "TSP+"), ("Test Car Sport 4-door SUV", "TSP+")):
            with self.subTest(heading=heading):
                fragment = f'<h1>{heading}{badge}</h1>'
                report, _ = real.parse_iihs_page(url, url, page.format(fragment))
                self.assertEqual(report["iihsSummary"].get("award"), expected)
        for other in ("Test Car", "Test Car Sport"):
            with self.subTest(second_heading=other):
                fragment = f'<h1>Test Car Sport</h1><section><h1>{other}{badge}</h1></section>'
                report, _ = real.parse_iihs_page(url, url, page.format(fragment))
                self.assertNotIn("award", report["iihsSummary"])
        fragment = '<header><h1>Test Car</h1></header><div class="tsp-award">Top Safety Pick+</div>'
        report, _ = real.parse_iihs_page(url, url, page.format(fragment))
        self.assertNotIn("award", report["iihsSummary"])

    def test_iihs_award_respects_section_headings_and_actual_icon_paths(self):
        import sync_overseas as real
        url = "https://www.iihs.org/ratings/vehicle/test/car/2027"
        page = (f'<link rel="canonical" href="{url}"><title>2027 Test Car</title>'
                '<main><h1>Test Car</h1>{}'
                '<table><tr><td>Small overlap front</td><td>G</td></tr></table></main>')
        badge = '<div class="tsp-award">Top Safety Pick+</div>'
        for fragment, expected in (
                ('<h2>Another car</h2>' + badge, None),
                ('<h3>Related vehicles</h3><p>Other model</p><a href="#other">' + badge + '</a>', None),
                ('<img class="tsp-award" src="/blank.svg?name=/tsp2027.svg">', None),
                ('<span class="tsp-award" style="background:url(/other.svg#/tspPlus2027.svg)"></span>', None),
                ('<img class="tsp-award" src="/badges/tsp2027.svg?size=2">', "TSP"),
                ("""<span class="tsp-award" style="background: url('/badges/tspPlus2027.svg#mark')"></span>""", "TSP+"),
                (badge + '<h2>Another car</h2>', "TSP+")):
            with self.subTest(fragment=fragment):
                report, _ = real.parse_iihs_page(url, url, page.format(fragment))
                self.assertEqual(report["iihsSummary"].get("award"), expected)


@unittest.skipUnless(find_spec("bs4") and find_spec("httpx"), "requires BeautifulSoup and HTTPX")
class OfflineCiasi(unittest.TestCase):
    row = ('<tr><td><a href="/products/show-974.html">fixture</a></td>'
           '<td>Fixture</td><td>Model</td><td>Code</td><td>SUV</td><td>Factory</td>'
           '<td>G</td><td>G+</td><td>A</td><td>M</td></tr>')
    table = (
        '<div class="tableTit">2024</div><table><tr>'
        '<th>详情</th><th>品牌</th><th>车型</th><th>车型型号</th><th>车型级别</th><th>生产企业</th>'
        '<th>耐撞性与维修经济性</th><th>车内乘员安全</th><th>车外行人安全</th><th>车辆辅助安全</th>'
        '</tr>{}</table>'
    )

    def parse(self, html, status=200, **fields):
        import httpx
        import sync_ciasi as real
        from bs4 import BeautifulSoup
        self.assertIs(real.BeautifulSoup, BeautifulSoup)
        self.assertIs(real.httpx, httpx)
        def respond(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.params["rule_id"], "0")
            return httpx.Response(status, json={"data": {"views": html}, **fields})
        with httpx.Client(transport=httpx.MockTransport(respond), trust_env=False) as client:
            return real.parse_list_entries(client, 2021, 2026)

    def test_normal_list(self):
        pickup = self.row.replace("974", "975").replace("SUV", "皮卡")
        entries, skipped = self.parse(self.table.format(self.row + pickup))
        self.assertEqual([e["show_id"] for e in entries], [974])
        self.assertEqual([e["show_id"] for e in skipped], [975])
        self.assertEqual(entries[0]["year"], 2024)
        self.assertEqual(entries[0]["summary"], {"crashworthinessAndRepair": "G", "occupantSafety": "G+",
                                                "pedestrianSafety": "A", "safetyAssist": "M"})

    def test_bad_response(self):
        with self.assertRaisesRegex(ValueError, "HTTP 404"):
            self.parse(self.table.format(self.row), status=404)
        with self.assertRaisesRegex(ValueError, "业务响应"):
            self.parse(self.table.format(self.row), success=False)

    def test_bad_structure(self):
        for html, message in ((self.table.format(self.row) + "<table></table>", "不匹配"),
                              (self.table.format("<tr><td>short</td></tr>"), "列数不足"),
                              (self.table.format(self.row).replace("2024", "unknown"), "列表年份")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.parse(html)

    def test_duplicate_show_id(self):
        with self.assertRaisesRegex(ValueError, "重复"):
            self.parse(self.table.format(self.row * 2))

    def test_no_valid_grades(self):
        row = self.row
        for grade in ("G", "G+", "A", "M"):
            row = row.replace(f">{grade}<", ">N/A<")
        with self.assertRaisesRegex(ValueError, "无有效评级"):
            self.parse(self.table.format(row))


@unittest.skipUnless(find_spec("PIL") and find_spec("httpx"), "requires Pillow and HTTPX")
class OfflineWebP(unittest.TestCase):
    def test_bing_does_not_retry_rejected_results_without_their_titles(self):
        import httpx
        import fetch_car_images as real

        base = "https://www.bydauto.com.cn/car.jpg"
        def search(html):
            transport = httpx.MockTransport(lambda _: httpx.Response(200, text=html))
            with httpx.Client(transport=transport) as client:
                return real.search_bing_images(client, "G90")

        result = '<a m="{&quot;murl&quot;:&quot;' + base + '&quot;,&quot;t&quot;:&quot;other&quot;}"></a>'
        self.assertEqual(search('<a m="[]"></a>' + result), [])
        self.assertEqual(search(result.replace("other", "G90")), [base])
        self.assertEqual(search('murl&quot;:&quot;' + base + '&quot;'), [base])

    def test_registered_hosts_only_even_after_redirects(self):
        import httpx
        import fetch_car_images as real

        base = "https://youjia-image.cdn.bcebos.com/seriesImage/car.png"
        self.assertEqual(real._expand_yoojia_image_urls([base.replace("https:", "http:")]), [base])
        self.assertTrue(real._allowed_url("https://car12.autoimg.cn/cardfs/series/a.png", "autohome"))
        self.assertTrue(real._allowed_url("https://www.bydauto.com.cn/a.png", "bing"))
        calls = []

        def redirect(request):
            calls.append(str(request.url))
            return httpx.Response(302, headers={"Location": "https://other.invalid/image.jpg"})

        with httpx.Client(transport=httpx.MockTransport(redirect), follow_redirects=True) as client:
            for address in ("http://www.bydauto.com.cn/img", "https://www.bydauto.com.cn.other.invalid/img",
                            "https://www.bydauto.com.cn:443/img", "https://private@www.bydauto.com.cn/img",
                            "https://www.bydauto.com.cn\\other/img", "https://127.0.0.1/img",
                            "//www.bydauto.com.cn/img", "https://www.bydauto.com.cn/img#fragment"):
                with self.subTest(address=address), self.assertRaises(real.FetchLimit):
                    real.request_with_retry(client, address, image_source="bing")
            self.assertEqual(calls, [])
            for source, url in (("yoojia", base), (None, "https://www.yoojia.com/search")):
                with self.assertRaises(real.FetchLimit):
                    real.request_with_retry(client, url, image_source=source)
            self.assertEqual(calls, [base, "https://www.yoojia.com/search"])

    def test_relative_redirect_retry_and_hop_limit(self):
        import httpx
        import fetch_car_images as real

        calls = []
        url = "https://car12.autoimg.cn/cardfs/series/a.png"

        def serve(request):
            self.assertEqual(request.headers["accept-encoding"], "identity")
            calls.append(request.url.path)
            if len(calls) == 1:
                return httpx.Response(503)
            if request.url.path.endswith("b.png"):
                return httpx.Response(200, content=b"test")
            return httpx.Response(302, headers={"Location": "b.png"})

        with httpx.Client(transport=httpx.MockTransport(serve)) as client, patch("time.sleep"):
            with contextlib.redirect_stdout(io.StringIO()):
                result = real.request_with_retry(client, url, image_source="autohome")
            self.assertEqual(result.content, b"test")
            self.assertEqual(calls, ["/cardfs/series/a.png"] * 2 + ["/cardfs/series/b.png"])

        loop = MagicMock(side_effect=lambda _: httpx.Response(302, headers={"Location": url}))
        with httpx.Client(transport=httpx.MockTransport(loop)) as client, self.assertRaises(real.FetchLimit):
            real.request_with_retry(client, url, image_source="autohome")
        self.assertEqual(loop.call_count, real.MAX_REDIRECTS + 1)

    def test_response_limit_checks_headers_and_stream_before_decoding(self):
        import httpx
        import fetch_car_images as real

        class Blocks(httpx.SyncByteStream):
            def __iter__(self):
                yield b"a" * 65536
                yield b"b" * 65536
                raise AssertionError("stream must close at the limit")

        for headers in ({}, {"Content-Length": "65537"}, {"Content-Length": "bad"}, {"Content-Encoding": "gzip"}):
            stream = Blocks()
            serve = lambda _: httpx.Response(200, stream=stream, headers=headers)
            with self.subTest(headers=headers), httpx.Client(transport=httpx.MockTransport(serve)) as client, \
                    patch.object(real, "MAX_RESPONSE_BYTES", 65536), patch.object(real.Image, "open") as decoder:
                ok, _ = real.download_and_convert(client, ["https://www.bydauto.com.cn/img"], io.BytesIO(), source="bing")
                self.assertFalse(ok)
                decoder.assert_not_called()

    def test_pixel_limit_precedes_conversion(self):
        import httpx
        import fetch_car_images as real

        name = "public/images/cars/aito-m7-2022.webp"
        body = guard.git_files(guard.INITIAL, name)[name]
        stream = httpx.MockTransport(lambda _: httpx.Response(200, content=body))
        out = io.BytesIO()
        with httpx.Client(transport=stream) as client, patch.object(real, "MAX_IMAGE_PIXELS", 10), \
                patch.object(real.Image.Image, "convert") as convert:
            ok, reason = real.download_and_convert(client, ["https://www.bydauto.com.cn/img"], out, source="bing")
            self.assertFalse(ok)
            self.assertIn("像素超限", reason)
            self.assertFalse(out.getvalue())
            convert.assert_not_called()

    def test_real_conversion_and_decode(self):
        import httpx
        import fetch_car_images as real
        from PIL import Image, features
        if not features.check("webp"):
            self.skipTest("Pillow has no WebP codec")
        self.assertIs(real.Image, Image)
        self.assertIs(real.httpx, httpx)
        name = "public/images/cars/aito-m7-2022.webp"
        source = guard.git_files(guard.INITIAL, name)[name]
        transport = httpx.MockTransport(lambda req: httpx.Response(200, content=source))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            dest = root / "review"
            catalog = root / "cars.json"
            original = guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG]
            catalog.write_bytes(original)
            client = httpx.Client(transport=transport, trust_env=False)
            with patch.object(real, "CARS_JSON", catalog), patch.object(real, "OUT_DIR", root), \
                    patch.object(real, "search_bing_images", return_value=["https://www.bydauto.com.cn/test.webp"]), \
                    patch.object(real.httpx, "Client", return_value=client), contextlib.redirect_stdout(io.StringIO()), \
                    patch.object(sys, "argv", ["images", "--source", "bing", "--id", "aito-m7-2022",
                                               "--candidate-dir", str(dest)]):
                real.main()
            self.assertEqual(catalog.read_bytes(), original)
            self.assertTrue((dest / "candidate.json").is_file())
            with Image.open(dest / "aito-m7-2022.webp") as decoded:
                decoded.load()
                self.assertEqual(decoded.format, "WEBP")
                self.assertGreater(decoded.width, 0)
