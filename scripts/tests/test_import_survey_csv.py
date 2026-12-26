#!/usr/bin/env python3
"""scripts/import_survey_csv.py 核心回归测试（使用仓外合成脱敏问卷 CSV 与 ZIP）。"""
from __future__ import annotations

import contextlib
import csv
import io
import json
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import import_survey_csv as mod  # noqa: E402

SAMPLE_CARS = [
    {"id": "li-auto-l6-2024", "brand": "理想", "model": "理想 L6", "verificationStatus": "community-verified", "keywords": ["理想L6"]},
    {"id": "li-auto-l9-2026", "brand": "理想", "model": "理想 L9", "verificationStatus": "unverified", "keywords": ["理想L9"]},
    {"id": "volvo-xc60-2024", "brand": "沃尔沃", "model": "XC60", "verificationStatus": "community-verified", "keywords": ["沃尔沃XC60"]},
    {"id": "toyota-corolla-2019", "brand": "丰田", "model": "卡罗拉（2019款）", "verificationStatus": "community-verified", "keywords": ["卡罗拉"]},
    {"id": "toyota-corolla-cross-2024", "brand": "丰田", "model": "卡罗拉锐放", "verificationStatus": "unverified", "keywords": ["锐放"]},
    {"id": "haval-big-dog-2026", "brand": "哈弗", "model": "哈弗大狗（2026款）", "verificationStatus": "community-verified", "keywords": ["大狗"]},
    {"id": "haval-big-dog-plus-2026", "brand": "哈弗", "model": "哈弗大狗 PLUS（2026款）", "verificationStatus": "unverified", "keywords": ["大狗PLUS"]},
    {"id": "zeekr-007-2024", "brand": "极氪", "model": "007（2024款）", "verificationStatus": "community-verified", "keywords": ["极氪007"]},
    {"id": "dongfeng-epi-007-2024", "brand": "东风奕派", "model": "eπ007（2024款）", "verificationStatus": "unverified", "keywords": ["eπ007", "奕派007"]},
    {"id": "xpeng-p7-2024", "brand": "小鹏", "model": "P7（2024款）", "verificationStatus": "unverified", "keywords": ["小鹏P7"]},
    {"id": "xpeng-p7-plus-2025", "brand": "小鹏", "model": "P7+", "verificationStatus": "unverified", "keywords": ["P7+"]},
    {"id": "toyota-camry-2024", "brand": "丰田", "model": "凯美瑞", "verificationStatus": "community-verified", "keywords": ["九代凯美瑞"]},
    {"id": "byd-seagull-2025", "brand": "比亚迪", "model": "海鸥（2025款）", "verificationStatus": "community-verified", "keywords": ["海鸥"]},
    {"id": "geely-galaxy-e5-2025", "brand": "吉利银河", "model": "银河E5（2025款）", "verificationStatus": "unverified", "keywords": ["银河E5"]},
]
SAMPLE_BLACKLIST = {"old-stopped-car-2020"}

BASE_HEADERS = [
    mod.COL_RID,
    mod.COL_START,
    mod.COL_END,
    mod.COL_TYPE,
    mod.COL_CAR,
    mod.COL_CONTENT,
    "4.上传截图",
    mod.COL_REF,
    mod.COL_NICK,
]


def _write_csv(path: Path, headers: list[str], rows: list[list[str]], *, encoding: str = "utf-8-sig") -> Path:
    with open(path, "w", encoding=encoding, newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)
    return path


def _write_zip(path: Path, entries: dict[str, bytes], *, compression: int = zipfile.ZIP_DEFLATED) -> Path:
    with zipfile.ZipFile(path, "w", compression=compression) as zf:
        for name, body in entries.items():
            zf.writestr(name, body)
    return path


class CsvAllowlistAndIsolationTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)

    def test_privacy_columns_are_dropped_and_whitelisted_attachment_subq_kept(self):
        headers = BASE_HEADERS + ["4.1 上传截图", "IP地址", "微信OpenID", "UA设备", "4.上传截图_内部追踪码"]
        secret_ip, secret_oid, secret_ua, secret_trace = "203.0.113.99", "oX_SECRET_OPENID", "SecretUA/9.0", "TRACE_XYZ"
        csv_path = _write_csv(
            self.tmp / "28964187_privacy.csv",
            headers,
            [[
                "001", "2026-12-25 10:00", "2026-12-25 10:05", "纠错已有车型",
                "[车安图鉴纠错] ID: toyota-camry-2024 | 丰田 凯美瑞",
                "实测有后排预紧与侧气帘，含 DLT 动态锁舌",
                '=Hyperlink("https://example.invalid/001_a.png", "001_a.png")',
                "https://www.c-iasi.org/example", "测试群友",
                "https://example.invalid/001_b.png",
                secret_ip, secret_oid, secret_ua, secret_trace,
            ]],
        )
        records, _ = mod.read_csv_records(csv_path)
        self.assertEqual(len(records), 1)
        row = records[0]["row"]
        self.assertIn("4.1 上传截图", row)
        for forbidden in ("IP地址", "微信OpenID", "UA设备", "4.上传截图_内部追踪码"):
            self.assertNotIn(forbidden, row)

        result = mod.process_survey_csv(
            csv_path, SAMPLE_CARS, SAMPLE_BLACKLIST, "28964187",
            {"schemaVersion": 2, "records": {}, "legacyIds": set()},
            [], self.tmp / "att",
        )
        report = mod.render_markdown_report(result, SAMPLE_CARS)
        for secret in (secret_ip, secret_oid, secret_ua, secret_trace):
            self.assertNotIn(secret, report)
        hyperlinks = result["submissions"][0]["hyperlinkAttachments"]
        self.assertEqual([h["url"] for h in hyperlinks], ["https://example.invalid/001_a.png", "https://example.invalid/001_b.png"])
        self.assertEqual(hyperlinks[0]["filename"], "001_a.png")

    def test_blank_and_malformed_rows_isolated_with_zero_cell_echo(self):
        secret_leak = "SENSITIVE_MISALIGNED_OPENID_999"
        csv_path = _write_csv(
            self.tmp / "28964187_malformed.csv",
            BASE_HEADERS,
            [
                ["001", "", "", "纠错已有车型", "丰田 凯美瑞", "正常行", "", "", "群友甲"],
                ["", "", "", "", "", "", "", "", ""],
                ["002", "", "", "纠错已有车型", "丰田 凯美瑞", secret_leak, "", "", "群友乙", "EXTRA_COL"],
            ],
        )
        zip_path = _write_zip(self.tmp / "28964187_malformed.zip", {"001_pic.png": b"PNGDATA"})
        result = mod.process_survey_csv(
            csv_path, SAMPLE_CARS, SAMPLE_BLACKLIST, "28964187",
            {"schemaVersion": 2, "records": {}, "legacyIds": set()},
            [zip_path], self.tmp / "att",
        )
        self.assertFalse(result["canAdvanceState"])
        self.assertIn("ROW_ANOMALY_ISOLATED", result["blockingCodes"])
        self.assertIn("UNCLAIMED_EVIDENCE", result["blockingCodes"])
        report = mod.render_markdown_report(result, SAMPLE_CARS)
        self.assertNotIn(secret_leak, report)
        self.assertIn("CSV_BLANK_ROW", report)
        self.assertIn("CSV_EXTRA_COLUMNS", report)
        ok_sub = next(s for s in result["submissions"] if s["rid"] == "001")
        self.assertEqual(ok_sub["localFiles"], [])
        self.assertFalse(ok_sub["eligibleForMarkProcessed"])
        self.assertEqual(result["unclaimedEvidence"][0]["reasonCode"], "ATT_BATCH_HAS_MALFORMED_ROW")

    def test_strict_csv_rejects_unclosed_quote_and_duplicate_headers(self):
        bad_quote = self.tmp / "28964187_badquote.csv"
        bad_quote.write_text('编号,2.品牌、车型及具体年款配置,3.核心资料或纠错说明\n001,"未闭合,说明\n', encoding="utf-8")
        with self.assertRaises(mod.CsvParseError):
            mod.read_csv_records(bad_quote)

        dup_hdr = _write_csv(self.tmp / "28964187_duphdr.csv", ["编号", "编号", mod.COL_CAR, mod.COL_CONTENT], [])
        with self.assertRaises(mod.CsvParseError):
            mod.read_csv_records(dup_hdr)


class RoutingAndConflictTests(unittest.TestCase):
    def setUp(self):
        self.idx = mod.build_catalog_index(SAMPLE_CARS, SAMPLE_BLACKLIST)

    def _route(self, car_raw: str, content: str = "", ref_link: str = "") -> dict:
        return mod.route_submission(car_raw, content, ref_link, SAMPLE_CARS, SAMPLE_BLACKLIST, self.idx)

    def test_exact_id_priority_and_external_url_masking(self):
        r1 = self._route("[车安图鉴纠错] ID: haval-big-dog-2026 | 哈弗 哈弗大狗（2026款）", "补充侧气帘")
        self.assertEqual((r1["status"], r1["targetCarId"]), ("exact_id", "haval-big-dog-2026"))

        r2 = self._route("极氪 007", "对比链接 https://evil.example/review?car=byd-seagull-2025&id=byd-seagull-2025")
        self.assertEqual((r2["status"], r2["targetCarId"]), ("exact_name", "zeekr-007-2024"))

        r3 = self._route("海鸥", "见站内页 https://www.safecar.dpdns.org/?car=byd-seagull-2025")
        self.assertEqual((r3["status"], r3["targetCarId"]), ("exact_id", "byd-seagull-2025"))
        self.assertTrue(any("正文（Q3）" in a for a in r3["advisories"]))

    def test_multi_id_and_invalid_or_blacklisted_id_never_fallback(self):
        r_multi = self._route("ID: byd-seagull-2025", "还提到 car_id: toyota-camry-2024")
        self.assertEqual(r_multi["status"], "id_conflict")
        self.assertIsNone(r_multi["targetCarId"])

        r_bl = self._route("ID: old-stopped-car-2020 凯美瑞", "测试黑名单不回退")
        self.assertEqual(r_bl["status"], "id_not_found")
        self.assertIsNone(r_bl["targetCarId"])

        r_bad = self._route("ID: BAD_ID! 凯美瑞", "")
        self.assertEqual(r_bad["status"], "id_not_found")
        self.assertIsNone(r_bad["targetCarId"])

    def test_b7_protocol_relative_external_url_masking_and_site_multi_param(self):
        # 1) External full & protocol-relative URLs (including quotes, brackets, IPv6, colon context) MUST be masked.
        for ext_url in (
            "https://external.invalid/a'car_id=li-auto-l6-2024",
            "https://external.invalid/?a[]=x&car_id=li-auto-l6-2024",
            "//external.invalid/?car_id=li-auto-l6-2024",
            "//external.invalid/a'car_id=li-auto-l6-2024",
            "//[::1]/?car_id=li-auto-l6-2024",
            "ftp://external.invalid/?car_id=li-auto-l6-2024",
            "https://external.invalid/a,car_id=li-auto-l6-2024",
            "https://external.invalid/a;safecar.dpdns.org/?car=li-auto-l6-2024",
            "https://www.safecar.dpdns.org@evil.com/?car=toyota-corolla-2019",
            "https://www.safecar.dpdns.org:badport/?car=li-auto-l6-2024",
        ):
            with self.subTest(ext_url=ext_url):
                r_q5 = self._route("理想 L6", "参考资料", ext_url)
                self.assertEqual((r_q5["status"], r_q5["targetCarId"]), ("exact_name", "li-auto-l6-2024"))
                r_q3 = self._route("理想 L6", f"参考：{ext_url}")
                self.assertEqual((r_q3["status"], r_q3["targetCarId"]), ("exact_name", "li-auto-l6-2024"))
                r_colon = self._route("理想 L6", f"参考:{ext_url}")
                self.assertEqual((r_colon["status"], r_colon["targetCarId"]), ("exact_name", "li-auto-l6-2024"))

        # 2) Site protocol-relative / full / relative URLs with conflicting ?car= params MUST return id_conflict.
        for site_url in (
            "https://www.safecar.dpdns.org/?car=li-auto-l6-2024'&car=volvo-xc60-2024",
            "//www.safecar.dpdns.org/?car=li-auto-l6-2024'&car=volvo-xc60-2024",
            "/?car=li-auto-l6-2024&ids[]=1&car=volvo-xc60-2024",
        ):
            with self.subTest(site_url=site_url):
                r_c = self._route("纠错", "见链接", site_url)
                self.assertEqual(r_c["status"], "id_conflict")
                self.assertIsNone(r_c["targetCarId"])

        # 3) Valid site protocol-relative URL routes cleanly to exact_id.
        r_site_pr = self._route("纠错", "见链接", "//www.safecar.dpdns.org/?car=li-auto-l6-2024")
        self.assertEqual((r_site_pr["status"], r_site_pr["targetCarId"]), ("exact_id", "li-auto-l6-2024"))

    def test_b7_nested_external_url_parameters_cannot_declare_an_id(self):
        for link in (
            "https://external.invalid/?filters=[[1,2],[3,4]]&car_id=li-auto-l6-2024",
            "https://external.invalid/?filters=[[1, 2], [3, 4]]&car_id=li-auto-l6-2024",
            "//external.invalid/?name=参数（附注）&car_id=li-auto-l6-2024",
            "//external.invalid/?name=备注（附注 说明，其他）&car_id=li-auto-l6-2024",
            "//external.invalid/?q=车型，备注&car_id=li-auto-l6-2024",
            '//[::1]/?filter=[["示例【1】"]]#car_id=li-auto-l6-2024',
        ):
            with self.subTest(link=link):
                for fields in ((link, "", ""), ("纠错", link, ""), ("纠错", "", link)):
                    result = self._route(*fields)
                    self.assertIsNone(result["targetCarId"])
                    self.assertEqual(result["candidateCarIds"], [])
                independent = self._route("纠错", f"参考：{link}\ncar_id=li-auto-l9-2026")
                self.assertEqual((independent["status"], independent["targetCarId"]), ("exact_id", "li-auto-l9-2026"))
        for left, right in ("（）", "()", "[]", "【】"):
            site = self._route("纠错", f"{left}https://safecar.dpdns.org/?car=li-auto-l6-2024{right}。")
            self.assertEqual((site["status"], site["targetCarId"]), ("exact_id", "li-auto-l6-2024"))
        corrected = self._route("纠错", "https://safecar.dpdns.org/?car=li-auto-l6-2024，实际为L9")
        self.assertEqual(corrected["status"], "exact_id_conflict")
        separate = self._route("纠错", "https://external.invalid/a，https://safecar.dpdns.org/?car=li-auto-l6-2024")
        self.assertEqual(separate["targetCarId"], "li-auto-l6-2024")

    def test_b7_explicit_correction_with_same_brand_short_name(self):
        tag = "[车安图鉴纠错] ID: li-auto-l6-2024 | 理想 理想 L6"
        for fields in (
            (tag + " 实际为L9", "", ""),
            ("纠错", tag + "\n应为：l9", ""),
            ("纠错", "", tag + "\n实际为L9"),
            ("ID: li-auto-l6-2024", "应为 L9", ""),
        ):
            with self.subTest(fields=fields):
                result = self._route(*fields)
                self.assertEqual((result["status"], result["targetCarId"]), ("exact_id_conflict", None))
                self.assertEqual(result["candidateCarIds"], ["li-auto-l6-2024", "li-auto-l9-2026"])
        for note in ("参考L9", "实际为L6", "实际为L90", "应为L9Pro", "应为L9+", "应为XC60"):
            with self.subTest(note=note):
                self.assertEqual(self._route(tag, note)["status"], "exact_id")

    def test_b7_q3_q5_cross_line_and_trailing_model_conflicts_after_tag_strip(self):
        # Same-line trailing conflict in Q3
        r_q3 = self._route("纠错", "[车安图鉴纠错] ID: li-auto-l6-2024 | 理想 理想 L6 实际为理想 L9")
        self.assertEqual(r_q3["status"], "exact_id_conflict")
        self.assertIsNone(r_q3["targetCarId"])
        self.assertIn("li-auto-l9-2026", r_q3["candidateCarIds"])

        # Cross-line remaining text conflict in Q3 (newline after clipboard tag)
        r_q3_nl = self._route("纠错", "[车安图鉴纠错] ID: li-auto-l6-2024 | 理想 理想 L6\n实际为理想 L9")
        self.assertEqual(r_q3_nl["status"], "exact_id_conflict")
        self.assertIsNone(r_q3_nl["targetCarId"])
        self.assertIn("li-auto-l9-2026", r_q3_nl["candidateCarIds"])

        # Cross-line conflict in Q5 (clipboard tag + newline conflicting brand & conflicting model) & year conflict
        r_q5_brand = self._route("纠错", "见链接", "[车安图鉴纠错] ID: li-auto-l6-2024 | 理想 理想 L6\n备注：实际参考沃尔沃 XC60")
        self.assertEqual(r_q5_brand["status"], "exact_id_conflict")
        self.assertIsNone(r_q5_brand["targetCarId"])
        self.assertTrue(any("沃尔沃" in f for f in r_q5_brand["flags"]))

        r_q5_nl = self._route("纠错", "见链接", "[车安图鉴纠错] ID: li-auto-l6-2024 | 理想 理想 L6\n实际为理想 L9")
        self.assertEqual(r_q5_nl["status"], "exact_id_conflict")
        self.assertIsNone(r_q5_nl["targetCarId"])
        self.assertIn("li-auto-l9-2026", r_q5_nl["candidateCarIds"])

        r_q5_yr = self._route("纠错", "见链接", "[车安图鉴纠错] ID: toyota-corolla-2019 | 丰田 卡罗拉（2019款） 2026款")
        self.assertEqual(r_q5_yr["status"], "exact_id_conflict")
        self.assertIsNone(r_q5_yr["targetCarId"])

        # Bidirectional long/short conflicts (卡罗拉/锐放, 大狗/大狗PLUS, P7/P7+, eπ007/007)
        for q2, q3, id_a, id_b in (
            ("卡罗拉锐放", "ID: toyota-corolla-2019", "toyota-corolla-2019", "toyota-corolla-cross-2024"),
            ("卡罗拉", "ID: toyota-corolla-cross-2024", "toyota-corolla-cross-2024", "toyota-corolla-2019"),
            ("哈弗大狗 PLUS", "ID: haval-big-dog-2026", "haval-big-dog-2026", "haval-big-dog-plus-2026"),
            ("哈弗大狗", "ID: haval-big-dog-plus-2026", "haval-big-dog-plus-2026", "haval-big-dog-2026"),
            ("小鹏 P7+", "ID: xpeng-p7-2024", "xpeng-p7-2024", "xpeng-p7-plus-2025"),
            ("小鹏 P7", "ID: xpeng-p7-plus-2025", "xpeng-p7-plus-2025", "xpeng-p7-2024"),
            ("eπ007", "ID: zeekr-007-2024", "zeekr-007-2024", "dongfeng-epi-007-2024"),
        ):
            with self.subTest(q2=q2, q3=q3):
                res = self._route(q2, q3)
                self.assertEqual(res["status"], "exact_id_conflict")
                self.assertIsNone(res["targetCarId"])
                self.assertIn(id_a, res["candidateCarIds"])
                self.assertIn(id_b, res["candidateCarIds"])

    def test_clipboard_tag_longest_prefix_and_bidirectional_model_conflict(self):
        r_tag = self._route("[车安图鉴纠错] ID: haval-big-dog-2026 | 哈弗 哈弗大狗 PLUS", "")
        self.assertEqual(r_tag["status"], "exact_id_conflict")
        self.assertIsNone(r_tag["targetCarId"])
        self.assertIn("haval-big-dog-plus-2026", r_tag["candidateCarIds"])

        r_short = self._route("小鹏 P7", "ID: xpeng-p7-plus-2025")
        self.assertEqual(r_short["status"], "exact_id_conflict")
        self.assertIn("xpeng-p7-2024", r_short["candidateCarIds"])

    def test_cross_brand_short_name_conflict(self):
        r = self._route("007（2024款）", "ID: dongfeng-epi-007-2024")
        self.assertEqual(r["status"], "exact_id_conflict")
        self.assertIsNone(r["targetCarId"])
        self.assertIn("zeekr-007-2024", r["candidateCarIds"])

    def test_explicit_model_year_conflict_never_uses_id_suffix(self):
        # 凯美瑞库内车名未写年款（虽 ID 含 2024），只给人工提醒不判冲突
        r_ok = self._route("2026款 丰田 凯美瑞", "ID: toyota-camry-2024")
        self.assertEqual((r_ok["status"], r_ok["targetCarId"]), ("exact_id", "toyota-camry-2024"))
        self.assertTrue(any("2026款" in a for a in r_ok["advisories"]))

        # 海鸥库内车名显式含（2025款），提 2024款 触发硬冲突
        r_conflict = self._route("2024款 比亚迪 海鸥", "ID: byd-seagull-2025")
        self.assertEqual(r_conflict["status"], "exact_id_conflict")
        self.assertIsNone(r_conflict["targetCarId"])

        # 无 ID 精确车名命中但年款冲突 -> 降级为候选
        r_name_yr = self._route("2024款 比亚迪 海鸥", "")
        self.assertEqual(r_name_yr["status"], "year_mismatch_candidate")
        self.assertIsNone(r_name_yr["targetCarId"])

    def test_compatible_brand_and_ambiguity_flags(self):
        r_geely = self._route("吉利 银河E5", "")
        self.assertEqual((r_geely["status"], r_geely["targetCarId"]), ("exact_name", "geely-galaxy-e5-2025"))

        flags = mod.detect_ambiguities("后排有预紧安全带，全系6气囊", {"status": "unmatched", "targetCarId": None, "candidateCarIds": [], "flags": [], "advisories": []}, "新增车型")
        joined = " ".join(flags)
        self.assertIn("DLT", joined)
        self.assertIn("指导价", joined)
        self.assertIn("AEB", joined)
        self.assertIn("侧气帘", joined)


class ZipSecurityAndBatchMatchingTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)

    def test_zip_blocks_slip_reserved_symlink_encrypted_and_bomb(self):
        bad_zip = self.tmp / "28964187_bad.zip"
        with zipfile.ZipFile(bad_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("../escape.png", b"x")
            zf.writestr("CON.png", b"x")
            zf.writestr("COM\u00b9.png", b"x")
            sym = zipfile.ZipInfo("001_sym.png")
            sym.external_attr = (0o120777 << 16)
            zf.writestr(sym, b"target")
            enc = zipfile.ZipInfo("001_enc.png")
            zf.writestr(enc, b"secret")
            zf.writestr("001_ok.png", b"GOOD_PNG")
        # Python zipfile.writestr 会清除加密位，手动置位本地头与中央目录加密标记以模拟加密条目
        raw = bytearray(bad_zip.read_bytes())
        with zipfile.ZipFile(bad_zip, "r") as zf:
            enc_info = zf.getinfo("001_enc.png")
            raw[enc_info.header_offset + 6] |= 1
        cd_idx = raw.rfind(b"001_enc.png")
        cd_sig = raw.rfind(b"PK\x01\x02", 0, cd_idx)
        raw[cd_sig + 8] |= 1
        bad_zip.write_bytes(bytes(raw))

        out_dir = self.tmp / "extract"
        res = mod.extract_or_scan_attachments([bad_zip], out_dir)
        self.assertEqual(len(res["securityIssues"]), 5)
        self.assertEqual(len(res["files"]), 1)
        self.assertEqual(res["files"][0]["basename"], "001_ok.png")
        self.assertTrue(res["files"][0]["path"].is_file())

        bomb_zip = _write_zip(self.tmp / "28964187_bomb.zip", {"001_big.bin": b"A" * 1024})
        bomb_res = mod.extract_or_scan_attachments([bomb_zip], self.tmp / "extract_bomb", max_zip_single_file_bytes=256)
        self.assertEqual(bomb_res["files"], [])
        self.assertTrue(bomb_res["securityIssues"])

    def test_i6_spoofed_zip_dir_hidden_payload_and_symlink_subdir_recorded_as_security_issues(self):
        # 1. Construct a DEFLATE ZIP directory entry whose declared file_size is 0 but actually decompresses to bytes.
        spoof_zip = self.tmp / "28964187_dirbomb.zip"
        name_b = b"sub/"
        payload = b"HIDDEN13BYTES"
        comp = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
        comp_data = comp.compress(payload) + comp.flush()
        crc = zlib.crc32(payload) & 0xFFFFFFFF
        lh = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, zipfile.ZIP_DEFLATED, 0, 0, crc, len(comp_data), 0, len(name_b), 0)
        cd = struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, zipfile.ZIP_DEFLATED, 0, 0, crc, len(comp_data), 0, len(name_b), 0, 0, 0, 0, 0, 0)
        cd_off = len(lh) + len(name_b) + len(comp_data)
        eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, 1, 1, len(cd) + len(name_b), cd_off, 0)
        spoof_zip.write_bytes(lh + name_b + comp_data + cd + name_b + eocd)

        res_zip = mod.extract_or_scan_attachments([spoof_zip], self.tmp / "ext_dirbomb")
        self.assertEqual(res_zip["files"], [])
        self.assertTrue(any("隐藏数据负载" in msg for msg in res_zip["securityIssues"]), res_zip["securityIssues"])

        # 2. Directory scan with symlink/reparse subdirectory MUST record security issue and block state advancement.
        att_dir = self.tmp / "att_dir"
        (att_dir / "ok_sub").mkdir(parents=True)
        (att_dir / "link_sub").mkdir()
        (att_dir / "ok_sub" / "001_a.png").write_bytes(b"OK")
        (att_dir / "link_sub" / "001_secret.png").write_bytes(b"SECRET")
        real_check = mod._is_reparse_or_symlink

        def fake_is_link(p: Path) -> bool:
            return p.name == "link_sub" or real_check(p)

        with patch.object(mod, "_is_reparse_or_symlink", side_effect=fake_is_link):
            res_dir = mod.extract_or_scan_attachments([att_dir], self.tmp / "ext_dir")
        self.assertEqual([f["origBasename"] for f in res_dir["files"]], ["001_a.png"])
        self.assertTrue(any("符号链接/目录联接子目录" in msg and "link_sub" in msg for msg in res_dir["securityIssues"]), res_dir["securityIssues"])

        csv_path = _write_csv(
            self.tmp / "28964187_dirlink.csv",
            BASE_HEADERS,
            [["001", "", "", "纠错已有车型", "丰田 凯美瑞", "测试", '=Hyperlink("https://example.invalid/a.png", "a.png")', "", "甲"]],
        )
        with patch.object(mod, "_is_reparse_or_symlink", side_effect=fake_is_link):
            proc = mod.process_survey_csv(
                csv_path, SAMPLE_CARS, SAMPLE_BLACKLIST, "28964187",
                {"schemaVersion": 2, "records": {}, "legacyIds": set()},
                [att_dir], self.tmp / "ext_dir2",
            )
        self.assertFalse(proc["canAdvanceState"])
        self.assertIn("ATT_SECURITY_ISSUE", proc["blockingCodes"])

    def test_batch_zip_matching_and_collision_isolation(self):
        csv_path = _write_csv(self.tmp / "28964187_b1.csv", BASE_HEADERS, [["001", "", "", "纠错", "凯美瑞", "ok", "", "", "甲"]])
        z_main = _write_zip(self.tmp / "28964187_b1.zip", {"001_a.png": b"IMG1"})
        z_part = _write_zip(self.tmp / "28964187_b1_part1.zip", {"001_a.png": b"IMG2_DIFF"})
        z_other = _write_zip(self.tmp / "28964187_other.zip", {"001_x.png": b"OTHER"})

        matched, unconfirmed = mod.resolve_attachments_sources(csv_path, None, "28964187")
        self.assertEqual(matched, [z_main, z_part])
        self.assertEqual(unconfirmed, [z_other])

        # 跨问卷显式 ZIP 拒绝
        cross_zip = _write_zip(self.tmp / "99999999_other.zip", {"001_a.png": b"X"})
        with self.assertRaises(mod.AttachmentError):
            mod.resolve_attachments_sources(csv_path, cross_zip, "28964187")

        # 同编号跨来源同名异内容 -> ATT_RID_CONFLICT 转待认领证据
        res = mod.process_survey_csv(
            csv_path, SAMPLE_CARS, SAMPLE_BLACKLIST, "28964187",
            {"schemaVersion": 2, "records": {}, "legacyIds": set()},
            matched, self.tmp / "att", unconfirmed_batch_zips=unconfirmed,
        )
        self.assertFalse(res["canAdvanceState"])
        self.assertIn("ATT_NAME_CONFLICT", res["blockingCodes"])
        self.assertIn("UNCONFIRMED_BATCH_ZIP", res["blockingCodes"])
        self.assertEqual(len(res["unclaimedEvidence"]), 2)
        self.assertTrue(all(u["reasonCode"] == "ATT_RID_CONFLICT" for u in res["unclaimedEvidence"]))


class EndToEndCliAndReadOnlyCleanupTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.inbox = self.tmp / "inbox"
        self.inbox.mkdir()
        self.downloads = self.tmp / "downloads"
        self.downloads.mkdir()
        self.csv_path = _write_csv(
            self.inbox / "28964187_batch.csv",
            BASE_HEADERS,
            [[
                "001", "2026-12-25 11:00", "2026-12-25 11:02", "纠错已有车型",
                "[车安图鉴纠错] ID: toyota-camry-2024 | 丰田 凯美瑞",
                "已核实后排预紧含 DLT 动态锁舌与贯穿侧气帘",
                '=Hyperlink("https://example.invalid/001_ev.png", "001_ev.png")',
                "https://www.c-iasi.org/camry", "群友测试",
            ]],
        )
        self.zip_path = _write_zip(self.inbox / "28964187_batch.zip", {"001_ev.png": b"EVIDENCE_BYTES"})

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with patch.object(mod, "load_catalog_cars", return_value=SAMPLE_CARS), \
             patch.object(mod, "load_blacklist_car_ids", return_value=SAMPLE_BLACKLIST), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = mod.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_preview_mark_dedup_drift_and_readonly_cleanup_never_deletes(self):
        state_file = self.inbox / ".processed_ids.json"

        # 1. 无 csv_path 的 --cleanup -> 退出码 2
        rc, _, err = self._run_cli(["--cleanup", "--inbox-dir", str(self.inbox)])
        self.assertEqual(rc, 2)
        self.assertIn("csv_path", err)

        # 2. 预览模式：解压附件、输出清单、不写状态文件
        rc, out, err = self._run_cli([str(self.csv_path), "--inbox-dir", str(self.inbox), "--survey-id", "28964187"])
        self.assertEqual(rc, 0, err)
        self.assertIn("精确ID", out)
        self.assertFalse(state_file.exists())
        att_root = self.inbox / "attachments"
        preview_dirs = list(att_root.iterdir())
        self.assertEqual(len(preview_dirs), 1)

        # 3. 未标记直接 --cleanup -> 退出码 2，不新增解压目录，不删任何文件
        rc, _, err = self._run_cli([str(self.csv_path), "--inbox-dir", str(self.inbox), "--survey-id", "28964187", "--cleanup"])
        self.assertEqual(rc, 2)
        self.assertIn("--mark-processed", err)
        self.assertEqual(list(att_root.iterdir()), preview_dirs)

        # 4. 旧版裸编号状态先提醒，执行 --mark-processed 后原子迁移为 v2
        state_file.write_text('["001"]\n', encoding="utf-8")
        rc, out, err = self._run_cli([str(self.csv_path), "--inbox-dir", str(self.inbox), "--survey-id", "28964187", "--mark-processed"])
        self.assertEqual(rc, 0, err)
        self.assertIn("已记录 1 条已处理记录", out)
        saved = json.loads(state_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["schemaVersion"], 2)
        self.assertIn("28964187:001", saved["records"])
        self.assertNotIn("legacyIds", saved)

        # 5. 二次运行自动跳过已处理记录
        rc, out, err = self._run_cli([str(self.csv_path), "--inbox-dir", str(self.inbox), "--survey-id", "28964187"])
        self.assertEqual(rc, 0, err)
        self.assertIn("跳过已处理：1 条", out)

        # 6. --cleanup --browser-downloads 只读列出同 SHA-256 副本并跳过异内容副本，且绝不删除任何文件
        dl_csv = self.downloads / self.csv_path.name
        dl_csv.write_bytes(self.csv_path.read_bytes())
        dl_zip = self.downloads / self.zip_path.name
        dl_zip.write_bytes(b"DIFFERENT_CONTENT")
        rc, out, err = self._run_cli([
            str(self.csv_path), "--inbox-dir", str(self.inbox), "--survey-id", "28964187",
            "--cleanup", "--browser-downloads", str(self.downloads),
        ])
        self.assertEqual(rc, 0, err)
        self.assertIn("已停用自动删除", out)
        self.assertIn("浏览器下载目录同 SHA-256 候选副本", out)
        self.assertIn("跳过下载目录同名异内容文件", out)
        for must_exist in (self.csv_path, self.zip_path, state_file, dl_csv, dl_zip, *preview_dirs):
            self.assertTrue(must_exist.exists(), f"只读模式严禁删除：{must_exist}")

        # 7. 内容变更触发 PROCESSED_FINGERPRINT_MISMATCH（退出码 2）
        _write_csv(
            self.csv_path, BASE_HEADERS,
            [["001", "2026-12-25 11:00", "2026-12-25 11:02", "纠错已有车型", "[车安图鉴纠错] ID: toyota-camry-2024 | 丰田 凯美瑞", "修改后的正文", '=Hyperlink("https://example.invalid/001_ev.png", "001_ev.png")', "", "群友测试"]],
        )
        rc, out, err = self._run_cli([str(self.csv_path), "--inbox-dir", str(self.inbox), "--survey-id", "28964187"])
        self.assertEqual(rc, 2)
        self.assertIn("ROW_ANOMALY_ISOLATED", err)
        self.assertIn("摘要发生变更", out)

    def test_i4_filename_prefix_stripped_match_and_mismatch_blocks_state(self):
        # 1. Stripped `<rid>_` filename match (local `001_ev.png` matches hyperlink filename `ev.png`) passes cleanly.
        inbox_ok = self.tmp / "inbox_i4_ok"
        inbox_ok.mkdir()
        csv_ok = _write_csv(
            inbox_ok / "28964187_match.csv",
            BASE_HEADERS,
            [[
                "001", "", "2026-12-25 11:02", "纠错已有车型",
                "[车安图鉴纠错] ID: toyota-camry-2024 | 丰田 凯美瑞",
                "已核实后排预紧含 DLT 动态锁舌与贯穿侧气帘",
                '=Hyperlink("https://example.invalid/ev.png", "ev.png")',
                "", "群友甲",
            ]],
        )
        _write_zip(inbox_ok / "28964187_match.zip", {"001_ev.png": b"IMG_OK"})
        rc_ok, _, err_ok = self._run_cli([str(csv_ok), "--inbox-dir", str(inbox_ok), "--survey-id", "28964187", "--mark-processed"])
        self.assertEqual(rc_ok, 0, err_ok)

        # 2. Mismatched filename (`001_real.png` vs hyperlink `wrong.png`) MUST flag manual review and block state advancement.
        state_bad = self.tmp / "inbox_i4" / ".processed_ids.json"
        inbox_i4 = state_bad.parent
        inbox_i4.mkdir()
        csv_bad = _write_csv(
            inbox_i4 / "28964187_mismatch.csv",
            BASE_HEADERS,
            [[
                "002", "", "2026-12-25 11:05", "纠错已有车型",
                "[车安图鉴纠错] ID: toyota-camry-2024 | 丰田 凯美瑞",
                "已核实后排预紧含 DLT 动态锁舌与贯穿侧气帘",
                '=Hyperlink("https://example.invalid/wrong.png", "wrong.png")',
                "", "群友乙",
            ]],
        )
        _write_zip(inbox_i4 / "28964187_mismatch.zip", {"002_real.png": b"IMG_REAL"})
        rc_bad, out_bad, err_bad = self._run_cli([str(csv_bad), "--inbox-dir", str(inbox_i4), "--survey-id", "28964187", "--mark-processed"])
        self.assertEqual(rc_bad, 2)
        self.assertIn("ATT_FILENAME_MISMATCH", err_bad)
        self.assertIn("wrong.png", out_bad)
        self.assertIn("需人工复核", out_bad)
        self.assertFalse(state_bad.exists())

    def test_i4_exact_matches_precede_column_prefixes_regardless_of_order(self):
        for filenames, labels, blocked in (
            (["001_right_left.png"], ["left.png"], True),
            (["001_right_left.png", "001_left.png"], ["left.png", "right_left.png"], False),
            (["001_4_left.png", "001_left.png"], ["left.png", "4_left.png"], False),
            (["001_4_left.png"], ["left.png"], False),
            (["001_4.1_left.png"], ["left.png"], True),
            (["001_left.png", "001_Left.png"], ["left.png", "LEFT.png"], True),
            (["001_4_left.png", "001_left.png"], ["left.png", "left.png"], True),
            (["001_left.png"], ["001_left.png", "left.png"], True),
            (["001_001_left.png", "001_left.png"], ["001_left.png"], True),
            (["001_001_left.png", "001_left.png"], ["001_left.png", "left.png"], True),
        ):
            for files in (filenames, filenames[::-1]):
                for links in (labels, labels[::-1]):
                    with self.subTest(files=files, links=links):
                        notes, mismatch = mod._check_attachment_consistency(
                            "001", [{"origBasename": f} for f in files],
                            [{"column": "4.上传截图", "filename": name} for name in links],
                        )
                        self.assertEqual(mismatch, blocked, notes)
        self.assertEqual(mod._check_attachment_consistency(
            "001", [{"origBasename": "001_4.1_left.png"}], [{"column": "4.1 上传截图", "filename": "left.png"}],
        ), ([], False))

    def test_i4_arbitrary_suffix_does_not_advance_state(self):
        _write_csv(self.csv_path, BASE_HEADERS, [[
            "001", "", "", "", "理想 L6", "测试", '=Hyperlink("https://test.invalid/left","left.png")', "", "",
        ]])
        _write_zip(self.zip_path, {"001_right_left.png": b"right"})
        rc, _, err = self._run_cli([str(self.csv_path), "--inbox-dir", str(self.inbox), "--mark-processed"])
        self.assertEqual(rc, 2)
        self.assertIn("ATT_FILENAME_MISMATCH", err)
        self.assertFalse((self.inbox / ".processed_ids.json").exists())

    def test_i5_v2_semicolon_fingerprint_from_91b0ce2(self):
        # 旧版解析器及指纹函数计算的固定值，禁止用当前实现现场生成期望值。
        cell = 'https://test.invalid/a; =Hyperlink("https://test.invalid/b","b.png"); https://test.invalid/c;'
        row = ["001", "", "", "", "理想 L6", "测试", cell, "", ""]
        old_record = {
            "surveyId": "28964187", "rid": "001",
            "contentSha256": "bd7f24ae3f8e65dbbe00c723d1e7e641ef297c919f51c78a16756bc4e718d271",
            "attachmentsSha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
        }
        state = {"schemaVersion": 2, "records": {"28964187:001": old_record}, "legacyIds": []}
        for value in (cell, cell.replace("/a;", "/other;")):
            row[6] = value
            _write_csv(self.csv_path, BASE_HEADERS, [row])
            result = mod.process_survey_csv(
                self.csv_path, SAMPLE_CARS, SAMPLE_BLACKLIST, "28964187", state, [], self.inbox / "att",
            )
            if value == cell:
                self.assertEqual(len(result["skippedProcessed"]), 1)
                self.assertEqual(result["submissions"], [])
            else:
                self.assertIn("PROCESSED_FINGERPRINT_MISMATCH", result["submissions"][0]["errorCodes"])
        plain = "https://test.invalid/a;b;"
        self.assertEqual(mod.parse_hyperlinks({"4.上传截图": plain})[0]["url"], plain)

    def test_i5_legacy_state_formats_and_mixed_plain_url_hyperlink_fingerprint(self):
        # 1. Legacy `{"ids": [...]}` and legacy flat dict `{"001": true, "009": "2026-12-01"}` load and migrate cleanly.
        for label, legacy_payload in (
            ("ids-wrapper", {"ids": ["001", "009"]}),
            ("old-id-map", {"001": True, "009": "2026-12-01", "010": None}),
        ):
            with self.subTest(label=label):
                box = self.tmp / f"legacy_{label}"
                box.mkdir()
                st_file = box / ".processed_ids.json"
                st_file.write_text(json.dumps(legacy_payload, ensure_ascii=False), encoding="utf-8")
                loaded = mod.load_processed_state(st_file)
                self.assertEqual(loaded["schemaVersion"], 2)
                self.assertIn("001", loaded["legacyIds"])
                self.assertIn("009", loaded["legacyIds"])

                cpath = _write_csv(
                    box / "28964187_leg.csv",
                    BASE_HEADERS,
                    [["001", "", "2026-12-25 11:00", "纠错已有车型", "丰田 凯美瑞", "旧状态复核", "", "", "群友甲"]],
                )
                # Preview flags legacy review without skipping; standalone --cleanup blocks (exit 2).
                rc_p, out_p, _ = self._run_cli([str(cpath), "--inbox-dir", str(box), "--survey-id", "28964187"])
                self.assertEqual(rc_p, 0)
                self.assertIn("旧版裸编号状态", out_p)
                rc_c, _, _ = self._run_cli([str(cpath), "--inbox-dir", str(box), "--survey-id", "28964187", "--cleanup"])
                self.assertEqual(rc_c, 2)

                # --mark-processed migrates 001 to v2 and preserves remaining legacyIds.
                rc_m, _, err_m = self._run_cli([str(cpath), "--inbox-dir", str(box), "--survey-id", "28964187", "--mark-processed"])
                self.assertEqual(rc_m, 0, err_m)
                migrated = json.loads(st_file.read_text(encoding="utf-8"))
                self.assertIn("28964187:001", migrated["records"])
                self.assertIn("009", migrated["legacyIds"])
                self.assertNotIn("001", migrated["legacyIds"])

        # 2. Mixed plain URL (with comma) + =Hyperlink in attachment cell preserves exact URLs & fingerprint sensitivity.
        mix_box = self.tmp / "mixed_fp"
        mix_box.mkdir()
        mix_state = mix_box / ".processed_ids.json"
        cell_v1 = 'https://test.invalid/a,part1\n=Hyperlink("https://test.invalid/b.png", "b.png")'
        cell_v2 = 'https://test.invalid/a,part2\n=Hyperlink("https://test.invalid/b.png", "b.png")'
        mix_csv = _write_csv(
            mix_box / "28964187_mix.csv",
            BASE_HEADERS,
            [["1", "", "2026-12-25 10:00", "纠错", "丰田 凯美瑞", "混合附件指纹", cell_v1, "https://ref.invalid/k", "群友甲"]],
        )
        rc1, _, err1 = self._run_cli([str(mix_csv), "--inbox-dir", str(mix_box), "--survey-id", "28964187", "--mark-processed"])
        self.assertEqual(rc1, 0, err1)
        fp1 = mod.load_processed_state(mix_state)["records"]["28964187:1"]["contentSha256"]

        # Unchanged mixed cell skips cleanly.
        res_same = mod.process_survey_csv(
            mix_csv, SAMPLE_CARS, SAMPLE_BLACKLIST, "28964187",
            mod.load_processed_state(mix_state), [], mix_box / "att",
        )
        self.assertEqual(len(res_same["skippedProcessed"]), 1)

        # Changing the plain URL comma suffix alters contentSha256 and blocks skip.
        _write_csv(
            mix_csv,
            BASE_HEADERS,
            [["1", "", "2026-12-25 10:00", "纠错", "丰田 凯美瑞", "混合附件指纹", cell_v2, "https://ref.invalid/k", "群友甲"]],
        )
        res_diff = mod.process_survey_csv(
            mix_csv, SAMPLE_CARS, SAMPLE_BLACKLIST, "28964187",
            mod.load_processed_state(mix_state), [], mix_box / "att",
        )
        self.assertEqual(res_diff["skippedProcessed"], [])
        self.assertEqual(
            [h["url"] for h in res_diff["submissions"][0]["hyperlinkAttachments"]],
            ["https://test.invalid/a,part2", "https://test.invalid/b.png"],
        )
        self.assertNotEqual(res_diff["submissions"][0]["contentSha256"], fp1)
        self.assertIn("PROCESSED_FINGERPRINT_MISMATCH", res_diff["submissions"][0]["errorCodes"])

    def test_minor1_cli_runs_directly_under_normal_and_isolated_python_flags(self):
        script = str(ROOT / "scripts" / "import_survey_csv.py")
        for flags in (["-B", "-X", "utf8"], ["-I", "-B", "-X", "utf8"]):
            with self.subTest(flags=flags):
                proc = subprocess.run(
                    [sys.executable, *flags, script, str(self.csv_path), "--inbox-dir", str(self.inbox), "--survey-id", "28964187"],
                    cwd=str(ROOT),
                    capture_output=True,
                    encoding="utf-8",
                    timeout=60,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("腾讯问卷纠错/补录待审核清单", proc.stdout)

    def test_in_repo_inbox_dir_is_rejected(self):
        rc, _, err = self._run_cli([str(self.csv_path), "--inbox-dir", str(ROOT / "tmp-bad-inbox")])
        self.assertEqual(rc, 1)
        self.assertIn("仓库外", err)


if __name__ == "__main__":
    unittest.main()
