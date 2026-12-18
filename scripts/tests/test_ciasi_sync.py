"""Comprehensive behavioral regression tests for safe C-IASI sync (Stage 1A-PR2 & review fixes)."""
from __future__ import annotations

import contextlib
import copy
from importlib.util import find_spec
import io
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.append(str(Path(__file__).resolve().parents[1]))
import catalog_guard as guard

with patch.dict(sys.modules, {k: MagicMock() for k in ("httpx", "bs4")}):
    import sync_ciasi as ci


def _load_baseline_catalog() -> dict:
    raw = guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG]
    return json.loads(raw)


def _sample_entry(
    show_id: int,
    *,
    year: int = 2025,
    raw_brand: str = "测试品牌",
    raw_model: str = "测试车型",
    model_num: str = "TEST001",
    level: str = "SUV",
    body_type: str | None = "suv",
    body_type_status: str = "recognized",
    manufacturer: str = "测试车企",
    summary: dict | None = None,
    list_protocols: list | None = None,
    has_high_trim_star: bool = False,
    nev_grade: str | None = None,
    report_url: str | None = None,
) -> dict:
    return {
        "show_id": show_id,
        "year": year,
        "list_protocols": list(list_protocols or []),
        "raw_brand": raw_brand,
        "raw_model": raw_model,
        "model_num": model_num,
        "level": level,
        "body_type": body_type,
        "body_type_status": body_type_status,
        "manufacturer": manufacturer,
        "summary": summary
        if summary is not None
        else {
            "crashworthinessAndRepair": "G",
            "occupantSafety": "G+",
            "pedestrianSafety": "G",
            "safetyAssist": "G+",
        },
        "nev_grade": nev_grade,
        "has_high_trim_star": has_high_trim_star,
        "report_url": report_url if report_url is not None else ci.SHOW_URL_TEMPLATE.format(show_id=show_id),
    }


def _sample_detail(
    *,
    trims: list[dict] | None = None,
    sub_ratings: dict | None = None,
    sub_rating_conflicts: dict | None = None,
    unrecognized_ratings: list[dict] | None = None,
    score_anomalies: list[dict] | None = None,
    protocol_mentions: list | None = None,
    tested_msrp: float | None = 19.98,
) -> dict:
    return {
        "is_new_template": True,
        "tested_msrp": tested_msrp,
        "trims": list(trims or []),
        "sub_ratings": dict(
            sub_ratings
            if sub_ratings is not None
            else {
                "driverSmallOverlap25": "G",
                "passengerSmallOverlap25": "G",
                "sideImpact": "G",
                "roofStrength": "G",
                "whiplashSeats": "G",
            }
        ),
        "sub_rating_conflicts": dict(sub_rating_conflicts or {}),
        "unrecognized_ratings": list(unrecognized_ratings or []),
        "score_anomalies": list(score_anomalies or []),
        "protocol_mentions": list(protocol_mentions or []),
        "protocol_version": (
            protocol_mentions[0]
            if protocol_mentions and len(protocol_mentions) == 1 and isinstance(protocol_mentions[0], str)
            else None
        ),
        "c2c_score": "41/44分",
        "vru_score": None,
        "assist_rate": "90.00%",
        "ped_rate": None,
    }


def _find_car(catalog: dict, car_id: str) -> dict:
    return next(c for c in catalog["cars"] if c["id"] == car_id)


def _find_ciasi_test(car: dict, show_id: int) -> dict:
    suffix = f"show-{show_id}.html"
    return next(t for t in car["crashTests"] if t["agency"] == "C-IASI" and t["reportUrl"].endswith(suffix))


def _matching_pair_for_existing(car: dict, test: dict) -> tuple[dict, dict]:
    """Build a fully consistent fetched (entry, detail) pair matching an existing catalog C-IASI test."""
    show_id = int(guard.report_key(test).split(":", 1)[1])
    trim_parts = [p.strip() for p in str(test.get("testedTrim") or "").split("/") if p.strip()]
    trims = [{"name": name, "config": {}} for name in trim_parts]
    model_num = trim_parts[0].split("（")[0].split("(")[0].strip() if trim_parts else ""
    sub_ratings = {
        k: v
        for k, v in (test.get("details") or {}).items()
        if k in ci.COMPARABLE_DETAIL_GRADE_KEYS
    }
    entry = _sample_entry(
        show_id,
        year=test["testYear"],
        raw_brand=car["brand"],
        raw_model=car["model"],
        model_num=model_num,
        body_type=car.get("bodyType"),
        summary=test["summary"],
        list_protocols=[test["protocolVersion"]],
        report_url=test["reportUrl"],
    )
    detail = _sample_detail(
        trims=trims,
        sub_ratings=sub_ratings,
        protocol_mentions=[test["protocolVersion"]],
    )
    notes = test["details"].get("additionalNotes", "")
    for key, pattern in (("c2c_score", r"AEB车对车\s*([\d.]+/[\d.]+分)"),
                         ("assist_rate", r"辅助安全得分率\s*([\d.]+%)")):
        match = re.search(pattern, notes)
        detail[key] = match[1] if match else None
    nev = re.search(r"新能源汽车专项评级\s*(G\+?|A|M|P)", notes)
    entry["nev_grade"] = nev[1] if nev else None
    return entry, detail


class CiasiHistoryProtectionTests(unittest.TestCase):
    """Category A: Historical data protection & 95-report replay against official baseline."""

    @classmethod
    def setUpClass(cls):
        cls.baseline = _load_baseline_catalog()
        cls.baseline_bytes = guard.encoded(cls.baseline)

    def test_reproduces_old_85_report_loss_scenario_and_preserves_all_95(self):
        l6 = _find_car(self.baseline, "li-auto-l6-2024")
        t974 = _find_ciasi_test(l6, 974)
        entry, detail = _matching_pair_for_existing(l6, t974)

        result = ci.reconcile_ciasi_sync(
            self.baseline,
            [(entry, detail)],
            min_year=2021,
            max_year=2026,
            limit=None,
            black_ids=set(),
            black_models=set(),
            black_show_ids=set(),
        )

        proposed = result["proposedCatalog"]
        self.assertEqual(guard.encoded(proposed), self.baseline_bytes)

        ciasi_cars = [c for c in proposed["cars"] if any(t["agency"] == "C-IASI" for t in c["crashTests"])]
        ciasi_reports = [t for c in proposed["cars"] for t in c["crashTests"] if t["agency"] == "C-IASI"]
        self.assertEqual(len(ciasi_cars), 93)
        self.assertEqual(len(ciasi_reports), 95)

        audit = result["audit"]
        self.assertEqual(len(audit["matchedUnchanged"]), 1)
        self.assertEqual(audit["matchedUnchanged"][0]["reportKey"], "C-IASI:974")
        self.assertEqual(len(audit["absentOutOfRange"]), 1)
        self.assertEqual(audit["absentOutOfRange"][0]["carId"], "toyota-corolla-2019")
        self.assertEqual(audit["absentOutOfRange"][0]["reportKey"], "C-IASI:844")
        self.assertTrue(audit["absentOutOfRange"][0]["preservedInProposedCatalog"])
        self.assertEqual(len(audit["absentFromUpstreamInRange"]), 93)
        self.assertTrue(all(x["preservedInProposedCatalog"] for x in audit["absentFromUpstreamInRange"]))
        self.assertEqual(result["completeness"]["existingAssignmentPreservation"]["preserved"], 95)
        self.assertEqual(result["completeness"]["existingAssignmentPreservation"]["missing"], 0)
        self.assertEqual(result["completeness"]["collectionCompleteness"], "partial")

    def test_full_95_historical_reports_replay_on_official_baseline(self):
        # Replay all 95 official C-IASI reports under default 2021-2026 and expanded 2019-2026.
        all_pairs = []
        in_default_pairs = []
        for car in self.baseline["cars"]:
            for test in car["crashTests"]:
                if test["agency"] != "C-IASI":
                    continue
                pair = _matching_pair_for_existing(car, test)
                all_pairs.append(pair)
                if 2021 <= test["testYear"] <= 2026:
                    in_default_pairs.append(pair)
        self.assertEqual(len(all_pairs), 95)
        self.assertEqual(len(in_default_pairs), 94)

        res_default = ci.reconcile_ciasi_sync(
            self.baseline,
            in_default_pairs,
            min_year=2021,
            max_year=2026,
            limit=None,
            black_ids=set(),
            black_models=set(),
            black_show_ids=set(),
        )
        self.assertEqual(guard.encoded(res_default["proposedCatalog"]), self.baseline_bytes)
        self.assertEqual(res_default["audit"]["conflicts"], [])
        self.assertEqual(res_default["audit"]["absentFromUpstreamInRange"], [])
        self.assertEqual(len(res_default["audit"]["absentOutOfRange"]), 1)
        self.assertEqual(
            len(res_default["audit"]["matchedUnchanged"]) + len(res_default["audit"]["matchedUnconfirmed"]),
            94,
        )
        self.assertEqual(res_default["completeness"]["collectionCompleteness"], "unverifiable")

        res_expanded = ci.reconcile_ciasi_sync(
            self.baseline,
            all_pairs,
            min_year=2019,
            max_year=2026,
            limit=None,
            black_ids=set(),
            black_models=set(),
            black_show_ids=set(),
        )
        self.assertEqual(guard.encoded(res_expanded["proposedCatalog"]), self.baseline_bytes)
        self.assertEqual(res_expanded["audit"]["conflicts"], [])
        self.assertEqual(res_expanded["audit"]["absentFromUpstreamInRange"], [])
        self.assertEqual(res_expanded["audit"]["absentOutOfRange"], [])
        self.assertFalse(res_expanded["restrictedScope"])
        self.assertEqual(res_expanded["completeness"]["requestedScope"]["yearRangeRelation"], "expanded")
        self.assertEqual(res_expanded["completeness"]["collectionCompleteness"], "unverifiable")
        # Corolla 2019 has uncomparable aebCarToCar -> must go to matchedUnconfirmed, NOT matchedUnchanged.
        unconf_cars = {u["carId"] for u in res_expanded["audit"]["matchedUnconfirmed"]}
        self.assertEqual(unconf_cars, {"toyota-corolla-2019"})
        self.assertEqual(len(res_expanded["audit"]["matchedUnchanged"]), 94)
        self.assertIn("details.additionalNotes", res_expanded["audit"]["matchedUnconfirmed"][0]["unconfirmedFields"])

    def test_zero_successful_details_fails_closed_without_losing_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            catalog_path = root / "cars.json"
            raw = guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG]
            catalog_path.write_bytes(raw)
            out_dir = root / "review"

            entry = _sample_entry(974, year=2024, raw_brand="理想", raw_model="理想 L6")
            with patch.object(ci, "CARS_JSON", catalog_path), \
                 patch.object(ci, "parse_list_entries", return_value=([entry], [])), \
                 patch.object(ci, "request_with_retry", side_effect=TimeoutError("timeout")), \
                 patch.object(sys, "argv", ["sync_ciasi.py", "--candidate-dir", str(out_dir)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, "未生成候选"):
                    ci.main()

            self.assertFalse((out_dir / "candidate.json").exists())
            self.assertEqual(catalog_path.read_bytes(), raw)

    def test_verified_unverified_unmapped_and_multi_report_cars_unchanged(self):
        model_y = _find_car(self.baseline, "tesla-model-y-2024")
        t1013 = _find_ciasi_test(model_y, 1013)
        entry, detail = _matching_pair_for_existing(model_y, t1013)

        result = ci.reconcile_ciasi_sync(
            self.baseline,
            [(entry, detail)],
            min_year=2024,
            max_year=2025,
            limit=None,
            black_ids=set(),
            black_models=set(),
            black_show_ids=set(),
        )
        proposed = result["proposedCatalog"]

        for orig_car, prop_car in zip(self.baseline["cars"], proposed["cars"]):
            self.assertEqual(guard.encoded(orig_car), guard.encoded(prop_car), orig_car["id"])

        prop_y = _find_car(proposed, "tesla-model-y-2024")
        self.assertEqual(
            [guard.report_key(t) for t in prop_y["crashTests"] if t["agency"] == "C-IASI"],
            ["C-IASI:1013", "C-IASI:784"],
        )
        prop_l9 = _find_car(proposed, "li-auto-l9-2026")
        self.assertEqual(
            [guard.report_key(t) for t in prop_l9["crashTests"] if t["agency"] == "C-IASI"],
            ["C-IASI:1018", "C-IASI:749"],
        )

    def test_blacklist_never_deletes_existing_report(self):
        l6 = _find_car(self.baseline, "li-auto-l6-2024")
        t974 = _find_ciasi_test(l6, 974)
        black_entry = _sample_entry(974, year=2024, raw_brand="理想", raw_model="理想 L6", summary=t974["summary"])
        other_car = _find_car(self.baseline, "xiaomi-su7-2024")
        t881 = _find_ciasi_test(other_car, 881)
        fetched_entry, fetched_detail = _matching_pair_for_existing(other_car, t881)

        result = ci.reconcile_ciasi_sync(
            self.baseline,
            [(fetched_entry, fetched_detail)],
            min_year=2021,
            max_year=2026,
            limit=None,
            black_ids=set(),
            black_models=set(),
            black_show_ids={974},
            pre_blacklisted_entries=[black_entry],
        )

        self.assertEqual(guard.encoded(result["proposedCatalog"]), self.baseline_bytes)
        skipped = result["audit"]["skippedBlacklisted"]
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0]["reportKey"], "C-IASI:974")
        self.assertEqual(skipped[0]["existingOwnerCarIds"], ["li-auto-l6-2024"])
        self.assertTrue(skipped[0]["preservedInProposedCatalog"])
        absent_974 = next(x for x in result["audit"]["unfetchedInRange"] if x["reportKey"] == "C-IASI:974")
        self.assertEqual(absent_974["reason"], "blacklisted_show_id_not_fetched")
        self.assertTrue(absent_974["preservedInProposedCatalog"])

    def test_legitimate_shared_ciasi_report_preserved_and_evaluated_per_owner(self):
        catalog = copy.deepcopy(self.baseline)
        l6 = _find_car(catalog, "li-auto-l6-2024")
        t974 = _find_ciasi_test(l6, 974)
        # Sibling 1 has exact same brand/model suffix variant; Sibling 2 has a different model name.
        sibling_same = copy.deepcopy(l6)
        sibling_same["id"] = "li-auto-l6-edition-2024"
        sibling_same["model"] = "理想 L6（特别版）"
        sibling_diff = copy.deepcopy(l6)
        sibling_diff["id"] = "li-auto-l6-other-2024"
        sibling_diff["model"] = "理想 L6X"
        catalog["cars"].extend([sibling_same, sibling_diff])

        entry, detail = _matching_pair_for_existing(l6, t974)
        result = ci.reconcile_ciasi_sync(
            catalog,
            [(entry, detail)],
            min_year=2021,
            max_year=2026,
            limit=None,
            black_ids=set(),
            black_models=set(),
            black_show_ids=set(),
        )
        # Shared reports are NEVER deleted or migrated.
        self.assertEqual(guard.encoded(result["proposedCatalog"]), guard.encoded(catalog))
        # Each owner is evaluated independently!
        matched_ids = [m["carId"] for m in result["audit"]["matchedUnchanged"]]
        self.assertEqual(matched_ids, ["li-auto-l6-2024"])
        uncertain = result["audit"]["matchedUnconfirmed"]
        self.assertEqual([x["carId"] for x in uncertain], ["li-auto-l6-edition-2024"])
        self.assertIn("model_suffix_unconfirmed", uncertain[0]["unconfirmedReasons"])
        self.assertTrue(uncertain[0]["sharedReport"])
        self.assertEqual(result["audit"]["pendingReview"][0]["unconfirmedId"], uncertain[0]["unconfirmedId"])
        self.assertTrue(all(m["sharedReport"] for m in result["audit"]["matchedUnchanged"]))
        conflict_ids = [c["carId"] for c in result["audit"]["conflicts"]]
        self.assertEqual(conflict_ids, ["li-auto-l6-other-2024"])
        self.assertIn("model_mismatch_with_existing_owner", result["audit"]["conflicts"][0]["conflictReasons"])


class CiasiAuditAndMatchingTests(unittest.TestCase):
    """Category B & P1-01, P2-01, P2-02, P2-03, P2-04: Consistency, conflicts, matching, IDs."""

    @classmethod
    def setUpClass(cls):
        cls.baseline = _load_baseline_catalog()

    def _run(self, items, *, catalog=None, black_ids=None, black_models=None):
        return ci.reconcile_ciasi_sync(
            catalog or self.baseline,
            items,
            min_year=2021,
            max_year=2026,
            limit=None,
            black_ids=black_ids or set(),
            black_models=black_models or set(),
            black_show_ids=set(),
        )

    def test_p1_01_existing_report_consistency_six_scenarios(self):
        l6 = _find_car(self.baseline, "li-auto-l6-2024")
        t974 = _find_ciasi_test(l6, 974)

        # Scenario 1: Upstream missing a summary grade -> matchedUnconfirmed, NOT matchedUnchanged.
        e1, d1 = _matching_pair_for_existing(l6, t974)
        e1["summary"] = {k: v for k, v in e1["summary"].items() if k != "safetyAssist"}
        r1 = self._run([(e1, d1)])
        self.assertEqual(r1["audit"]["matchedUnchanged"], [])
        self.assertEqual(len(r1["audit"]["matchedUnconfirmed"]), 1)
        self.assertIn("summary.safetyAssist", r1["audit"]["matchedUnconfirmed"][0]["unconfirmedFields"])

        # Scenario 2: Upstream missing an existing structured detail grade -> matchedUnconfirmed.
        e2, d2 = _matching_pair_for_existing(l6, t974)
        del d2["sub_ratings"]["whiplashSeats"]
        r2 = self._run([(e2, d2)])
        self.assertEqual(r2["audit"]["matchedUnchanged"], [])
        self.assertEqual(len(r2["audit"]["matchedUnconfirmed"]), 1)
        self.assertIn("details.whiplashSeats", r2["audit"]["matchedUnconfirmed"][0]["unconfirmedFields"])

        # Scenario 3: Protocol unknown -> matchedUnconfirmed, NOT matchedUnchanged.
        e3, d3 = _matching_pair_for_existing(l6, t974)
        e3["list_protocols"] = []
        d3["protocol_mentions"] = []
        d3["protocol_version"] = None
        r3 = self._run([(e3, d3)])
        self.assertEqual(r3["audit"]["matchedUnchanged"], [])
        self.assertEqual(len(r3["audit"]["matchedUnconfirmed"]), 1)
        self.assertIn("protocolVersion", r3["audit"]["matchedUnconfirmed"][0]["unconfirmedFields"])

        # Scenario 4: Brand unknown vs model/testedTrim mismatch -> unconfirmed / conflicts.
        e4a, d4a = _matching_pair_for_existing(l6, t974)
        e4a["raw_brand"] = ""
        r4a = self._run([(e4a, d4a)])
        self.assertEqual(r4a["audit"]["matchedUnchanged"], [])
        self.assertIn("car.brand", r4a["audit"]["matchedUnconfirmed"][0]["unconfirmedFields"])

        e4b, d4b = _matching_pair_for_existing(l6, t974)
        e4b["raw_model"] = "理想 L9"
        d4b["trims"] = [{"name": "2026款 Ultra", "config": {}}]
        r4b = self._run([(e4b, d4b)])
        self.assertEqual(r4b["audit"]["matchedUnchanged"], [])
        self.assertIn("model_mismatch_with_existing_owner", r4b["audit"]["conflicts"][0]["conflictReasons"])
        self.assertIn("tested_trim_changed", r4b["audit"]["conflicts"][0]["conflictReasons"])

        # Scenario 5: Existing uncomparable detail field (aebCarToCar on Corolla 2019) -> matchedUnconfirmed.
        corolla = _find_car(self.baseline, "toyota-corolla-2019")
        t844 = _find_ciasi_test(corolla, 844)
        e5, d5 = _matching_pair_for_existing(corolla, t844)
        r5 = ci.reconcile_ciasi_sync(
            self.baseline, [(e5, d5)], min_year=2019, max_year=2026, limit=None,
            black_ids=set(), black_models=set(), black_show_ids=set(),
        )
        self.assertEqual(r5["audit"]["matchedUnchanged"], [])
        self.assertEqual(len(r5["audit"]["matchedUnconfirmed"]), 1)
        self.assertIn("details.aebCarToCar", r5["audit"]["matchedUnconfirmed"][0]["unconfirmedFields"])

        # Scenario 6: Detail has unrecognized rating or score anomaly -> matchedUnconfirmed, NOT matchedUnchanged.
        e6, d6 = _matching_pair_for_existing(l6, t974)
        d6["unrecognized_ratings"] = [{"field": "sideImpact", "rawText": "优秀", "rawImgSrc": None, "region": "boxfirstR"}]
        r6 = self._run([(e6, d6)])
        self.assertEqual(r6["audit"]["matchedUnchanged"], [])
        self.assertIn("detail_unrecognized_rating_evidence", r6["audit"]["matchedUnconfirmed"][0]["unconfirmedReasons"])

    def test_existing_report_unchanged_vs_grade_protocol_url_brand_conflicts(self):
        l6 = _find_car(self.baseline, "li-auto-l6-2024")
        t974 = _find_ciasi_test(l6, 974)

        # 1. Fully verified match -> matchedUnchanged
        e_ok, d_ok = _matching_pair_for_existing(l6, t974)
        res_ok = self._run([(e_ok, d_ok)])
        self.assertEqual(len(res_ok["audit"]["matchedUnchanged"]), 1)
        self.assertEqual(res_ok["audit"]["conflicts"], [])
        self.assertEqual(res_ok["audit"]["matchedUnconfirmed"], [])
        self.assertIn("fetched", res_ok["audit"]["matchedUnchanged"][0])

        # 2. Summary grade + protocol changed -> audit.conflicts, existing report unchanged
        e_diff, d_diff = _matching_pair_for_existing(l6, t974)
        e_diff["summary"] = dict(t974["summary"], occupantSafety="G")
        e_diff["list_protocols"] = ["2020版规程"]
        d_diff["protocol_mentions"] = ["2020版规程"]
        res_diff = self._run([(e_diff, d_diff)])
        self.assertEqual(guard.encoded(res_diff["proposedCatalog"]), guard.encoded(self.baseline))
        self.assertEqual(res_diff["audit"]["matchedUnchanged"], [])
        conflict = res_diff["audit"]["conflicts"][0]
        self.assertIn("summary_grade_changed", conflict["conflictReasons"])
        self.assertIn("protocol_changed", conflict["conflictReasons"])

        # 3. URL casing / brand mismatch on existing report identity -> audit.conflicts
        cat_url = copy.deepcopy(self.baseline)
        _find_ciasi_test(_find_car(cat_url, "li-auto-l6-2024"), 974)["reportUrl"] = (
            "https://WWW.CIASI.ORG.CN/products/show-974.html"
        )
        e_url, d_url = _matching_pair_for_existing(l6, t974)
        e_url["raw_brand"] = "问界"
        res_url = self._run([(e_url, d_url)], catalog=cat_url)
        self.assertEqual(guard.encoded(res_url["proposedCatalog"]), guard.encoded(cat_url))
        c_reasons = res_url["audit"]["conflicts"][0]["conflictReasons"]
        self.assertIn("report_url_mismatch", c_reasons)
        self.assertIn("brand_mismatch_with_existing_owner", c_reasons)

    def test_new_report_for_existing_car_and_new_car_candidate_never_touch_proposed_catalog(self):
        civic_new = (
            _sample_entry(9001, year=2026, raw_brand="本田", raw_model="思域", list_protocols=["2023版规程"]),
            _sample_detail(protocol_mentions=["2023版规程"]),
        )
        brand_new = (
            _sample_entry(9002, year=2026, raw_brand="星途", raw_model="全新测试SUV", list_protocols=["2023版规程"]),
            _sample_detail(protocol_mentions=["2023版规程"]),
        )
        res = self._run([civic_new, brand_new])

        self.assertEqual(guard.encoded(res["proposedCatalog"]), guard.encoded(self.baseline))
        self.assertEqual(len(res["proposedCatalog"]["cars"]), 161)

        pending = {item["showId"]: item for item in res["audit"]["pendingReview"]}
        self.assertEqual(set(pending), {9001, 9002})

        p9001 = pending[9001]
        self.assertEqual(p9001["kind"], "new_report_for_existing_car")
        self.assertEqual([m["carId"] for m in p9001["candidateMatches"]], ["honda-civic-2023"])
        self.assertIn("suffix_or_generation_check_required", p9001["reviewReasons"])
        self.assertIn("target_car_is_verified", p9001["reviewReasons"])

        p9002 = pending[9002]
        self.assertEqual(p9002["kind"], "new_car_candidate")
        nc = res["audit"]["newCarCandidates"][0]
        self.assertEqual(nc["candidateId"], p9002["candidateId"])
        self.assertTrue(nc["reviewRequired"] and nc["notAddedToProposedCatalog"])
        self.assertEqual(nc["normalizedBrand"], "星途")
        self.assertEqual(nc["normalizedModel"], "全新测试SUV")

    def test_cross_brand_homonyms_and_suffixes_never_mismerge(self):
        cases = [
            (9101, "尚界", "H5", ["shangjie-h5-2025"], ["hongqi-h5-2022"]),
            (9102, "红旗", "H5", ["hongqi-h5-2022"], ["shangjie-h5-2025"]),
            (9103, "小鹏", "P7", ["xpeng-p7-2025"], ["honda-p7-2025"]),
            (9104, "本田", "P7", ["honda-p7-2025"], ["xpeng-p7-2025"]),
            (9105, "别克", "E5", ["buick-e5-2023"], ["audi-e5-2025"]),
            (9106, "奥迪", "E5", ["audi-e5-2025"], ["buick-e5-2023"]),
            (9107, "小鹏", "P7+", ["xpeng-p7-plus-2025"], []),
            (9108, "新品牌测试", "H5", [], ["hongqi-h5-2022", "shangjie-h5-2025"]),
        ]
        items = [
            (_sample_entry(sid, year=2026, raw_brand=brand, raw_model=model), _sample_detail())
            for sid, brand, model, _, _ in cases
        ]
        res = self._run(items)
        self.assertEqual(guard.encoded(res["proposedCatalog"]), guard.encoded(self.baseline))

        pending = {item["showId"]: item for item in res["audit"]["pendingReview"]}
        for sid, brand, model, expected_matches, expected_cross in cases:
            with self.subTest(brand=brand, model=model):
                item = pending[sid]
                self.assertEqual([m["carId"] for m in item["candidateMatches"]], expected_matches)
                cross_ids = [c["carId"] for c in item["crossBrandSameModelWarnings"]]
                for cid in expected_cross:
                    self.assertIn(cid, cross_ids)

    def test_unknown_brand_and_multiple_candidates_go_to_pending_review(self):
        catalog = copy.deepcopy(self.baseline)
        corolla = _find_car(catalog, "toyota-corolla-2019")
        corolla_2025 = copy.deepcopy(corolla)
        corolla_2025["id"] = "toyota-corolla-2025"
        corolla_2025["model"] = "卡罗拉（2025款）"
        corolla_2025["crashTests"] = []
        catalog["cars"].append(corolla_2025)

        items = [
            (_sample_entry(9201, year=2026, raw_brand="", raw_model="H5"), _sample_detail()),
            (_sample_entry(9202, year=2026, raw_brand="未知", raw_model="P7"), _sample_detail()),
            (_sample_entry(9203, year=2026, raw_brand="丰田", raw_model="卡罗拉"), _sample_detail()),
        ]
        res = self._run(items, catalog=catalog)
        self.assertEqual(guard.encoded(res["proposedCatalog"]), guard.encoded(catalog))
        self.assertEqual(res["audit"]["newCarCandidates"], [])

        pending = {item["showId"]: item for item in res["audit"]["pendingReview"]}
        for sid in (9201, 9202):
            self.assertEqual(pending[sid]["kind"], "unconfirmed_identity")
            self.assertIsNone(pending[sid]["suggestedId"])
            self.assertEqual(pending[sid]["candidateMatches"], [])
            self.assertIn("unknown_brand", pending[sid]["reviewReasons"])
            self.assertGreater(len(pending[sid]["nameOnlyHints"]), 0)

        ambiguous = pending[9203]
        self.assertEqual(ambiguous["kind"], "ambiguous_car_match")
        self.assertIsNone(ambiguous["suggestedId"])
        self.assertIn("multiple_candidate_cars", ambiguous["reviewReasons"])
        self.assertEqual(
            [m["carId"] for m in ambiguous["candidateMatches"]],
            ["toyota-corolla-2019", "toyota-corolla-2025"],
        )

    def test_p2_01_duplicate_invalid_show_zero_and_leading_zero_identities_fail_closed(self):
        # 1. Invalid reportUrl in existing catalog
        bad_url_cat = copy.deepcopy(self.baseline)
        _find_car(bad_url_cat, "li-auto-l6-2024")["crashTests"][0]["reportUrl"] = "https://www.ciasi.org.cn/"
        with self.assertRaisesRegex(ValueError, "无法解析的 C-IASI 报告身份"):
            ci.build_existing_ciasi_index(bad_url_cat)

        # 2. show-0.html in existing catalog -> fail-closed
        zero_cat = copy.deepcopy(self.baseline)
        _find_car(zero_cat, "li-auto-l6-2024")["crashTests"][0]["reportUrl"] = (
            "https://www.ciasi.org.cn/products/show-0.html"
        )
        with self.assertRaisesRegex(ValueError, "非正整数"):
            ci.build_existing_ciasi_index(zero_cat)

        # 3. Leading-zero show-0974.html in existing catalog -> fail-closed
        lead_cat = copy.deepcopy(self.baseline)
        _find_car(lead_cat, "li-auto-l6-2024")["crashTests"][0]["reportUrl"] = (
            "https://www.ciasi.org.cn/products/show-0974.html"
        )
        with self.assertRaisesRegex(ValueError, "前导零"):
            ci.build_existing_ciasi_index(lead_cat)

        # 4. Duplicate C-IASI report identity within same car
        dup_cat = copy.deepcopy(self.baseline)
        l6 = _find_car(dup_cat, "li-auto-l6-2024")
        l6["crashTests"].append(copy.deepcopy(l6["crashTests"][0]))
        with self.assertRaisesRegex(ValueError, "重复 C-IASI 报告身份"):
            ci.build_existing_ciasi_index(dup_cat)

        # 5. Duplicate show_id in fetched batch
        e = _sample_entry(9301, year=2026, raw_brand="理想", raw_model="测试车")
        with self.assertRaisesRegex(ValueError, "重复"):
            self._run([(e, _sample_detail()), (e, _sample_detail())])

        # 6. Invalid show_id, empty URL, leading zero URL, or mismatched URL
        with self.assertRaisesRegex(ValueError, "非法"):
            ci._validate_show_id_and_url(0, "https://www.ciasi.org.cn/products/show-0.html")
        with self.assertRaisesRegex(ValueError, "缺失"):
            ci._validate_show_id_and_url(974, "")
        with self.assertRaisesRegex(ValueError, "前导零"):
            ci._validate_show_id_and_url(974, "https://www.ciasi.org.cn/products/show-0974.html")
        with self.assertRaisesRegex(ValueError, "不一致"):
            ci._validate_show_id_and_url(974, "https://www.ciasi.org.cn/products/show-975.html")

    def test_p2_02_legacy_fixed_mapping_conflicts_do_not_override_identity(self):
        # Legacy mapping points show-9988 -> li-auto-l6-2024, but fetched report is 问界 M99.
        with patch.dict(ci.EXISTING_CAR_SHOW_IDS, {"li-auto-l6-2024": [974, 9988]}):
            item = (_sample_entry(9988, year=2026, raw_brand="问界", raw_model="M99"), _sample_detail())
            res = self._run([item])
        p = res["audit"]["pendingReview"][0]
        self.assertEqual(p["kind"], "legacy_hint_conflict")
        self.assertEqual(p["candidateMatches"], [])
        self.assertIn("legacy_hint_conflict", p["reviewReasons"])
        self.assertEqual(p["legacyHintConflicts"][0]["carId"], "li-auto-l6-2024")
        self.assertIn("legacy_hint_brand_mismatch", p["legacyHintConflicts"][0]["conflictReasons"])
        self.assertIn("legacy_hint_model_mismatch", p["legacyHintConflicts"][0]["conflictReasons"])
        self.assertEqual(res["audit"]["newCarCandidates"], [])

    def test_p2_03_star_model_blacklist_p7_plus_and_suggested_id_collisions(self):
        # 1. Trailing '*' preserved in rawModel, stripped for blacklist matching against ("智己", "L7")
        star_black = (_sample_entry(9401, year=2026, raw_brand="智己", raw_model="L7*"), _sample_detail())
        # 2. P7 vs P7+ for a brand with no existing P7 -> distinct slugs (xpeng-p7-2026 vs xpeng-p7-plus-2026)
        p7_slug, _ = ci.build_slug_id_and_code("小鹏", "P7", 2026)
        p7_plus_slug, _ = ci.build_slug_id_and_code("小鹏", "P7+", 2026)
        self.assertEqual(p7_slug, "xpeng-p7-2026")
        self.assertEqual(p7_plus_slug, "xpeng-p7-plus-2026")
        self.assertNotEqual(p7_slug, p7_plus_slug)

        # 3. suggestedId checks existing public IDs & same-batch collisions, and returns None for unmapped brand.
        catalog = copy.deepcopy(self.baseline)
        # Inject an existing car whose public ID is 'exeed-x99-2026' (different model name so candidate is new).
        dummy = copy.deepcopy(catalog["cars"][0])
        dummy["id"] = "exeed-x99-2026"
        dummy["brand"] = "星途"
        dummy["model"] = "占位车型"
        dummy["crashTests"] = []
        catalog["cars"].append(dummy)

        items = [
            star_black,
            (_sample_entry(9402, year=2026, raw_brand="星途", raw_model="X99", body_type="suv"), _sample_detail()),
            (_sample_entry(9403, year=2026, raw_brand="星途", raw_model="X99", body_type="sedan"), _sample_detail()),
            (_sample_entry(9404, year=2026, raw_brand="未收录新品牌", raw_model="Alpha"), _sample_detail()),
        ]
        res = self._run(items, catalog=catalog, black_models={("智己", "L7")})

        # 9401 skipped via blacklist even though raw_model had '*'
        self.assertEqual([s["showId"] for s in res["audit"]["skippedBlacklisted"]], [9401])
        self.assertEqual(res["audit"]["skippedBlacklisted"][0]["rawModel"], "L7*")
        self.assertEqual(res["audit"]["skippedBlacklisted"][0]["normalizedModel"], "L7")

        cands = {c["reportKeys"][0]: c for c in res["audit"]["newCarCandidates"]}
        # 9402 & 9403 avoid colliding with existing 'exeed-x99-2026' and with each other!
        self.assertEqual(cands["C-IASI:9403"]["suggestedId"], "exeed-x99-2026-2")
        self.assertEqual(cands["C-IASI:9402"]["suggestedId"], "exeed-x99-2026-3")
        # 9404 has unmapped brand -> suggestedId is None (does not fabricate car-alpha-2026).
        self.assertIsNone(cands["C-IASI:9404"]["suggestedId"])
        self.assertEqual(cands["C-IASI:9404"]["suggestedIdStatus"], "brand_slug_unmapped_manual_required")

    def test_p2_04_unknown_body_type_never_defaults_to_sedan_and_trucks_filtered(self):
        self.assertEqual(ci.classify_vehicle_level("中型SUV"), ("suv", "recognized", None))
        self.assertEqual(ci.classify_vehicle_level("中大型MPV"), ("mpv", "recognized", None))
        self.assertEqual(ci.classify_vehicle_level("紧凑型轿车"), ("sedan", "recognized", None))
        self.assertEqual(ci.classify_vehicle_level("皮卡"), (None, "out_of_scope", "out_of_scope_vehicle_type:皮卡"))
        self.assertEqual(ci.classify_vehicle_level("轻型货车"), (None, "out_of_scope", "out_of_scope_vehicle_type:货车"))
        for unknown_lvl in ("", "未知", "跨界车", "特种乘用车"):
            with self.subTest(level=unknown_lvl):
                self.assertEqual(ci.classify_vehicle_level(unknown_lvl), (None, "unknown", None))

        item = (
            _sample_entry(
                9450, year=2026, raw_brand="星途", raw_model="跨界新车",
                level="跨界车", body_type=None, body_type_status="unknown",
            ),
            _sample_detail(),
        )
        res = self._run([item])
        nc = res["audit"]["newCarCandidates"][0]
        self.assertIsNone(nc["bodyType"])
        self.assertEqual(nc["bodyTypeStatus"], "unknown")
        self.assertIn("bodyType", nc["unknownFields"])
        self.assertIn("body_type_unknown", nc["reviewReasons"])


class CiasiSafetyConfigAndProtocolTests(unittest.TestCase):
    """Category D & P1-03, P1-04: Airbag counts (no fake 0/False) & protocol resolution."""

    def test_p1_03_unknown_optional_and_partial_airbag_counts_never_fake_zero(self):
        # 1. Empty trims -> unknown, None (never 0)
        empty_obs = ci.extract_tested_trim_observations([], has_high_trim_star=False)
        self.assertEqual(empty_obs["airbagCountStatus"], "unknown")
        self.assertIsNone(empty_obs["observedTestedAirbagCountMin"])
        self.assertIsNone(empty_obs["confirmedPresentAirbagLowerBoundMin"])

        # 2. Only unknown or optional or partial none -> MUST NOT produce 0!
        for label, cfg in (
            ("only_unknown", {"前/后排侧气帘": "unknown"}),
            ("only_optional", {"前/后排侧气帘": "optional", "前排侧气囊": "optional"}),
            ("partial_none", {"驾驶席膝部气囊": "none"}),
        ):
            with self.subTest(case=label):
                obs = ci.extract_tested_trim_observations([{"name": "T1", "config": cfg}], has_high_trim_star=False)
                self.assertEqual(obs["airbagCountStatus"], "unknown")
                self.assertIsNone(obs["observedTestedAirbagCountMin"])
                self.assertIsNone(obs["confirmedPresentAirbagLowerBoundMin"])
                t0 = obs["trims"][0]
                self.assertIsNone(t0["observedTestedAirbagCount"])
                self.assertIsNone(t0["confirmedPresentAirbagLowerBound"])
                if label == "partial_none":
                    self.assertEqual(t0["confirmedAbsentAirbagItems"], ["驾驶席膝部气囊"])
                    self.assertEqual(len(t0["unknownOrMissingAirbagItems"]), 7)

        # 3. Category labels do not establish the number of independent physical units.
        partial_cfg = {
            "驾驶员正面气囊": "standard",
            "前排乘员正面气囊": "standard",
            "前排侧气囊": "standard",
            "前/后排侧气帘": "standard",
            "AEB": "standard",
        }
        partial_obs = ci.extract_tested_trim_observations(
            [{"name": "2025款 旗舰版", "config": partial_cfg}], has_high_trim_star=False
        )
        self.assertEqual(partial_obs["scope"], "tested_trim_only")
        self.assertFalse(partial_obs["representsLineupStandard"])
        self.assertEqual(partial_obs["airbagCountStatus"], "unknown")
        self.assertIsNone(partial_obs["observedTestedAirbagCountMin"])
        self.assertIsNone(partial_obs["confirmedPresentAirbagLowerBoundMin"])
        self.assertEqual(len(partial_obs["trims"][0]["confirmedStandardAirbagItems"]), 4)
        for key, value in partial_obs["lineupStandard"].items():
            self.assertEqual(value, "unknown", f"{key} must remain unknown")

        # 4. Exhausting the known labels still supplies no direct count.
        complete_cfg = {k: "none" for k in ci.AIRBAG_ITEMS}
        complete_cfg.update(
            {
                "驾驶员正面气囊": "standard",
                "前排乘员正面气囊": "standard",
                "前排侧气囊": "standard",
                "前/后排侧气帘": "standard",
            }
        )
        complete_obs = ci.extract_tested_trim_observations(
            [{"name": "2025款 完整表", "config": complete_cfg}], has_high_trim_star=False
        )
        self.assertEqual(complete_obs["airbagCountStatus"], "unknown")
        self.assertIsNone(complete_obs["observedTestedAirbagCountMin"])
        self.assertIsNone(complete_obs["observedTestedAirbagCountMax"])
        self.assertIsNone(complete_obs["confirmedPresentAirbagLowerBoundMin"])
        for labels in (ci.AIRBAG_ITEMS, {"前排侧气囊"}, {"前/后排侧气帘"}):
            obs = ci.extract_tested_trim_observations(
                [{"name": "T", "config": {k: "standard" for k in labels}}], False
            )
            self.assertIsNone(obs["observedTestedAirbagCountMax"])
            self.assertIsNone(obs["confirmedPresentAirbagLowerBoundMax"])
        for key, value in complete_obs["lineupStandard"].items():
            self.assertEqual(value, "unknown")

    def test_protocol_never_inferred_from_year_and_preserves_unrecognized_and_conflicts(self):
        p_missing = ci.resolve_protocol([], [])
        self.assertIsNone(p_missing["version"])
        self.assertEqual(p_missing["status"], "unknown")
        self.assertEqual(p_missing["parseStatus"], "missing")
        self.assertFalse(p_missing["inferredFromYear"])

        p_official = ci.resolve_protocol([], ["2023版规程"])
        self.assertEqual(p_official["version"], "2023版规程")
        self.assertEqual(p_official["status"], "official")
        self.assertEqual(p_official["parseStatus"], "recognized")

        p_conflict = ci.resolve_protocol(["2020版规程"], ["2023版规程"])
        self.assertIsNone(p_conflict["version"])
        self.assertEqual(p_conflict["status"], "conflict")
        self.assertEqual(p_conflict["rawValues"], ["2020版规程", "2023版规程"])

        # Unrecognized protocol declaration must be preserved, not silently dropped.
        p_unrec = ci.resolve_protocol([], ["试行补充测评规程"])
        self.assertIsNone(p_unrec["version"])
        self.assertEqual(p_unrec["status"], "unknown")
        self.assertEqual(p_unrec["parseStatus"], "unrecognized_declaration")
        self.assertEqual(len(p_unrec["rawDeclarations"]), 1)
        self.assertFalse(p_unrec["rawDeclarations"][0]["recognized"])


class CiasiDeterminismAndCliValidationTests(unittest.TestCase):
    """Category E & P2-07: CLI arg validation, order invariance, and REAL PYTHONHASHSEED verification."""

    @classmethod
    def setUpClass(cls):
        cls.baseline = _load_baseline_catalog()

    def test_invalid_cli_args_rejected_before_dir_creation_or_request(self):
        bad_arg_sets = [
            ["--limit", "0"],
            ["--limit", "-5"],
            ["--min-year", "2026", "--max-year", "2024"],
            ["--min-year", "1999", "--max-year", "2024"],
            ["--min-year", "2021", "--max-year", "2200"],
            ["--delay-min", "-0.1"],
            ["--delay-max", "-1"],
            ["--delay-min", "2.0", "--delay-max", "1.0"],
            ["--delay-min", "nan"],
            ["--delay-max", "inf"],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for idx, extra_args in enumerate(bad_arg_sets):
                dest = root / f"bad-{idx}"
                with self.subTest(args=extra_args), \
                     patch.object(ci, "request_with_retry", side_effect=AssertionError("must not request")) as req, \
                     patch.object(sys, "argv", ["sync_ciasi.py", "--candidate-dir", str(dest), *extra_args]), \
                     contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as cm:
                        ci.main()
                    self.assertEqual(cm.exception.code, 2)
                    self.assertFalse(dest.exists())
                    req.assert_not_called()

    def test_deterministic_repeated_runs_and_shuffled_upstream_order(self):
        l6 = _find_car(self.baseline, "li-auto-l6-2024")
        t974 = _find_ciasi_test(l6, 974)
        items = [
            _matching_pair_for_existing(l6, t974),
            (_sample_entry(9501, year=2026, raw_brand="星途", raw_model="纯中文车型甲"), _sample_detail()),
            (_sample_entry(9502, year=2026, raw_brand="本田", raw_model="思域"), _sample_detail()),
            (_sample_entry(9503, year=2026, raw_brand="", raw_model="H5"), _sample_detail()),
        ]
        run1 = ci.reconcile_ciasi_sync(
            self.baseline, items, min_year=2021, max_year=2026, limit=None,
            black_ids=set(), black_models=set(), black_show_ids=set(),
        )
        run2 = ci.reconcile_ciasi_sync(
            self.baseline, list(reversed(items)), min_year=2021, max_year=2026, limit=None,
            black_ids=set(), black_models=set(), black_show_ids=set(),
        )
        self.assertEqual(guard.encoded(run1), guard.encoded(run2))
        review_ids = [r["reviewId"] for r in run1["audit"]["pendingReview"]]
        self.assertEqual(len(review_ids), len(set(review_ids)))
        cand_ids = [c["candidateId"] for c in run1["audit"]["newCarCandidates"]]
        self.assertEqual(len(cand_ids), len(set(cand_ids)))

    def test_p2_07_deterministic_across_python_processes_with_effective_hash_seeds(self):
        # Run without -I in a sanitized environment so PYTHONHASHSEED truly takes effect,
        # and verify hash probes are equal for identical seeds and DIFFERENT for different seeds.
        probe = (
            "import json, sys; from unittest.mock import MagicMock, patch\n"
            "sys.path.insert(0, 'scripts')\n"
            "import catalog_guard as g\n"
            "with patch.dict(sys.modules, {'httpx': MagicMock(), 'bs4': MagicMock()}):\n"
            "    import sync_ciasi as ci\n"
            "cat = json.loads(g.git_files(g.INITIAL, g.CATALOG)[g.CATALOG])\n"
            "e1 = {'show_id': 9601, 'year': 2026, 'raw_brand': '星途', 'raw_model': '星途纯中文车型', "
            "'body_type': 'suv', 'body_type_status': 'recognized', "
            "'summary': {'crashworthinessAndRepair': 'G', 'occupantSafety': 'G+', "
            "'pedestrianSafety': 'G', 'safetyAssist': 'G+'}, "
            "'report_url': 'https://www.ciasi.org.cn/products/show-9601.html'}\n"
            "d1 = {'trims': [], 'tested_msrp': None, 'sub_ratings': {'sideImpact': 'G'}, 'protocol_mentions': []}\n"
            "res = ci.reconcile_ciasi_sync(cat, [(e1, d1)], min_year=2021, max_year=2026, limit=None, "
            "black_ids=set(), black_models=set(), black_show_ids=set())\n"
            "print(json.dumps({'hashProbe': hash('safecar-hash-probe'), 'payload': g.encoded(res).decode('utf-8')}))\n"
        )
        base_env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}

        def run_with_seed(seed: str) -> dict:
            env = dict(base_env, PYTHONHASHSEED=seed)
            proc = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", "-s", "-c", probe],
                env=env, capture_output=True, encoding="utf-8", check=True,
            )
            return json.loads(proc.stdout.strip())

        r1a = run_with_seed("1")
        r1b = run_with_seed("1")
        r2 = run_with_seed("987654321")

        # Prove PYTHONHASHSEED actually took effect in the subprocesses!
        self.assertEqual(r1a["hashProbe"], r1b["hashProbe"])
        self.assertNotEqual(r1a["hashProbe"], r2["hashProbe"])
        # Business output must remain byte-for-byte identical across different hash seeds!
        self.assertEqual(r1a["payload"], r1b["payload"])
        self.assertEqual(r1a["payload"], r2["payload"])
        parsed = json.loads(r1a["payload"])
        self.assertRegex(parsed["audit"]["newCarCandidates"][0]["suggestedId"], r"^exeed-model-[0-9a-f]{8}-2026$")


@unittest.skipUnless(find_spec("bs4") and find_spec("httpx"), "requires BeautifulSoup and HTTPX")
class OfflineCiasiEndToEnd(unittest.TestCase):
    """Category C & P1-02, P1-04, P1-05, P1-06, P1-07, P2-05, P2-06: Real BS4 + HTTPX MockTransport."""

    STANDARD_HEADERS = (
        "<tr>"
        "<th>详情</th><th>品牌</th><th>车型</th><th>车型型号</th><th>车型级别</th><th>生产企业</th>"
        "<th>耐撞性与维修经济性</th><th>车内乘员安全</th><th>车外行人安全</th><th>车辆辅助安全</th>"
        "</tr>"
    )

    NEW_DETAIL_HTML = """
    <html><body>
      <nav class="site-nav"><a href="/rules">2017版规程</a><a href="/rules">2020版规程</a></nav>
      <h1 class="detail_title">C-IASI 2023版规程测评结果</h1>
      <div class="report_meta"><p>新车指导价为 24.98 万元</p></div>
      <div class="twoList">
        <div class="boxTwo">
          <table>
            <tr><th>LXA6493SHEVX02（2024款 PRO）</th></tr>
            <tr><td><span>驾驶员正面气囊</span><img src="/img/icon-greendi.png"/></td></tr>
            <tr><td><span>前排乘员正面气囊</span><img src="/img/icon-greendi.png"/></td></tr>
            <tr><td><span>前排侧气囊</span><img src="/img/icon-greendi.png"/></td></tr>
            <tr><td><span>前/后排侧气帘</span><img src="/img/icon-greendi.png"/></td></tr>
            <tr><td><span>AEB</span><img src="/img/icon-greendi.png"/></td></tr>
          </table>
        </div>
        <div class="boxTwo">
          <table>
            <tr><th>LXA6493SHEVX01（2024款 MAX）</th></tr>
            <tr><td><span>驾驶员正面气囊</span><img src="/img/icon-greendi.png"/></td></tr>
            <tr><td><span>前排乘员正面气囊</span><img src="/img/icon-greendi.png"/></td></tr>
            <tr><td><span>前排侧气囊</span><img src="/img/icon-greendi.png"/></td></tr>
            <tr><td><span>前/后排侧气帘</span><img src="/img/icon-greendi.png"/></td></tr>
            <tr><td><span>AEB</span><img src="/img/icon-greendi.png"/></td></tr>
          </table>
        </div>
      </div>
      <div class="twoList_right">
        <div class="boxfirstR">
          <table>
            <tr><td>驾驶员侧正面25%偏置碰撞</td><td><img src="/assets/img/car/level1/2.png"/></td></tr>
            <tr><td>乘员侧正面25%偏置碰撞</td><td><img src="/assets/img/car/level1/2.png"/></td></tr>
            <tr><td>侧面碰撞</td><td><img src="/assets/img/car/level1/2.png"/></td></tr>
            <tr><td>车顶强度</td><td><img src="/assets/img/car/level1/2.png"/></td></tr>
            <tr><td>座椅/头枕</td><td><img src="/assets/img/car/level1/2.png"/></td></tr>
          </table>
        </div>
        <div>AEB C2C，满分 44 分 <td>41</td> 辅助安全 得分率 89.01%</div>
      </div>
      <footer>历年规程参考：2017版规程 辅助安全 得分率 100%</footer>
    </body></html>
    """

    OLD_DETAIL_HTML_NO_PROTOCOL = """
    <html><body>
      <nav>导航：2017版规程 | 2020版规程 | 2023版规程</nav>
      <div class="pur_left_con">
        <div class="pur_le_item"><p>2022款 入门版</p></div>
        <div class="pur_le_item"><div class="pur_l_txt"><p>驾驶员正面气囊</p></div><div class="pur_l_rig"><img src="/img/icon-greendi.png"/></div></div>
      </div>
      <div class="pur_right_con">
        <table>
          <tr><td>驾驶员侧正面25%偏置碰撞</td><td>G</td></tr>
          <tr><td>侧面碰撞</td><td>G</td></tr>
        </table>
      </div>
      <footer>版权所有 历史规程说明：2020版规程</footer>
    </body></html>
    """

    @staticmethod
    def _row(
        show_id: int,
        brand: str,
        model: str,
        *,
        grades=("A", "G+", "G+", "G+"),
        level="SUV",
        model_num=None,
        star="",
        href=None,
    ):
        c, o, p, s = grades
        link_href = href if href is not None else f"/products/show-{show_id}.html"
        mnum = model_num if model_num is not None else f"CODE-{show_id}"
        return (
            f'<tr><td><a href="{link_href}">详情</a></td>'
            f"<td>{brand}</td><td>{model}{star}</td><td>{mnum}</td><td>{level}</td><td>测试厂</td>"
            f"<td>{c}</td><td>{o}</td><td>{p}</td><td>{s}</td></tr>"
        )

    @classmethod
    def _table(cls, year_title: str | int, rows_html: str, title_suffix: str = "") -> str:
        title = f"{year_title}年{title_suffix}" if isinstance(year_title, int) else f"{year_title}{title_suffix}"
        return f'<div class="tableTit">{title}</div><table>{cls.STANDARD_HEADERS}{rows_html}</table>'

    def _real_modules(self):
        import httpx
        import sync_ciasi as real
        from bs4 import BeautifulSoup
        self.assertIs(real.BeautifulSoup, BeautifulSoup)
        self.assertIs(real.httpx, httpx)
        return real, httpx

    def _cli(self, html, detail=None, *options, reject=False, payload=None):
        """Exercise production client options, real parsers, reconciliation and candidate writer."""
        real, httpx = self._real_modules()
        client_type = httpx.Client
        self.requests = []

        def respond(request):
            self.requests.append(str(request.url))
            self.assertEqual(request.url.host, "www.ciasi.org.cn")
            if "get_products_list" in request.url.path:
                return httpx.Response(200, json=payload if payload is not None else {"data": {"views": html}})
            if callable(detail):
                return detail(request)
            return httpx.Response(200, text=detail if detail is not None else self.NEW_DETAIL_HTML)

        def client(**kwargs):
            self.assertIs(kwargs["follow_redirects"], False)
            return client_type(transport=httpx.MockTransport(respond), trust_env=False, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            catalog = Path(tmp) / "cars.json"
            original = guard.encoded(_load_baseline_catalog())
            catalog.write_bytes(original)
            dest = Path(tmp) / "out"
            argv = ["sync_ciasi.py", "--candidate-dir", str(dest), *options]
            with patch.object(real, "CARS_JSON", catalog), patch.object(httpx, "Client", side_effect=client), \
                 patch("time.sleep"), patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                if reject:
                    with self.assertRaises((ValueError, SystemExit)):
                        real.main()
                else:
                    real.main()
            self.assertEqual(catalog.read_bytes(), original)
            candidate = dest / "candidate.json"
            if reject:
                self.assertFalse(candidate.exists())
                return
            result = json.loads(candidate.read_bytes())
            self.assertEqual(guard.encoded(result["proposedCatalog"]), original)
            self.assertEqual(result["counts"]["missing"], 0)
            for key, items in result["audit"].items():
                self.assertEqual(result["counts"][key], len(items), key)
            return result

    def _l6(self, **kwargs):
        return self._row(974, "理想", "理想 L6", model_num="LXA6493SHEVX02", **kwargs)

    def test_round2_owner_identity_and_note_scores(self):
        html = self._table(2024, self._l6())
        detail = self.NEW_DETAIL_HTML
        ok = self._cli(html)["audit"]["matchedUnchanged"][0]["fetched"]
        self.assertEqual(ok["scores"]["assistRate"], "89.01%")
        for reason, listing, page, queue in (
            ("model_num_mismatch_with_existing_trim", html.replace("LXA6493SHEVX02", "ALT-999"), detail, "conflicts"),
            ("detail_model_num_changed", html, detail.replace("LXA6493SHEVX01", "ALT-999"), "conflicts"),
            ("tested_trim_incomplete", html, re.sub(r"<th>.*?</th>", "<th>2024款</th>", detail), "matchedUnconfirmed"),
            ("model_suffix_unconfirmed", html.replace("L6", "L6（海外版）"), detail, "matchedUnconfirmed"),
            ("note_score_changed", html, detail.replace(">41<", ">1<").replace("89.01%", "10%"), "conflicts"),
            ("note_score_missing", html, detail.replace("辅助安全 得分率 89.01%", ""), "matchedUnconfirmed"),
        ):
            with self.subTest(reason=reason):
                audit = self._cli(listing, page)["audit"]
                self.assertEqual(len(audit["matchedUnchanged"]), 0)
                hit = audit[queue][0]
                if queue == "conflicts":
                    self.assertIn(reason, hit["conflictReasons"])
                    if reason == "note_score_changed":
                        self.assertEqual({d["field"] for d in hit["diffs"]}, {"scores.c2cScore", "scores.assistRate"})
                else:
                    self.assertIn(reason, hit["unconfirmedReasons"])
                    self.assertEqual(hit["unconfirmedId"], audit["pendingReview"][0]["unconfirmedId"])

    def test_round2_entire_row_and_raw_path(self):
        _, httpx = self._real_modules()
        row = self._l6()
        path = "/products/show-881.html/../show-974.html"
        for bad in (
            row.replace("<tr>", """<tr onclick="location.href='/products/show-881.html'">"""),
            row.replace("<a ", """<a onclick="window.open('/products/show-881.html')" """),
            row.replace("<td>", '<td onclick="location.href=dynamicTarget">', 1),
            row.replace("<a ", """<a onclick="go('/products/show-974.html'+suffix)" """),
            self._l6(href=path), self._l6(href=path.replace("..", "%2e%2e")), self._l6(href=""),
        ):
            with self.subTest(row=bad):
                self._cli(self._table(2024, bad), reject=True)
                self.assertEqual(len(self.requests), 1)
        self._cli(self._table(2024, row), lambda req: httpx.Response(302, headers={"Location": path}), reject=True)
        self.assertEqual(len(self.requests), 2)
        valid = self._l6(href="show-974.html").replace("<tr>", """<tr onclick="window.open('/products/show-974.html')">""")
        item = self._cli(self._table(2024, valid))["audit"]["matchedUnchanged"][0]
        self.assertEqual(len(item["fetched"]["identityClues"]), 2)

        def one_redirect(req):
            if len(self.requests) == 2:
                return httpx.Response(302, headers={"Location": "show-974.html"})
            return httpx.Response(200, text=self.NEW_DETAIL_HTML)

        self.assertEqual(self._cli(self._table(2024, row), one_redirect)["counts"]["matchedUnchanged"], 1)
        self.assertEqual(len(self.requests), 3)

    def test_round2_config_categories_are_not_counts(self):
        rows = "".join(f'<tr><td><span>{name}</span><img src="icon-radca.png"></td></tr>' for name in (
            "前/后排侧气帘", "前排侧气囊", "后排侧气囊", "驾驶员正面气囊", "前排乘员正面气囊",
            "前排中间气囊", "驾驶席膝部气囊", "副驾驶席膝部气囊"))
        extra = '<tr><td><span>后排中央气囊</span><img src="icon-greendi.png"></td></tr>'
        for more in ("", extra, extra + extra.replace("greendi", "radca")):
            with self.subTest(more=more):
                page = re.sub(r'(<th>.*?</th></tr>).*?</table>', r'\1' + rows + more + '</table>', self.NEW_DETAIL_HTML, flags=re.S)
                hit = self._cli(self._table(2024, self._l6()), page)["audit"]
                record = (hit["matchedUnchanged"] + hit["matchedUnconfirmed"] + hit["conflicts"])[0]["fetched"]
                safety = record["testedTrimSafety"]
                self.assertEqual(safety["airbagCountStatus"], "unknown")
                self.assertIsNone(safety["observedTestedAirbagCountMin"])
                self.assertIsNone(safety["confirmedPresentAirbagLowerBoundMax"])
                self.assertIn("testedTrimAirbagCount", record["unknownFields"])
                trim = safety["trims"][0]
                self.assertEqual(len(trim["configObservations"]), 8 + more.count("<tr>"))
                if more.count("<tr>") == 2:
                    self.assertEqual(trim["config"]["后排中央气囊"], "unknown")
                    self.assertEqual(len(hit["matchedUnchanged"]), 0)

    def test_round2_current_report_protocol(self):
        for statement, state in (
            ("本报告不适用2023版规程", "unknown"), ("本次未采用2023版规程", "unknown"),
            ("下载中心：2020版规程", "unknown"), ("本次适用规程：新版（待发布）", "unknown"),
            ("上一代采用2020版规程，本次适用2023版规程", "official"),
            ("本次适用2020版规程，本报告采用2023版规程", "conflict"),
        ):
            with self.subTest(statement=statement):
                page = self.NEW_DETAIL_HTML.replace("C-IASI 2023版规程测评结果", statement)
                a = self._cli(self._table(2024, self._l6()), page)["audit"]
                queue = {"unknown": "matchedUnconfirmed", "conflict": "conflicts", "official": "matchedUnchanged"}[state]
                self.assertEqual(len(a[queue]), 1)
                proto = a[queue][0]["fetched"]["protocol"]
                self.assertEqual(proto["status"], state)
                self.assertTrue(any(statement in x["text"] for x in proto["rawDeclarations"]))

    def test_round2_only_test_year(self):
        for title in ("2025年款车型", "2023年版规程", "2025年款（2023年版规程）"):
            with self.subTest(title=title):
                self._cli(self._table(title, self._l6()), reject=True)
                self.assertEqual(len(self.requests), 1)
        a = self._cli(self._table("2023年版规程 2024年测评", self._l6()))["audit"]
        self.assertEqual(a["matchedUnchanged"][0]["fetched"]["testYear"], 2024)

    def test_round2_rating_and_score_evidence(self):
        html = self._table(2024, self._l6())
        original = self.NEW_DETAIL_HTML
        mixed = original.replace('2.png"/>', '2.png"/>P', 1)
        a = self._cli(html, mixed)["audit"]
        self.assertEqual(len(a["matchedUnchanged"]), 0)
        f = a["conflicts"][0]["fetched"]
        self.assertEqual(f["subRatingConflicts"]["driverSmallOverlap25"], ["G", "P"])
        self.assertEqual(f["rawSummaryCells"]["occupantSafety"]["rawText"], "G+")
        cell = f["rawSubObservations"]["driverSmallOverlap25"][0]
        self.assertEqual(cell["rawText"], "P")
        self.assertIn("2.png", cell["rawImgSrc"])
        summary = html.replace(">A</td>", '><img src="/assets/img/car/level1/3.png"/>P</td>')
        hit = self._cli(summary)["audit"]["conflicts"][0]
        self.assertIn("summary_rating_conflict", hit["conflictReasons"])
        self.assertEqual(hit["fetched"]["rawSummaryCells"]["crashworthinessAndRepair"]["grades"], ["A", "P"])
        conflicting = original.replace("89.01%", "89.01% 辅助安全 得分率 71%")
        hit = self._cli(html, conflicting)["audit"]["conflicts"][0]
        self.assertIn("score_observations_conflict", hit["conflictReasons"])
        for text in ("辅助安全 得分率 89.01% 999%", "辅助安全 得分率 89.01% 辅助安全 得分率 999%",
                     "辅助安全 得分率 未公布。行人保护 得分率 81%", "上一代辅助安全得分率 84%"):
            with self.subTest(text=text):
                a = self._cli(html, original.replace("辅助安全 得分率 89.01%", text))["audit"]
                self.assertEqual(len(a["matchedUnchanged"]), 0)
                f = a["matchedUnconfirmed"][0]["fetched"]
                self.assertTrue(f["scoreAnomalies"])
                self.assertTrue(f["rawScoreObservations"])
                if "行人" in text:
                    self.assertIsNone(f["scores"]["assistRate"])
                    self.assertEqual(f["scores"]["pedRate"], "81%")
        self._cli(html, '<div class="pur_left_con"></div><div class="report_body">上一代辅助安全得分率 84%</div>', reject=True)

    def test_round2_fixed_hint_trim_conflict(self):
        real, _ = self._real_modules()
        with patch.dict(real.EXISTING_CAR_SHOW_IDS, {"li-auto-l6-2024": [974, 9988]}):
            result = self._cli(self._table(2024, self._row(9988, "理想", "理想 L6", model_num="ALT-999")))
        review = result["audit"]["pendingReview"][0]
        self.assertIn("list_detail_model_num_conflict", review["reviewReasons"])
        self.assertEqual(review["kind"], "identity_conflict")
        self.assertEqual(review["fetched"]["modelNum"], "ALT-999")
        self.assertEqual(review["fetched"]["detailModelNums"], ["LXA6493SHEVX02", "LXA6493SHEVX01"])
        self.assertEqual(result["audit"]["newCarCandidates"], [])

    def test_round2_all_95_limit_and_filters(self):
        tables = {}
        for car in _load_baseline_catalog()["cars"]:
            for test in car["crashTests"]:
                if test["agency"] == "C-IASI":
                    sid = int(guard.report_key(test).split(":")[1])
                    tables.setdefault(test["testYear"], []).append(self._row(sid, car["brand"], car["model"]))
        html = "".join(self._table(year, "".join(rows)) for year, rows in tables.items())
        res = self._cli(html, None, "--limit", "1")
        self.assertEqual(res["counts"]["absentFromUpstreamInRange"], 0)
        self.assertEqual(res["counts"]["excludedByLimit"], 93)
        self.assertEqual(res["counts"]["unfetchedInRange"], 93)
        self.assertEqual(res["counts"]["absentOutOfRange"], 1)
        self.assertNotIn("existing_in_range_reports_absent_from_upstream", res["incompleteReasons"])
        self.assertTrue(all(x["observedInUpstream"] for x in res["audit"]["excludedByLimit"]))
        mixed = self._l6() + self._row(6508, "测试", "卡车", level="轻型货车") + self._row(6509, "测试", "皮卡", level="皮卡")
        res = self._cli(self._table(2024, mixed))
        self.assertEqual(res["counts"]["skipped"], 2)
        self.assertEqual(res["counts"]["skippedPickups"], 1)
        self.assertEqual(res["counts"]["filteredVehicleTypes"], 2)
        self.assertEqual(res["audit"]["filteredVehicleTypes"][0]["filterReason"], "out_of_scope_vehicle_type:货车")

        # Cross-check overlap of per-assignment review, conflict and new-car group records.
        mixed = (self._l6() + self._row(881, "小米", "小米 SU7", model_num="BJ7000MBEVR2")
                 + self._row(9950, "星途", "试验车", model_num="LXA6493SHEVX02"))
        short = self.NEW_DETAIL_HTML.replace("C-IASI 2023版规程测评结果", "未知规程")
        res = self._cli(self._table(2024, mixed), short)
        audit = res["audit"]
        self.assertEqual([x["showId"] for x in audit["conflicts"]], [881])
        self.assertEqual([x["showId"] for x in audit["matchedUnconfirmed"]], [974])
        by_id = {x["showId"]: x for x in audit["pendingReview"]}
        self.assertEqual(len(audit["pendingReview"]), 2)
        self.assertEqual(by_id[974]["unconfirmedId"], audit["matchedUnconfirmed"][0]["unconfirmedId"])
        self.assertEqual(by_id[9950]["candidateId"], audit["newCarCandidates"][0]["candidateId"])

    def test_round2_business_failures_and_observation_lifetime(self):
        html = self._table(2024, self._l6())
        for fields in ({"truncated": True}, {"success": False}, {"code": 500}, {"data": None},
                       {"data": {"views": []}}, {"data": {"views": html, "truncated": True}}):
            with self.subTest(fields=fields):
                self._cli(html, reject=True, payload={"data": {"views": html}, **fields})
                self.assertEqual(len(self.requests), 1)
        for value in ("--", "X"):
            self._cli(self._table(2024, self._l6(grades=(value,) * 4)), reject=True)
        real, _ = self._real_modules()
        self.assertFalse(hasattr(real, "_LAST_LIST_OBSERVATIONS"))
        _, httpx = self._real_modules()
        observed = {123: {}}
        with httpx.Client(transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"data": {"views": html}})
        ), trust_env=False) as client:
            entries, skipped = real.parse_list_entries(client, 2021, 2026, observations=observed)
            self.assertEqual(set(observed), {974})
            self.assertEqual((entries, skipped), real.parse_list_entries(client, 2021, 2026))

    def test_real_end_to_end_list_and_detail_parsing_preserves_catalog(self):
        real, httpx = self._real_modules()
        list_html = (
            self._table(
                2024,
                self._row(974, "理想", "理想 L6", grades=("A", "G+", "G+", "G+"), model_num="LXA6493SHEVX02")
                + self._row(9901, "星途", "星辰测试SUV", model_num="LXA6493SHEVX02", grades=("G", "G+", "G", "G+")),
                title_suffix="（2023版规程）",
            )
            + self._table(2022, self._row(9902, "极光", "无规程车", grades=("G", "G", "G", "G")))
        )

        def handler(request):
            if "get_products_list.html" in str(request.url):
                return httpx.Response(200, json={"data": {"views": list_html}})
            if "show-974.html" in str(request.url):
                return httpx.Response(200, text=self.NEW_DETAIL_HTML)
            if "show-9901.html" in str(request.url):
                return httpx.Response(200, text=self.NEW_DETAIL_HTML)
            if "show-9902.html" in str(request.url):
                return httpx.Response(200, text=self.OLD_DETAIL_HTML_NO_PROTOCOL)
            return httpx.Response(404, text="not found")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cat_path = root / "cars.json"
            raw = guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG]
            cat_path.write_bytes(raw)
            out_dir = root / "candidate-e2e"
            client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False)
            with patch.object(real, "CARS_JSON", cat_path), \
                 patch.object(real.httpx, "Client", return_value=client), \
                 patch("time.sleep"), \
                 patch.object(sys, "argv", ["sync_ciasi.py", "--candidate-dir", str(out_dir)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                real.main()

            self.assertEqual(cat_path.read_bytes(), raw)
            manifest = json.loads((out_dir / "candidate.json").read_bytes())
            self.assertTrue(manifest["reviewRequired"] and manifest["incomplete"])
            self.assertEqual(manifest["counts"]["missing"], 0)
            self.assertEqual(manifest["missingAssignments"], [])
            self.assertEqual(guard.encoded(manifest["proposedCatalog"]), guard.encoded(json.loads(raw)))

            self.assertIn("upstream_completeness_unverifiable", manifest["incompleteReasons"])
            self.assertEqual(manifest["completeness"]["upstreamCompletenessProof"], "unverifiable")
            self.assertEqual(manifest["completeness"]["manualReviewStatus"], "pending")

            # 974 matches cleanly despite <nav>/<footer> historical protocols!
            self.assertEqual([m["showId"] for m in manifest["audit"]["matchedUnchanged"]], [974])
            new_cands = {c["normalizedModel"]: c for c in manifest["audit"]["newCarCandidates"]}
            self.assertEqual(set(new_cands), {"星辰测试SUV", "无规程车"})

            # Partial category evidence provides no numeric lower bound.
            c9901 = new_cands["星辰测试SUV"]
            self.assertEqual(c9901["testedTrimSafety"]["airbagCountStatus"], "unknown")
            self.assertIsNone(c9901["testedTrimSafety"]["observedTestedAirbagCountMax"])
            self.assertIsNone(c9901["testedTrimSafety"]["confirmedPresentAirbagLowerBoundMax"])
            self.assertEqual(c9901["testedTrimSafety"]["lineupStandard"]["curtainStandard"], "unknown")
            self.assertEqual(c9901["testedTrimSafety"]["lineupStandard"]["aebStandard"], "unknown")
            self.assertEqual(c9901["testedTrimSafety"]["lineupStandard"]["l2Standard"], "unknown")

            # 9902 had protocol ONLY in nav/footer -> MUST remain unknown (never guessed from 2022 or nav!).
            c9902_report = new_cands["无规程车"]["reports"][0]
            self.assertIsNone(c9902_report["protocol"]["version"])
            self.assertEqual(c9902_report["protocol"]["status"], "unknown")
            self.assertFalse(c9902_report["protocol"]["inferredFromYear"])

    def test_p1_02_raw_url_validation_and_redirect_guards(self):
        real, httpx = self._real_modules()

        # 1. External domain disguise in list row (https://evil.example & //evil.example) -> rejected
        for bad_href in (
            "https://evil.example/products/show-974.html",
            "//evil.example/products/show-974.html",
            "http://www.ciasi.org.cn/products/show-974.html",
            "/products/show-0.html",
            "/products/show-0974.html",
        ):
            html = self._table(2024, self._row(974, "理想", "理想 L6", href=bad_href))
            with self.subTest(bad_href=bad_href), \
                 httpx.Client(
                     transport=httpx.MockTransport(lambda _r, h=html: httpx.Response(200, json={"data": {"views": h}})),
                     trust_env=False,
                 ) as client, \
                 self.assertRaises(ValueError):
                real.parse_list_entries(client, 2021, 2026)

        # 2. Conflicting href vs onclick in same row -> rejected
        conflict_row = (
            '<tr><td onclick="window.open(\'/products/show-975.html\')">'
            '<a href="/products/show-974.html">详情</a></td>'
            "<td>理想</td><td>理想 L6</td><td>CODE</td><td>SUV</td><td>厂</td>"
            "<td>A</td><td>G+</td><td>G+</td><td>G+</td></tr>"
        )
        conflict_html = self._table(2024, conflict_row)
        with httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"data": {"views": conflict_html}})),
            trust_env=False,
        ) as client, self.assertRaisesRegex(ValueError, "冲突"):
            real.parse_list_entries(client, 2021, 2026)

        # 3. Redirect to external domain -> rejected BEFORE requesting external host!
        requested_hosts = []

        def ext_redirect_handler(request):
            requested_hosts.append(request.url.host)
            if "get_products_list.html" in str(request.url):
                return httpx.Response(200, json={"data": {"views": self._table(2024, self._row(974, "理想", "理想 L6"))}})
            return httpx.Response(302, headers={"Location": "https://evil.example/products/show-974.html"})

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cat_path = root / "cars.json"
            cat_path.write_bytes(guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG])
            out_dir = root / "ext-redir"
            client = httpx.Client(transport=httpx.MockTransport(ext_redirect_handler), trust_env=False, follow_redirects=False)
            with patch.object(real, "CARS_JSON", cat_path), \
                 patch.object(real.httpx, "Client", return_value=client), \
                 patch.object(sys, "argv", ["sync_ciasi.py", "--candidate-dir", str(out_dir)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, "未生成候选"):
                    real.main()
            self.assertNotIn("evil.example", requested_hosts)
            self.assertFalse((out_dir / "candidate.json").exists())

        # 4. Redirect to different official report ID (show-974 -> show-975) -> rejected!
        def diff_id_redirect(request):
            if "show-974.html" in str(request.url):
                return httpx.Response(302, headers={"Location": "/products/show-975.html"})
            return httpx.Response(200, text=self.NEW_DETAIL_HTML)

        with httpx.Client(transport=httpx.MockTransport(diff_id_redirect), trust_env=False, follow_redirects=False) as client:
            with self.assertRaisesRegex(ValueError, "改变了报告身份"):
                real.request_with_retry(
                    client, "https://www.ciasi.org.cn/products/show-974.html", expected_show_id=974
                )

    # Reduced C-IASI rows: the result label and its value have separate block parents.
    ASSIST_NEW = """
        <div class="boxsecondR"><div class="threeListItem active"><table>
          <tr><td rowspan="5"></td><td></td><td><p>车对车自动紧急制动系统（AEB C2C,满分44分）</p></td><td><div>41</div></td></tr>
          <tr><td></td><td>车道辅助系统（LSS,满分14分）</td><td>14</td></tr>
          <tr><td></td><td>整车前照灯（满分22分）</td><td>19.62</td></tr>
          <tr><td colspan="2"><p>总得分（满分83分）</p></td><td><div>79.62</div></td></tr>
          <tr><td colspan="2"><p>得分率</p></td><td><div>95.9%</div></td></tr>
        </table></div></div>"""
    ASSIST_OLD = """
        <div class="pa_tab_box"><table>
          <tr><td>G</td><td></td><td>车对车自动紧急制动系统<br>（AEB C2C,满分22分）</td><td>21</td></tr>
          <tr><td>行人与骑行者自动紧急制动系统<br>（AEB VRU,满分56分）</td><td>48</td></tr>
          <tr><td>车道辅助系统<br>（LSS,满分14分）</td><td>14</td></tr>
          <tr><td>整车前照灯<br>（HEADLAMP,满分22分）</td><td>19.13</td></tr>
          <tr><td colspan="2"><p>总得分（满分114分）</p></td><td><div><span>104.13</span></div></td></tr>
          <tr><td colspan="2"><p>得分率</p></td><td><div><span>91.3%</span></div></td></tr>
        </table></div>"""

    def _parse_tables(self, markup):
        real, _ = self._real_modules()
        return real.parse_detail_page(self.OLD_DETAIL_HTML_NO_PROTOCOL.replace("<footer>", markup + "<footer>"))

    def test_assist_tables_isolate_other_indices(self):
        other = """
          <div class="boxsecondR"><div class="threeListItem">
            <table><tr><td>低速主动安全</td><td>得分率（满分100分）</td><td>89.01%</td></tr></table>
            <table><tr><td>头型试验（满分18分）</td><td>12.517</td></tr>
              <tr><td>AEB VRU（满分18分）</td><td>17.400</td></tr><tr><td>得分率</td><td>81.4%</td></tr></table>
            <table><tr><td>总得分(21分)</td><td>21</td></tr><tr><td>得分率</td><td>100.0%</td></tr></table>
          </div></div>"""
        self.assertIsNone(self._parse_tables(other)["assist_rate"])
        new = self._parse_tables(other + self.ASSIST_NEW)
        self.assertEqual((new["assist_rate"], new["c2c_score"], new["vru_score"]), ("95.9%", "41/44分", None))
        pedestrian = '<div class="pa_tab_box"><table><tr><td>得分率</td><td>74%</td></tr></table></div>'
        old = self._parse_tables(pedestrian + self.ASSIST_OLD)
        self.assertEqual((old["assist_rate"], old["c2c_score"], old["vru_score"]), ("91.3%", "21/22分", "48/56分"))
        self.assertFalse(any(a["field"] == "assistRate" for a in old["score_anomalies"]))

    def test_assist_preserves_explicit_precision_and_truncation(self):
        for table, expected in (
            (self.ASSIST_NEW.replace("95.9%", "95.90%") + '<div class="report_body">辅助安全得分率 95.9%</div>', "95.90%"),
            (self.ASSIST_NEW.replace("79.62", "74.36").replace("19.62", "15.36").replace("95.9%", "89.5%"), "89.5%"),
            (self.ASSIST_NEW.replace("79.62", "83.00").replace("95.9%", "100.0%"), "100.0%"),
            (self.ASSIST_OLD.replace("104.13", "99.5").replace("91.3%", "87.30%"), "87.30%"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(self._parse_tables(table)["assist_rate"], expected)

    def test_assist_requires_one_complete_consistent_table(self):
        table = self.ASSIST_NEW
        for before, after in (
            ("整车前照灯", "其他项目"), ("车道辅助系统", "其他项目"), ("车对车自动紧急制动系统", "其他项目"),
            ("总得分", "分项"), ("得分率", "未公布"), ("得分率", "历史得分率"),
            ("满分44分", "满分84分"), ("满分83分", "满分84分"), ("79.62", "84"), ("79.62", "0"), ("79.62", "NaN"),
            ("95.9%", ""), ("95.9%", "100.1%"), ("95.9%", "-1%"), ("95.9%", "95.9% 81.4%"),
            ("</table>", "<tr><td>得分率</td><td>95.9%</td></tr></table>"),
            ("</table>", "<tr><td>整车前照灯</td><td>12</td></tr></table>"),
            ("</table>", "<tr><td>总得分（满分83分）</td><td>79.62</td></tr></table>"),
            ("</table>", "<tr><td>低速主动安全</td><td>89.01%</td></tr></table>"),
        ):
            with self.subTest(before=before, after=after):
                detail = self._parse_tables(table.replace(before, after))
                self.assertIsNone(detail["assist_rate"])
                self.assertTrue(any(x["field"] == "assistRate" for x in detail["score_anomalies"]))
                self.assertTrue(any(x["field"] == "assistRate" for x in detail["raw_score_observations"]))

    def test_assist_ignores_outside_and_historical_tables(self):
        for noise in ('<aside>{}</aside>', '<div class="history">{}</div>', '<footer>{}</footer>'):
            with self.subTest(noise=noise):
                self.assertIsNone(self._parse_tables(noise.format(self.ASSIST_NEW))["assist_rate"])
                self.assertEqual(self._parse_tables(noise.format(self.ASSIST_NEW) + self.ASSIST_OLD)["assist_rate"], "91.3%")
        self.assertIsNone(self._parse_tables(self.ASSIST_NEW.replace("threeListItem", "other"))["assist_rate"])

    def test_assist_table_context_can_disqualify_the_whole_result(self):
        for table in (self.ASSIST_NEW, self.ASSIST_OLD):
            for heading in ("<h3>上一款车型历史结果</h3>", "<p>其他车型对比</p>"):
                with self.subTest(heading=heading, old=table == self.ASSIST_OLD):
                    detail = self._parse_tables(table.replace("<table>", heading + "<table>"))
                    self.assertIsNone(detail["assist_rate"])
                    self.assertIsNone(detail["c2c_score"])
                    self.assertIsNone(detail["vru_score"])
                    self.assertTrue(any(x["field"] == "assistRate" for x in detail["score_anomalies"]))

    def test_assist_multiple_tables_and_conflicting_prose(self):
        for other, reason in (
            (self.ASSIST_NEW, "multiple_assist_tables"),
            (self.ASSIST_OLD, "conflicting_scores"),
            ('<div class="report_body">辅助安全得分率 71%</div>', "conflicting_scores"),
        ):
            with self.subTest(reason=reason):
                detail = self._parse_tables(self.ASSIST_NEW + other)
                self.assertIsNone(detail["assist_rate"])
                self.assertIn(reason, [a["reason"] for a in detail["score_anomalies"]])
                if reason == "multiple_assist_tables":
                    self.assertIsNone(detail["c2c_score"])
                self.assertEqual(sum(o["field"] == "assistRate" for o in detail["raw_score_observations"]), 2)

    def test_protocol_page_year_is_evidence_only(self):
        real, _ = self._real_modules()
        for year in ("2023", "2024"):
            markup = f'<div class="carTopRTxt"><p>测评年份：2025年</p><p>规程版本：{year}年</p></div>'
            declarations = self._parse_tables(markup)["protocol_mentions"]
            for listing in ([], ["2023版规程"]):
                with self.subTest(year=year, listing=listing):
                    proto = real.resolve_protocol(listing, declarations)
                    self.assertEqual(proto["status"], "unknown")
                    self.assertIsNone(proto["version"])
                    self.assertFalse(proto["inferredFromYear"])
                    self.assertIn(f"规程版本：{year}年", [x["text"] for x in proto["rawDeclarations"]])

    def test_assist_table_cli_reports_note_conflict_without_mutation(self):
        page = self.NEW_DETAIL_HTML.replace("<div>AEB C2C，满分 44 分 <td>41</td> 辅助安全 得分率 89.01%</div>", "")
        page = page.replace("<footer>", self.ASSIST_NEW + "<footer>")
        audit = self._cli(self._table(2024, self._l6()), page)["audit"]
        self.assertFalse(audit["matchedUnchanged"])
        hit, = audit["conflicts"]
        self.assertIn("note_score_changed", hit["conflictReasons"])
        self.assertEqual([d["field"] for d in hit["diffs"]], ["scores.assistRate"])
        self.assertEqual(hit["fetched"]["scores"]["assistRate"], "95.9%")

    def test_p1_04_scoped_protocol_excludes_nav_footer_and_history(self):
        real, _ = self._real_modules()
        # 1. Nav/footer/history noise ignored; report-bound heading protocol recognized.
        d1 = real.parse_detail_page(self.NEW_DETAIL_HTML)
        p1 = real.resolve_protocol([], d1["protocol_mentions"])
        self.assertEqual(p1["status"], "official")
        self.assertEqual(p1["version"], "2023版规程")

        # 2. Only nav/footer/history mentions -> unknown!
        d2 = real.parse_detail_page(self.OLD_DETAIL_HTML_NO_PROTOCOL)
        p2 = real.resolve_protocol([], d2["protocol_mentions"])
        self.assertEqual(p2["status"], "unknown")
        self.assertIsNone(p2["version"])
        self.assertEqual(p2["parseStatus"], "missing")

        # 3. Unrecognized declaration in report title -> preserved, status stays unknown.
        unrec_html = self.OLD_DETAIL_HTML_NO_PROTOCOL.replace(
            '<div class="pur_left_con">',
            '<h1 class="detail_title">车型（试行修订测评规程）</h1><div class="pur_left_con">',
        )
        d3 = real.parse_detail_page(unrec_html)
        p3 = real.resolve_protocol([], d3["protocol_mentions"])
        self.assertEqual(p3["status"], "unknown")
        self.assertEqual(p3["parseStatus"], "unrecognized_declaration")
        self.assertTrue(any("试行修订测评规程" in x["text"] for x in p3["rawDeclarations"]))

        # 4. Conflicting report-bound declarations -> conflict!
        conflict_html = self.NEW_DETAIL_HTML.replace(
            '<div class="twoList_right">',
            '<div class="twoList_right"><p>适用2020版规程</p>',
        )
        d4 = real.parse_detail_page(conflict_html)
        p4 = real.resolve_protocol([], d4["protocol_mentions"])
        self.assertEqual(p4["status"], "conflict")
        self.assertEqual(p4["rawValues"], ["2020版规程", "2023版规程"])

    def test_p1_05_http200_business_status_and_truncation_nine_scenarios(self):
        real, httpx = self._real_modules()
        valid_row = self._row(974, "理想", "理想 L6")
        valid_html = self._table(2024, valid_row)

        def call_list(status=200, *, json_body=None, text_body=None):
            def handler(_req):
                if text_body is not None:
                    return httpx.Response(status, text=text_body)
                return httpx.Response(status, json=json_body)
            with patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()), \
                 httpx.Client(transport=httpx.MockTransport(handler), trust_env=False) as client:
                return real.parse_list_entries(client, 2021, 2026)

        with self.assertRaises(httpx.HTTPStatusError):
            call_list(500, text_body="err")

        # Nine+ HTTP 200 business-failure, bool/int trap, truncation, and contradiction scenarios:
        bad_cases = [
            ("http_404", 404, None, "not found", "HTTP 404"),
            ("invalid_json", 200, None, "<html>not json</html>", "业务响应异常"),
            ("status_bool_false_trap", 200, {"status": False, "data": {"views": valid_html}}, None, "业务响应异常"),
            ("success_str_false", 200, {"success": "false", "data": {"views": valid_html}}, None, "业务响应异常"),
            ("success_int_zero", 200, {"success": 0, "data": {"views": valid_html}}, None, "业务响应异常"),
            ("nested_data_code_500", 200, {"code": 0, "data": {"code": 500, "views": valid_html}}, None, "业务响应异常"),
            ("unrecognized_status", 200, {"status": "degraded", "data": {"views": valid_html}}, None, "业务响应异常"),
            ("error_dict_obj", 200, {"error": {"code": 1}, "data": {"views": valid_html}}, None, "业务响应异常"),
            ("has_more_str_true", 200, {"hasMore": "true", "data": {"views": valid_html}}, None, "截断"),
            ("is_end_false", 200, {"data": {"views": valid_html, "isEnd": False}}, None, "截断"),
            ("next_page_present", 200, {"data": {"views": valid_html, "nextPage": 2}}, None, "下一页"),
            ("multi_page", 200, {"data": {"views": valid_html, "pages": 2}}, None, "多页"),
            ("outer_vs_inner_total_conflict", 200, {"total": 10, "data": {"total": 1, "views": valid_html}}, None, "矛盾"),
            ("same_layer_total_alias_conflict", 200, {"data": {"total": 5, "totalCount": 1, "views": valid_html}}, None, "矛盾"),
            ("count_lt_total_truncation", 200, {"data": {"total": 5, "count": 1, "views": valid_html}}, None, "截断"),
            ("count_gt_total_contradiction", 200, {"data": {"total": 1, "count": 5, "views": valid_html}}, None, "矛盾"),
            ("total_gt_page_size", 200, {"data": {"total": 5, "pageSize": 1, "views": valid_html}}, None, "截断"),
            ("declared_total_mismatch", 200, {"data": {"views": valid_html, "total": 5}}, None, "总数与声明不符"),
            ("empty_views", 200, {"data": {"views": "   "}}, None, "列表为空"),
            ("empty_model_name", 200, {"data": {"views": self._table(2024, self._row(974, "理想", ""))}}, None, "缺少车型名称"),
            ("cross_year_dup_show_id", 200, {"data": {"views": self._table(2024, valid_row) + self._table(2020, valid_row)}}, None, "重复"),
        ]
        for label, status, jbody, tbody, expected_re in bad_cases:
            with self.subTest(case=label), self.assertRaisesRegex(ValueError, expected_re):
                call_list(status, json_body=jbody, text_body=tbody)

        # Consistent full total + returned count (1 == 1) succeeds cleanly!
        ok_entries, _ = call_list(200, json_body={"success": True, "code": 0, "data": {"total": 1, "count": 1, "views": valid_html}})
        self.assertEqual(len(ok_entries), 1)

    def test_manufacturer_header_on_current_public_table(self):
        real, httpx = self._real_modules()
        html = self._table(2025, self._row(974, "示例", "样车")).replace("生产企业", "生产厂家")

        def parse(source):
            with httpx.Client(
                transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"data": {"views": source}})),
                trust_env=False,
            ) as client:
                return real.parse_list_entries(client, 2021, 2026)

        entries, _ = parse(html)
        self.assertEqual(entries[0]["manufacturer"], "测试厂")
        self.assertEqual(entries[0]["model_num"], "CODE-974")
        self.assertEqual(entries[0]["summary"]["crashworthinessAndRepair"], "A")
        with self.assertRaisesRegex(ValueError, "无法识别的列"):
            parse(html.replace("生产厂家", "生产厂家地址"))
        with self.assertRaisesRegex(ValueError, "重复列角色"):
            parse(html.replace("生产厂家", "生产厂家</th><th>生产企业"))

    def test_p1_06_table_headers_extra_columns_and_test_year(self):
        real, httpx = self._real_modules()

        def parse_html(html):
            with httpx.Client(
                transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"data": {"views": html}})),
                trust_env=False,
            ) as client:
                return real.parse_list_entries(client, 2021, 2026)

        # 1. Missing header row -> rejected (never blindly skips first data row!)
        no_header_html = f'<div class="tableTit">2024年</div><table>{self._row(974, "理想", "理想 L6")}</table>'
        with self.assertRaisesRegex(ValueError, "缺少表头"):
            parse_html(no_header_html)

        # 2. Extra remark & sequence columns shifting column positions -> resolved accurately by header name!
        extra_col_html = (
            '<div class="tableTit">2023版规程 2025年测评结果</div><table>'
            "<tr><th>序号</th><th>详情</th><th>品牌</th><th>车型</th><th>备注</th><th>车型型号</th>"
            "<th>车型级别</th><th>生产企业</th><th>耐撞性与维修经济性</th><th>车内乘员安全</th>"
            "<th>车外行人安全</th><th>车辆辅助安全</th></tr>"
            '<tr><td>1</td><td><a href="/products/show-974.html">看</a></td>'
            "<td>理想</td><td>理想 L6</td><td>高配备注</td><td>LXA6493</td><td>SUV</td><td>理想汽车</td>"
            "<td>A</td><td>G+</td><td>G+</td><td>G+</td></tr></table>"
        )
        entries, _ = parse_html(extra_col_html)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["year"], 2025)  # NOT 2023!
        self.assertEqual(entries[0]["raw_model"], "理想 L6")
        self.assertEqual(entries[0]["model_num"], "LXA6493")
        self.assertEqual(entries[0]["summary"]["crashworthinessAndRepair"], "A")
        p = real.resolve_protocol(entries[0]["list_protocols"], [])
        self.assertEqual(p["version"], "2023版规程")

        # 3. Title with ONLY protocol year (no test year) -> rejected!
        only_proto_html = self._table("2023版规程", self._row(974, "理想", "理想 L6"))
        with self.assertRaisesRegex(ValueError, "仅含规程年份"):
            parse_html(only_proto_html)

        # 4. Title with ONLY model year (2025款) -> rejected!
        only_my_html = self._table("2025款车型", self._row(974, "理想", "理想 L6"))
        with self.assertRaisesRegex(ValueError, "列表年份"):
            parse_html(only_my_html)

        # 5. Row column count != header column count -> rejected!
        shifted_row_html = self._table(
            2024,
            self._row(974, "理想", "理想 L6").replace("</tr>", "<td>extra</td></tr>"),
        )
        with self.assertRaisesRegex(ValueError, "列数与表头不匹配"):
            parse_html(shifted_row_html)

    def test_p1_07_detail_ratings_conflicts_scoped_scores_and_ranges(self):
        real, _ = self._real_modules()

        # 1. Arbitrary HTML without detail container rejected.
        with self.assertRaisesRegex(ValueError, "详情无有效评级或缺失必要结构"):
            real.parse_detail_page("<html><body><div>辅助安全 得分率 99%</div></body></html>")

        # 2. Score ONLY in footer (outside report container) or out-of-range 150% -> rejected!
        footer_only = (
            '<html><body><div class="twoList"><div class="boxTwo"><table><tr><th>T</th></tr></table></div></div>'
            "<footer>辅助安全 得分率 95.0%</footer></body></html>"
        )
        with self.assertRaisesRegex(ValueError, "详情无有效评级或缺失必要结构"):
            real.parse_detail_page(footer_only)

        out_of_range_only = (
            '<html><body><div class="twoList_right"><div>辅助安全 得分率 150.0%</div></div></body></html>'
        )
        with self.assertRaisesRegex(ValueError, "详情无有效评级或缺失必要结构"):
            real.parse_detail_page(out_of_range_only)

        # 3. Duplicate sub-item with conflicting valid grades + unrecognized rating + out-of-range score!
        mixed_html = """
        <html><body>
          <div class="twoList_right">
            <div class="boxfirstR">
              <table>
                <tr><td>驾驶员侧正面25%偏置碰撞</td><td>G</td></tr>
                <tr><td>侧面碰撞</td><td>G</td></tr>
                <tr><td>侧面碰撞</td><td>P</td></tr>
                <tr><td>车顶强度</td><td>优秀</td></tr>
              </table>
            </div>
            <div>AEB C2C，满分 44 分 <td>99</td> 辅助安全 得分率 120.5%</div>
          </div>
        </body></html>
        """
        detail = real.parse_detail_page(mixed_html)
        self.assertEqual(detail["sub_ratings"], {"driverSmallOverlap25": "G"})
        self.assertEqual(detail["sub_rating_conflicts"], {"sideImpact": ["G", "P"]})
        self.assertEqual(len(detail["unrecognized_ratings"]), 1)
        self.assertEqual(detail["unrecognized_ratings"][0]["rawText"], "优秀")
        self.assertIsNone(detail["c2c_score"])
        self.assertIsNone(detail["assist_rate"])
        self.assertEqual(len(detail["score_anomalies"]), 2)

    def test_real_detail_missing_structure_no_ratings_and_partial_failure(self):
        real, httpx = self._real_modules()
        empty_box = '<div class="twoList"><div class="boxTwo"><table><tr><th>Trim</th></tr></table></div></div>'
        with self.assertRaisesRegex(ValueError, "详情无有效评级或缺失必要结构"):
            real.parse_detail_page(empty_box)

        list_html = self._table(
            2024,
            self._row(974, "理想", "理想 L6") + self._row(881, "小米", "小米 SU7"),
        )

        def handler(request):
            if "get_products_list.html" in str(request.url):
                return httpx.Response(200, json={"data": {"views": list_html}})
            if "show-974.html" in str(request.url):
                return httpx.Response(200, text=self.NEW_DETAIL_HTML)
            return httpx.Response(404, text="missing")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cat_path = root / "cars.json"
            raw = guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG]
            cat_path.write_bytes(raw)
            out_dir = root / "partial-fail"
            client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False)
            with patch.object(real, "CARS_JSON", cat_path), \
                 patch.object(real.httpx, "Client", return_value=client), \
                 patch("time.sleep"), \
                 patch.object(sys, "argv", ["sync_ciasi.py", "--candidate-dir", str(out_dir)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, "未生成候选"):
                    real.main()

            self.assertFalse((out_dir / "candidate.json").exists())
            self.assertEqual(cat_path.read_bytes(), raw)

    def test_real_empty_in_range_list_fails_closed(self):
        real, httpx = self._real_modules()
        empty_table_html = self._table(2024, "")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cat_path = root / "cars.json"
            raw = guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG]
            cat_path.write_bytes(raw)
            out_dir = root / "empty-list"
            client = httpx.Client(
                transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"data": {"views": empty_table_html}})),
                trust_env=False,
                follow_redirects=False,
            )
            with patch.object(real, "CARS_JSON", cat_path), \
                 patch.object(real.httpx, "Client", return_value=client), \
                 patch.object(sys, "argv", ["sync_ciasi.py", "--candidate-dir", str(out_dir)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, "结果为空"):
                    real.main()
            self.assertFalse((out_dir / "candidate.json").exists())
            self.assertEqual(cat_path.read_bytes(), raw)

    def test_p2_05_completeness_absent_reasons_and_expanded_year_range(self):
        real, httpx = self._real_modules()
        # Upstream returns:
        # - show-881 sorts before show-974 in 2024, so only 881 is fetched.
        # - show-977 (existing 2024, but upstream moved it to 2019 out of default 2021-2026!)
        # - show-979 (existing 2024, but upstream changed level to 货车 -> filtered_out_of_scope!)
        # - show-767 (not returned by upstream at all -> not_returned_by_upstream!)
        list_html = (
            self._table(
                2024,
                self._row(974, "理想", "理想 L6", model_num="LXA6493SHEVX02")
                + self._row(881, "小米", "小米 SU7")
                + self._row(979, "大众", "帕萨特 Pro", level="轻型货车"),
                title_suffix="（2023版规程）",
            )
            + self._table(2019, self._row(977, "问界", "问界 M9"))
        )

        def handler(request):
            if "get_products_list.html" in str(request.url):
                return httpx.Response(200, json={"data": {"views": list_html}})
            return httpx.Response(200, text=self.NEW_DETAIL_HTML)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cat_path = root / "cars.json"
            raw = guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG]
            cat_path.write_bytes(raw)
            out_dir = root / "absent-reasons"
            client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False)
            with patch.object(real, "CARS_JSON", cat_path), \
                 patch.object(real.httpx, "Client", return_value=client), \
                 patch("time.sleep"), \
                 patch.object(sys, "argv", ["sync_ciasi.py", "--limit", "1", "--candidate-dir", str(out_dir)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                real.main()

            manifest = json.loads((out_dir / "candidate.json").read_bytes())
            # Sorted by (-year, show_id): 2024 show-881 < show-974, so --limit 1 picks 881!
            in_range_by_id = {x["showId"]: x for x in manifest["audit"]["unfetchedInRange"]}
            self.assertEqual(manifest["counts"]["absentFromUpstreamInRange"], 90)
            self.assertEqual(manifest["counts"]["excludedByLimit"], 1)
            self.assertEqual(manifest["counts"]["unfetchedInRange"], 93)
            self.assertTrue(all(not x["observedInUpstream"] for x in manifest["audit"]["absentFromUpstreamInRange"]))
            self.assertEqual(in_range_by_id[974]["reason"], "excluded_by_limit")
            self.assertEqual(in_range_by_id[977]["reason"], "upstream_year_changed_out_of_range")
            self.assertEqual(in_range_by_id[977]["observedUpstreamYear"], 2019)
            self.assertEqual(in_range_by_id[979]["reason"], "filtered_out_of_scope_vehicle_type")
            self.assertEqual(in_range_by_id[767]["reason"], "not_returned_by_upstream")
            self.assertFalse(in_range_by_id[767]["observedInUpstream"])

            # Expanded year range (2019-2026) with no limit is NOT marked limited or narrowed!
            out_exp = root / "expanded-range"
            client2 = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False)
            with patch.object(real, "CARS_JSON", cat_path), \
                 patch.object(real.httpx, "Client", return_value=client2), \
                 patch("time.sleep"), \
                 patch.object(
                     sys,
                     "argv",
                     ["sync_ciasi.py", "--min-year", "2019", "--max-year", "2026", "--candidate-dir", str(out_exp)],
                 ), \
                 contextlib.redirect_stdout(io.StringIO()):
                real.main()
            exp_manifest = json.loads((out_exp / "candidate.json").read_bytes())
            self.assertFalse(exp_manifest["limited"])
            self.assertEqual(exp_manifest["completeness"]["requestedScope"]["yearRangeRelation"], "expanded")
            self.assertNotIn("narrowed_year_range", exp_manifest["incompleteReasons"])
            self.assertIn("upstream_completeness_unverifiable", exp_manifest["incompleteReasons"])

    def test_p2_06_cli_limit_deterministic_under_shuffled_upstream_order(self):
        real, httpx = self._real_modules()
        rows_2025 = [
            self._row(9920, "星途", "新车乙", grades=("G", "G+", "G", "G+")),
            self._row(9910, "星途", "新车甲", grades=("G", "G+", "G", "G+")),
        ]
        rows_2024 = [
            self._row(974, "理想", "理想 L6", model_num="LXA6493SHEVX02"),
            self._row(881, "小米", "小米 SU7"),
        ]
        html_forward = self._table(2025, "".join(rows_2025), "（2023版规程）") + self._table(2024, "".join(rows_2024))
        html_shuffled = self._table(2024, "".join(reversed(rows_2024))) + self._table(2025, "".join(reversed(rows_2025)), "（2023版规程）")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cat_path = root / "cars.json"
            cat_path.write_bytes(guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG])
            outputs = []
            for idx, list_html in enumerate((html_forward, html_shuffled)):
                out_dir = root / f"limit-order-{idx}"

                def handler(request, html=list_html):
                    if "get_products_list.html" in str(request.url):
                        return httpx.Response(200, json={"data": {"views": html}})
                    return httpx.Response(200, text=self.NEW_DETAIL_HTML)

                client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False)
                with patch.object(real, "CARS_JSON", cat_path), \
                     patch.object(real.httpx, "Client", return_value=client), \
                     patch("time.sleep"), \
                     patch.object(sys, "argv", ["sync_ciasi.py", "--limit", "2", "--candidate-dir", str(out_dir)]), \
                     contextlib.redirect_stdout(io.StringIO()):
                    real.main()
                outputs.append((out_dir / "candidate.json").read_bytes())

            self.assertEqual(outputs[0], outputs[1])
            manifest = json.loads(outputs[0])
            # Selected top 2 by (-year, show_id): 2025 show-9910 and 2025 show-9920!
            self.assertEqual(sorted(r["showId"] for r in manifest["audit"]["pendingReview"]), [9910, 9920])
            self.assertEqual(manifest["scope"]["limitSelectionOrder"], "testYear_desc_showId_asc")

    def test_unverifiable_completeness_even_when_all_existing_reports_matched(self):
        real, httpx = self._real_modules()
        mini_catalog = copy.deepcopy(_load_baseline_catalog())
        l6 = _find_car(mini_catalog, "li-auto-l6-2024")
        mini_catalog["cars"] = [l6]
        list_html = self._table(
            2024,
            self._row(974, "理想", "理想 L6", grades=("A", "G+", "G+", "G+"), model_num="LXA6493SHEVX02"),
            title_suffix="（2023版规程）",
        )

        def handler(request):
            if "get_products_list.html" in str(request.url):
                return httpx.Response(200, json={"data": {"views": list_html}})
            return httpx.Response(200, text=self.NEW_DETAIL_HTML)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            cat_path = root / "cars.json"
            cat_path.write_bytes(guard.encoded(mini_catalog))
            out_dir = root / "mini-complete"
            client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False)
            with patch.object(real, "CARS_JSON", cat_path), \
                 patch.object(real.httpx, "Client", return_value=client), \
                 patch("time.sleep"), \
                 patch.object(sys, "argv", ["sync_ciasi.py", "--candidate-dir", str(out_dir)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                real.main()

            manifest = json.loads((out_dir / "candidate.json").read_bytes())
            self.assertEqual(manifest["counts"]["missing"], 0)
            self.assertEqual(manifest["audit"]["absentFromUpstreamInRange"], [])
            self.assertEqual(manifest["audit"]["absentOutOfRange"], [])
            self.assertTrue(manifest["incomplete"])
            self.assertFalse(manifest["limited"])
            self.assertEqual(manifest["completeness"]["collectionCompleteness"], "unverifiable")
            self.assertEqual(manifest["incompleteReasons"], ["upstream_completeness_unverifiable"])
            self.assertTrue(manifest["completeness"]["existingAssignmentPreservation"]["allPreserved"])
            self.assertEqual(manifest["completeness"]["manualReviewStatus"], "pending")
