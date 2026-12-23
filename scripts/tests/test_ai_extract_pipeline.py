"""Offline unit tests for Stage 08 AI extraction pre-classifier, runner, and bundle validator.

Pure Python standard library, zero network access, zero repository mutations.
"""
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_extract_pipeline as p
import backup_catalog
import trial_contract as c
import trial_extract as e

DYNAMIC_COMMIT = "1234567890abcdef1234567890abcdef12345678"
URL = "https://www.miit.gov.cn/synthetic-spec.pdf"
REPORT_KEY = "Euro-NCAP:54321"
REPORT_URL = "https://www.euroncap.com/assessments/xpeng/x9/54321/"
SCOPE_ALL = {"versionId": "v-one", "scope": {"kind": "all"}}
VERSION = {
    "market": "CN",
    "modelYear": 2026,
    "generationId": "unknown",
    "revisionId": "unknown",
    "trims": {"t-lo": "2026款标准版", "t-hi": "2026款长续航版"},
}
CAR_A = {
    "id": "xpeng-x9-2024",
    "safetyTags": [],
    "hardware": {"airbags": {"curtainStandard": True}},
    "referenceLinks": [{"url": URL, "type": "official-spec"}],
    "crashTests": [{"agency": "Euro-NCAP", "reportUrl": REPORT_URL}],
}
CAR_B = {
    "id": "byd-tang-2026",
    "safetyTags": [],
    "hardware": {"airbags": {"curtainStandard": True}},
    "referenceLinks": [{"url": URL, "type": "official-spec"}],
    "crashTests": [],
}


def _domestic_task(qid, slice_text, *, car_id="xpeng-x9-2024", page=2, page_mode=None, network_approved=False):
    sha = e.digest(slice_text.encode("utf-8"))
    task = {
        "questionId": qid,
        "carId": car_id,
        "fieldFamily": "curtain",
        "originalDigest": "a" * 64,
        "sourceDigest": sha,
        "page": page,
        "section": "安全配置",
        "kind": "spec",
        "credit": "official",
        "linkType": "official-spec",
        "market": "CN",
        "modelYear": 2026,
        "versionId": "v-one",
        "version": deepcopy(VERSION),
        "target": {"fieldKey": "hardware.airbags.curtainStandard"},
        "appliesTo": deepcopy(SCOPE_ALL),
        "networkApproved": network_approved,
    }
    if page_mode is not None:
        task["pageMode"] = page_mode
    if "全列" in slice_text and "气帘" in slice_text and "图例 ●" in slice_text:
        task.update(header="全列", column="全列", row="气帘", legend="图例 ●")
    return task, sha


def _report_task(qid, slice_text, *, car_id="xpeng-x9-2024", page=1, sample_trim="XPENG X9 2WD Long Range Pro",
                 network_approved=False):
    sha = e.digest(slice_text.encode("utf-8"))
    task = {
        "questionId": qid,
        "carId": car_id,
        "fieldFamily": "crashTests",
        "originalDigest": "b" * 64,
        "sourceDigest": sha,
        "page": page,
        "section": "Rating Overview",
        "kind": "crash",
        "credit": "agency",
        "market": "EU",
        "modelYear": 2026,
        "reportKey": REPORT_KEY,
        "testMarket": "EU",
        "testYear": 2026,
        "sampleModelYear": 2026,
        "sampleTrim": sample_trim,
        "protocolVersion": "Euro NCAP 2026",
        "target": {"fieldKey": "crashTests", "reportKey": REPORT_KEY},
        "appliesTo": None,
        "networkApproved": network_approved,
    }
    return task, sha


def _domestic_answer(excerpt="全列 气帘 ● 标配", page=2, *, value="standard", reasons=()):
    return {
        "prediction": {
            "target": {"fieldKey": "hardware.airbags.curtainStandard"},
            "appliesTo": deepcopy(SCOPE_ALL),
            "result": {"kind": "availability", "value": value},
            "locator": {"page": page, "section": "安全配置", "excerpt": excerpt} if excerpt else None,
            "reportFacts": None,
            "review": {"status": "pending"},
        },
        "conflictReasons": list(reasons),
    }


def _report_answer(excerpt="Side chest / pelvis airbag", page=1, *, sample_trim="XPENG X9 2WD Long Range Pro"):
    return {
        "prediction": {
            "target": {"fieldKey": "crashTests", "reportKey": REPORT_KEY},
            "appliesTo": None,
            "result": {"kind": "report", "value": "confirmed"},
            "locator": {"page": page, "section": "Rating Overview", "excerpt": excerpt},
            "reportFacts": {
                "testMarket": "EU",
                "testYear": 2026,
                "sampleModelYear": 2026,
                "sampleTrim": sample_trim,
                "protocolVersion": "Euro NCAP 2026",
                "dimensions": ["碰撞防护", "撞后救援", "碰撞预防", "安全驾驶"],
            },
            "review": {"status": "pending"},
        },
        "conflictReasons": [],
    }


def _valid_bundle():
    return {
        "schemaVersion": 1,
        "bundleKind": "stage08-ai-candidates",
        "baseCommit": DYNAMIC_COMMIT,
        "targetCarId": "xpeng-x9-2024",
        "generatedAt": "2026-12-15T02:00:00Z",
        "modelName": "dsh-deepseek",
        "promptVersion": "stage08-v1",
        "adapterMode": "replay",
        "items": [
            {
                "itemId": "cand_001",
                "questionId": "q_report",
                "extractability": "text_ok",
                "status": "ready",
                "target": {"fieldKey": "crashTests", "reportKey": REPORT_KEY},
                "appliesTo": None,
                "effectiveResult": {"kind": "report", "value": "confirmed"},
                "rawResult": {"kind": "report", "value": "confirmed"},
                "locator": {
                    "page": 1,
                    "section": "Rating Overview",
                    "excerpt": "Side chest / pelvis airbag",
                },
                "reportFacts": {
                    "testMarket": "EU",
                    "testYear": 2026,
                    "sampleModelYear": 2026,
                    "sampleTrim": "XPENG X9 2WD Long Range Pro",
                    "protocolVersion": "Euro NCAP 2026",
                    "dimensions": ["碰撞防护", "撞后救援", "碰撞预防", "安全驾驶"],
                },
                "ruleFlags": [],
                "conflictReasons": [],
                "review": {"status": "pending"},
                "fallbackMessage": None,
            },
            {
                "itemId": "cand_002",
                "questionId": "q_visual",
                "extractability": "visual_icon_table",
                "status": "manual_visual_required",
                "target": {"fieldKey": "hardware.airbags.curtainStandard"},
                "appliesTo": None,
                "effectiveResult": {"kind": "availability", "value": "unknown"},
                "rawResult": None,
                "locator": None,
                "reportFacts": None,
                "ruleFlags": [],
                "conflictReasons": ["VISUAL_ICON_TABLE"],
                "review": {"status": "pending"},
                "fallbackMessage": "本页为图标或色点装备表且缺少可解析符号映射，已跳过纯文本提取，请打开原件第3页人工核填",
            },
        ],
    }


class ExtractabilityClassifierTests(unittest.TestCase):
    def test_text_ok_normal_prose_and_spec_table(self):
        samples = [
            "全列 气帘 ● 标配 图例 ●",
            "安全配置表\n图例：● 标配 ○ 选装 — 未配备\n前排侧气囊 ● ●\n侧气帘 ● ●\n膝部气囊 — ○",
            "XPENG X9 2WD Long Range Pro\nSide chest / pelvis airbag: Standard across all trims\nAdult Occupant 88%",
        ]
        for text in samples:
            with self.subTest(text=text[:30]):
                mode, msg = p.classify_page_extractability(text, page=2)
                self.assertEqual(mode, "text_ok")
                self.assertIsNone(msg)

    def test_scan_image_pdf_empty_and_page_number_only(self):
        samples = ["", "   \n\f\t  ", "Page 3 of 12\n", "第 5 页\n", "12\n", "--- 4 ---"]
        for text in samples:
            with self.subTest(text=repr(text)):
                mode, msg = p.classify_page_extractability(text, page=5)
                self.assertEqual(mode, "scan_image_pdf")
                self.assertIn("第5页", msg)
                c.safe_text(msg, 160)

    def test_garbled_font_map_pua_replacement_cid_and_mojibake(self):
        samples = [
            "\ue001\ue002\ue003\ue004\ue005\ue006\ue007\ue008",
            "安全配置 \ufffd\ufffd\ufffd 气囊系统说明",
            "(cid:101)(cid:102)(cid:103)(cid:104) 安全气囊配置",
            "å®‰å…¨æ°”å›Šé…ç½®è¡¨æ ‡é…å®‰å…¨å¸¦é¢„ç´§",
        ]
        for text in samples:
            with self.subTest(text=repr(text[:20])):
                mode, msg = p.classify_page_extractability(text, page=7)
                self.assertEqual(mode, "garbled_font_map")
                self.assertIn("第7页", msg)
                c.safe_text(msg, 160)

    def test_visual_icon_table_euroncap_missing_dots(self):
        euroncap_equip = (
            "Safety Equipment\n"
            "Fitted to test car   Standard   Optional   Not available   Not applicable\n"
            "Driver   Passenger   Rear\n"
            "Frontal Airbag\n"
            "Belt Pretensioner\n"
            "Belt Loadlimiter\n"
            "Side Head Airbag\n"
            "Side Chest / Pelvis Airbag\n"
            "Centre Airbag\n"
            "Knee Airbag\n"
        )
        mode, msg = p.classify_page_extractability(euroncap_equip, page=4)
        self.assertEqual(mode, "visual_icon_table")
        self.assertIn("第4页", msg)
        c.safe_text(msg, 160)

    def test_visual_icon_table_chinese_spec_missing_dots(self):
        missing_dots = (
            "安全配置表\n"
            "图例： 标配   选装   未配备\n"
            "入门版   高配版\n"
            "主副驾驶安全气囊\n"
            "前排侧气囊\n"
            "侧气帘\n"
            "膝部气囊\n"
        )
        mode, msg = p.classify_page_extractability(missing_dots, page=3)
        self.assertEqual(mode, "visual_icon_table")
        self.assertIn("第3页", msg)
        with_dots = missing_dots.replace("侧气帘", "侧气帘 ● ●").replace("图例：", "图例：●")
        self.assertEqual(p.classify_page_extractability(with_dots, page=3), ("text_ok", None))

    def test_visual_icon_table_euroncap_en_dash_title_missing_dots(self):
        euroncap_dash = (
            "Euro NCAP – XPENG X9 2026 – Safety Equipment\n"
            "Fitted to test car   Standard   Optional   Not fitted   Not applicable\n"
            "Driver   Passenger   Rear\n"
            "Frontal Airbag\n"
            "Belt Pretensioner\n"
            "Belt Loadlimiter\n"
            "Side Head Airbag\n"
            "Side Chest / Pelvis Airbag\n"
            "Centre Airbag\n"
            "Knee Airbag\n"
        )
        mode, msg = p.classify_page_extractability(euroncap_dash, page=4)
        self.assertEqual(mode, "visual_icon_table")
        self.assertIn("第4页", msg)
        c.safe_text(msg, 160)

    def test_visual_icon_table_chinese_legend_symbols_kept_but_rows_empty(self):
        legend_only_symbols = (
            "安全配置表\n"
            "图例：● 标配 ○ 选装 — 未配备\n"
            "注：实际配置以官方交付为准，● 代表标准配置\n"
            "入门版   长续航版   四驱版\n"
            "主/副驾驶座安全气囊\n"
            "前/后排侧气囊\n"
            "前/后排头部气囊(气帘)\n"
            "膝部气囊\n"
        )
        mode, msg = p.classify_page_extractability(legend_only_symbols, page=3)
        self.assertEqual(mode, "visual_icon_table")
        self.assertIn("第3页", msg)
        c.safe_text(msg, 160)

    def test_visual_icon_table_chinese_dimension_title_times_rows_empty(self):
        dim_title_empty_rows = (
            "2026款 参数配置表（长×宽×高 5293×1988×1785mm）\n"
            "基础版   高配版\n"
            "主副驾驶安全气囊\n"
            "前排侧气囊\n"
            "侧气帘\n"
            "膝部气囊\n"
        )
        mode, msg = p.classify_page_extractability(dim_title_empty_rows, page=5)
        self.assertEqual(mode, "visual_icon_table")
        self.assertIn("第5页", msg)
        c.safe_text(msg, 160)

    def test_text_ok_tables_with_explicit_row_values_and_symbols(self):
        cn_valued = (
            "2026款 参数配置表（长×宽×高 5293×1988×1785mm）\n"
            "图例：● 标配 ○ 选装 — 无\n"
            "基础版   高配版\n"
            "主副驾驶安全气囊   ●   ●\n"
            "前排侧气囊   标配   标配\n"
            "侧气帘   选装   标配\n"
            "膝部气囊   —   ○\n"
        )
        en_valued = (
            "Euro NCAP – Safety Equipment\n"
            "Legend: Standard / Optional / Not fitted\n"
            "Frontal Airbag   Standard   Standard\n"
            "Side Head Airbag   Standard   Standard\n"
            "Knee Airbag   Optional   Not fitted\n"
        )
        for sample in (cn_valued, en_valued):
            with self.subTest(sample=sample[:28]):
                self.assertEqual(p.classify_page_extractability(sample, page=2), ("text_ok", None))

    def test_collapsed_equipment_row_tables_with_and_without_values(self):
        cn_collapsed_empty = (
            "安全配置表\n"
            "图例：● 标配 ○ 选装 — 未配备\n"
            "入门版   高配版\n"
            "主副驾驶安全气囊   前排侧气囊   侧气帘   膝部气囊\n"
        )
        en_collapsed_empty = (
            "Euro NCAP – XPENG X9 2026 – Safety Equipment\n"
            "Fitted to test car   Standard   Optional   Not fitted   Not applicable\n"
            "Driver   Passenger   Rear\n"
            "Frontal Airbag   Belt Pretensioner   Side Head Airbag   Centre Airbag   Knee Airbag\n"
        )
        for page_no, sample in ((3, cn_collapsed_empty), (4, en_collapsed_empty)):
            with self.subTest(kind="empty", page=page_no):
                mode, msg = p.classify_page_extractability(sample, page=page_no)
                self.assertEqual(mode, "visual_icon_table")
                self.assertIn(f"第{page_no}页", msg)
                c.safe_text(msg, 160)

        cn_collapsed_valued = (
            "安全配置表\n"
            "图例：● 标配 ○ 选装 — 未配备\n"
            "入门版   高配版\n"
            "主副驾驶安全气囊 ● ●   前排侧气囊 标配 标配   侧气帘 选装 标配   膝部气囊 — ○\n"
        )
        en_collapsed_valued = (
            "Euro NCAP – XPENG X9 2026 – Safety Equipment\n"
            "Fitted to test car   Standard   Optional   Not fitted   Not applicable\n"
            "Driver   Passenger   Rear\n"
            "Frontal Airbag Standard   Side Head Airbag Standard   Knee Airbag Optional\n"
        )
        for sample in (cn_collapsed_valued, en_collapsed_valued):
            with self.subTest(kind="valued", sample=sample[:24]):
                self.assertEqual(p.classify_page_extractability(sample, page=2), ("text_ok", None))

    def test_manifest_page_mode_override_and_invalid_hint(self):
        mode, msg = p.classify_page_extractability("全列 气帘 ● 标配 图例 ●", hint="visual_icon_table", page=6)
        self.assertEqual(mode, "visual_icon_table")
        self.assertIn("第6页", msg)
        self.assertEqual(p.classify_page_extractability("some text", hint="text_ok", page=1), ("text_ok", None))
        with self.assertRaises(ValueError):
            p.classify_page_extractability("some text", hint="ocr_auto")

    def test_all_fallback_messages_pass_safe_text(self):
        for mode in ("visual_icon_table", "scan_image_pdf", "garbled_font_map"):
            msg = p._extractability_fallback_message(mode, page=9)
            c.safe_text(msg, 160)
        for code in ("OFFLINE", "NO_KEY", "RPM", "RPD", "HTTP_429", "TIMEOUT", "NETWORK_FAILURE",
                     "PRIVATE_INPUT", "PRIVATE_OUTPUT", "MISSING_RESPONSE", "INVALID_RESPONSE", "HTTP_503"):
            msg = p._failure_fallback_message(code, page=2)
            c.safe_text(msg, 160)

    def test_backup_catalog_allowlist_for_stage08_files(self):
        self.assertTrue(backup_catalog.allowed("scripts/ai_extract_pipeline.py"))
        self.assertTrue(backup_catalog.allowed("scripts/tests/test_ai_extract_pipeline.py"))


class Stage08PipelineBaseTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=os.environ.get("TEMP"))
        self.base_dir = Path(self.temp.name).resolve()
        self.repo = self.base_dir / "fake_repo"
        self.run_dir = self.base_dir / "external_run"
        self.out_dir = self.base_dir / "external_out"
        (self.repo / "src/data").mkdir(parents=True)
        (self.run_dir / "slices").mkdir(parents=True)
        (self.run_dir / "replay").mkdir(parents=True)
        (self.run_dir / "manual").mkdir(parents=True)
        self.out_dir.mkdir(parents=True)

        self.catalog_path = self.repo / "src/data/cars.json"
        self.catalog_bytes = e.encode({"cars": [CAR_A, CAR_B]})
        self.catalog_sha = e.digest(self.catalog_bytes)
        self.catalog_path.write_bytes(self.catalog_bytes)

        self.patches = [
            patch.object(p, "ROOT", self.repo),
            patch("socket.socket.connect", side_effect=AssertionError("network forbidden")),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        try:
            self.assertEqual(self.catalog_path.read_bytes(), self.catalog_bytes)
        finally:
            for item in reversed(self.patches):
                item.stop()
            self.temp.cleanup()

    def write_slice(self, text):
        raw = text.encode("utf-8")
        sha = e.digest(raw)
        (self.run_dir / "slices" / (sha + ".txt")).write_bytes(raw)
        return sha

    def write_manifest(self, tasks):
        raw = b"".join(e.encode(row) + b"\n" for row in tasks)
        (self.run_dir / "manifest.jsonl").write_bytes(raw)

    def write_replay(self, qid, obj, *, folder="replay", raw_bytes=None):
        data = raw_bytes if raw_bytes is not None else e.encode(obj)
        (self.run_dir / folder / (qid + ".json")).write_bytes(data)


class DynamicBaselineAndPrepareTests(Stage08PipelineBaseTest):
    def test_dynamic_base_commit_not_hardcoded_to_stage06(self):
        base = p.load_baseline(
            repo_root=self.repo,
            base_commit=DYNAMIC_COMMIT,
            expected_catalog_sha256=self.catalog_sha,
        )
        self.assertEqual(base["baseCommit"], DYNAMIC_COMMIT)
        self.assertNotEqual(base["baseCommit"], c.BASE_COMMIT)
        self.assertEqual(base["catalogSha256"], self.catalog_sha)
        self.assertEqual(len(base["cars"]), 2)
        self.assertIn("xpeng-x9-2024", base["cars"])

        for bad_commit in ("ca7adac", "A" * 40, "0" * 40, "g" * 40, 123):
            with self.subTest(bad_commit=bad_commit), self.assertRaises(ValueError):
                p.load_baseline(repo_root=self.repo, base_commit=bad_commit)
        with self.assertRaises(ValueError):
            p.load_baseline(repo_root=self.repo, base_commit=DYNAMIC_COMMIT, expected_catalog_sha256="f" * 64)

    def test_load_baseline_resolves_git_head_on_real_repo(self):
        real_repo = Path(__file__).resolve().parents[2]
        expected_snapshot = c.load_json_strict((real_repo / "src/data/cars.json").read_bytes())
        expected_ids = {car["id"] for car in expected_snapshot["cars"]}
        base = p.load_baseline(repo_root=real_repo)
        self.assertRegex(base["baseCommit"], r"^[0-9a-f]{40}$")
        self.assertNotEqual(base["baseCommit"], c.BASE_COMMIT)
        self.assertGreater(len(base["cars"]), 0)
        self.assertEqual(len(base["cars"]), len(expected_snapshot["cars"]))
        self.assertEqual(set(base["cars"].keys()), expected_ids)

    def test_prepare_generates_isolated_stateless_prompts_for_text_ok_only(self):
        t1_text = "全列 气帘 ● 标配 图例 ● UNIQUE_SLICE_ALPHA"
        t2_text = "XPENG X9 2WD Long Range Pro Side chest / pelvis airbag UNIQUE_SLICE_BETA"
        t3_text = "Safety Equipment\nFitted to test car Standard Optional Not available\nFrontal Airbag\nSide Head Airbag\nKnee Airbag\n"
        t4_text = "  \f  "
        t5_text = "\ue001\ue002\ue003\ue004\ue005\ue006\ue007"
        for text in (t1_text, t2_text, t3_text, t4_text, t5_text):
            self.write_slice(text)
        t1, _ = _domestic_task("q_ok_1", t1_text, page=2)
        t2, _ = _report_task("q_ok_2", t2_text, page=1)
        t3, _ = _domestic_task("q_vis", t3_text, page=3)
        t4, _ = _domestic_task("q_scan", t4_text, page=4)
        t5, _ = _domestic_task("q_garb", t5_text, page=5)
        self.write_manifest([t1, t2, t3, t4, t5])

        prepared = p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        self.assertEqual(prepared["summary"]["total"], 5)
        self.assertEqual(prepared["summary"]["promptCount"], 2)
        self.assertEqual(prepared["summary"]["manualVisualCount"], 3)
        self.assertEqual(prepared["summary"]["byExtractability"], {
            "text_ok": 2,
            "visual_icon_table": 1,
            "scan_image_pdf": 1,
            "garbled_font_map": 1,
        })

        prompt_files = sorted(f.name for f in (self.run_dir / "prompts").iterdir())
        self.assertEqual(prompt_files, ["q_ok_1.json", "q_ok_2.json"])

        p1 = c.load_json_strict((self.run_dir / "prompts/q_ok_1.json").read_bytes())
        p2 = c.load_json_strict((self.run_dir / "prompts/q_ok_2.json").read_bytes())
        self.assertIn("UNIQUE_SLICE_ALPHA", p1["slice"])
        self.assertNotIn("UNIQUE_SLICE_BETA", json.dumps(p1, ensure_ascii=False))
        self.assertNotIn("carId", json.dumps(p1, ensure_ascii=False))
        self.assertEqual(p1["responseTemplate"]["prediction"]["review"], {"status": "pending"})
        self.assertIn("禁止借用其他页", p1["statelessRule"])
        self.assertIn("UNIQUE_SLICE_BETA", p2["slice"])
        self.assertNotIn("UNIQUE_SLICE_ALPHA", json.dumps(p2, ensure_ascii=False))

    def test_prepare_cleans_stale_prompt_when_page_mode_changes(self):
        text = "全列 气帘 ● 标配 图例 ●"
        self.write_slice(text)
        t1, _ = _domestic_task("q1", text)
        self.write_manifest([t1])
        p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        self.assertTrue((self.run_dir / "prompts/q1.json").is_file())

        t1["pageMode"] = "visual_icon_table"
        self.write_manifest([t1])
        prepared = p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        self.assertEqual(prepared["summary"]["promptCount"], 0)
        self.assertFalse((self.run_dir / "prompts/q1.json").exists())

    def test_prepare_rejects_in_repo_and_traversal_paths(self):
        for bad in (self.repo, self.repo / "sub", self.base_dir / "external_run/../fake_repo", "relative_dir"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                p.validate_external_run_dir(bad, repo_root=self.repo)

    def test_prepare_rejects_git_checkouts_inside_and_around_the_run_directory(self):
        text = "全列 气帘 ● 标配 图例 ●"
        self.write_slice(text)
        task, _ = _domestic_task("q_git", text)
        self.write_manifest([task])
        (self.run_dir / "prompts").mkdir()
        for directory in (self.run_dir / "slices", self.run_dir / "prompts", self.run_dir):
            with self.subTest(directory=directory.name):
                marker = directory / ".git"
                marker.touch()
                with self.assertRaises(ValueError):
                    p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
                self.assertFalse((self.run_dir / "prepared.json").exists())
                self.assertFalse((self.run_dir / "prompts/q_git.json").exists())
                marker.unlink()

    def test_baseline_accepts_own_catalog_and_plain_external_override_only(self):
        (self.repo / ".git").touch()
        override = self.out_dir / "catalog.json"
        override.write_bytes(self.catalog_bytes)
        for path in (self.catalog_path, override):
            base = p.load_baseline(repo_root=self.repo, base_commit=DYNAMIC_COMMIT, catalog_path=path)
            self.assertEqual(base["catalogSha256"], self.catalog_sha)
        (self.out_dir / ".git").mkdir()
        with self.assertRaises(ValueError):
            p.load_baseline(repo_root=self.repo, base_commit=DYNAMIC_COMMIT, catalog_path=override)

    def test_prepare_rejects_symlink_reparse_and_hardlink(self):
        reparse = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(Path, "lstat", return_value=reparse), self.assertRaises(ValueError):
            p.validate_external_run_dir(self.run_dir, repo_root=self.repo)

        link = self.base_dir / "linked_run"
        try:
            link.symlink_to(self.run_dir, target_is_directory=True)
        except OSError:
            symlink_stat = SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0)
            with patch.object(Path, "lstat", return_value=symlink_stat), self.assertRaises(ValueError):
                p.validate_external_run_dir(link, repo_root=self.repo)
        else:
            with self.assertRaises(ValueError):
                p.validate_external_run_dir(link, repo_root=self.repo)

        text = "全列 气帘 ● 标配 图例 ●"
        sha = self.write_slice(text)
        t1, _ = _domestic_task("q_hl", text)
        self.write_manifest([t1])
        slice_file = self.run_dir / "slices" / (sha + ".txt")
        hardlink = self.base_dir / "hardlink_slice.txt"
        try:
            os.link(slice_file, hardlink)
        except OSError:
            fake_hl = SimpleNamespace(st_mode=stat.S_IFREG, st_nlink=2, st_file_attributes=0)
            with patch.object(Path, "lstat", return_value=fake_hl), self.assertRaises(ValueError):
                p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        else:
            with self.assertRaises(ValueError):
                p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)

    def test_prepare_rejects_slice_digest_mismatch_and_empty_text_ok(self):
        text = "全列 气帘 ● 标配 图例 ●"
        sha = self.write_slice(text)
        t1, _ = _domestic_task("q1", text)
        self.write_manifest([t1])
        (self.run_dir / "slices" / (sha + ".txt")).write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)

        empty_sha = self.write_slice("   \n ")
        t2, _ = _domestic_task("q2", "   \n ", page_mode="text_ok")
        t2["sourceDigest"] = empty_sha
        self.write_manifest([t2])
        with self.assertRaises(ValueError):
            p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)


class PipelineExecutionAndIsolationTests(Stage08PipelineBaseTest):
    def test_dsh_replay_e2e_prepare_run_pack_validate_with_spaced_slash(self):
        t1_text = "XPENG X9 2WD Long Range Pro Side chest / pelvis airbag"
        t2_text = "全列 气帘 ● 标配 图例 ●"
        t3_text = "Safety Equipment\nFitted to test car Standard Optional Not available\nFrontal Airbag\nSide Head Airbag\nCentre Airbag\n"
        for text in (t1_text, t2_text, t3_text):
            self.write_slice(text)
        t1, _ = _report_task("q_slash", t1_text, page=1)
        t2, _ = _domestic_task("q_curtain", t2_text, page=2)
        t3, _ = _domestic_task("q_visual", t3_text, page=3)
        self.write_manifest([t1, t2, t3])
        self.write_replay("q_slash", _report_answer("Side chest / pelvis airbag", page=1))
        self.write_replay("q_curtain", _domestic_answer("全列 气帘 ● 标配", page=2))

        p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        adapter = p.Stage08OfflineAdapter(self.run_dir, repo_root=self.repo)
        p.run_pipeline(
            self.run_dir,
            adapter,
            "dsh-deepseek",
            adapter_mode="replay",
            repo_root=self.repo,
            base_commit=DYNAMIC_COMMIT,
        )
        out_file = self.out_dir / "xpeng-x9-candidates.json"
        bundle = p.pack_bundle(
            self.run_dir,
            out_file,
            generated_at="2026-12-15T02:30:00Z",
            repo_root=self.repo,
        )
        verified = p.validate_stage08_bundle(out_file.read_bytes(), expected_car_id="xpeng-x9-2024")
        self.assertEqual(verified, bundle)
        self.assertEqual(bundle["baseCommit"], DYNAMIC_COMMIT)
        self.assertEqual(len(bundle["items"]), 3)
        self.assertEqual(bundle["items"][0]["locator"]["excerpt"], "Side chest / pelvis airbag")
        self.assertEqual(bundle["items"][0]["effectiveResult"], {"kind": "report", "value": "confirmed"})
        self.assertEqual(bundle["items"][1]["effectiveResult"], {"kind": "availability", "value": "standard"})
        self.assertEqual(bundle["items"][2]["status"], "manual_visual_required")
        self.assertEqual(bundle["items"][2]["effectiveResult"], {"kind": "availability", "value": "unknown"})
        raw_text = out_file.read_text(encoding="utf-8")
        self.assertNotIn(str(self.run_dir), raw_text)
        self.assertNotIn("blind", raw_text)
        self.assertNotIn("gold", raw_text)
        self.assertTrue(all(item["review"] == {"status": "pending"} for item in bundle["items"]))

    def test_non_text_ok_never_sent_to_adapter(self):
        s_vis = "Safety Equipment\nFitted to test car Standard Optional Not available\nFrontal Airbag\nSide Head Airbag\nKnee Airbag\n"
        s_scan = "  \f "
        s_garb = "\ue001\ue002\ue003\ue004\ue005\ue006"
        for text in (s_vis, s_scan, s_garb):
            self.write_slice(text)
        t1, _ = _domestic_task("q_v", s_vis, page=3)
        t2, _ = _domestic_task("q_s", s_scan, page=4)
        t3, _ = _domestic_task("q_g", s_garb, page=5)
        self.write_manifest([t1, t2, t3])

        class ForbiddenAdapter(e.Adapter):
            def extract(self, task, slices):
                raise AssertionError("non-text_ok slice must never invoke model adapter")

        state = p.run_pipeline(
            self.run_dir,
            ForbiddenAdapter(),
            "dsh-deepseek",
            adapter_mode="replay",
            repo_root=self.repo,
            base_commit=DYNAMIC_COMMIT,
        )
        items = [r["item"] for r in state["records"]]
        self.assertEqual([i["extractability"] for i in items], ["visual_icon_table", "scan_image_pdf", "garbled_font_map"])
        self.assertTrue(all(i["status"] == "manual_visual_required" for i in items))
        self.assertTrue(all(i["effectiveResult"] == {"kind": "availability", "value": "unknown"} for i in items))
        self.assertTrue(all(i["review"] == {"status": "pending"} for i in items))
        self.assertIn("第3页", items[0]["fallbackMessage"])
        self.assertIn("第4页", items[1]["fallbackMessage"])
        self.assertIn("第5页", items[2]["fallbackMessage"])

    def test_legend_only_and_dimension_tables_skip_prompt_and_adapter(self):
        s_eu_dash = (
            "Euro NCAP – XPENG X9 – Safety Equipment\n"
            "Fitted to test car   Standard   Optional   Not fitted\n"
            "Frontal Airbag\n"
            "Side Head Airbag\n"
            "Knee Airbag\n"
        )
        s_cn_legend = (
            "安全配置表\n"
            "图例：● 标配 ○ 选装 — 无\n"
            "主副驾驶安全气囊\n"
            "前排侧气囊\n"
            "侧气帘\n"
            "膝部气囊\n"
        )
        s_cn_dim = (
            "参数配置表 长×宽×高 5293×1988×1785\n"
            "主副驾驶安全气囊\n"
            "前排侧气囊\n"
            "侧气帘\n"
            "膝部气囊\n"
        )
        for text in (s_eu_dash, s_cn_legend, s_cn_dim):
            self.write_slice(text)
        t1, _ = _domestic_task("q_eu_dash", s_eu_dash, page=3)
        t2, _ = _domestic_task("q_cn_legend", s_cn_legend, page=4)
        t3, _ = _domestic_task("q_cn_dim", s_cn_dim, page=5)
        self.write_manifest([t1, t2, t3])

        prepared = p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        self.assertEqual(prepared["summary"]["promptCount"], 0)
        self.assertEqual(prepared["summary"]["byExtractability"]["visual_icon_table"], 3)
        self.assertEqual(list((self.run_dir / "prompts").iterdir()), [])

        class ForbiddenAdapter(e.Adapter):
            def extract(self, task, slices):
                raise AssertionError("visual_icon_table must never invoke adapter")

        state = p.run_pipeline(
            self.run_dir,
            ForbiddenAdapter(),
            "dsh-deepseek",
            adapter_mode="replay",
            repo_root=self.repo,
            base_commit=DYNAMIC_COMMIT,
        )
        self.assertTrue(all(r["item"]["extractability"] == "visual_icon_table" for r in state["records"]))
        self.assertTrue(all(r["item"]["status"] == "manual_visual_required" for r in state["records"]))

    def test_collapsed_same_line_chinese_table_skips_prompt_and_adapter(self):
        cn_collapsed = (
            "安全配置表\n"
            "图例：● 标配 ○ 选装 — 未配备\n"
            "入门版   高配版\n"
            "主副驾驶安全气囊   前排侧气囊   侧气帘   膝部气囊\n"
        )
        self.write_slice(cn_collapsed)
        task, _ = _domestic_task("q_cn_collapsed", cn_collapsed, page=6)
        self.write_manifest([task])

        prepared = p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        self.assertEqual(prepared["summary"]["promptCount"], 0)
        self.assertEqual(prepared["summary"]["byExtractability"]["visual_icon_table"], 1)
        self.assertEqual(list((self.run_dir / "prompts").iterdir()), [])

        class ForbiddenAdapter(e.Adapter):
            def extract(self, task, slices):
                raise AssertionError("collapsed chinese visual_icon_table must never invoke adapter")

        state = p.run_pipeline(
            self.run_dir,
            ForbiddenAdapter(),
            "dsh-deepseek",
            adapter_mode="replay",
            repo_root=self.repo,
            base_commit=DYNAMIC_COMMIT,
        )
        item = state["records"][0]["item"]
        self.assertEqual(item["extractability"], "visual_icon_table")
        self.assertEqual(item["status"], "manual_visual_required")
        self.assertEqual(item["effectiveResult"], {"kind": "availability", "value": "unknown"})

    def test_collapsed_same_line_euroncap_table_skips_prompt_and_adapter(self):
        en_collapsed = (
            "Euro NCAP – XPENG X9 2026 – Safety Equipment\n"
            "Fitted to test car   Standard   Optional   Not fitted   Not applicable\n"
            "Driver   Passenger   Rear\n"
            "Frontal Airbag   Belt Pretensioner   Side Head Airbag   Centre Airbag   Knee Airbag\n"
        )
        self.write_slice(en_collapsed)
        task, _ = _domestic_task("q_eu_collapsed", en_collapsed, page=7)
        self.write_manifest([task])

        prepared = p.prepare_run(self.run_dir, repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        self.assertEqual(prepared["summary"]["promptCount"], 0)
        self.assertEqual(prepared["summary"]["byExtractability"]["visual_icon_table"], 1)
        self.assertEqual(list((self.run_dir / "prompts").iterdir()), [])

        class ForbiddenAdapter(e.Adapter):
            def extract(self, task, slices):
                raise AssertionError("collapsed euroncap visual_icon_table must never invoke adapter")

        state = p.run_pipeline(
            self.run_dir,
            ForbiddenAdapter(),
            "dsh-deepseek",
            adapter_mode="replay",
            repo_root=self.repo,
            base_commit=DYNAMIC_COMMIT,
        )
        item = state["records"][0]["item"]
        self.assertEqual(item["extractability"], "visual_icon_table")
        self.assertEqual(item["status"], "manual_visual_required")
        self.assertEqual(item["effectiveResult"], {"kind": "availability", "value": "unknown"})

    def test_target_mismatch_locks_manifest_target_same_and_cross_result_kind(self):
        t_curtain_text = "全列 气帘 ● 标配 图例 ● 中央气囊 标配"
        t_count_text = "Euro NCAP 2026 XPENG X9 2WD Long Range Pro 7 airbags tested"
        self.write_slice(t_curtain_text)
        self.write_slice(t_count_text)

        # 1) Same result kind (availability -> availability): manifest asks curtainStandard, model answers center.
        t_same, _ = _domestic_task("q_same_kind", t_curtain_text, page=2)

        # 2) Cross result kind (count -> availability): manifest asks testedCount, model answers center.
        t_cross_avail, _ = _report_task("q_cross_avail", t_count_text, page=1)
        t_cross_avail["fieldFamily"] = "airbagCount"
        t_cross_avail["target"] = {"fieldKey": "hardware.airbags.testedCount", "reportKey": REPORT_KEY}

        # 3) Cross result kind (count -> report): manifest asks testedCount, model answers crashTests with reportFacts.
        t_cross_report, _ = _report_task("q_cross_report", t_count_text, page=1)
        t_cross_report["fieldFamily"] = "airbagCount"
        t_cross_report["target"] = {"fieldKey": "hardware.airbags.testedCount", "reportKey": REPORT_KEY}

        self.write_manifest([t_same, t_cross_avail, t_cross_report])

        wrong_center = _domestic_answer("全列 气帘 ● 标配", page=2)
        wrong_center["prediction"]["target"] = {"fieldKey": "hardware.airbags.center"}
        self.write_replay("q_same_kind", wrong_center)

        wrong_avail_for_count = _domestic_answer("7 airbags tested", page=1)
        wrong_avail_for_count["prediction"]["target"] = {"fieldKey": "hardware.airbags.center"}
        wrong_avail_for_count["prediction"]["locator"]["section"] = "Rating Overview"
        self.write_replay("q_cross_avail", wrong_avail_for_count)

        wrong_report_for_count = _report_answer("7 airbags tested", page=1)
        self.write_replay("q_cross_report", wrong_report_for_count)

        adapter = p.Stage08OfflineAdapter(self.run_dir, repo_root=self.repo)
        p.run_pipeline(self.run_dir, adapter, "dsh-deepseek", repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        out_file = self.out_dir / "target_mismatch.json"
        bundle = p.pack_bundle(self.run_dir, out_file, repo_root=self.repo)
        verified = p.validate_stage08_bundle(out_file.read_bytes(), expected_car_id="xpeng-x9-2024")
        self.assertEqual(verified, bundle)

        by_q = {item["questionId"]: item for item in bundle["items"]}

        same = by_q["q_same_kind"]
        self.assertEqual(same["target"], {"fieldKey": "hardware.airbags.curtainStandard"})
        self.assertEqual(same["effectiveResult"], {"kind": "availability", "value": "unknown"})
        self.assertEqual(same["status"], "manual_required")
        self.assertIsNone(same["rawResult"])
        self.assertIsNone(same["reportFacts"])
        self.assertIn("TARGET_MISMATCH", same["ruleFlags"])
        self.assertIn("TARGET_MISMATCH", same["conflictReasons"])
        self.assertIn("目标字段与原题不符", same["fallbackMessage"])

        for qid in ("q_cross_avail", "q_cross_report"):
            item = by_q[qid]
            self.assertEqual(item["target"], {"fieldKey": "hardware.airbags.testedCount", "reportKey": REPORT_KEY})
            self.assertEqual(item["effectiveResult"], {"kind": "count", "value": "unknown"})
            self.assertEqual(item["status"], "manual_required")
            self.assertIsNone(item["rawResult"])
            self.assertIsNone(item["reportFacts"])
            self.assertIn("TARGET_MISMATCH", item["ruleFlags"])
            self.assertIn("TARGET_MISMATCH", item["conflictReasons"])
            self.assertIn("目标字段与原题不符", item["fallbackMessage"])

    def test_rule_downgrades_force_unknown_effective_result(self):
        t1_text = "XPENG X9 2WD Long Range Pro rating overview"
        t2_text = "全列 气帘 ● 标配 图例 ● 如配备"
        t3_text = "全列 气帘 ● 标配 图例 ●"
        for text in (t1_text, t2_text, t3_text):
            self.write_slice(text)
        t1, _ = _report_task("q_trim_mismatch", t1_text, page=1)
        t2, _ = _domestic_task("q_conditional", t2_text, page=2)
        t3, _ = _domestic_task("q_missing_anchor", t3_text, page=2)
        self.write_manifest([t1, t2, t3])

        self.write_replay("q_trim_mismatch", _report_answer("XPENG X9 2WD", page=1, sample_trim="XPENG X9 2WD"))
        self.write_replay("q_conditional", _domestic_answer("全列 气帘 ● 标配", page=2))
        self.write_replay("q_missing_anchor", _domestic_answer("不存在的幻觉摘录", page=2))

        adapter = p.Stage08OfflineAdapter(self.run_dir, repo_root=self.repo)
        p.run_pipeline(self.run_dir, adapter, "dsh-deepseek", repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        bundle = p.pack_bundle(self.run_dir, self.out_dir / "downgraded.json", repo_root=self.repo)

        by_q = {item["questionId"]: item for item in bundle["items"]}
        self.assertIn("REPORT_SAMPLETRIM_MISMATCH", by_q["q_trim_mismatch"]["ruleFlags"])
        self.assertEqual(by_q["q_trim_mismatch"]["effectiveResult"]["value"], "unknown")
        self.assertIsNone(by_q["q_trim_mismatch"]["reportFacts"])
        self.assertEqual(by_q["q_trim_mismatch"]["rawResult"]["value"], "confirmed")

        self.assertIn("CONDITIONAL", by_q["q_conditional"]["ruleFlags"])
        self.assertEqual(by_q["q_conditional"]["effectiveResult"]["value"], "unknown")

        self.assertIn("MISSING_ANCHOR", by_q["q_missing_anchor"]["ruleFlags"])
        self.assertEqual(by_q["q_missing_anchor"]["effectiveResult"]["value"], "unknown")
        self.assertIsNone(by_q["q_missing_anchor"]["locator"])

    def test_single_question_failure_isolated_without_aborting_batch(self):
        texts = [f"全列 气帘 ● 标配 图例 ● 行{i}" for i in range(4)]
        tasks = []
        for i, text in enumerate(texts):
            self.write_slice(text)
            task, _ = _domestic_task(f"q{i}", text, page=i + 1)
            tasks.append(task)
        self.write_manifest(tasks)

        self.write_replay("q0", _domestic_answer("全列 气帘 ● 标配", page=1))
        self.write_replay("q1", None, raw_bytes=b'{"broken": NaN}')
        # q2 intentionally missing replay file -> MISSING_RESPONSE
        self.write_replay("q3", _domestic_answer("全列 气帘 ● 标配", page=4))

        adapter = p.Stage08OfflineAdapter(self.run_dir, repo_root=self.repo)
        p.run_pipeline(self.run_dir, adapter, "dsh-deepseek", repo_root=self.repo, base_commit=DYNAMIC_COMMIT)
        bundle = p.pack_bundle(self.run_dir, self.out_dir / "isolated.json", repo_root=self.repo)

        by_q = {item["questionId"]: item for item in bundle["items"]}
        self.assertEqual(by_q["q0"]["status"], "ready")
        self.assertEqual(by_q["q0"]["effectiveResult"]["value"], "standard")
        self.assertEqual(by_q["q1"]["status"], "manual_required")
        self.assertEqual(by_q["q1"]["conflictReasons"], ["INVALID_RESPONSE"])
        self.assertEqual(by_q["q1"]["effectiveResult"]["value"], "unknown")
        self.assertEqual(by_q["q2"]["status"], "manual_required")
        self.assertEqual(by_q["q2"]["conflictReasons"], ["MISSING_RESPONSE"])
        self.assertEqual(by_q["q3"]["status"], "ready")
        self.assertEqual(by_q["q3"]["effectiveResult"]["value"], "standard")

    def test_network_default_offline_fail_closed(self):
        text = "全列 气帘 ● 标配 图例 ●"
        self.write_slice(text)
        t1, _ = _domestic_task("q_off", text, network_approved=True)
        t2, _ = _domestic_task("q_unapproved", text, network_approved=False)
        self.write_manifest([t1, t2])

        with patch.object(e.request, "build_opener") as opener:
            for cls, mode in ((p.Stage08GeminiAdapter, "gemini"), (p.Stage08OpenAIAdapter, "openai")):
                adapter = cls(self.run_dir, "mock-model", endpoint="https://invalid.example/v1", repo_root=self.repo)
                state = p.run_pipeline(
                    self.run_dir,
                    adapter,
                    "mock-model",
                    adapter_mode=mode,
                    repo_root=self.repo,
                    base_commit=DYNAMIC_COMMIT,
                )
                for row in state["records"]:
                    self.assertEqual(row["item"]["status"], "manual_required")
                    self.assertEqual(row["item"]["conflictReasons"], ["OFFLINE"])
            # Even with allow_network=True, task without networkApproved=True stays OFFLINE.
            (self.run_dir / "run_state.json").unlink()
            adapter_on = p.Stage08GeminiAdapter(
                self.run_dir, "mock-model", allow_network=True, repo_root=self.repo
            )
            with patch.dict(os.environ, {"GEMINI_API_KEY": "dummy-test-key"}):
                state2 = p.run_pipeline(
                    self.run_dir,
                    adapter_on,
                    "mock-model",
                    adapter_mode="gemini",
                    question="q_unapproved",
                    repo_root=self.repo,
                    base_commit=DYNAMIC_COMMIT,
                )
            self.assertEqual(state2["records"][0]["item"]["conflictReasons"], ["OFFLINE"])
            opener.assert_not_called()

    def test_network_no_key_isolated_as_manual_required(self):
        text = "全列 气帘 ● 标配 图例 ●"
        self.write_slice(text)
        t1, _ = _domestic_task("q_nokey", text, network_approved=True)
        self.write_manifest([t1])

        env_clean = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "OPENAI_API_KEY")}
        with patch.dict(os.environ, env_clean, clear=True), patch.object(e.request, "build_opener") as opener:
            adapter = p.Stage08GeminiAdapter(self.run_dir, "gemini-mock", allow_network=True, repo_root=self.repo)
            state = p.run_pipeline(
                self.run_dir,
                adapter,
                "gemini-mock",
                adapter_mode="gemini",
                repo_root=self.repo,
                base_commit=DYNAMIC_COMMIT,
            )
            opener.assert_not_called()
        self.assertEqual(state["records"][0]["item"]["status"], "manual_required")
        self.assertEqual(state["records"][0]["item"]["conflictReasons"], ["NO_KEY"])

    def test_network_quota_stop_preserves_prior_successes(self):
        tasks = []
        for i in range(4):
            text = f"全列 气帘 ● 标配 图例 ● 项{i}"
            self.write_slice(text)
            task, _ = _domestic_task(f"q{i}", text, page=i + 1, network_approved=True)
            tasks.append(task)
        self.write_manifest(tasks)

        wire_ok = e.encode({
            "choices": [{"message": {"content": json.dumps(_domestic_answer("全列 气帘 ● 标配", page=1))}}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
        })

        class _OkResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n=-1):
                return wire_ok

        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-unit-secret"}), patch.object(
            e.request, "build_opener"
        ) as opener:
            opener.return_value.open.side_effect = [
                _OkResp(),
                HTTPError("https://invalid.example/v1", 429, "rate", {}, None),
                AssertionError("must stop calling network after HTTP_429"),
            ]
            adapter = p.Stage08OpenAIAdapter(
                self.run_dir,
                "openai-mock",
                allow_network=True,
                endpoint="https://invalid.example/v1",
                max_rpm=10,
                max_rpd=20,
                repo_root=self.repo,
            )
            p.run_pipeline(
                self.run_dir,
                adapter,
                "openai-mock",
                adapter_mode="openai",
                repo_root=self.repo,
                base_commit=DYNAMIC_COMMIT,
            )
            self.assertEqual(opener.return_value.open.call_count, 2)

        bundle = p.pack_bundle(self.run_dir, self.out_dir / "quota.json", repo_root=self.repo)
        by_q = {item["questionId"]: item for item in bundle["items"]}
        self.assertEqual(by_q["q0"]["status"], "ready")
        self.assertEqual(by_q["q0"]["effectiveResult"]["value"], "standard")
        for qid in ("q1", "q2", "q3"):
            self.assertEqual(by_q[qid]["status"], "manual_required")
            self.assertEqual(by_q[qid]["conflictReasons"], ["HTTP_429"])
            self.assertEqual(by_q[qid]["effectiveResult"]["value"], "unknown")

        # Also verify local RPM quota stops subsequent calls immediately.
        (self.run_dir / "requests.jsonl").unlink()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-unit-secret"}), patch.object(
            e.request, "build_opener"
        ) as opener:
            opener.return_value.open.return_value = _OkResp()
            adapter_rpm = p.Stage08OpenAIAdapter(
                self.run_dir,
                "openai-mock",
                allow_network=True,
                endpoint="https://invalid.example/v1",
                max_rpm=1,
                max_rpd=20,
                repo_root=self.repo,
            )
            state_rpm = p.run_pipeline(
                self.run_dir,
                adapter_rpm,
                "openai-mock",
                adapter_mode="openai",
                repo_root=self.repo,
                base_commit=DYNAMIC_COMMIT,
            )
            self.assertEqual(opener.return_value.open.call_count, 1)
        self.assertEqual(state_rpm["records"][0]["item"]["status"], "ready")
        self.assertEqual([r["item"]["conflictReasons"] for r in state_rpm["records"][1:]], [["RPM"]] * 3)

    def test_single_question_rerun_merges_without_overwriting_batch(self):
        tasks = []
        for idx, qid in enumerate(("q1", "q2", "q3"), start=1):
            text = f"全列 气帘 ● 标配 图例 ● 题目{idx}"
            self.write_slice(text)
            task, _ = _domestic_task(qid, text, page=idx, network_approved=True)
            tasks.append(task)
        self.write_manifest(tasks)

        def _make_resp(page):
            payload = e.encode({
                "choices": [{"message": {"content": json.dumps(_domestic_answer("全列 气帘 ● 标配", page=page))}}],
                "usage": {"prompt_tokens": 30, "completion_tokens": 15, "total_tokens": 45},
            })

            class _Resp:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def read(self, n=-1):
                    return payload

            return _Resp()

        # First batch run: q1 succeeds, q2 hits local RPM limit, q3 halted as manual_required.
        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-unit-secret"}), patch.object(
            e.request, "build_opener"
        ) as opener:
            opener.return_value.open.return_value = _make_resp(1)
            adapter_batch = p.Stage08OpenAIAdapter(
                self.run_dir,
                "openai-mock",
                allow_network=True,
                endpoint="https://invalid.example/v1",
                max_rpm=1,
                max_rpd=20,
                repo_root=self.repo,
            )
            state1 = p.run_pipeline(
                self.run_dir,
                adapter_batch,
                "openai-mock",
                adapter_mode="openai",
                repo_root=self.repo,
                base_commit=DYNAMIC_COMMIT,
            )
            self.assertEqual(opener.return_value.open.call_count, 1)
        self.assertEqual([r["item"]["questionId"] for r in state1["records"]], ["q1", "q2", "q3"])
        self.assertEqual([r["item"]["status"] for r in state1["records"]], ["ready", "manual_required", "manual_required"])
        self.assertEqual(state1["statusCounts"], {"ready": 1, "manual_required": 2, "manual_visual_required": 0})

        # Rerun only --question q2 after rate window clears; q1 and q3 must be preserved in manifest order.
        (self.run_dir / "requests.jsonl").unlink()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-unit-secret"}), patch.object(
            e.request, "build_opener"
        ) as opener:
            opener.return_value.open.return_value = _make_resp(2)
            adapter_q2 = p.Stage08OpenAIAdapter(
                self.run_dir,
                "openai-mock",
                allow_network=True,
                endpoint="https://invalid.example/v1",
                max_rpm=5,
                max_rpd=20,
                repo_root=self.repo,
            )
            state2 = p.run_pipeline(
                self.run_dir,
                adapter_q2,
                "openai-mock",
                adapter_mode="openai",
                question="q2",
                repo_root=self.repo,
                base_commit=DYNAMIC_COMMIT,
            )
            self.assertEqual(opener.return_value.open.call_count, 1)

        self.assertEqual([r["item"]["questionId"] for r in state2["records"]], ["q1", "q2", "q3"])
        self.assertEqual([r["item"]["status"] for r in state2["records"]], ["ready", "ready", "manual_required"])
        self.assertEqual(state2["statusCounts"], {"ready": 2, "manual_required": 1, "manual_visual_required": 0})

        out_file = self.out_dir / "merged_batch.json"
        bundle = p.pack_bundle(self.run_dir, out_file, repo_root=self.repo)
        verified = p.validate_stage08_bundle(out_file.read_bytes(), expected_car_id="xpeng-x9-2024")
        self.assertEqual(verified, bundle)
        self.assertEqual([i["questionId"] for i in bundle["items"]], ["q1", "q2", "q3"])
        self.assertEqual([i["itemId"] for i in bundle["items"]], ["cand_001", "cand_002", "cand_003"])
        self.assertEqual([i["status"] for i in bundle["items"]], ["ready", "ready", "manual_required"])
        self.assertEqual(bundle["items"][0]["effectiveResult"]["value"], "standard")
        self.assertEqual(bundle["items"][1]["effectiveResult"]["value"], "standard")
        self.assertEqual(bundle["items"][2]["conflictReasons"], ["RPM"])

    def test_single_question_rerun_rejects_mismatched_batch_metadata_fail_closed(self):
        t1_text = "全列 气帘 ● 标配 图例 ● 第一题"
        t2_text = "全列 气帘 ● 标配 图例 ● 第二题"
        self.write_slice(t1_text)
        self.write_slice(t2_text)
        t1, _ = _domestic_task("q1", t1_text, page=1)
        t2, _ = _domestic_task("q2", t2_text, page=2)
        self.write_manifest([t1, t2])
        self.write_replay("q1", _domestic_answer("全列 气帘 ● 标配", page=1))
        self.write_replay("q2", _domestic_answer("全列 气帘 ● 标配", page=2))

        adapter = p.Stage08OfflineAdapter(self.run_dir, repo_root=self.repo)
        p.run_pipeline(
            self.run_dir, adapter, "dsh-deepseek", adapter_mode="replay",
            repo_root=self.repo, base_commit=DYNAMIC_COMMIT,
        )
        original_state_bytes = (self.run_dir / "run_state.json").read_bytes()

        class GuardAdapter(e.Adapter):
            def extract(self, task, slices):
                raise AssertionError("mismatched batch metadata must fail before adapter call")

        # Mismatched modelName -> fail closed, keep existing run_state.json intact.
        with self.assertRaises(ValueError):
            p.run_pipeline(
                self.run_dir, GuardAdapter(), "other-model", adapter_mode="replay",
                question="q2", repo_root=self.repo, base_commit=DYNAMIC_COMMIT,
            )
        self.assertEqual((self.run_dir / "run_state.json").read_bytes(), original_state_bytes)

        # Mismatched adapterMode -> fail closed.
        with self.assertRaises(ValueError):
            p.run_pipeline(
                self.run_dir, GuardAdapter(), "dsh-deepseek", adapter_mode="manual",
                question="q2", repo_root=self.repo, base_commit=DYNAMIC_COMMIT,
            )
        self.assertEqual((self.run_dir / "run_state.json").read_bytes(), original_state_bytes)

        # Mismatched baseCommit -> fail closed.
        with self.assertRaises(ValueError):
            p.run_pipeline(
                self.run_dir, GuardAdapter(), "dsh-deepseek", adapter_mode="replay",
                question="q2", repo_root=self.repo, base_commit="fedcba0987654321fedcba0987654321fedcba09",
            )
        self.assertEqual((self.run_dir / "run_state.json").read_bytes(), original_state_bytes)

        # Mismatched manifestDigest -> fail closed.
        t2_changed = deepcopy(t2)
        t2_changed["section"] = "安全配置变更"
        self.write_manifest([t1, t2_changed])
        with self.assertRaises(ValueError):
            p.run_pipeline(
                self.run_dir, GuardAdapter(), "dsh-deepseek", adapter_mode="replay",
                question="q2", repo_root=self.repo, base_commit=DYNAMIC_COMMIT,
            )
        self.assertEqual((self.run_dir / "run_state.json").read_bytes(), original_state_bytes)

    def test_network_timeout_and_bad_wire_isolated(self):
        tasks = []
        for i in range(3):
            text = f"全列 气帘 ● 标配 图例 ● 项{i}"
            self.write_slice(text)
            task, _ = _domestic_task(f"q{i}", text, page=i + 1, network_approved=True)
            tasks.append(task)
        self.write_manifest(tasks)

        wire_ok = e.encode({
            "candidates": [{"content": {"parts": [{"text": json.dumps(_domestic_answer("全列 气帘 ● 标配", page=3))}]}}],
            "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 15, "totalTokenCount": 55},
        })

        class _BytesResp:
            def __init__(self, payload):
                self.payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n=-1):
                return self.payload

        secret = "dummy-gemini-unit-secret"
        with patch.dict(os.environ, {"GEMINI_API_KEY": secret}), patch.object(e.request, "build_opener") as opener:
            opener.return_value.open.side_effect = [
                TimeoutError("timed out"),
                _BytesResp(b"{not-valid-json"),
                _BytesResp(wire_ok),
            ]
            adapter = p.Stage08GeminiAdapter(
                self.run_dir, "gemini-mock", allow_network=True, max_rpm=10, max_rpd=20, repo_root=self.repo
            )
            state = p.run_pipeline(
                self.run_dir,
                adapter,
                "gemini-mock",
                adapter_mode="gemini",
                repo_root=self.repo,
                base_commit=DYNAMIC_COMMIT,
            )
        items = [r["item"] for r in state["records"]]
        self.assertEqual(items[0]["conflictReasons"], ["TIMEOUT"])
        self.assertEqual(items[1]["conflictReasons"], ["INVALID_RESPONSE"])
        self.assertEqual(items[2]["status"], "ready")
        self.assertEqual(items[2]["effectiveResult"]["value"], "standard")
        self.assertNotIn(secret, (self.run_dir / "usage.jsonl").read_text(encoding="utf-8"))

    def test_private_input_blocked_before_network_call(self):
        leaky_slices = [
            "全列 气帘 ● 标配 图例 ● 来源 D:/SafeCarPrivate/raw.pdf",
            "全列 气帘 ● 标配 图例 ● 联系 user@example.com",
            "全列 气帘 ● 标配 图例 ● sk-1234567890abcdef",
            "全列 气帘 ● 标配 图例 ● 手机号 13812345678",
        ]
        tasks = []
        for i, text in enumerate(leaky_slices):
            self.write_slice(text)
            task, _ = _domestic_task(f"q_priv_{i}", text, page=i + 1, network_approved=True)
            tasks.append(task)
        self.write_manifest(tasks)

        with patch.dict(os.environ, {"GEMINI_API_KEY": "dummy-secret"}), patch.object(
            e.request, "build_opener"
        ) as opener:
            adapter = p.Stage08GeminiAdapter(
                self.run_dir, "gemini-mock", allow_network=True, max_rpm=10, max_rpd=20, repo_root=self.repo
            )
            state = p.run_pipeline(
                self.run_dir,
                adapter,
                "gemini-mock",
                adapter_mode="gemini",
                repo_root=self.repo,
                base_commit=DYNAMIC_COMMIT,
            )
            opener.assert_not_called()
        for row in state["records"]:
            self.assertEqual(row["item"]["status"], "manual_required")
            self.assertEqual(row["item"]["conflictReasons"], ["PRIVATE_INPUT"])

    def test_private_output_key_leak_blocked_and_discarded(self):
        text = "全列 气帘 ● 标配 图例 ●"
        self.write_slice(text)
        t1, _ = _domestic_task("q_leak_net", text, page=1, network_approved=True)
        self.write_manifest([t1])

        secret = "dummy-openai-secret-987654"
        leaky_wire = e.encode({
            "choices": [{"message": {"content": json.dumps(_domestic_answer(secret, page=1))}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
        })

        class _LeakyResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n=-1):
                return leaky_wire

        with patch.dict(os.environ, {"OPENAI_API_KEY": secret}), patch.object(e.request, "build_opener") as opener:
            opener.return_value.open.return_value = _LeakyResp()
            adapter = p.Stage08OpenAIAdapter(
                self.run_dir,
                "openai-mock",
                allow_network=True,
                endpoint="https://invalid.example/v1",
                max_rpm=10,
                max_rpd=20,
                repo_root=self.repo,
            )
            state = p.run_pipeline(
                self.run_dir,
                adapter,
                "openai-mock",
                adapter_mode="openai",
                repo_root=self.repo,
                base_commit=DYNAMIC_COMMIT,
            )
        self.assertEqual(state["records"][0]["item"]["status"], "manual_required")
        self.assertEqual(state["records"][0]["item"]["conflictReasons"], ["PRIVATE_OUTPUT"])
        self.assertEqual(list((self.run_dir / "raw").iterdir()), [])
        self.assertNotIn(secret, (self.run_dir / "usage.jsonl").read_text(encoding="utf-8"))

        # Replay file containing leaked credential pattern is also blocked as PRIVATE_OUTPUT.
        self.write_replay("q_leak_net", _domestic_answer("AIzaSyD1234567890abcdefghijk", page=1))
        offline = p.Stage08OfflineAdapter(self.run_dir, repo_root=self.repo)
        state_off = p.run_pipeline(
            self.run_dir, offline, "dsh-deepseek", repo_root=self.repo, base_commit=DYNAMIC_COMMIT
        )
        self.assertEqual(state_off["records"][0]["item"]["conflictReasons"], ["PRIVATE_OUTPUT"])


class BundleValidatorSecurityTests(Stage08PipelineBaseTest):
    def test_validate_bundle_rejects_cross_car_mismatch(self):
        bundle = _valid_bundle()
        p.validate_stage08_bundle(bundle, expected_car_id="xpeng-x9-2024")
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(bundle, expected_car_id="byd-tang-2026")

    def test_validate_bundle_rejects_checked_review_and_checked_at(self):
        for bad_review in (
            {"status": "checked"},
            {"status": "checked", "checkedAt": "2026-12-15"},
            {"status": "pending", "checkedAt": "2026-12-15"},
            {},
        ):
            bundle = _valid_bundle()
            bundle["items"][0]["review"] = bad_review
            with self.subTest(bad_review=bad_review), self.assertRaises(ValueError):
                p.validate_stage08_bundle(bundle)

    def test_validate_bundle_rejects_rule_flags_without_unknown_downgrade(self):
        bundle = _valid_bundle()
        bundle["items"][0]["ruleFlags"] = ["REPORT_SAMPLETRIM_MISMATCH"]
        bundle["items"][0]["conflictReasons"] = ["REPORT_SAMPLETRIM_MISMATCH"]
        # Still confirmed -> must reject!
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(bundle)

        # Downgraded value=unknown but reportFacts left non-null -> must reject!
        bundle["items"][0]["effectiveResult"] = {"kind": "report", "value": "unknown"}
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(bundle)

        # Properly cleared reportFacts -> passes!
        bundle["items"][0]["reportFacts"] = None
        p.validate_stage08_bundle(bundle)

        # TARGET_MISMATCH with status=ready must be rejected even if effectiveResult is unknown.
        b_tm = _valid_bundle()
        b_tm["items"][0]["ruleFlags"] = ["TARGET_MISMATCH"]
        b_tm["items"][0]["conflictReasons"] = ["TARGET_MISMATCH"]
        b_tm["items"][0]["effectiveResult"] = {"kind": "report", "value": "unknown"}
        b_tm["items"][0]["reportFacts"] = None
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b_tm)

    def test_validate_bundle_rejects_non_ready_with_definite_result_or_ready_non_text_ok(self):
        b1 = _valid_bundle()
        b1["items"][1]["effectiveResult"] = {"kind": "availability", "value": "standard"}
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b1)

        b2 = _valid_bundle()
        b2["items"][0]["extractability"] = "scan_image_pdf"
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b2)

        b3 = _valid_bundle()
        b3["items"][1]["status"] = "manual_required"
        b3["items"][1]["extractability"] = "text_ok"
        b3["items"][1]["rawResult"] = {"kind": "availability", "value": "unknown"}
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b3)

    def test_validate_bundle_rejects_private_paths_and_keys_in_all_text_fields(self):
        bad_texts = [
            "D:/SafeCarPrivate/doc.pdf",
            "/etc/passwd",
            "../secret.json",
            "~/private/a",
            "sk-1234567890abcdef",
            "AIzaSyD1234567890abcdefghijk",
            "api_key=leak",
            "含密钥内容",
        ]
        for bad in bad_texts:
            with self.subTest(bad=bad):
                b1 = _valid_bundle()
                b1["items"][0]["locator"]["excerpt"] = bad
                with self.assertRaises(ValueError):
                    p.validate_stage08_bundle(b1)

                b2 = _valid_bundle()
                b2["items"][1]["fallbackMessage"] = bad
                with self.assertRaises(ValueError):
                    p.validate_stage08_bundle(b2)

                b3 = _valid_bundle()
                b3["modelName"] = bad
                with self.assertRaises(ValueError):
                    p.validate_stage08_bundle(b3)

                b4 = _valid_bundle()
                b4["items"][0]["reportFacts"]["sampleTrim"] = bad
                with self.assertRaises(ValueError):
                    p.validate_stage08_bundle(b4)

    def test_validate_bundle_rejects_extra_fields_and_blind_gold_keys(self):
        for key in ("extra", "blind", "gold"):
            b1 = _valid_bundle()
            b1[key] = "forbidden"
            with self.subTest(top=key), self.assertRaises(ValueError):
                p.validate_stage08_bundle(b1)

            b2 = _valid_bundle()
            b2["items"][0][key] = "forbidden"
            with self.subTest(item=key), self.assertRaises(ValueError):
                p.validate_stage08_bundle(b2)

    def test_validate_bundle_rejects_duplicate_json_keys_and_non_finite_numbers(self):
        valid_json = json.dumps(_valid_bundle(), ensure_ascii=False)
        dup_json = valid_json.replace('"schemaVersion": 1', '"schemaVersion": 1, "schemaVersion": 1', 1)
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(dup_json)

        nan_json = valid_json.replace('"page": 1', '"page": NaN', 1)
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(nan_json)

        inf_json = valid_json.replace('"page": 1', '"page": Infinity', 1)
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(inf_json)

        b_nan = _valid_bundle()
        b_nan["items"][0]["locator"]["page"] = float("nan")
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b_nan)

    def test_validate_bundle_rejects_excessive_items_duplicate_ids_and_invalid_base_commit(self):
        b_empty = _valid_bundle()
        b_empty["items"] = []
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b_empty)

        b_too_many = _valid_bundle()
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b_too_many, max_items=1)

        b_dup_id = _valid_bundle()
        b_dup_id["items"][1]["itemId"] = "CAND_001"
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b_dup_id)

        b_dup_q = _valid_bundle()
        b_dup_q["items"][1]["questionId"] = "Q_REPORT"
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b_dup_q)

        for bad_commit in ("ca7adac", "A" * 40, "0" * 40, "", None):
            b_sha = _valid_bundle()
            b_sha["baseCommit"] = bad_commit
            with self.subTest(bad_commit=bad_commit), self.assertRaises(ValueError):
                p.validate_stage08_bundle(b_sha)

        b_bool_ver = _valid_bundle()
        b_bool_ver["schemaVersion"] = True
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b_bool_ver)

        b_bad_ts = _valid_bundle()
        b_bad_ts["generatedAt"] = "2026-13-40T99:00:00Z"
        with self.assertRaises(ValueError):
            p.validate_stage08_bundle(b_bad_ts)

    def test_cli_subcommands_end_to_end_and_pack_rejects_in_repo_out(self):
        t1_text = "全列 气帘 ● 标配 图例 ●"
        t2_text = "全列 气帘 ● 标配 图例 ● 另一台车"
        self.write_slice(t1_text)
        self.write_slice(t2_text)
        t1, _ = _domestic_task("q_a", t1_text, car_id="xpeng-x9-2024", page=2)
        t2, _ = _domestic_task("q_b", t2_text, car_id="byd-tang-2026", page=2)
        self.write_manifest([t1, t2])
        self.write_replay("q_a", _domestic_answer("全列 气帘 ● 标配", page=2))
        self.write_replay("q_b", _domestic_answer("全列 气帘 ● 标配", page=2))

        with patch("sys.stdout", new=io.StringIO()), patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(p.main(["prepare", str(self.run_dir), "--base-commit", DYNAMIC_COMMIT]), 0)
            self.assertEqual(
                p.main([
                    "run", str(self.run_dir), "--model", "dsh-deepseek", "--adapter", "replay",
                    "--base-commit", DYNAMIC_COMMIT,
                ]),
                0,
            )
            # Multi-car run without --car-id must fail closed.
            out_file = self.out_dir / "car_a.json"
            self.assertEqual(p.main(["pack", str(self.run_dir), "--out", str(out_file)]), 1)
            self.assertFalse(out_file.exists())

            # Pack targeting inside repository must fail closed.
            bad_out = self.repo / "leaked.json"
            self.assertEqual(
                p.main(["pack", str(self.run_dir), "--out", str(bad_out), "--car-id", "xpeng-x9-2024"]),
                1,
            )
            self.assertFalse(bad_out.exists())

            # Pack with explicit --car-id to external path succeeds and validates.
            self.assertEqual(
                p.main(["pack", str(self.run_dir), "--out", str(out_file), "--car-id", "xpeng-x9-2024"]),
                0,
            )
            self.assertEqual(p.main(["validate-bundle", str(out_file), "--car-id", "xpeng-x9-2024"]), 0)
            self.assertEqual(p.main(["validate-bundle", str(out_file), "--car-id", "byd-tang-2026"]), 1)

            # A linked worktree uses a .git file. Neither read its bundle nor write a new one.
            (self.out_dir / ".git").touch()
            other_out = self.out_dir / "second.json"
            self.assertEqual(
                p.main(["pack", str(self.run_dir), "--out", str(other_out), "--car-id", "xpeng-x9-2024"]),
                1,
            )
            self.assertFalse(other_out.exists())
            self.assertEqual(p.main(["validate-bundle", str(out_file), "--car-id", "xpeng-x9-2024"]), 1)


if __name__ == "__main__":
    unittest.main()
