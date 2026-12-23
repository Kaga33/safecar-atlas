from __future__ import annotations

import csv
import ctypes
import errno
import io
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import import_survey_csv as mod  # noqa: E402

STANDARD_HEADERS = [
    "编号",
    "开始答题时间",
    "结束答题时间",
    "1.提交类型",
    "2.品牌、车型及具体年款配置",
    "3.核心资料或纠错说明",
    "4.上传截图",
    "5.官方报告或参考链接",
    "6.群内昵称（用于网站贡献者署名）",
]


def write_csv(
    path: Path,
    headers: list[str],
    rows: list[list[str]],
    encoding: str = "utf-8-sig",
) -> Path:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(headers)
    for r in rows:
        writer.writerow(r)
    path.write_bytes(buf.getvalue().encode(encoding))
    return path


def make_zip(path: Path, entries: list[tuple[str, bytes, int | None]]) -> Path:
    """构造测试 ZIP；每项为 (arcname, data, optional_unix_mode)。"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, data, mode in entries:
            zi = zipfile.ZipInfo(arcname)
            zi.compress_type = zipfile.ZIP_DEFLATED
            if mode is not None:
                zi.create_system = 3
                zi.external_attr = (mode & 0xFFFF) << 16
            zf.writestr(zi, data)
    return path


def make_spoofed_size_zip(path: Path, arcname: str, payload: bytes, declared_size: int) -> Path:
    """构造真实 DEFLATE ZIP，并将本地文件头与中央目录的 file_size 篡改为小于实际解压体积的值。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(arcname, payload)
    raw = bytearray(buf.getvalue())
    assert raw[0:4] == b"PK\x03\x04"
    assert struct.unpack_from("<I", raw, 22)[0] == len(payload)
    struct.pack_into("<I", raw, 22, declared_size)
    cd_off = raw.index(b"PK\x01\x02")
    assert struct.unpack_from("<I", raw, cd_off + 24)[0] == len(payload)
    struct.pack_into("<I", raw, cd_off + 24, declared_size)
    path.write_bytes(bytes(raw))
    return path


def make_stored_dir_mismatch_zip(
    path: Path,
    dir_name: str,
    hidden_bytes: bytes,
    extra_files: list[tuple[str, bytes]],
) -> Path:
    """构造 ZIP_STORED 目录条目（file_size=0 但 compress_size=len(hidden_bytes)>0）+ 正常文件的归档。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        zi = zipfile.ZipInfo(dir_name)
        zi.compress_type = zipfile.ZIP_STORED
        zf.writestr(zi, hidden_bytes)
        for fname, fdata in extra_files:
            zf.writestr(fname, fdata)
    raw = bytearray(buf.getvalue())
    assert raw[0:4] == b"PK\x03\x04"
    assert struct.unpack_from("<I", raw, 18)[0] == len(hidden_bytes)
    assert struct.unpack_from("<I", raw, 22)[0] == len(hidden_bytes)
    struct.pack_into("<I", raw, 22, 0)
    cd_off = raw.index(b"PK\x01\x02")
    assert struct.unpack_from("<I", raw, cd_off + 20)[0] == len(hidden_bytes)
    assert struct.unpack_from("<I", raw, cd_off + 24)[0] == len(hidden_bytes)
    struct.pack_into("<I", raw, cd_off + 24, 0)
    path.write_bytes(bytes(raw))
    return path


def capture_file_identity(path: Path) -> tuple[int, int, bytes]:
    st = os.lstat(path)
    return (st.st_ino, st.st_mtime_ns, path.read_bytes())


def try_create_dir_link(link_path: Path, target_dir: Path) -> bool:
    """在 Windows 使用 NTFS 目录联接（mklink /J），POSIX 使用目录符号链接；仅在 OS 拒绝时返回 False。"""
    try:
        if os.name == "nt":
            cp = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link_path), str(target_dir)],
                capture_output=True,
                text=True,
            )
            return cp.returncode == 0 and mod._is_reparse_or_symlink(link_path)
        os.symlink(target_dir, link_path, target_is_directory=True)
        return mod._is_reparse_or_symlink(link_path)
    except OSError:
        return False


def decode_commonmark_code_spans(text: str) -> list[str]:
    """按 CommonMark 规范解析文本中的代码跨度（支持任意长度反引号定界符与首尾单空格剥离）。"""
    spans: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "`":
            j = i
            while j < n and text[j] == "`":
                j += 1
            fence_len = j - i
            fence = "`" * fence_len
            k = j
            found_end = -1
            while k < n:
                pos = text.find(fence, k)
                if pos == -1:
                    break
                before_ok = pos == 0 or text[pos - 1] != "`"
                after_pos = pos + fence_len
                after_ok = after_pos == n or text[after_pos] != "`"
                if before_ok and after_ok:
                    found_end = pos
                    break
                k = pos + 1
            if found_end != -1:
                content = text[j:found_end]
                if (
                    len(content) >= 2
                    and content.startswith(" ")
                    and content.endswith(" ")
                    and any(ch != " " for ch in content)
                ):
                    content = content[1:-1]
                spans.append(content)
                i = found_end + fence_len
                continue
            i = j
        else:
            i += 1
    return spans


def run_cli(
    argv: list[str],
    inbox_dir: Path,
    state_file: Path,
    stdout_obj: io.TextIOBase | None = None,
) -> tuple[int, str, str]:
    out = stdout_obj if stdout_obj is not None else io.StringIO()
    err = io.StringIO()
    with (
        mock.patch.object(mod, "INBOX_DIR", inbox_dir),
        mock.patch.object(mod, "PROCESSED_IDS_FILE", state_file),
        redirect_stdout(out),
        redirect_stderr(err),
    ):
        rc = mod.main(argv)
    out_text = out.getvalue() if isinstance(out, io.StringIO) else ""
    return rc, out_text, err.getvalue()


class SurveyInboxTests(unittest.TestCase):
    def test_csv_and_attachment_sources_are_checked_before_reading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, other, inbox = root / "repo", root / "other", root / "inbox"
            for directory in (repo, other, inbox):
                directory.mkdir()
            (other / ".git").touch()
            state = inbox / ".processed_ids.json"
            csv_path = write_csv(inbox / "28964187_sample.csv", STANDARD_HEADERS, [])
            local = write_csv(repo / csv_path.name, STANDARD_HEADERS, [])
            remote = write_csv(other / csv_path.name, STANDARD_HEADERS, [])
            archive = make_zip(other / "28964187_sample.zip", [("1_sample.jpg", b"sample", None)])
            with mock.patch.object(mod, "ROOT", repo), mock.patch.object(mod, "_read_file_bounded_bytes") as read:
                for args in ([str(local)], [str(remote)], [str(csv_path), "--attachments", str(archive)],
                             [str(csv_path), "--attachments", str(other)]):
                    with self.subTest(args=args):
                        rc, _, err = run_cli(args, inbox, state)
                        self.assertEqual(rc, 1, err)
                        self.assertIn("仓库外", err)
                read.assert_not_called()
            self.assertFalse(state.exists())
            self.assertFalse((inbox / "attachments").exists())

    def test_sibling_csv_and_auto_zip_reject_shared_files_and_hidden_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo, inbox = root / "repo", root / "收件 目录"
            repo.mkdir()
            inbox.mkdir()
            state = inbox / ".processed_ids.json"
            csv_path = write_csv(inbox / "28964187_sample.csv", STANDARD_HEADERS,
                                 [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "样例", "", "", "A"]])
            archive = make_zip(csv_path.with_suffix(".zip"), [("1_sample.jpg", b"sample", None)])
            sibling = repo / ".." / inbox.name / csv_path.name
            with mock.patch.object(mod, "ROOT", repo):
                rc, _, err = run_cli([str(sibling)], inbox, state)
                self.assertEqual(rc, 0, err)
                os.link(archive, repo / archive.name)
                rc, _, err = run_cli([str(sibling)], inbox, state)
                self.assertEqual(rc, 1, err)
                self.assertIn("独立", err)
                original_stat = Path.lstat

                def link_stat(path):
                    if path == repo:
                        return os.stat_result((stat.S_IFLNK,) + (0,) * 9)
                    return original_stat(path)

                with mock.patch.object(Path, "lstat", link_stat):
                    with self.assertRaisesRegex(mod.CsvParseError, "符号链接"):
                        mod.validate_csv_input_path(sibling, "28964187", state)
            self.assertFalse(state.exists())

    def test_default_outputs_are_absolute_and_outside_repository(self) -> None:
        inbox = ROOT.parent / ".safecar-atlas-survey-inbox"
        self.assertEqual(mod.INBOX_DIR, inbox)
        self.assertEqual(mod.PROCESSED_IDS_FILE, inbox / ".processed_ids.json")
        lock = mod.state_lock_path(mod.PROCESSED_IDS_FILE)
        self.assertEqual(lock, inbox / ".processed_ids.json.lock")
        for path in (mod.INBOX_DIR / "attachments", mod.PROCESSED_IDS_FILE, lock):
            with self.subTest(path=path):
                self.assertTrue(path.is_absolute())
                self.assertFalse(path.resolve().is_relative_to(ROOT.resolve()))

    def test_inbox_override_keeps_preview_state_lock_and_cleanup_together(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            default = root / "unused"
            inbox = root / "private"
            state = inbox / ".processed_ids.json"
            lock = mod.state_lock_path(state)
            csv_path = write_csv(
                root / "28964187_batch.csv", STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "收件目录测试", "", "", "A"]],
            )
            package = make_zip(csv_path.with_suffix(".zip"), [("1_pic.jpg", b"TEST", None)])
            args = [str(csv_path), "--attachments", str(package), "--inbox-dir", str(inbox)]

            def invoke(*flags: str) -> tuple[int, str, str]:
                return run_cli([*args, *flags], default, default / state.name)

            self.assertEqual(invoke("--cleanup")[0], 2)
            self.assertFalse(inbox.exists())
            rc, _, err = invoke()
            self.assertEqual(rc, 0, err)
            attachments = inbox / "attachments"
            self.assertEqual([p.read_bytes() for p in attachments.glob("*/1_pic.jpg")], [b"TEST"])
            self.assertFalse(state.exists())
            self.assertFalse(lock.exists())
            rc, out, err = invoke("--mark-processed", "--cleanup")
            self.assertEqual(rc, 0, err)
            self.assertIn(str(state), out)
            self.assertIn("28964187:1", mod.load_processed_state(state)["records"])
            self.assertEqual(lock.read_bytes(), b"")
            before = {p: capture_file_identity(p) for p in inbox.rglob("*") if p.is_file()}
            rc, out, err = invoke("--cleanup")
            self.assertEqual(rc, 0, err)
            self.assertIn("待人工确认清理清单", out)
            self.assertEqual({p: capture_file_identity(p) for p in inbox.rglob("*") if p.is_file()}, before)
            self.assertFalse(default.exists())

    def test_repository_and_redirected_inbox_are_rejected_before_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            csv_path = write_csv(root / "28964187_batch.csv", STANDARD_HEADERS, [])
            inbox = root / "redirect"
            linked = try_create_dir_link(inbox, repo)
            with mock.patch.object(mod, "ROOT", repo.resolve()):
                for flags in ([], ["--mark-processed"], ["--cleanup"]):
                    args = [str(csv_path), *flags]
                    rc, _, err = run_cli([*args, "--inbox-dir", str(repo / "private")],
                                         inbox, inbox / ".processed_ids.json")
                    self.assertEqual(rc, 1, err)
                    self.assertIn("仓库外", err)
                    with mock.patch.object(mod, "_is_reparse_or_symlink",
                                           wraps=mod._is_reparse_or_symlink if linked else lambda p: p == inbox):
                        rc, _, err = run_cli(args, inbox, inbox / ".processed_ids.json")
                        self.assertEqual(rc, 1, err)
                        self.assertIn("符号链接", err)
            self.assertEqual(list(repo.iterdir()), [])


class ExactCarIdRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cars = mod.load_catalog_cars()
        cls.blacklist_ids = mod.load_blacklist_car_ids()

    def test_all_catalog_cars_clipboard_tags_route_uniquely_across_q2_q3_q5(self) -> None:
        """动态遍历真实 cars.json 全库 161 台车型，验证 Q2/Q3/Q5 标准剪贴板标签 100% 唯一精确命中。"""
        self.assertGreaterEqual(len(self.cars), 161)
        idx = mod.build_catalog_index(self.cars, self.blacklist_ids)
        for car in self.cars:
            tag = f"[车安图鉴纠错] ID: {car['id']} | {car['brand']} {car['model']}"
            for field, q2, q3, q5 in (
                ("Q2", tag, "安全带与气囊核验资料", ""),
                ("Q3", "纠错", tag, ""),
                ("Q5", "纠错", "安全带与气囊核验资料", tag),
            ):
                res = mod.route_submission(
                    car_raw=q2,
                    content=q3,
                    ref_link=q5,
                    cars=self.cars,
                    blacklist_ids=self.blacklist_ids,
                    catalog_index=idx,
                )
                self.assertEqual(res["status"], "exact_id", f"{field} failed for {car['id']}: {res}")
                self.assertEqual(res["targetCarId"], car["id"], f"{field} wrong target for {car['id']}")
                self.assertEqual(res["candidateCarIds"], [car["id"]], f"{field} multi-hit for {car['id']}")

    def test_extract_id_from_q2_q3_and_site_urls_only(self) -> None:
        r_q2 = mod.route_submission("car_id: li-auto-l6-2024", "说明", "", self.cars, self.blacklist_ids)
        self.assertEqual(r_q2["status"], "exact_id")
        self.assertEqual(r_q2["targetCarId"], "li-auto-l6-2024")

        r_q3 = mod.route_submission("纠错", "补充资料（车型ID：volvo-xc60-2024）", "", self.cars, self.blacklist_ids)
        self.assertEqual(r_q3["status"], "exact_id")
        self.assertEqual(r_q3["targetCarId"], "volvo-xc60-2024")
        self.assertTrue(any("正文（Q3）" in a for a in r_q3["advisories"]))

        for site_url in (
            "https://www.safecar.dpdns.org/?car=leapmotor-c10-2024",
            "https://safecar.dpdns.org/?car=leapmotor-c10-2024",
            "//www.safecar.dpdns.org/?car=leapmotor-c10-2024",
            "/?car=leapmotor-c10-2024",
            "?car=leapmotor-c10-2024",
        ):
            r_url = mod.route_submission("纠错", "后排预紧", site_url, self.cars, self.blacklist_ids)
            self.assertEqual(r_url["status"], "exact_id", site_url)
            self.assertEqual(r_url["targetCarId"], "leapmotor-c10-2024", site_url)

    def test_j_url_masking_single_quote_protocol_relative_comma_semicolon_fullwidth_colon_ipv6(self) -> None:
        """J：完整划分含单引号与协议相对 //... 的 URL 后再屏蔽；站内单引号/逗号/分号多参数不截断；全角冒号与 IPv6 安全处理。"""
        # 1) 站外 URL（含单引号 '、成对 []、协议相对 //...、半角冒号后 //、逗号、分号、伪造子域/userinfo、IPv6）完整屏蔽，绝不提取 ID
        for ext_url in (
            "https://external.invalid/a'car_id=li-auto-l6-2024",
            "https://external.invalid/?a[]=x&car_id=li-auto-l6-2024",
            "//external.invalid/?car_id=li-auto-l6-2024",
            "//external.invalid/a'car_id=li-auto-l6-2024",
            "//[::1]/?car_id=li-auto-l6-2024",
            "ftp://external.invalid/?car_id=li-auto-l6-2024",
            "https://external.invalid/a,car_id=li-auto-l6-2024",
            "https://external.invalid/a;safecar.dpdns.org/?car=li-auto-l6-2024",
            "https://www.autohome.com.cn/spec/?car=toyota-corolla-2019",
            "https://evil-safecar.dpdns.org/?car=toyota-corolla-2019",
            "https://safecar.dpdns.org.evil.com/?car=toyota-corolla-2019",
            "https://www.safecar.dpdns.org@evil.com/?car=toyota-corolla-2019",
            "https://example.com/detail;car_id=toyota-corolla-2019",
        ):
            mentions = mod.extract_explicit_car_ids("零跑 C10", "参考资料", ext_url)
            self.assertEqual(mentions, [], f"unexpected extraction from {ext_url}: {mentions}")
            mentions_q3 = mod.extract_explicit_car_ids("零跑 C10", f"参考：{ext_url}", "")
            self.assertEqual(mentions_q3, [], f"unexpected Q3 extraction from {ext_url}: {mentions_q3}")

        # 半角冒号语境下的协议相对 URL：参考://external.invalid/?car_id=li-auto-l6-2024 必须屏蔽
        self.assertEqual(
            mod.extract_explicit_car_ids("零跑 C10", "参考://external.invalid/?car_id=li-auto-l6-2024", ""),
            [],
        )

        # 2) 站内绝对/相对 URL 含单引号 '、成对 []、逗号 ,、分号 ; 绝不截断，多参数冲突均判 id_conflict / targetCarId=None
        for site_u, first_tok in (
            ("https://www.safecar.dpdns.org/?car=li-auto-l6-2024'&car=volvo-xc60-2024", "li-auto-l6-2024'"),
            ("//www.safecar.dpdns.org/?car=li-auto-l6-2024'&car=volvo-xc60-2024", "li-auto-l6-2024'"),
            ("/?car=li-auto-l6-2024'&car=volvo-xc60-2024", "li-auto-l6-2024'"),
            ("/?car=li-auto-l6-2024&ids[]=1&car=volvo-xc60-2024", "li-auto-l6-2024"),
            ("/?car=li-auto-l6-2024,extra&car=volvo-xc60-2024", "li-auto-l6-2024,extra"),
            ("/?car=li-auto-l6-2024;extra&car=volvo-xc60-2024", "li-auto-l6-2024;extra"),
        ):
            r_c = mod.route_submission("纠错", "见链接", site_u, self.cars, self.blacklist_ids)
            self.assertEqual(r_c["status"], "id_conflict", site_u)
            self.assertIsNone(r_c["targetCarId"], site_u)
            self.assertEqual(r_c["candidateCarIds"], [first_tok, "volvo-xc60-2024"], site_u)

        # Q4 附件列含 [] 的 URL 完整保真不截断
        q4_links = mod.parse_hyperlinks({"4.上传截图": "https://example.invalid/img?tags[]=front&id=1"})
        self.assertEqual(
            [item["url"] for item in q4_links],
            ["https://example.invalid/img?tags[]=front&id=1"],
        )

        # 站内单参数尾随单引号畸形 token 绝不截断回退
        r_single_quote = mod.route_submission(
            "理想 L6", "见链接", "https://www.safecar.dpdns.org/?car=li-auto-l6-2024'", self.cars, self.blacklist_ids
        )
        self.assertEqual(r_single_quote["status"], "id_not_found")
        self.assertIsNone(r_single_quote["targetCarId"])
        self.assertEqual(r_single_quote["candidateCarIds"], ["li-auto-l6-2024'"])

        # 3) 全角冒号“编号：ID: bad-id”、黑名单/未知/空 ID 绝不回退模糊匹配
        for q3 in ("编号：ID: bad-id", "参考车型ID: jiyue-01-2024", "ID: ", "车型ID："):
            r_bad = mod.route_submission("理想 L6", q3, "", self.cars, self.blacklist_ids)
            self.assertEqual(r_bad["status"], "id_not_found", q3)
            self.assertIsNone(r_bad["targetCarId"], q3)

        # 4) IPv6 URL 与非法端口 URL 绝不抛 ValueError，且不错误提取站内 ID
        for bad_netloc_url in (
            "https://[::1]/",
            "https://[::1]/path?car=li-auto-l6-2024",
            "https://[::1/broken",
            "https://www.safecar.dpdns.org:99999/?car=volvo-xc60-2024",
            "https://www.safecar.dpdns.org:abc/?car=volvo-xc60-2024",
        ):
            res_ip = mod.route_submission("理想 L6", "安全带", bad_netloc_url, self.cars, self.blacklist_ids)
            self.assertEqual(res_ip["targetCarId"], "li-auto-l6-2024", bad_netloc_url)

    def test_k_clipboard_tag_longest_model_and_cross_brand_short_name_conflicts(self) -> None:
        """K：标准标签先核对全目录最长车型（Q2/Q3/Q5 均检出冲突）+ Q2 独立短名跨品牌冲突（007 vs eπ007）。"""
        # 1) [车安图鉴纠错] ID: haval-big-dog-2026 | 哈弗 哈弗 大狗 PLUS 在 Q2 / Q3 / Q5 全部判 exact_id_conflict
        big_dog_conflict_tag = "[车安图鉴纠错] ID: haval-big-dog-2026 | 哈弗 哈弗 大狗 PLUS"
        for field, q2, q3, q5 in (
            ("Q2", big_dog_conflict_tag, "实拍说明", ""),
            ("Q3", "纠错", big_dog_conflict_tag, ""),
            ("Q5", "纠错", "实拍说明", big_dog_conflict_tag),
        ):
            r = mod.route_submission(q2, q3, q5, self.cars, self.blacklist_ids)
            self.assertEqual(r["status"], "exact_id_conflict", f"{field}: {r}")
            self.assertIsNone(r["targetCarId"], field)
            self.assertIn("haval-big-dog-2026", r["candidateCarIds"], field)
            self.assertIn("haval-big-dog-plus-2026", r["candidateCarIds"], field)

        # 更多最长车型前缀碰撞标准标签（A5L vs A5L Sportback、P7 vs P7+、卡罗拉 vs 卡罗拉锐放）
        for tag, short_id, long_id in (
            ("[车安图鉴纠错] ID: audi-a5l-2026 | 奥迪 A5L Sportback", "audi-a5l-2026", "audi-a5l-sportback-2025"),
            ("[车安图鉴纠错] ID: xpeng-p7-2025 | 小鹏 P7+", "xpeng-p7-2025", "xpeng-p7-plus-2025"),
            ("[车安图鉴纠错] ID: toyota-corolla-2019 | 丰田 卡罗拉锐放", "toyota-corolla-2019", "toyota-corolla-cross-2024"),
        ):
            r = mod.route_submission(tag, "说明", "", self.cars, self.blacklist_ids)
            self.assertEqual(r["status"], "exact_id_conflict", (tag, r))
            self.assertIsNone(r["targetCarId"], tag)
            self.assertIn(short_id, r["candidateCarIds"], tag)
            self.assertIn(long_id, r["candidateCarIds"], tag)

        # 含 '+' 前空格变体：Q2/Q3/Q5 "[车安图鉴纠错] ID: xpeng-p7-2025 | 小鹏 P7 +" 全部检出冲突，而配自身 ID 正常命中
        p7_space_plus_bad = "[车安图鉴纠错] ID: xpeng-p7-2025 | 小鹏 P7 +"
        for field, q2, q3, q5 in (
            ("Q2", p7_space_plus_bad, "实拍说明", ""),
            ("Q3", "纠错", p7_space_plus_bad, ""),
            ("Q5", "纠错", "实拍说明", p7_space_plus_bad),
        ):
            r_p7 = mod.route_submission(q2, q3, q5, self.cars, self.blacklist_ids)
            self.assertEqual(r_p7["status"], "exact_id_conflict", f"{field}: {r_p7}")
            self.assertIsNone(r_p7["targetCarId"], field)
            self.assertIn("xpeng-p7-plus-2025", r_p7["candidateCarIds"], field)

        r_p7_plus_ok = mod.route_submission(
            "[车安图鉴纠错] ID: xpeng-p7-plus-2025 | 小鹏 P7 +", "安全带资料", "", self.cars, self.blacklist_ids
        )
        self.assertEqual(r_p7_plus_ok["status"], "exact_id")
        self.assertEqual(r_p7_plus_ok["targetCarId"], "xpeng-p7-plus-2025")

        # 2) 跨品牌独立短名冲突：Q2 单填“007” / “2024款 007” / “007（2024款）”命中 zeekr-007-2024，与 Q3 ID: dongfeng-epi-007-2024 冲突
        for q2 in ("007", "2024款 007", "007（2024款）", "007(2024款)"):
            r_cross = mod.route_submission(q2, "ID: dongfeng-epi-007-2024", "", self.cars, self.blacklist_ids)
            self.assertEqual(r_cross["status"], "exact_id_conflict", (q2, r_cross))
            self.assertIsNone(r_cross["targetCarId"], q2)
            self.assertIn("dongfeng-epi-007-2024", r_cross["candidateCarIds"], q2)
            self.assertIn("zeekr-007-2024", r_cross["candidateCarIds"], q2)

        # 正例：Q2 单填“007” + Q3 给自身 ID: zeekr-007-2024 正常精确命中
        r_ok_007 = mod.route_submission("007", "ID: zeekr-007-2024", "", self.cars, self.blacklist_ids)
        self.assertEqual(r_ok_007["status"], "exact_id")
        self.assertEqual(r_ok_007["targetCarId"], "zeekr-007-2024")

    def test_q3_q5_clipboard_tag_trailing_model_year_and_bidirectional_long_short_conflicts(self) -> None:
        """Q3/Q5 标准标签后冲突车型/年款、同行双 ID 与双向长短车名（卡罗拉/大狗/P7/eπ007）冲突。"""
        r_q3 = mod.route_submission(
            "纠错", "[车安图鉴纠错] ID: li-auto-l6-2024 | 理想 理想 L6 实际为理想 L9", "", self.cars, self.blacklist_ids
        )
        self.assertEqual(r_q3["status"], "exact_id_conflict")
        self.assertIsNone(r_q3["targetCarId"])
        self.assertIn("li-auto-l9-2026", r_q3["candidateCarIds"])

        r_q3_nl = mod.route_submission(
            "纠错", "[车安图鉴纠错] ID: li-auto-l6-2024 | 理想 理想 L6\n实际为理想 L9", "", self.cars, self.blacklist_ids
        )
        self.assertEqual(r_q3_nl["status"], "exact_id_conflict")
        self.assertIsNone(r_q3_nl["targetCarId"])

        r_q5 = mod.route_submission(
            "纠错", "见链接", "[车安图鉴纠错] ID: toyota-corolla-2019 | 丰田 卡罗拉（2019款） 2026款", self.cars, self.blacklist_ids
        )
        self.assertEqual(r_q5["status"], "exact_id_conflict")
        self.assertIsNone(r_q5["targetCarId"])

        r_two = mod.route_submission(
            "[车安图鉴纠错] ID: li-auto-l6-2024 | 理想 理想 L6 ID: volvo-xc60-2024", "纠错", "", self.cars, self.blacklist_ids
        )
        self.assertEqual(r_two["status"], "id_conflict")
        self.assertIsNone(r_two["targetCarId"])
        self.assertEqual(r_two["candidateCarIds"], ["li-auto-l6-2024", "volvo-xc60-2024"])

        bidirectional_cases = [
            ("卡罗拉锐放", "ID: toyota-corolla-2019", "toyota-corolla-2019", "toyota-corolla-cross-2024"),
            ("卡罗拉", "ID: toyota-corolla-cross-2024", "toyota-corolla-cross-2024", "toyota-corolla-2019"),
            ("哈弗大狗 PLUS", "ID: haval-big-dog-2026", "haval-big-dog-2026", "haval-big-dog-plus-2026"),
            ("哈弗大狗", "ID: haval-big-dog-plus-2026", "haval-big-dog-plus-2026", "haval-big-dog-2026"),
            ("小鹏 P7+", "ID: xpeng-p7-2025", "xpeng-p7-2025", "xpeng-p7-plus-2025"),
            ("小鹏 P7", "ID: xpeng-p7-plus-2025", "xpeng-p7-plus-2025", "xpeng-p7-2025"),
            ("eπ007", "ID: zeekr-007-2024", "zeekr-007-2024", "dongfeng-epi-007-2024"),
        ]
        for q2, q3, id_a, id_b in bidirectional_cases:
            res = mod.route_submission(q2, q3, "", self.cars, self.blacklist_ids)
            self.assertEqual(res["status"], "exact_id_conflict", (q2, q3, res))
            self.assertIsNone(res["targetCarId"], (q2, q3))
            self.assertIn(id_a, res["candidateCarIds"], (q2, q3))
            self.assertIn(id_b, res["candidateCarIds"], (q2, q3))

        r_ok = mod.route_submission("哈弗大狗 PLUS 顶配", "ID: haval-big-dog-plus-2026", "", self.cars, self.blacklist_ids)
        self.assertEqual(r_ok["status"], "exact_id")
        self.assertEqual(r_ok["targetCarId"], "haval-big-dog-plus-2026")

        r_q3_yr = mod.route_submission("丰田卡罗拉", "2026款车型实拍", "", self.cars, self.blacklist_ids)
        self.assertEqual(r_q3_yr["status"], "year_mismatch_candidate")
        self.assertIsNone(r_q3_yr["targetCarId"])
        self.assertEqual(r_q3_yr["candidateCarIds"], ["toyota-corolla-2019"])

    def test_duplicate_car_query_params_malformed_tokens_and_catalog_blacklist_overlap(self) -> None:
        r_diff = mod.route_submission(
            "纠错", "见链接", "https://www.safecar.dpdns.org/?car=li-auto-l6-2024&car=volvo-xc60-2024", self.cars, self.blacklist_ids
        )
        self.assertEqual(r_diff["status"], "id_conflict")
        self.assertIsNone(r_diff["targetCarId"])

        r_empty = mod.route_submission("丰田卡罗拉", "见链接", "https://www.safecar.dpdns.org/?car=", self.cars, self.blacklist_ids)
        self.assertEqual(r_empty["status"], "id_not_found")
        self.assertIsNone(r_empty["targetCarId"])

        r_mal = mod.route_submission("ID: toyota-corolla-2019_extra 丰田卡罗拉", "后排安全带说明", "", self.cars, self.blacklist_ids)
        self.assertEqual(r_mal["status"], "id_not_found")
        self.assertIsNone(r_mal["targetCarId"])
        self.assertEqual(r_mal["candidateCarIds"], ["toyota-corolla-2019_extra"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_path = write_csv(
                tmp_path / "28964187_overlap.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "ID: li-auto-l6-2024", "说明", "", "", "A"]],
            )
            res = mod.process_survey_csv(
                csv_path=csv_path,
                cars=self.cars,
                blacklist_ids=self.blacklist_ids | {"li-auto-l6-2024"},
                survey_id="28964187",
                processed_state={"schemaVersion": 2, "records": {}, "legacyIds": set()},
                attachments_sources=[],
                extract_root=tmp_path / "att",
            )
            self.assertIn(mod.BLOCK_CATALOG_BLACKLIST_OVERLAP, res["blockingCodes"])
            self.assertFalse(res["canAdvanceState"])
            self.assertEqual(res["submissions"][0]["routing"]["status"], "exact_id_conflict")
            self.assertIsNone(res["submissions"][0]["routing"]["targetCarId"])


class IndependenceAndEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cars = mod.load_catalog_cars()
        cls.blacklist_ids = mod.load_blacklist_car_ids()

    def test_never_merge_same_nick_same_car_same_trim_or_anonymous(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_path = write_csv(
                tmp_path / "28964187_raw.csv",
                STANDARD_HEADERS,
                [
                    ["101", "2026-12-10 10:00", "2026-12-10 10:01", "纠错", "2024款 零跑C10", "24款后排有预紧", "", "", "群友A"],
                    ["102", "2026-12-10 10:02", "2026-12-10 10:03", "纠错", "2025款 零跑C10", "25款取消后排预紧", "", "", "群友A"],
                    ["103", "2026-12-10 10:04", "2026-12-10 10:05", "纠错", "[车安图鉴纠错] ID: leapmotor-c10-2024 | 零跑 零跑 C10", "舒享版低配说明", "", "", "群友A"],
                    ["104", "2026-12-10 10:06", "2026-12-10 10:07", "纠错", "[车安图鉴纠错] ID: leapmotor-c10-2024 | 零跑 零跑 C10", "舒享版低配补充图", "", "", "群友A"],
                    ["105", "2026-12-10 10:08", "2026-12-10 10:09", "纠错", "[车安图鉴纠错] ID: leapmotor-c10-2024 | 零跑 零跑 C10", "匿名提交1", "", "", ""],
                    ["106", "2026-12-10 10:10", "2026-12-10 10:11", "纠错", "[车安图鉴纠错] ID: leapmotor-c10-2024 | 零跑 零跑 C10", "匿名提交2", "", "", "   \t  "],
                ],
            )
            res = mod.process_survey_csv(
                csv_path, self.cars, self.blacklist_ids, "28964187",
                {"schemaVersion": 2, "records": {}, "legacyIds": set()}, [], tmp_path / "att",
            )
            self.assertEqual(len(res["submissions"]), 6)
            by_rid = {s["rid"]: s for s in res["submissions"]}
            self.assertEqual(by_rid["101"]["carRaw"], "2024款 零跑C10")
            self.assertEqual(by_rid["102"]["carRaw"], "2025款 零跑C10")
            self.assertEqual(by_rid["105"]["nickDisplay"], "匿名群友")
            self.assertEqual(by_rid["106"]["nickDisplay"], "匿名群友")

    def test_exact_rid_prefix_1_10_01_and_local_plus_hyperlink_coexistence(self) -> None:
        """精确区分 1 / 10 / 01 前缀，且本地图与问卷超链接并存保留。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_path = write_csv(
                tmp_path / "28964187_pfx.csv",
                STANDARD_HEADERS,
                [
                    ["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "编号1", '=Hyperlink("https://example.invalid/1_a.jpg", "a.jpg")', "", "群友A"],
                    ["10", "", "2026-12-10 10:01", "纠错", "理想 L6", "编号10", '=Hyperlink("https://example.invalid/10_b.jpg", "b.jpg")', "", "群友A"],
                    ["01", "", "2026-12-10 10:02", "纠错", "理想 L6", "编号01", '=Hyperlink("https://example.invalid/01_c.jpg", "c.jpg")', "", "群友A"],
                ],
            )
            zpath = make_zip(
                tmp_path / "28964187_pfx.zip",
                [("1_a.jpg", b"IMG_1", None), ("10_b.jpg", b"IMG_10", None), ("01_c.jpg", b"IMG_01", None)],
            )
            res = mod.process_survey_csv(
                csv_path, self.cars, self.blacklist_ids, "28964187",
                {"schemaVersion": 2, "records": {}, "legacyIds": set()}, [zpath], tmp_path / "att",
            )
            self.assertEqual(res["unclaimedEvidence"], [])
            by_rid = {s["rid"]: s for s in res["submissions"]}
            self.assertEqual([f["origBasename"] for f in by_rid["1"]["localFiles"]], ["1_a.jpg"])
            self.assertEqual([f["origBasename"] for f in by_rid["10"]["localFiles"]], ["10_b.jpg"])
            self.assertEqual([f["origBasename"] for f in by_rid["01"]["localFiles"]], ["01_c.jpg"])
            for rid, expected_url in (
                ("1", "https://example.invalid/1_a.jpg"),
                ("10", "https://example.invalid/10_b.jpg"),
                ("01", "https://example.invalid/01_c.jpg"),
            ):
                self.assertEqual([h["url"] for h in by_rid[rid]["hyperlinkAttachments"]], [expected_url])
            md = mod.render_markdown_report(res, self.cars)
            self.assertIn("本地图 1 张 / 超链接 1 条", md)

    def test_q4_url_comma_preserved_and_distinct_fingerprint_q5_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_q4.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "Q4逗号URL", "https://test.invalid/a,part1", "https://ref.invalid/constant", "群友A"]],
            )
            self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 0)
            fp1 = mod.load_processed_state(state_file)["records"]["28964187:1"]["contentSha256"]

            write_csv(
                csv_path,
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "Q4逗号URL", "https://test.invalid/a,part2", "https://ref.invalid/constant", "群友A"]],
            )
            res = mod.process_survey_csv(
                csv_path, self.cars, self.blacklist_ids, "28964187",
                mod.load_processed_state(state_file), [], inbox / "att",
            )
            self.assertEqual(res["skippedProcessed"], [])
            self.assertEqual(res["submissions"][0]["hyperlinkAttachments"][0]["url"], "https://test.invalid/a,part2")
            self.assertNotEqual(res["submissions"][0]["contentSha256"], fp1)
            self.assertEqual(run_cli([str(csv_path), "--cleanup"], inbox, state_file)[0], 2)
            self.assertTrue(csv_path.exists())

    def test_model_year_boundaries_and_word_boundary_guards(self) -> None:
        self.assertEqual(mod.extract_model_years("2019款 丰田卡罗拉"), [2019])
        self.assertEqual(mod.extract_model_years("标致 2008"), [])
        self.assertEqual(mod.extract_model_years("2039款 概念车"), [])
        self.assertEqual(mod.extract_model_years("批次20241231"), [])
        self.assertEqual(mod.extract_model_years("优惠2025元"), [])

        r_epi = mod.route_submission("eπ007", "实拍", "", self.cars, self.blacklist_ids)
        self.assertEqual(r_epi["targetCarId"], "dongfeng-epi-007-2024")
        self.assertNotIn("zeekr-007-2024", r_epi["candidateCarIds"])

        r_classic = mod.route_submission("经典轩逸", "2气囊", "", self.cars, self.blacklist_ids)
        self.assertEqual(r_classic["status"], "keyword_candidate")
        self.assertIsNone(r_classic["targetCarId"])

        r_l6 = mod.route_submission("理想L6 Pro", "安全带", "", self.cars, self.blacklist_ids)
        self.assertIsNone(r_l6["targetCarId"])
        self.assertEqual(r_l6["candidateCarIds"], ["li-auto-l6-2024"])

        r_l90 = mod.route_submission("乐道L90", "安全带", "", self.cars, self.blacklist_ids)
        self.assertEqual(r_l90["targetCarId"], "onvo-l90-2026")
        self.assertNotIn("li-auto-l9-2026", r_l90["candidateCarIds"])

        r_gl8 = mod.route_submission("别克GL8", "安全带", "", self.cars, self.blacklist_ids)
        self.assertIsNone(r_gl8["targetCarId"])
        self.assertEqual(r_gl8["candidateCarIds"], ["buick-gl8-phev-2024"])


class RaceIsolationStateAndReadonlyCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cars = mod.load_catalog_cars()
        cls.blacklist_ids = mod.load_blacklist_car_ids()

    def test_f_single_immutable_zip_read_eliminates_aba_race(self) -> None:
        """F：模拟读 ZIP 期间 A->B->A 替换，哈希、成员校验与解压均严格来自同一份不可变 bytes，绝不产生错位摘要。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_aba.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "ABA测试", "", "", "群友A"]],
            )
            zip_path = make_zip(inbox / "28964187_aba.zip", [("1_pic.jpg", b"VERSION_A_DATA", None)])
            bytes_a = zip_path.read_bytes()
            sha_a = mod.hashlib.sha256(bytes_a).hexdigest()
            bytes_b = make_zip(Path(tmp) / "tmp_b.zip", [("1_pic.jpg", b"VERSION_B_SWAPPED", None)]).read_bytes()

            real_read_bounded = mod._read_file_bounded_bytes
            real_zipfile = mod.zipfile.ZipFile
            opened_from_bytesio = {"count": 0}

            def read_then_swap_to_b(path: Path, max_bytes: int | None = None):
                raw, snap = real_read_bounded(path, max_bytes=max_bytes)
                if path == zip_path:
                    # 在读完不可变 bytes 后立即把磁盘替换为 B（模拟 A->B 竞态窗口）
                    zip_path.write_bytes(bytes_b)
                return raw, snap

            def spy_zipfile(file: object, *args: object, **kwargs: object):
                # 确认 ZipFile 仅打开内存 BytesIO 而非重新打开磁盘路径
                if isinstance(file, io.BytesIO):
                    opened_from_bytesio["count"] += 1
                else:
                    raise AssertionError(f"ZipFile must open BytesIO, got {type(file)}")
                return real_zipfile(file, *args, **kwargs)

            with (
                mock.patch.object(mod, "_read_file_bounded_bytes", side_effect=read_then_swap_to_b),
                mock.patch.object(mod.zipfile, "ZipFile", side_effect=spy_zipfile),
            ):
                att = mod.extract_or_scan_attachments([zip_path], inbox / "att")

            # 模拟 B -> A 恢复（完整 A->B->A 竞态）
            zip_path.write_bytes(bytes_a)

            self.assertEqual(opened_from_bytesio["count"], 1)
            self.assertEqual(att["sourceSnapshots"][zip_path]["sha256"], sha_a)
            self.assertEqual(len(att["files"]), 1)
            extracted_file = att["files"][0]
            self.assertEqual(extracted_file["path"].read_bytes(), b"VERSION_A_DATA")
            self.assertEqual(
                extracted_file["sha256"],
                mod.hashlib.sha256(b"VERSION_A_DATA").hexdigest(),
            )

            # 若读完后磁盘持续停留在 B（未恢复），锁内 TOCTOU 复核同样拦截写入 .processed_ids.json
            with mock.patch.object(mod, "_read_file_bounded_bytes", side_effect=read_then_swap_to_b):
                rc_b, _, err_b = run_cli([str(csv_path), "--mark-processed"], inbox, state_file)
            self.assertEqual(rc_b, 1)
            self.assertIn("TOCTOU", err_b)
            self.assertFalse(state_file.exists())

    def test_d_parent_dir_permission_error_and_competing_csv_during_flush_and_mixed_batch(self) -> None:
        """D：父目录遍历 PermissionError 直接阻断；flush 期间新增竞争 a_part1.csv 锁内阻断；混合目录与异问卷 ZIP 阻断。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_a = write_csv(
                inbox / "28964187_a.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "批A", "", "", "A"]],
            )
            p1_zip = make_zip(inbox / "28964187_a_part1.zip", [("1_p1.jpg", b"P1", None)])

            # 1) 父目录遍历 PermissionError 绝不静默当无附件继续！
            with mock.patch("os.scandir", side_effect=PermissionError("parent dir denied")):
                with self.assertRaises(mod.AttachmentError):
                    mod.resolve_attachments_sources(csv_a, None, "28964187")
                with self.assertRaises(mod.AttachmentError):
                    mod.snapshot_parent_batch_dir(inbox, "28964187")
                rc_perm, _, err_perm = run_cli([str(csv_a)], inbox, state_file)
            self.assertEqual(rc_perm, 1)
            self.assertIn("无法遍历", err_perm)

            # 2) stdout flush 期间新增竞争 CSV 28964187_a_part1.csv -> 锁内复核拦截写入 .processed_ids.json
            real_write = mod._write_all_stdout
            competing_csv = inbox / "28964187_a_part1.csv"
            created = {"done": False}

            def add_competing_csv_during_stdout(text: str) -> None:
                real_write(text)
                if not created["done"]:
                    created["done"] = True
                    write_csv(
                        competing_csv,
                        STANDARD_HEADERS,
                        [["1", "", "2026-12-10 10:05", "纠错", "理想 L6", "竞争批次", "", "", "B"]],
                    )

            with mock.patch.object(mod, "_write_all_stdout", side_effect=add_competing_csv_during_stdout):
                rc_comp, _, err_comp = run_cli([str(csv_a), "--mark-processed"], inbox, state_file)
            self.assertEqual(rc_comp, 1)
            self.assertIn("TOCTOU", err_comp)
            self.assertFalse(state_file.exists())
            competing_csv.unlink()

            # 3) 混合目录竞争 CSV + 未确认异批后缀 ZIP + 显式跨问卷 ZIP
            csv_ab = write_csv(
                inbox / "28964187_a_b.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:05", "纠错", "理想 L6", "批AB", "", "", "B"]],
            )
            zip_ab = make_zip(inbox / "28964187_a_b.zip", [("1_ab.jpg", b"AB", None)])
            zip_a2 = make_zip(inbox / "28964187_a-2.zip", [("1_a2.jpg", b"A2", None)])

            matched, unconfirmed = mod.resolve_attachments_sources(csv_a, None, "28964187")
            self.assertEqual([p.name for p in matched], [p1_zip.name])
            self.assertEqual({p.name for p in unconfirmed}, {"28964187_a_b.zip", "28964187_a-2.zip"})

            rc_mix, out_mix, err_mix = run_cli([str(csv_a), "--mark-processed", "--cleanup"], inbox, state_file)
            self.assertEqual(rc_mix, 2)
            self.assertIn(mod.BLOCK_UNCONFIRMED_BATCH_ZIP, err_mix)
            self.assertNotIn("1_ab.jpg", out_mix)
            self.assertFalse(state_file.exists())
            for p in (csv_a, csv_ab, p1_zip, zip_ab, zip_a2):
                self.assertTrue(p.exists())

            other_zip = make_zip(inbox / "99999999_b.zip", [("1_other.jpg", b"OTHER", None)])
            rc_x, _, err_x = run_cli(
                [str(csv_a), "--attachments", str(other_zip), "--mark-processed", "--cleanup"],
                inbox,
                state_file,
            )
            self.assertEqual(rc_x, 1)
            self.assertIn("问卷 ID（99999999）", err_x)
            self.assertFalse(state_file.exists())
            self.assertTrue(other_zip.exists())

    def test_readonly_cleanup_checklist_preserves_all_files_downloads_overlap_and_relative_paths(self) -> None:
        """--cleanup 已停用自动删除：只读输出手工清理清单，100% 留存源 CSV/ZIP/下载副本/状态/解压目录与 keep.txt。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inbox = root / "inbox"
            downloads = root / "downloads"
            other_cwd = root / "other_cwd"
            inbox.mkdir()
            downloads.mkdir()
            other_cwd.mkdir()
            state_file = inbox / ".processed_ids.json"

            csv_path = write_csv(
                inbox / "28964187_batch.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "只读清理测试", "", "", "群友A"]],
            )
            zip_path = make_zip(inbox / "28964187_batch.zip", [("1_pic.jpg", b"CONTENT_A", None)])

            dl_csv_same = downloads / csv_path.name
            dl_csv_same.write_bytes(csv_path.read_bytes())
            dl_zip_diff = downloads / zip_path.name
            make_zip(dl_zip_diff, [("1_pic.jpg", b"DIFFERENT_CONTENT", None)])

            id_csv = capture_file_identity(csv_path)
            id_zip = capture_file_identity(zip_path)
            id_dl_csv = capture_file_identity(dl_csv_same)
            id_dl_zip_diff = capture_file_identity(dl_zip_diff)

            # 1) 未标记时直接 --cleanup -> 退出 2，不删任何文件，不输出清理清单
            rc_unmarked, out_unmarked, _ = run_cli([str(csv_path), "--cleanup"], inbox, state_file)
            self.assertEqual(rc_unmarked, 2)
            self.assertNotIn("待人工确认清理清单", out_unmarked)
            self.assertEqual(capture_file_identity(csv_path), id_csv)
            self.assertEqual(capture_file_identity(zip_path), id_zip)

            # 2) --cleanup 无 csv_path -> 退出 2
            rc_nocsv, _, _ = run_cli(["--cleanup"], inbox, state_file)
            self.assertEqual(rc_nocsv, 2)

            # 3) 先预览并在解压目录写入外部 keep.txt，确认再次运行完全保留 keep.txt 的 st_ino/mtime/字节
            rc_pre, _, _ = run_cli([str(csv_path)], inbox, state_file)
            self.assertEqual(rc_pre, 0)
            att_root = inbox / "attachments"
            run1_dirs = [p for p in att_root.iterdir() if p.is_dir()]
            self.assertGreaterEqual(len(run1_dirs), 1)
            keep_file = run1_dirs[0] / "keep.txt"
            keep_file.write_text("KEEP_ME", encoding="utf-8")
            id_keep = capture_file_identity(keep_file)

            # 4) --mark-processed --cleanup --browser-downloads <downloads> -> 写状态并只读输出清理清单，零删除！
            rc_mc, out_mc, err_mc = run_cli(
                [str(csv_path), "--mark-processed", "--cleanup", "--browser-downloads", str(downloads)],
                inbox,
                state_file,
            )
            self.assertEqual(rc_mc, 0, err_mc)
            self.assertIn("待人工确认清理清单（已停用自动删除，以下文件未被删除，请核对后手工清理）", out_mc)
            self.assertIn(os.path.realpath(csv_path), out_mc)
            self.assertIn(os.path.realpath(zip_path), out_mc)
            self.assertIn(os.path.realpath(dl_csv_same), out_mc)
            self.assertIn("跳过浏览器下载目录同名异内容文件", out_mc)
            id_state = capture_file_identity(state_file)
            # 100% 全部完好留存且 st_ino / st_mtime_ns / 完整字节不变！
            for fp, expected_id in (
                (csv_path, id_csv),
                (zip_path, id_zip),
                (dl_csv_same, id_dl_csv),
                (dl_zip_diff, id_dl_zip_diff),
                (keep_file, id_keep),
            ):
                self.assertEqual(capture_file_identity(fp), expected_id, f"file modified/deleted: {fp}")

            # 5) --browser-downloads 指向源目录（inbox）-> 排除重复列出，仍退出 0 且零删除
            rc_same_dir, out_same_dir, err_same_dir = run_cli(
                [str(csv_path), "--cleanup", "--browser-downloads", str(inbox)],
                inbox,
                state_file,
            )
            self.assertEqual(rc_same_dir, 0, err_same_dir)
            self.assertIn("与源目录重合", out_same_dir)
            self.assertNotIn("浏览器下载目录同 SHA-256 候选副本", out_same_dir)
            self.assertEqual(capture_file_identity(csv_path), id_csv)
            self.assertEqual(capture_file_identity(zip_path), id_zip)
            self.assertEqual(capture_file_identity(state_file), id_state)

            # 6) 跨目录相对路径调用 -> 输出规范化绝对路径，零删除
            old_cwd = os.getcwd()
            try:
                os.chdir(other_cwd)
                rel_csv = os.path.relpath(csv_path, other_cwd)
                rel_dl = os.path.relpath(downloads, other_cwd)
                rc_rel, out_rel, err_rel = run_cli(
                    [rel_csv, "--cleanup", "--browser-downloads", rel_dl],
                    inbox,
                    state_file,
                )
            finally:
                os.chdir(old_cwd)
            self.assertEqual(rc_rel, 0, err_rel)
            self.assertIn(os.path.realpath(csv_path), out_rel)
            self.assertIn(os.path.realpath(dl_csv_same), out_rel)
            for fp, expected_id in (
                (csv_path, id_csv),
                (zip_path, id_zip),
                (dl_csv_same, id_dl_csv),
                (dl_zip_diff, id_dl_zip_diff),
                (state_file, id_state),
                (keep_file, id_keep),
            ):
                self.assertEqual(capture_file_identity(fp), expected_id, f"file modified/deleted: {fp}")

            # 7) 内部状态/锁文件路径别名拒绝
            self.assertEqual(run_cli([str(state_file), "--cleanup"], inbox, state_file)[0], 1)
            self.assertEqual(run_cli([str(mod.state_lock_path(state_file)), "--cleanup"], inbox, state_file)[0], 1)

    def test_p0_1_exclusive_extract_never_overwrites_preexisting_file_all_modes(self) -> None:
        """P0-1：在 P / C / M / M+C 四种模式下模拟抢占创建目标文件，严格断言外部文件 st_ino/mtime/字节 100% 不被覆盖。"""
        real_alloc = mod._allocate_non_colliding_relpath

        for mode_name, extra_args in (
            ("P", []),
            ("M", ["--mark-processed"]),
            ("M+C", ["--mark-processed", "--cleanup"]),
            ("C", ["--cleanup"]),
        ):
            with self.subTest(mode=mode_name):
                with tempfile.TemporaryDirectory() as tmp:
                    inbox = Path(tmp) / "inbox"
                    inbox.mkdir()
                    state_file = inbox / ".processed_ids.json"
                    csv_path = write_csv(
                        inbox / "28964187_p01.csv",
                        STANDARD_HEADERS,
                        [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "独占写测试", "", "", "群友A"]],
                    )
                    make_zip(inbox / "28964187_p01.zip", [("1_pic.jpg", b"ZIP_PAYLOAD", None)])
                    if mode_name == "C":
                        self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 0)

                    preempted: dict[str, Any] = {}

                    def alloc_and_preempt(segments, used_ci, extract_dir):
                        alloc_segs, renamed = real_alloc(segments, used_ci, extract_dir)
                        if extract_dir is not None and not preempted:
                            race_target = extract_dir.joinpath(*alloc_segs)
                            race_target.parent.mkdir(parents=True, exist_ok=True)
                            race_target.write_bytes(b"EXTERNAL_PREEMPTED_DATA")
                            preempted["path"] = race_target
                            preempted["identity"] = capture_file_identity(race_target)
                        return alloc_segs, renamed

                    with mock.patch.object(mod, "_allocate_non_colliding_relpath", side_effect=alloc_and_preempt):
                        rc, out, _ = run_cli([str(csv_path), *extra_args], inbox, state_file)

                    if mode_name == "C":
                        # 单 C 纯内存核验，零落盘解压
                        self.assertEqual(rc, 0)
                        self.assertEqual(preempted, {})
                    else:
                        self.assertIn("path", preempted)
                        self.assertEqual(
                            capture_file_identity(preempted["path"]),
                            preempted["identity"],
                            f"{mode_name} overwrote preexisting external file!",
                        )
                        if mode_name in ("P", "M"):
                            self.assertEqual(rc, 0)
                            # 解压文件改名写入 __dup1，外部文件毫发无损
                            dup_file = preempted["path"].parent / "1_pic__dup1.jpg"
                            self.assertTrue(dup_file.exists())
                            self.assertEqual(dup_file.read_bytes(), b"ZIP_PAYLOAD")
                        else:
                            # M+C：外部抢占文件留在解压目录中，出清单前重验检出混入外部文件 -> 拒列清单退出 1
                            self.assertEqual(rc, 1)
                            self.assertNotIn("待人工确认清理清单", out)

    def test_p0_2_atomic_state_temp_swap_fail_preserves_substitute_and_swap_succeed_reread_aborts(self) -> None:
        """P0-2：内核独占句柄原子提交与句柄级回滚（持有只读句柄触发替换失败/尝试换位/刷盘失败均保留历史9与88及外部文件且零孤儿；落盘重读异常不发清单退出1）。"""
        preset_state = {
            "schemaVersion": 2,
            "records": {
                "28964187:9": {
                    "surveyId": "28964187",
                    "rid": "9",
                    "contentSha256": "a" * 64,
                    "attachmentsSha256": "b" * 64,
                }
            },
            "legacyIds": ["88"],
        }

        # 场景 1：预置历史 28964187:9 + 旧编号 88，Windows 实测持只读状态句柄触发真实 FileRenameInfo 替换失败，
        # 同时在提交瞬间尝试外部篡改/换位自产临时文件 -> 外部劫持被 dwShareMode=0 拒绝，句柄级 FileDispositionInfo 仅清理自产文件、
        # 不留孤儿、历史 9 与 88 完好、外部替代文件 100% 完好留存。
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            state_file.write_text(json.dumps(preset_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            orig_state_bytes = state_file.read_bytes()
            orig_state_id = capture_file_identity(state_file)
            external_sub = inbox / "precious_substitute.tmp"
            external_sub.write_bytes(b"PRECIOUS_SUBSTITUTE_FILE")
            external_sub_id = capture_file_identity(external_sub)
            csv_path = write_csv(
                inbox / "28964187_p02a.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "内核独占提交测试", "", "", "A"]],
            )

            if os.name == "nt":
                hijack_blocked: dict[str, bool] = {"write_denied": False, "replace_denied": False}
                real_build_rename = mod._win32_build_rename_info

                def attempt_hijack_before_rename(dst_abs: str, replace_if_exists: bool = True):
                    tmps = [p for p in inbox.glob(f".{state_file.name}.*.tmp")]
                    self.assertEqual(len(tmps), 1)
                    own_tmp = tmps[0]
                    try:
                        own_tmp.write_text("[]\n", encoding="utf-8")
                    except PermissionError:
                        hijack_blocked["write_denied"] = True
                    try:
                        os.replace(external_sub, own_tmp)
                    except PermissionError:
                        hijack_blocked["replace_denied"] = True
                    return real_build_rename(dst_abs, replace_if_exists)

                # 持有只读句柄（仅共享读、不共享删除），在 Windows 内核层真实阻止 FileRenameInfo(ReplaceIfExists=True)
                h_ro = mod._win32_kernel32.CreateFileW(
                    str(state_file),
                    mod._WIN32_GENERIC_READ,
                    mod._WIN32_FILE_SHARE_READ,
                    None,
                    mod._WIN32_OPEN_EXISTING,
                    mod._WIN32_FILE_ATTRIBUTE_NORMAL,
                    None,
                )
                self.assertNotEqual(h_ro, mod._WIN32_INVALID_HANDLE_VALUE)
                try:
                    with mock.patch.object(mod, "_win32_build_rename_info", side_effect=attempt_hijack_before_rename):
                        rc1, out1, err1 = run_cli(
                            [str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file
                        )
                finally:
                    mod._win32_kernel32.CloseHandle(h_ro)

                self.assertEqual(rc1, 1)
                self.assertNotIn("待人工确认清理清单", out1)
                self.assertIn("FileRenameInfo", err1)
                self.assertTrue(hijack_blocked["write_denied"])
                self.assertTrue(hijack_blocked["replace_denied"])
                self.assertEqual(list(inbox.glob(f".{state_file.name}.*.tmp")), [])
                self.assertEqual(state_file.read_bytes(), orig_state_bytes)
                self.assertEqual(capture_file_identity(state_file), orig_state_id)
                self.assertEqual(capture_file_identity(external_sub), external_sub_id)
                loaded_after = mod.load_processed_state(state_file)
                self.assertIn("28964187:9", loaded_after["records"])
                self.assertIn("88", loaded_after["legacyIds"])
            else:
                with mock.patch("os.replace", side_effect=PermissionError("replace blocked")):
                    rc1, out1, _ = run_cli(
                        [str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file
                    )
                self.assertEqual(rc1, 1)
                self.assertNotIn("待人工确认清理清单", out1)
                self.assertEqual(state_file.read_bytes(), orig_state_bytes)
                self.assertEqual(capture_file_identity(external_sub), external_sub_id)

        # 场景 2：FlushFileBuffers / fsync 失败 -> 句柄级回滚仅清理自产临时文件（零孤儿），历史 28964187:9 与 88 完好
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            state_file.write_text(json.dumps(preset_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            orig_state_bytes = state_file.read_bytes()
            csv_path = write_csv(
                inbox / "28964187_p02b.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "刷盘失败回滚", "", "", "A"]],
            )
            if os.name == "nt":
                with mock.patch.object(mod._win32_kernel32, "FlushFileBuffers", return_value=0):
                    rc_fl, out_fl, err_fl = run_cli(
                        [str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file
                    )
                self.assertEqual(rc_fl, 1)
                self.assertNotIn("待人工确认清理清单", out_fl)
                self.assertIn("FlushFileBuffers", err_fl)
                self.assertEqual(list(inbox.glob(f".{state_file.name}.*.tmp")), [])

                # 若刷盘失败且 FileDispositionInfo 句柄回滚也失败 -> stderr 明确告警，不删外部文件且原历史完好
                real_set_info = mod._win32_kernel32.SetFileInformationByHandle

                def fail_disposition_only(h: int, info_cls: int, buf: object, sz: int) -> int:
                    if info_cls == mod._WIN32_FILE_DISPOSITION_INFO_CLASS:
                        return 0
                    return real_set_info(h, info_cls, buf, sz)

                with mock.patch.object(mod._win32_kernel32, "FlushFileBuffers", return_value=0), \
                     mock.patch.object(mod._win32_kernel32, "SetFileInformationByHandle", side_effect=fail_disposition_only):
                    rc_df, out_df, err_df = run_cli(
                        [str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file
                    )
                self.assertEqual(rc_df, 1)
                self.assertNotIn("待人工确认清理清单", out_df)
                self.assertIn("按句柄回滚临时文件", err_df)
                self.assertIn("可能残留未提交临时文件", err_df)
                self.assertEqual(state_file.read_bytes(), orig_state_bytes)
            else:
                with mock.patch("os.fsync", side_effect=OSError("fsync failed")):
                    rc_fl, out_fl, _ = run_cli(
                        [str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file
                    )
                self.assertEqual(rc_fl, 1)
                self.assertNotIn("待人工确认清理清单", out_fl)
            self.assertEqual(state_file.read_bytes(), orig_state_bytes)
            loaded_fl = mod.load_processed_state(state_file)
            self.assertIn("28964187:9", loaded_fl["records"])
            self.assertIn("88", loaded_fl["legacyIds"])

        # 场景 3：提交后落盘内容意外变成空列表 [] -> 锁内落盘重读检出丢失，严禁发清单且退出 1
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            state_file.write_text(json.dumps(preset_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            csv_path = write_csv(
                inbox / "28964187_p02c.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "落盘重读校验", "", "", "A"]],
            )

            def write_empty_state(state: dict[str, Any], sf: Path | None = None) -> None:
                target = sf if sf is not None else state_file
                target.write_text("[]\n", encoding="utf-8")

            with mock.patch.object(mod, "save_processed_state", side_effect=write_empty_state):
                rc2, out2, err2 = run_cli([str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file)
            self.assertEqual(rc2, 1)
            self.assertNotIn("待人工确认清理清单", out2)
            self.assertIn("重读", err2)

    def test_p1_1_hardlink_dangling_symlink_lock_and_state_files_blocked(self) -> None:
        """P1-1：硬链接 keep.txt 作锁/状态文件绝不写 0x30 且阻断；悬空锁链接与悬空状态链接全部拦截。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            lock_file = mod.state_lock_path(state_file)
            csv_path = write_csv(
                inbox / "28964187_p11.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "链接防护", "", "", "A"]],
            )

            # 1) 0 字节 keep.txt 硬链接作锁文件 -> 未标记 C / M / M+C 全部拒绝，且 keep.txt 保持 0 字节不变
            keep_txt = Path(tmp) / "keep.txt"
            keep_txt.write_bytes(b"")
            os.link(keep_txt, lock_file)
            keep_id = capture_file_identity(keep_txt)
            for extra in (["--cleanup"], ["--mark-processed"], ["--mark-processed", "--cleanup"]):
                rc, out, err = run_cli([str(csv_path), *extra], inbox, state_file)
                self.assertEqual(rc, 1, extra)
                self.assertIn("硬链接", err, extra)
                self.assertNotIn("待人工确认清理清单", out, extra)
                self.assertEqual(capture_file_identity(keep_txt), keep_id, extra)
                self.assertEqual(keep_txt.read_bytes(), b"", extra)
            lock_file.unlink()

            # 2) 硬链接作状态文件 -> 拒绝读取与写入
            os.link(keep_txt, state_file)
            rc_st, _, err_st = run_cli([str(csv_path), "--mark-processed"], inbox, state_file)
            self.assertEqual(rc_st, 1)
            self.assertIn("硬链接", err_st)
            self.assertEqual(capture_file_identity(keep_txt), keep_id)
            state_file.unlink()

            # 3) 悬空锁符号链接与悬空状态符号链接（优先真实 os.symlink，无权限时退回 lstat 模拟）
            missing_target = Path(tmp) / "must_never_be_created.txt"
            real_sym_ok = False
            try:
                os.symlink(missing_target, lock_file)
                real_sym_ok = True
            except OSError:
                real_sym_ok = False

            if real_sym_ok:
                rc_dl, _, err_dl = run_cli([str(csv_path), "--mark-processed"], inbox, state_file)
                self.assertEqual(rc_dl, 1)
                self.assertIn("符号链接", err_dl)
                self.assertFalse(missing_target.exists())
                lock_file.unlink()

                os.symlink(missing_target, state_file)
                rc_ds, _, err_ds = run_cli([str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file)
                self.assertEqual(rc_ds, 1)
                self.assertIn("符号链接", err_ds)
                self.assertFalse(missing_target.exists())
                self.assertTrue(os.path.islink(state_file))
                state_file.unlink()
            else:
                real_lstat = os.lstat

                class FakeSymlinkStat:
                    st_mode = stat.S_IFLNK | 0o777
                    st_nlink = 1
                    st_file_attributes = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)

                for fake_target in (lock_file, state_file):
                    with mock.patch(
                        "os.lstat",
                        side_effect=lambda p, ft=fake_target: FakeSymlinkStat() if Path(str(p)) == ft else real_lstat(p),
                    ):
                        rc_f, _, err_f = run_cli([str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file)
                    self.assertEqual(rc_f, 1)
                    self.assertIn("符号链接", err_f)
                    self.assertFalse(missing_target.exists())

            # 4) lstat 通过后、CreateFileW/打开前路径被换位（真实符号链接或不同 inode 普通文件 + 内核重解析点属性）
            keep_keep = Path(tmp) / "keep_after_lstat.txt"
            keep_keep.write_bytes(b"KEEP_DO_NOT_LOCK_OR_MODIFY")
            keep_keep_id = capture_file_identity(keep_keep)
            real_val = mod._validate_nonlink_regular_path

            for target_kind, target_path in (("lock", lock_file), ("state", state_file)):
                if lock_file.exists():
                    lock_file.unlink()
                if state_file.exists():
                    state_file.unlink()
                if target_kind == "lock":
                    lock_file.write_bytes(b"")
                else:
                    state_file.write_text(
                        json.dumps({"schemaVersion": 2, "records": {}}), encoding="utf-8"
                    )
                swapped = {"done": False}
                moved_orig = Path(tmp) / f"moved_orig_{target_kind}"

                def swap_right_after_pre_lstat(p: Path, label: str, allow_missing: bool = True):
                    st = real_val(p, label, allow_missing=allow_missing)
                    if p == target_path and st is not None and not swapped["done"]:
                        swapped["done"] = True
                        os.replace(target_path, moved_orig)
                        try:
                            os.symlink(keep_keep, target_path)
                        except OSError:
                            # 无 symlink 权限时替换为独立新普通文件，触发打开后句柄 inode 漂移拦截
                            target_path.write_bytes(b"SWAPPED_OTHER_INODE")
                    return st

                try:
                    with mock.patch.object(mod, "_validate_nonlink_regular_path", side_effect=swap_right_after_pre_lstat):
                        rc_sw, out_sw, err_sw = run_cli(
                            [str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file
                        )
                    self.assertEqual(rc_sw, 1, target_kind)
                    self.assertNotIn("待人工确认清理清单", out_sw, target_kind)
                    self.assertTrue(
                        ("符号链接" in err_sw)
                        or ("身份漂移" in err_sw)
                        or ("symbolic link" in err_sw.lower())
                        or (f"[Errno {errno.ELOOP}]" in err_sw),
                        f"{target_kind} unexpected stderr: {err_sw}",
                    )
                    self.assertEqual(capture_file_identity(keep_keep), keep_keep_id, target_kind)
                finally:
                    if target_path.exists() or os.path.islink(target_path):
                        target_path.unlink()
                    if moved_orig.exists():
                        moved_orig.unlink()

            # 5) Windows 内核句柄层：即使绕过 pre-lstat，GetFileInformationByHandle 返回 REPARSE_POINT 时必须立即 CloseHandle 并退出 1
            if os.name == "nt":
                lock_file.write_bytes(b"")
                real_get_info = mod._win32_kernel32.GetFileInformationByHandle
                real_close = mod._win32_kernel32.CloseHandle
                closed_handles: list[int] = []

                def fake_reparse_info(h: int, info_ptr: object) -> int:
                    ok = real_get_info(h, info_ptr)
                    if ok:
                        info_obj = ctypes.cast(info_ptr, ctypes.POINTER(mod._Win32ByHandleFileInfo)).contents
                        info_obj.dwFileAttributes |= mod._WIN32_FILE_ATTRIBUTE_REPARSE_POINT
                    return ok

                def track_close(h: int) -> int:
                    closed_handles.append(int(h))
                    return real_close(h)

                with mock.patch.object(mod._win32_kernel32, "GetFileInformationByHandle", side_effect=fake_reparse_info), \
                     mock.patch.object(mod._win32_kernel32, "CloseHandle", side_effect=track_close):
                    rc_rp, out_rp, err_rp = run_cli(
                        [str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file
                    )
                self.assertEqual(rc_rp, 1)
                self.assertNotIn("待人工确认清理清单", out_rp)
                self.assertIn("内核句柄拦截", err_rp)
                self.assertTrue(closed_handles)
                self.assertEqual(capture_file_identity(keep_keep), keep_keep_id)
                lock_file.unlink()

    def test_p1_2_single_c_pure_in_memory_and_mc_extract_dir_reverify_junction_replace_keep_txt(self) -> None:
        """P1-2：单 C 纯内存核验零新解压目录零持久锁文件；M+C 解压子目录换成联接/普通目录或放入 keep.txt 均拒列并报错。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_p12.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "解压目录复核", "", "", "A"]],
            )
            make_zip(inbox / "28964187_p12.zip", [("1_pic.jpg", b"IMG_DATA", None)])

            # 1) 先标记，清空 attachments 与 .lock，再跑单 C -> 纯内存核验，零新解压目录、零新锁文件
            self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 0)
            att_root = inbox / "attachments"
            shutil.rmtree(att_root)
            lock_path = mod.state_lock_path(state_file)
            if lock_path.exists():
                lock_path.unlink()

            rc_c, out_c, err_c = run_cli([str(csv_path), "--cleanup"], inbox, state_file)
            self.assertEqual(rc_c, 0, err_c)
            self.assertIn("待人工确认清理清单", out_c)
            self.assertNotIn("本次独占解压目录", out_c)
            self.assertFalse(att_root.exists())
            self.assertFalse(lock_path.exists())

            # 2) M+C 期间对本次创建的解压子目录做三种篡改：放 keep.txt / 换成新普通目录 / 换成指向父目录的真实目录联接
            for tamper_mode in ("keep_txt", "replace_dir", "replace_junction"):
                with self.subTest(tamper_mode=tamper_mode):
                    if state_file.exists():
                        state_file.unlink()
                    if att_root.exists():
                        shutil.rmtree(att_root)
                    real_write = mod._write_all_stdout
                    done = {"flag": False}
                    created_link_to_clean: list[Path] = []

                    def tamper_ext_dir(text: str) -> None:
                        real_write(text)
                        if done["flag"]:
                            return
                        done["flag"] = True
                        ext_dirs = [p for p in att_root.iterdir() if p.is_dir()]
                        self.assertEqual(len(ext_dirs), 1)
                        target_dir = ext_dirs[0]
                        if tamper_mode == "keep_txt":
                            (target_dir / "keep.txt").write_text("KEEP", encoding="utf-8")
                        elif tamper_mode == "replace_dir":
                            moved = Path(tmp) / f"moved_{tamper_mode}"
                            os.replace(target_dir, moved)
                            target_dir.mkdir()
                            shutil.copy2(moved / "1_pic.jpg", target_dir / "1_pic.jpg")
                        elif tamper_mode == "replace_junction":
                            moved = Path(tmp) / f"moved_{tamper_mode}"
                            os.replace(target_dir, moved)
                            ok_link = try_create_dir_link(target_dir, inbox)
                            if ok_link:
                                created_link_to_clean.append(target_dir)
                            else:
                                target_dir.mkdir()

                    try:
                        with mock.patch.object(mod, "_write_all_stdout", side_effect=tamper_ext_dir):
                            rc_t, out_t, err_t = run_cli(
                                [str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file
                            )
                        self.assertEqual(rc_t, 1, err_t)
                        self.assertNotIn("待人工确认清理清单", out_t)
                        self.assertIn("禁止列入清理清单", err_t)
                    finally:
                        for lnk in created_link_to_clean:
                            if os.path.exists(lnk) or os.path.islink(lnk):
                                try:
                                    os.rmdir(lnk)
                                except OSError:
                                    lnk.unlink(missing_ok=True)

    def test_p1_3_lossless_markdown_code_spans_distinguish_backtick_and_apostrophe_files(self) -> None:
        """P1-3：含反引号与单引号的同名系文件共存时，CommonMark 多反引号代码跨度逐字符无损还原原始路径。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inbox = root / "inbox"
            downloads = root / "downloads"
            inbox.mkdir()
            downloads.mkdir()
            state_file = inbox / ".processed_ids.json"

            csv_bt = write_csv(
                inbox / "28964187_a`b.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "反引号文件", "", "", "A"]],
            )
            csv_ap = write_csv(
                inbox / "28964187_a'b.csv",
                STANDARD_HEADERS,
                [["2", "", "2026-12-10 10:01", "纠错", "零跑 C10", "单引号文件", "", "", "B"]],
            )
            zip_bt = make_zip(inbox / "28964187_a`b.zip", [("1_bt.jpg", b"BT_IMG", None)])
            make_zip(inbox / "28964187_a'b.zip", [("2_ap.jpg", b"AP_IMG", None)])

            dl_csv_bt = downloads / csv_bt.name
            dl_csv_bt.write_bytes(csv_bt.read_bytes())
            dl_zip_bt = downloads / zip_bt.name
            dl_zip_bt.write_bytes(zip_bt.read_bytes())

            rc, out, err = run_cli(
                [
                    str(csv_bt),
                    "--attachments",
                    str(zip_bt),
                    "--mark-processed",
                    "--cleanup",
                    "--browser-downloads",
                    str(downloads),
                ],
                inbox,
                state_file,
            )
            self.assertEqual(rc, 0, err)
            checklist_sec = out.split("## 待人工确认清理清单", 1)[1]
            decoded_spans = decode_commonmark_code_spans(checklist_sec)
            self.assertIn(os.path.realpath(csv_bt), decoded_spans)
            self.assertIn(os.path.realpath(zip_bt), decoded_spans)
            self.assertIn(os.path.realpath(dl_csv_bt), decoded_spans)
            self.assertIn(os.path.realpath(dl_zip_bt), decoded_spans)
            self.assertNotIn(os.path.realpath(csv_ap), decoded_spans)

    def test_p1_4_mc_csv_replaced_after_state_commit_revokes_checklist_exit_1(self) -> None:
        """P1-4：M+C 状态提交后输出清单前替换 CSV -> 撤销清理清单、退出码 1 且 stderr 明确说明状态已写与漂移。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_p14.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "初版CSV", "", "", "A"]],
            )
            real_save = mod.save_processed_state

            def save_then_mutate_csv(state: dict[str, Any], sf: Path | None = None) -> None:
                real_save(state, sf)
                write_csv(
                    csv_path,
                    STANDARD_HEADERS,
                    [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "提交后被替换的新CSV", "", "", "A"]],
                )

            with mock.patch.object(mod, "save_processed_state", side_effect=save_then_mutate_csv):
                rc, out, err = run_cli([str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file)

            self.assertEqual(rc, 1)
            self.assertNotIn("待人工确认清理清单", out)
            self.assertIn("状态已写入", err)
            self.assertIn("漂移", err)
            self.assertIn("已取消清理清单", err)
            self.assertIn("28964187:1", mod.load_processed_state(state_file)["records"])

        # 场景 2：真实子进程在两次目标复核入口通过显式握手尝试抢锁 -> 写出最终清单前全程无法取锁，退出后方可取锁
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_p14_lock.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "连续持锁验证", "", "", "A"]],
            )
            make_zip(inbox / "28964187_p14_lock.zip", [("1_img.jpg", b"IMG_LOCK", None)])

            def probe_subprocess_lock(tag: str) -> subprocess.CompletedProcess[str]:
                ready_flag = Path(tmp) / f"probe_ready_{tag}.flag"
                probe_code = "\n".join([
                    "import sys",
                    "from pathlib import Path",
                    f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})",
                    "import import_survey_csv as m",
                    f"Path({str(ready_flag)!r}).write_text('started', encoding='utf-8')",
                    f"with m.StateFileLock(Path({str(state_file)!r}), timeout_seconds=0.12):",
                    "    print('ACQUIRED')",
                ])
                proc = subprocess.run(
                    [sys.executable, "-I", "-B", "-X", "utf8", "-c", probe_code],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=10,
                )
                self.assertTrue(ready_flag.exists(), tag)
                return proc

            probe_results: dict[str, list[subprocess.CompletedProcess[str]]] = {
                "first_read": [],
                "inputs": [],
                "checklist": [],
                "final_write": [],
            }
            real_load_state = mod.load_processed_state
            real_rev_inputs = mod._reverify_all_inputs_toctou
            real_rev_targets = mod._reverify_checklist_targets
            real_write_stdout = mod._write_all_stdout

            def wrap_load_state(*a: Any, **kw: Any) -> dict[str, Any]:
                if not probe_results["first_read"]:
                    probe_results["first_read"].append(probe_subprocess_lock("first_read"))
                return real_load_state(*a, **kw)

            def wrap_rev_inputs(*a: Any, **kw: Any) -> None:
                probe_results["inputs"].append(probe_subprocess_lock(f"in_{len(probe_results['inputs'])}"))
                return real_rev_inputs(*a, **kw)

            def wrap_rev_targets(*a: Any, **kw: Any) -> None:
                probe_results["checklist"].append(probe_subprocess_lock("checklist"))
                return real_rev_targets(*a, **kw)

            def wrap_write_stdout(text: str) -> None:
                if "待人工确认清理清单" in text:
                    probe_results["final_write"].append(probe_subprocess_lock("final_write"))
                return real_write_stdout(text)

            with mock.patch.object(mod, "load_processed_state", side_effect=wrap_load_state), \
                 mock.patch.object(mod, "_reverify_all_inputs_toctou", side_effect=wrap_rev_inputs), \
                 mock.patch.object(mod, "_reverify_checklist_targets", side_effect=wrap_rev_targets), \
                 mock.patch.object(mod, "_write_all_stdout", side_effect=wrap_write_stdout):
                rc_lk, out_lk, err_lk = run_cli([str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file)

            self.assertEqual(rc_lk, 0, err_lk)
            self.assertIn("待人工确认清理清单", out_lk)
            self.assertEqual(len(probe_results["first_read"]), 1)
            self.assertGreaterEqual(len(probe_results["inputs"]), 2)
            self.assertEqual(len(probe_results["checklist"]), 1)
            self.assertEqual(len(probe_results["final_write"]), 1)
            for group_name in ("first_read", "inputs", "checklist", "final_write"):
                for idx, p in enumerate(probe_results[group_name]):
                    self.assertNotEqual(
                        p.returncode, 0, f"{group_name} hook #{idx} unexpectedly acquired lock!"
                    )
                    self.assertNotIn("ACQUIRED", p.stdout)

            # 主进程已结束并释放锁 -> 子进程现在可立即成功取锁
            p_after = probe_subprocess_lock("after_exit")
            self.assertEqual(p_after.returncode, 0, p_after.stderr)
            self.assertIn("ACQUIRED", p_after.stdout)

        # 场景 3：无锁文件单 C 场景，在输出清单前状态被清空 records -> 立即阻断退出 2，不发清单且零新建锁文件
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            lock_file = mod.state_lock_path(state_file)
            csv_path = write_csv(
                inbox / "28964187_p14_c_only.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "无锁单C漂移", "", "", "A"]],
            )
            self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 0)
            if lock_file.exists():
                lock_file.unlink()
            self.assertFalse(lock_file.exists())

            real_rev_targets2 = mod._reverify_checklist_targets

            def clear_state_before_final_reread(*a: Any, **kw: Any) -> None:
                real_rev_targets2(*a, **kw)
                mod.save_processed_state({"schemaVersion": 2, "records": {}, "legacyIds": set()}, state_file)

            with mock.patch.object(mod, "_reverify_checklist_targets", side_effect=clear_state_before_final_reread):
                rc_c, out_c, err_c = run_cli([str(csv_path), "--cleanup"], inbox, state_file)
            self.assertEqual(rc_c, 2)
            self.assertNotIn("待人工确认清理清单", out_c)
            self.assertIn(mod.BLOCK_STATE_CONCURRENT_DRIFT, err_c)
            self.assertFalse(lock_file.exists())

    def test_p2_case_insensitive_zip_parent_dirs_mc_and_single_c_succeed(self) -> None:
        """P2：ZIP 同时包含 dir/1_a.jpg 与 DIR/1_b.jpg 时，M+C 与随后单 C 均正常退出 0 且输出清单。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_case.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "大小写目录测试", "", "", "A"]],
            )
            make_zip(
                inbox / "28964187_case.zip",
                [("dir/1_a.jpg", b"IMG_LOWER", None), ("DIR/1_b.jpg", b"IMG_UPPER", None)],
            )

            rc_mc, out_mc, err_mc = run_cli([str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file)
            self.assertEqual(rc_mc, 0, err_mc)
            self.assertIn("1_a.jpg", out_mc)
            self.assertIn("1_b.jpg", out_mc)
            self.assertIn("待人工确认清理清单", out_mc)
            self.assertIn("本次独占解压目录", out_mc)

            rc_c, out_c, err_c = run_cli([str(csv_path), "--cleanup"], inbox, state_file)
            self.assertEqual(rc_c, 0, err_c)
            self.assertIn("待人工确认清理清单", out_c)

    def test_p2_browser_downloads_io_or_invalid_dir_returns_exit_1(self) -> None:
        """P2：显式传入 --browser-downloads 若目录无效/为链接/扫描或读候选失败，返回退出码 1 而非悄悄返回 0。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inbox = root / "inbox"
            downloads = root / "downloads"
            inbox.mkdir()
            downloads.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_p2.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "下载目录报错", "", "", "A"]],
            )
            self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 0)

            # 1) 不存在的目录
            rc_missing, out_m, _ = run_cli(
                [str(csv_path), "--cleanup", "--browser-downloads", str(root / "no_such_dl")],
                inbox,
                state_file,
            )
            self.assertEqual(rc_missing, 1)
            self.assertNotIn("待人工确认清理清单", out_m)

            # 2) 遍历 --browser-downloads 遇 PermissionError
            real_scandir = os.scandir

            def deny_dl_scandir(path: object):
                if Path(str(path)) == downloads:
                    raise PermissionError("downloads denied")
                return real_scandir(path)

            with mock.patch("os.scandir", side_effect=deny_dl_scandir):
                rc_perm, out_p, _ = run_cli(
                    [str(csv_path), "--cleanup", "--browser-downloads", str(downloads)],
                    inbox,
                    state_file,
                )
            self.assertEqual(rc_perm, 1)
            self.assertNotIn("待人工确认清理清单", out_p)

            # 3) 读取 --browser-downloads 内同名候选文件遇 PermissionError
            dl_cand = downloads / csv_path.name
            dl_cand.write_bytes(csv_path.read_bytes())
            real_stream = mod._stream_file_sha256

            def deny_cand_read(p: Path):
                if p == dl_cand:
                    raise PermissionError("cand unreadable")
                return real_stream(p)

            with mock.patch.object(mod, "_stream_file_sha256", side_effect=deny_cand_read):
                rc_cread, out_cr, _ = run_cli(
                    [str(csv_path), "--cleanup", "--browser-downloads", str(downloads)],
                    inbox,
                    state_file,
                )
            self.assertEqual(rc_cread, 1)
            self.assertNotIn("待人工确认清理清单", out_cr)

    def test_attachment_add_remove_modify_and_missing_digest_all_block_skip(self) -> None:
        """恢复关键回归：附件新增、删除、修改（A->B）以及旧状态缺失 attachmentsSha256 全部阻断跳过与推进。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_att.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "附件变更检测", "", "", "群友A"]],
            )

            # 场景 1：最初无附件 -> 标记 -> 新增附件 ZIP -> 必须阻断跳过
            self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 0)
            zip_path = make_zip(inbox / "28964187_att.zip", [("1_pic.jpg", b"CONTENT_A", None)])
            res_add = mod.process_survey_csv(
                csv_path, self.cars, self.blacklist_ids, "28964187",
                mod.load_processed_state(state_file), [zip_path], inbox / "att1",
            )
            self.assertEqual(res_add["skippedProcessed"], [])
            self.assertIn("PROCESSED_FINGERPRINT_MISMATCH", res_add["submissions"][0]["errorCodes"])
            self.assertFalse(res_add["canAdvanceState"])
            self.assertEqual(run_cli([str(csv_path), "--cleanup"], inbox, state_file)[0], 2)

            # 重新建立“有附件 CONTENT_A”的已处理状态
            state_file.unlink()
            self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 0)

            # 场景 2：修改附件（CONTENT_A -> CONTENT_B）-> 必须阻断跳过
            make_zip(zip_path, [("1_pic.jpg", b"CONTENT_B", None)])
            res_mod = mod.process_survey_csv(
                csv_path, self.cars, self.blacklist_ids, "28964187",
                mod.load_processed_state(state_file), [zip_path], inbox / "att2",
            )
            self.assertEqual(res_mod["skippedProcessed"], [])
            self.assertIn("PROCESSED_FINGERPRINT_MISMATCH", res_mod["submissions"][0]["errorCodes"])
            self.assertEqual(run_cli([str(csv_path), "--cleanup"], inbox, state_file)[0], 2)

            # 场景 3：删除附件（移走 ZIP，从 1 张变 0 张）-> 必须阻断跳过
            zip_path.unlink()
            res_del = mod.process_survey_csv(
                csv_path, self.cars, self.blacklist_ids, "28964187",
                mod.load_processed_state(state_file), [], inbox / "att3",
            )
            self.assertEqual(res_del["skippedProcessed"], [])
            self.assertIn("PROCESSED_FINGERPRINT_MISMATCH", res_del["submissions"][0]["errorCodes"])
            self.assertEqual(run_cli([str(csv_path), "--cleanup"], inbox, state_file)[0], 2)

            # 场景 4：旧版 v2 状态缺失 attachmentsSha256 (null) -> 必须阻断跳过
            st_raw = json.loads(state_file.read_text(encoding="utf-8"))
            st_raw["records"]["28964187:1"]["attachmentsSha256"] = None
            state_file.write_text(json.dumps(st_raw), encoding="utf-8")
            res_missing = mod.process_survey_csv(
                csv_path, self.cars, self.blacklist_ids, "28964187",
                mod.load_processed_state(state_file), [], inbox / "att4",
            )
            self.assertEqual(res_missing["skippedProcessed"], [])
            self.assertIn("STATE_MISSING_ATTACHMENT_DIGEST", res_missing["submissions"][0]["errorCodes"])
            self.assertEqual(run_cli([str(csv_path), "--cleanup"], inbox, state_file)[0], 2)

    def test_in_lock_flush_state_drift_and_toctou_all_sources(self) -> None:
        """锁内复核：flush 期间状态回退为空、跳过行附件摘要漂移、ZIP 替换/消失、新增分卷、显式目录换图均阻断。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_d.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "记录1", "", "", "A"]],
            )
            zip_path = make_zip(inbox / "28964187_d.zip", [("1_a.jpg", b"IMG1", None)])
            self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 0)

            real_write = mod._write_all_stdout

            # 1) flush 期间状态被回退为空 -> --cleanup 返回 2 (STATE_CONCURRENT_DRIFT)
            flag = {"done": False}

            def revert_state(text: str) -> None:
                real_write(text)
                if not flag["done"]:
                    flag["done"] = True
                    mod.save_processed_state({"schemaVersion": 2, "records": {}, "legacyIds": set()}, state_file)

            with mock.patch.object(mod, "_write_all_stdout", side_effect=revert_state):
                rc_rev, _, err_rev = run_cli([str(csv_path), "--cleanup"], inbox, state_file)
            self.assertEqual(rc_rev, 2)
            self.assertIn(mod.BLOCK_STATE_CONCURRENT_DRIFT, err_rev)

            # 2) 混合新旧行（1 已标 + 2 新增），flush 期间篡改 1 的附件摘要 -> 既不写 2 也返回 2
            self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 0)
            write_csv(
                csv_path,
                STANDARD_HEADERS,
                [
                    ["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "记录1", "", "", "A"],
                    ["2", "", "2026-12-10 10:05", "纠错", "零跑 C10", "记录2", "", "", "B"],
                ],
            )
            flag["done"] = False

            def tamper_att(text: str) -> None:
                real_write(text)
                if not flag["done"]:
                    flag["done"] = True
                    st = mod.load_processed_state(state_file)
                    st["records"]["28964187:1"]["attachmentsSha256"] = "0" * 64
                    mod.save_processed_state(st, state_file)

            with mock.patch.object(mod, "_write_all_stdout", side_effect=tamper_att):
                rc_mix, _, err_mix = run_cli([str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file)
            self.assertEqual(rc_mix, 2)
            self.assertIn(mod.BLOCK_STATE_CONCURRENT_DRIFT, err_mix)
            self.assertNotIn("28964187:2", mod.load_processed_state(state_file)["records"])

            # 3) TOCTOU：ZIP 替换、ZIP 消失、新增分卷、显式目录换图均在写状态前阻断（exit 1）
            state_file.unlink()
            write_csv(
                csv_path,
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "初版", "", "", "A"]],
            )
            for mode in ("swap_zip", "vanish_zip", "add_vol"):
                make_zip(zip_path, [("1_a.jpg", b"A", None)])
                new_vol = inbox / "28964187_d_part2.zip"
                if new_vol.exists():
                    new_vol.unlink()
                flag["done"] = False

                def mutate_during_stdout(text: str, m: str = mode) -> None:
                    real_write(text)
                    if not flag["done"]:
                        flag["done"] = True
                        if m == "swap_zip":
                            make_zip(zip_path, [("1_a.jpg", b"SWAPPED", None)])
                        elif m == "vanish_zip":
                            zip_path.unlink()
                        elif m == "add_vol":
                            make_zip(new_vol, [("1_b.jpg", b"B", None)])

                with mock.patch.object(mod, "_write_all_stdout", side_effect=mutate_during_stdout):
                    rc_t, _, err_t = run_cli([str(csv_path), "--mark-processed"], inbox, state_file)
                self.assertEqual(rc_t, 1, mode)
                self.assertIn("TOCTOU", err_t, mode)
                self.assertFalse(state_file.exists(), mode)
                if new_vol.exists():
                    new_vol.unlink()

            # 显式目录换图 + 目录遍历 PermissionError
            att_dir = Path(tmp) / "exp_dir"
            att_dir.mkdir()
            (att_dir / "1_d.jpg").write_bytes(b"DIR_A")
            flag["done"] = False

            def swap_dir(text: str) -> None:
                real_write(text)
                if not flag["done"]:
                    flag["done"] = True
                    (att_dir / "1_d.jpg").write_bytes(b"DIR_B")

            with mock.patch.object(mod, "_write_all_stdout", side_effect=swap_dir):
                rc_d, _, err_d = run_cli(
                    [str(csv_path), "--attachments", str(att_dir), "--mark-processed"], inbox, state_file
                )
            self.assertEqual(rc_d, 1)
            self.assertIn("TOCTOU", err_d)
            self.assertFalse(state_file.exists())

            def walk_perm_err(top: object, followlinks: bool = False, onerror: object = None):
                if callable(onerror):
                    onerror(PermissionError("access denied"))
                return iter(())

            with mock.patch("os.walk", side_effect=walk_perm_err):
                with self.assertRaises(mod.AttachmentError):
                    mod.scan_explicit_directory_manifest(att_dir)

    def test_legacy_bare_ids_review_and_migration_without_deletion(self) -> None:
        """旧版裸编号：预览提示复核不跳过；单独 --cleanup 阻断退出 2；--mark-processed 迁移 v2 并保留全部文件。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            state_file.write_text(json.dumps(["101", "88"]), encoding="utf-8")

            csv1 = write_csv(
                inbox / "28964187_b1.csv",
                STANDARD_HEADERS,
                [["101", "", "2026-12-10 10:00", "纠错", "理想 L6", "旧号复核", "", "", "群友A"]],
            )
            zip1 = make_zip(inbox / "28964187_b1.zip", [("101_a.jpg", b"A", None)])

            rc_pre, out_pre, _ = run_cli([str(csv1)], inbox, state_file)
            self.assertEqual(rc_pre, 0)
            self.assertIn("旧版裸编号已处理状态", out_pre)

            rc_c_only, _, _ = run_cli([str(csv1), "--cleanup"], inbox, state_file)
            self.assertEqual(rc_c_only, 2)
            self.assertTrue(csv1.exists())
            self.assertTrue(zip1.exists())

            rc_mc, out_mc, err_mc = run_cli([str(csv1), "--mark-processed", "--cleanup"], inbox, state_file)
            self.assertEqual(rc_mc, 0, err_mc)
            self.assertIn("待人工确认清理清单", out_mc)
            self.assertTrue(csv1.exists())
            self.assertTrue(zip1.exists())
            saved = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertIn("28964187:101", saved["records"])
            self.assertIn("attachmentsSha256", saved["records"]["28964187:101"])
            self.assertEqual(saved["legacyIds"], ["88"])

    def test_real_subprocess_concurrent_lock_merge_and_conflict_blocking(self) -> None:
        """真实多进程并发：双进程并发写入不同编号正确合并；同号异内容并发写入冲突阻断退出 2；持锁超时退出 1。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inbox = root / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"

            csv1 = write_csv(
                inbox / "28964187_p1.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "子进程1", "", "", "A"]],
            )
            csv2 = write_csv(
                inbox / "28964187_p2.csv",
                STANDARD_HEADERS,
                [["2", "", "2026-12-10 10:01", "纠错", "零跑 C10", "子进程2", "", "", "B"]],
            )

            runner_code = (
                "import sys; from pathlib import Path; "
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
                "import import_survey_csv as mod; "
                "mod.INBOX_DIR = Path(sys.argv[1]); "
                "mod.PROCESSED_IDS_FILE = Path(sys.argv[2]); "
                "raise SystemExit(mod.main(sys.argv[3:]))"
            )

            # 1) 两子进程并发标记不同编号 -> 均退出 0 且合并保留全部 2 条记录
            p1 = subprocess.Popen(
                [sys.executable, "-I", "-B", "-X", "utf8", "-c", runner_code, str(inbox), str(state_file), str(csv1), "--mark-processed"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
            )
            p2 = subprocess.Popen(
                [sys.executable, "-I", "-B", "-X", "utf8", "-c", runner_code, str(inbox), str(state_file), str(csv2), "--mark-processed"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
            )
            _, err1 = p1.communicate(timeout=20)
            _, err2 = p2.communicate(timeout=20)
            self.assertEqual(p1.returncode, 0, err1)
            self.assertEqual(p2.returncode, 0, err2)
            merged = mod.load_processed_state(state_file)["records"]
            self.assertIn("28964187:1", merged)
            self.assertIn("28964187:2", merged)

            # 2) 两子进程对同一编号 99 写入不同内容（显式握手文件同步竞争时点，绝不依赖盲目 sleep）-> 必为一成一败(exit 2)
            csv_c1 = write_csv(
                inbox / "28964187_c1.csv",
                STANDARD_HEADERS,
                [["99", "", "2026-12-10 10:05", "纠错", "理想 L6", "冲突版本1", "", "", "A"]],
            )
            csv_c2 = write_csv(
                inbox / "28964187_c2.csv",
                STANDARD_HEADERS,
                [["99", "", "2026-12-10 10:06", "纠错", "理想 L6", "冲突版本2", "", "", "B"]],
            )
            ready1 = root / "ready1.flag"
            ready2 = root / "ready2.flag"
            handshake_runner = "\n".join(
                [
                    "import sys",
                    "from pathlib import Path",
                    f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})",
                    "import import_survey_csv as mod",
                    "mod.INBOX_DIR = Path(sys.argv[1])",
                    "mod.PROCESSED_IDS_FILE = Path(sys.argv[2])",
                    "ready_file = Path(sys.argv[3])",
                    "real_lock = mod.StateFileLock",
                    "class HandshakeLock(real_lock):",
                    "    def __enter__(self):",
                    "        ready_file.write_text('ready', encoding='utf-8')",
                    "        return super().__enter__()",
                    "mod.StateFileLock = HandshakeLock",
                    "raise SystemExit(mod.main(sys.argv[4:]))",
                ]
            )
            with mod.StateFileLock(state_file, timeout_seconds=5.0):
                pc1 = subprocess.Popen(
                    [sys.executable, "-I", "-B", "-X", "utf8", "-c", handshake_runner, str(inbox), str(state_file), str(ready1), str(csv_c1), "--mark-processed"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                )
                pc2 = subprocess.Popen(
                    [sys.executable, "-I", "-B", "-X", "utf8", "-c", handshake_runner, str(inbox), str(state_file), str(ready2), str(csv_c2), "--mark-processed"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                )
                deadline = time.monotonic() + 15.0
                while not (ready1.exists() and ready2.exists()):
                    if pc1.poll() is not None or pc2.poll() is not None:
                        _, e1 = pc1.communicate(timeout=5)
                        _, e2 = pc2.communicate(timeout=5)
                        raise AssertionError(f"child exited before barrier: rc={(pc1.returncode, pc2.returncode)}, err={(e1, e2)}")
                    if time.monotonic() >= deadline:
                        raise AssertionError("timed out waiting for child subprocesses to reach lock barrier")
                    time.sleep(0.01)
            _, cerr1 = pc1.communicate(timeout=20)
            _, cerr2 = pc2.communicate(timeout=20)
            self.assertEqual(sorted([pc1.returncode, pc2.returncode]), [0, 2], (cerr1, cerr2))
            self.assertIn("28964187:99", mod.load_processed_state(state_file)["records"])

            # 3) 锁被持续占用超时 -> 退出 1
            real_lock_cls = mod.StateFileLock
            with real_lock_cls(state_file, timeout_seconds=1.0):
                with mock.patch.object(
                    mod,
                    "StateFileLock",
                    lambda sf, timeout_seconds=10.0, **kw: real_lock_cls(sf, timeout_seconds=0.1, **kw),
                ):
                    rc_lock, _, err_lock = run_cli([str(csv1), "--cleanup"], inbox, state_file)
            self.assertEqual(rc_lock, 1)
            self.assertIn("互斥锁超时", err_lock)

    def test_p1_4_deterministic_interleaving_a_rename_before_close_blocks_b_no_winerror_32(self) -> None:
        """P1-4 确定性双进程交错 1：A(M+C) FileRenameInfo 成功后、CloseHandle 前放行 B(M) -> B 阻塞等锁不报 WinError 32，双方均退出 0 且保留 88/1/2 双摘要。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inbox = root / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            state_file.write_text(json.dumps(["88"]), encoding="utf-8")
            csv_a = write_csv(
                inbox / "28964187_a.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "交错方向1-A", "", "", "群友A"]],
            )
            csv_b = write_csv(
                inbox / "28964187_b.csv",
                STANDARD_HEADERS,
                [["2", "", "2026-12-10 10:01", "纠错", "零跑 C10", "交错方向1-B", "", "", "群友B"]],
            )

            a_renamed_flag = root / "a_renamed.flag"
            release_a_flag = root / "release_a.flag"
            b_wait_lock_flag = root / "b_wait_lock.flag"

            runner_a = "\n".join([
                "import os, sys, time",
                "from pathlib import Path",
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})",
                "import import_survey_csv as mod",
                "mod.INBOX_DIR = Path(sys.argv[1])",
                "mod.PROCESSED_IDS_FILE = Path(sys.argv[2])",
                "renamed_flag = Path(sys.argv[3])",
                "release_flag = Path(sys.argv[4])",
                "if os.name == 'nt':",
                "    real_set_info = mod._win32_kernel32.SetFileInformationByHandle",
                "    def pause_after_rename(h, info_cls, buf, sz):",
                "        ok = real_set_info(h, info_cls, buf, sz)",
                "        if ok and info_cls == mod._WIN32_FILE_RENAME_INFO_CLASS:",
                "            renamed_flag.write_text('renamed', encoding='utf-8')",
                "            dl = time.monotonic() + 8.0",
                "            while not release_flag.exists() and time.monotonic() < dl:",
                "                time.sleep(0.01)",
                "        return ok",
                "    mod._win32_kernel32.SetFileInformationByHandle = pause_after_rename",
                "else:",
                "    real_save = mod.save_processed_state",
                "    def pause_after_save(st, sf=None):",
                "        real_save(st, sf)",
                "        renamed_flag.write_text('renamed', encoding='utf-8')",
                "        dl = time.monotonic() + 8.0",
                "        while not release_flag.exists() and time.monotonic() < dl:",
                "            time.sleep(0.01)",
                "    mod.save_processed_state = pause_after_save",
                "raise SystemExit(mod.main(sys.argv[5:]))",
            ])
            runner_b = "\n".join([
                "import sys",
                "from pathlib import Path",
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})",
                "import import_survey_csv as mod",
                "mod.INBOX_DIR = Path(sys.argv[1])",
                "mod.PROCESSED_IDS_FILE = Path(sys.argv[2])",
                "wait_flag = Path(sys.argv[3])",
                "real_lock = mod.StateFileLock",
                "class NotifyLock(real_lock):",
                "    def __enter__(self):",
                "        wait_flag.write_text('waiting', encoding='utf-8')",
                "        return super().__enter__()",
                "mod.StateFileLock = NotifyLock",
                "raise SystemExit(mod.main(sys.argv[4:]))",
            ])

            pa = subprocess.Popen(
                [
                    sys.executable, "-I", "-B", "-X", "utf8", "-c", runner_a,
                    str(inbox), str(state_file), str(a_renamed_flag), str(release_a_flag),
                    str(csv_a), "--mark-processed", "--cleanup",
                ],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            )
            pb: subprocess.Popen[str] | None = None
            try:
                dl = time.monotonic() + 10.0
                while not a_renamed_flag.exists():
                    if pa.poll() is not None or time.monotonic() >= dl:
                        break
                    time.sleep(0.01)
                self.assertTrue(a_renamed_flag.exists(), "Process A did not reach post-FileRenameInfo pause")
                self.assertIsNone(pa.poll())

                pb = subprocess.Popen(
                    [
                        sys.executable, "-I", "-B", "-X", "utf8", "-c", runner_b,
                        str(inbox), str(state_file), str(b_wait_lock_flag),
                        str(csv_b), "--mark-processed",
                    ],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                )
                dl2 = time.monotonic() + 10.0
                while not b_wait_lock_flag.exists():
                    if pb.poll() is not None or time.monotonic() >= dl2:
                        break
                    time.sleep(0.01)
                self.assertTrue(b_wait_lock_flag.exists(), "Process B did not reach lock wait")
                time.sleep(0.2)
                self.assertIsNone(pb.poll(), "Process B exited early instead of blocking on StateFileLock!")
            finally:
                release_a_flag.write_text("go", encoding="utf-8")

            out_a, err_a = pa.communicate(timeout=15)
            assert pb is not None
            out_b, err_b = pb.communicate(timeout=15)
            self.assertEqual(pa.returncode, 0, f"A failed: {err_a}")
            self.assertEqual(pb.returncode, 0, f"B failed: {err_b}")
            self.assertIn("待人工确认清理清单", out_a)
            self.assertNotIn("WinError 32", err_b)
            self.assertNotIn("WinError 32", out_b)

            final_state = mod.load_processed_state(state_file)
            self.assertEqual(final_state["legacyIds"], {"88"})
            for k in ("28964187:1", "28964187:2"):
                self.assertIn(k, final_state["records"])
                self.assertTrue(mod._is_sha256_hex(final_state["records"][k]["contentSha256"]))
                self.assertTrue(mod._is_sha256_hex(final_state["records"][k]["attachmentsSha256"]))

    def test_p1_4_deterministic_interleaving_b_first_open_state_blocks_a_no_winerror_5(self) -> None:
        """P1-4 确定性双进程交错 2：B(M) 持锁首次打开状态文件后放行 A(M+C) -> A 阻塞等锁不报 WinError 5，双方均退出 0 且保留 88/1/2 双摘要。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inbox = root / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            state_file.write_text(json.dumps(["88"]), encoding="utf-8")
            csv_a = write_csv(
                inbox / "28964187_a.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "交错方向2-A", "", "", "群友A"]],
            )
            csv_b = write_csv(
                inbox / "28964187_b.csv",
                STANDARD_HEADERS,
                [["2", "", "2026-12-10 10:01", "纠错", "零跑 C10", "交错方向2-B", "", "", "群友B"]],
            )

            b_opened_flag = root / "b_opened_state.flag"
            release_b_flag = root / "release_b.flag"
            a_wait_lock_flag = root / "a_wait_lock.flag"

            runner_b = "\n".join([
                "import os, sys, time",
                "from pathlib import Path",
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})",
                "import import_survey_csv as mod",
                "mod.INBOX_DIR = Path(sys.argv[1])",
                "mod.PROCESSED_IDS_FILE = Path(sys.argv[2])",
                "opened_flag = Path(sys.argv[3])",
                "release_flag = Path(sys.argv[4])",
                "real_open_nonlink = mod._open_regular_nonlink_fd",
                "paused = {'done': False}",
                "def pause_on_first_state_open(path, **kw):",
                "    fd = real_open_nonlink(path, **kw)",
                "    if fd is not None and not kw.get('write_mode') and not paused['done']:",
                "        paused['done'] = True",
                "        opened_flag.write_text('opened', encoding='utf-8')",
                "        dl = time.monotonic() + 8.0",
                "        while not release_flag.exists() and time.monotonic() < dl:",
                "            time.sleep(0.01)",
                "    return fd",
                "mod._open_regular_nonlink_fd = pause_on_first_state_open",
                "raise SystemExit(mod.main(sys.argv[5:]))",
            ])
            runner_a = "\n".join([
                "import sys",
                "from pathlib import Path",
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})",
                "import import_survey_csv as mod",
                "mod.INBOX_DIR = Path(sys.argv[1])",
                "mod.PROCESSED_IDS_FILE = Path(sys.argv[2])",
                "wait_flag = Path(sys.argv[3])",
                "real_lock = mod.StateFileLock",
                "class NotifyLock(real_lock):",
                "    def __enter__(self):",
                "        wait_flag.write_text('waiting', encoding='utf-8')",
                "        return super().__enter__()",
                "mod.StateFileLock = NotifyLock",
                "raise SystemExit(mod.main(sys.argv[4:]))",
            ])

            pb = subprocess.Popen(
                [
                    sys.executable, "-I", "-B", "-X", "utf8", "-c", runner_b,
                    str(inbox), str(state_file), str(b_opened_flag), str(release_b_flag),
                    str(csv_b), "--mark-processed",
                ],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            )
            pa: subprocess.Popen[str] | None = None
            try:
                dl = time.monotonic() + 10.0
                while not b_opened_flag.exists():
                    if pb.poll() is not None or time.monotonic() >= dl:
                        break
                    time.sleep(0.01)
                self.assertTrue(b_opened_flag.exists(), "Process B did not open state file under lock")
                self.assertIsNone(pb.poll())

                pa = subprocess.Popen(
                    [
                        sys.executable, "-I", "-B", "-X", "utf8", "-c", runner_a,
                        str(inbox), str(state_file), str(a_wait_lock_flag),
                        str(csv_a), "--mark-processed", "--cleanup",
                    ],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                )
                dl2 = time.monotonic() + 10.0
                while not a_wait_lock_flag.exists():
                    if pa.poll() is not None or time.monotonic() >= dl2:
                        break
                    time.sleep(0.01)
                self.assertTrue(a_wait_lock_flag.exists(), "Process A did not reach lock wait")
                time.sleep(0.2)
                self.assertIsNone(pa.poll(), "Process A exited early instead of blocking on StateFileLock!")
            finally:
                release_b_flag.write_text("go", encoding="utf-8")

            out_b, err_b = pb.communicate(timeout=15)
            assert pa is not None
            out_a, err_a = pa.communicate(timeout=15)
            self.assertEqual(pb.returncode, 0, f"B failed: {err_b}")
            self.assertEqual(pa.returncode, 0, f"A failed: {err_a}")
            self.assertIn("待人工确认清理清单", out_a)
            self.assertNotIn("WinError 5", err_a)
            self.assertNotIn("WinError 5", out_a)

            final_state = mod.load_processed_state(state_file)
            self.assertEqual(final_state["legacyIds"], {"88"})
            for k in ("28964187:1", "28964187:2"):
                self.assertIn(k, final_state["records"])
                self.assertTrue(mod._is_sha256_hex(final_state["records"][k]["contentSha256"]))
                self.assertTrue(mod._is_sha256_hex(final_state["records"][k]["attachmentsSha256"]))

    def test_corrupt_state_duplicate_json_keys_and_invalid_survey_id_preserve_state_byte_for_byte(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_ok.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "正常", "", "", "A"]],
            )
            for bad_raw in (
                '{"schemaVersion": 2, "records": {}, "records": {}}',
                "{not valid json",
            ):
                state_file.write_bytes(bad_raw.encode("utf-8"))
                self.assertEqual(run_cli([str(csv_path), "--mark-processed"], inbox, state_file)[0], 1)
                self.assertEqual(state_file.read_bytes(), bad_raw.encode("utf-8"))

            valid_bytes = b'{"schemaVersion": 2, "records": {}}\n'
            state_file.write_bytes(valid_bytes)
            for bad_sid in ("", "   ", "28964187:1", "abc", "28964187/1"):
                self.assertEqual(run_cli([str(csv_path), "--survey-id", bad_sid], inbox, state_file)[0], 1)
                self.assertEqual(state_file.read_bytes(), valid_bytes)


class AttachmentSecurityAndGlobalConflictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cars = mod.load_catalog_cars()
        cls.blacklist_ids = mod.load_blacklist_car_ids()

    def test_p1_7_zip_stored_dir_entry_nonzero_compress_size_blocked(self) -> None:
        """P1-7：ZIP_STORED 目录条目 file_size=0 但 compress_size>0 + 正常图片，必须拦截阻断不写状态不出清单。"""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_p17.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "STORED目录隐藏负载", "", "", "A"]],
            )
            bad_stored_zip = make_stored_dir_mismatch_zip(
                inbox / "28964187_p17.zip",
                "sub/",
                b"HIDDEN13BYTES",
                [("1_ok.jpg", b"OK_IMG")],
            )
            att = mod.extract_or_scan_attachments([bad_stored_zip], inbox / "ext_p17")
            self.assertTrue(
                any("声明体积" in m and "存储体积" in m for m in att["securityIssues"]),
                att["securityIssues"],
            )
            rc, out, err = run_cli([str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file)
            self.assertEqual(rc, 2)
            self.assertIn(mod.BLOCK_ATT_SECURITY_ISSUE, err)
            self.assertNotIn("待人工确认清理清单", out)
            self.assertFalse(state_file.exists())

    def test_real_streaming_decompression_bomb_and_spoofed_dir_payload(self) -> None:
        """真实构造头声明 file_size < 阈值但实际解压超限的流式炸弹，准确命中流式解压超限拦截（非预检）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bomb_zip = make_spoofed_size_zip(
                tmp_path / "28964187_bomb.zip",
                "1_bomb.jpg",
                b"A" * 2048,
                declared_size=10,
            )
            ext_dir = tmp_path / "ext_bomb"
            att = mod.extract_or_scan_attachments(
                [bomb_zip], ext_dir, max_zip_single_file_bytes=512, max_zip_total_bytes=1024
            )
            self.assertEqual(att["files"], [])
            self.assertTrue(any("实际流式解压字节数超过安全上限" in m for m in att["securityIssues"]), att["securityIssues"])
            self.assertFalse(any("单文件声明体积超过上限" in m for m in att["securityIssues"]))
            # 未落盘任何半成品解压文件
            self.assertFalse(ext_dir.exists())

            # 同样检测 file_size 伪装为 0 但实际携带隐藏 deflate 负载的目录条目
            dir_bomb = make_spoofed_size_zip(
                tmp_path / "28964187_dirbomb.zip",
                "sub/",
                b"HIDDEN13BYTES",
                declared_size=0,
            )
            att_dir = mod.extract_or_scan_attachments([dir_bomb], tmp_path / "ext_dirbomb")
            self.assertEqual(att_dir["files"], [])
            self.assertTrue(any("隐藏数据负载" in m for m in att_dir["securityIssues"]), att_dir["securityIssues"])

    def test_same_basename_zips_in_different_dirs_conflict_by_source_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            d1, d2 = tmp_path / "dir1", tmp_path / "dir2"
            d1.mkdir()
            d2.mkdir()
            z1 = make_zip(d1 / "28964187_same.zip", [("1_a.jpg", b"FROM_D1", None)])
            z2 = make_zip(d2 / "28964187_same.zip", [("1_b.jpg", b"FROM_D2", None)])

            att = mod.extract_or_scan_attachments([z1, z2], tmp_path / "ext")
            clean_by_rid, conflicts, unclaimed = mod._analyze_global_attachments(att["files"])
            self.assertEqual(clean_by_rid, {})
            self.assertIn("1", conflicts)
            self.assertEqual(len(unclaimed), 2)
            self.assertEqual({u["sourceId"] for u in unclaimed}, {att["files"][0]["sourceId"], att["files"][1]["sourceId"]})
            self.assertTrue(all(u["reasonCode"] == "ATT_RID_CONFLICT" for u in unclaimed))

    def test_zip_dir_payload_windows_illegal_reserved_nul_zip_slip_and_explicit_dir_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"
            csv_path = write_csv(
                inbox / "28964187_badzip.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "安全测试", "", "", "A"]],
            )
            bad_zip = make_zip(
                inbox / "28964187_badzip.zip",
                [
                    ("sub/", b"HIDDEN13BYTES", None),
                    ("1_?.jpg", b"QMARK", None),
                    ("../escape.jpg", b"BAD", None),
                    ("CONIN$.txt", b"BAD", None),
                    ("COM\u00b9.txt", b"BAD", None),
                    ("LPT\u00b2.jpg", b"BAD", None),
                    ("NUL.png", b"BAD", None),
                    ("101_link.jpg", b"/etc/passwd", stat.S_IFLNK | 0o777),
                    ("1_safe.jpg", b"SAFE", None),
                ],
            )
            att = mod.extract_or_scan_attachments([bad_zip], inbox / "ext")
            self.assertEqual([f["origBasename"] for f in att["files"]], ["1_safe.jpg"])
            self.assertEqual(len(att["securityIssues"]), 8)
            joined = "\n".join(att["securityIssues"])
            self.assertIn("隐藏数据负载", joined)
            self.assertIn("Windows 非法字符", joined)
            self.assertIn("Zip Slip", joined)
            self.assertIn("保留设备名", joined)
            self.assertIn("符号链接", joined)

            nul_zi = zipfile.ZipInfo("1_a.jpg")
            nul_zi.orig_filename = "1_a.jpg\x00.txt"
            self.assertIsNone(mod._validate_zip_member_path(nul_zi)[0])

            rc, _, err = run_cli([str(csv_path), "--mark-processed", "--cleanup"], inbox, state_file)
            self.assertEqual(rc, 2)
            self.assertIn(mod.BLOCK_ATT_SECURITY_ISSUE, err)
            self.assertTrue(bad_zip.exists())
            self.assertFalse(state_file.exists())

            # 归档体积超限与声明总字节超限
            two_zip = make_zip(
                inbox / "28964187_two.zip",
                [("101_p1.jpg", b"A" * 600, None), ("101_p2.jpg", b"B" * 600, None)],
            )
            att_two = mod.extract_or_scan_attachments(
                [two_zip], inbox / "ext_two", max_zip_total_bytes=1024, max_zip_single_file_bytes=4096
            )
            self.assertEqual(len(att_two["files"]), 1)
            self.assertTrue(any("解压总字节数超过安全上限" in m for m in att_two["securityIssues"]))

            att_arch = mod.extract_or_scan_attachments([two_zip], inbox / "ext_arch", max_zip_archive_bytes=10)
            self.assertEqual(att_arch["files"], [])
            self.assertTrue(any("文件体积超过安全上限" in m for m in att_arch["securityIssues"]))

            # 显式目录符号链接 / 真实目录联接（mklink /J 或 os.symlink，不支持时回退 mock）拦截
            exp_dir = Path(tmp) / "exp_att"
            exp_dir.mkdir()
            (exp_dir / "1_ok.jpg").write_bytes(b"OK")
            outside_dir = Path(tmp) / "outside_target"
            outside_dir.mkdir()
            (outside_dir / "1_secret.jpg").write_bytes(b"SECRET")

            real_root_link = Path(tmp) / "exp_root_link"
            real_sub_link = exp_dir / "link_sub"
            created_links: list[Path] = []
            try:
                if try_create_dir_link(real_root_link, exp_dir):
                    created_links.append(real_root_link)
                    with self.assertRaises(mod.AttachmentError):
                        mod.resolve_attachments_sources(csv_path, real_root_link, "28964187")
                else:
                    with mock.patch.object(mod, "_is_reparse_or_symlink", side_effect=lambda p: p == exp_dir):
                        with self.assertRaises(mod.AttachmentError):
                            mod.resolve_attachments_sources(csv_path, exp_dir, "28964187")

                if try_create_dir_link(real_sub_link, outside_dir):
                    created_links.append(real_sub_link)
                    members, sec = mod.scan_explicit_directory_manifest(exp_dir)
                    self.assertEqual([m[0] for m in members], ["1_ok.jpg"])
                    self.assertEqual(len(sec), 1)
                else:
                    real_sub_link.mkdir()
                    with mock.patch.object(mod, "_is_reparse_or_symlink", side_effect=lambda p: p == real_sub_link):
                        members, sec = mod.scan_explicit_directory_manifest(exp_dir)
                    self.assertEqual([m[0] for m in members], ["1_ok.jpg"])
                    self.assertEqual(len(sec), 1)
            finally:
                for lnk in created_links:
                    try:
                        os.rmdir(lnk)
                    except OSError:
                        lnk.unlink(missing_ok=True)

    def test_global_case_collision_and_unclaimed_evidence_markdown_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_path = write_csv(
                tmp_path / "28964187_g.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "冲突测试", "", "", "A"]],
            )
            zip_a = make_zip(
                tmp_path / "28964187_g_part1.zip",
                [("a/1_x.jpg", b"A_LOWER", None), ("a/1_X.jpg", b"A_UPPER", None)],
            )
            zip_b = make_zip(tmp_path / "28964187_g_part2.zip", [("1_y.jpg", b"B_Y", None)])
            res1 = mod.process_survey_csv(
                csv_path, self.cars, self.blacklist_ids, "28964187",
                {"schemaVersion": 2, "records": {}, "legacyIds": set()}, [zip_a, zip_b], tmp_path / "ext1",
            )
            self.assertEqual(res1["submissions"][0]["localFiles"], [])
            self.assertEqual(len(res1["unclaimedEvidence"]), 3)

            evil_member = "orphan_`![evil](evil.png)`.jpg"
            z_md = make_zip(tmp_path / "28964187_u.zip", [(evil_member, b"IMG", None)])
            res_md = mod.process_survey_csv(
                csv_path, self.cars, self.blacklist_ids, "28964187",
                {"schemaVersion": 2, "records": {}, "legacyIds": set()}, [z_md], tmp_path / "ext_md",
            )
            md = mod.render_markdown_report(res_md, self.cars)
            unclaimed_sec = md.split("## 待认领证据", 1)[1]
            # P1-3：使用 CommonMark 无损双反引号代码跨度，既不破坏跨度触发图片渲染，又无损保留原始文件名
            self.assertIn(f"``{evil_member}``", unclaimed_sec)
            self.assertIn(evil_member, decode_commonmark_code_spans(unclaimed_sec))


class CsvRobustnessExitCodesAndInvariantsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cars = mod.load_catalog_cars()
        cls.blacklist_ids = mod.load_blacklist_car_ids()

    def test_csv_encodings_multiline_quotes_bad_quotes_headers_and_blank_lines(self) -> None:
        """UTF-8 BOM、GB18030、非法字节、合法多行引号、未闭引号、闭引号后非法字符、物理空行、空表头、重复表头。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # 1) UTF-8 BOM + 合法多行引号
            bom_csv = write_csv(
                tmp_path / "28964187_bom.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "第一行说明\n第二行补充", "", "", "群友A"]],
                encoding="utf-8-sig",
            )
            recs_bom, meta_bom = mod.read_csv_records(bom_csv)
            self.assertEqual(meta_bom["encoding"], "utf-8-sig")
            self.assertEqual(len(recs_bom), 1)
            self.assertIn("第二行补充", recs_bom[0]["row"][mod.COL_CONTENT])

            # 2) GB18030
            gb_csv = write_csv(
                tmp_path / "28964187_gb.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "中文编码测试", "", "", "群友A"]],
                encoding="gb18030",
            )
            recs_gb, meta_gb = mod.read_csv_records(gb_csv)
            self.assertEqual(meta_gb["encoding"], "gb18030")
            self.assertEqual(recs_gb[0]["row"][mod.COL_CONTENT], "中文编码测试")

            # 3) 非法字节
            bad_bytes_csv = tmp_path / "28964187_badbytes.csv"
            bad_bytes_csv.write_bytes(b"\xff\xfe\x80\x81\x82")
            with self.assertRaises(mod.CsvParseError):
                mod.read_csv_records(bad_bytes_csv)

            # 4) 未闭引号
            unclosed = tmp_path / "28964187_unclosed.csv"
            unclosed.write_text(
                '编号,2.品牌、车型及具体年款配置,3.核心资料或纠错说明\r\n1,理想 L6,"first\r\n2,零跑 C10,second\r\n',
                encoding="utf-8-sig",
            )
            with self.assertRaises(mod.CsvParseError):
                mod.read_csv_records(unclosed)

            # 5) 闭引号后非法字符
            bad_after_quote = tmp_path / "28964187_afterquote.csv"
            bad_after_quote.write_text(
                '编号,2.品牌、车型及具体年款配置,3.核心资料或纠错说明\r\n1,理想 L6,"abc"extra\r\n',
                encoding="utf-8-sig",
            )
            with self.assertRaises(mod.CsvParseError):
                mod.read_csv_records(bad_after_quote)

            # 6) 空表头 & 重复表头
            empty_hdr = tmp_path / "28964187_ehdr.csv"
            empty_hdr.write_text("编号, ,2.品牌、车型及具体年款配置,3.核心资料或纠错说明\r\n1,x,理想 L6,说明\r\n", encoding="utf-8-sig")
            with self.assertRaises(mod.CsvParseError):
                mod.read_csv_records(empty_hdr)

            dup_hdr = tmp_path / "28964187_dhdr.csv"
            dup_hdr.write_text("编号,2.品牌、车型及具体年款配置,3.核心资料或纠错说明,编号\r\n1,理想 L6,说明,1\r\n", encoding="utf-8-sig")
            with self.assertRaises(mod.CsvParseError):
                mod.read_csv_records(dup_hdr)

            # 7) 物理空行 \r\n\r\n 隔离为 CSV_BLANK_ROW
            phys_blank = tmp_path / "28964187_phys.csv"
            phys_blank.write_bytes(
                ("编号,2.品牌、车型及具体年款配置,3.核心资料或纠错说明\r\n1,理想 L6,正常行\r\n\r\n2,零跑 C10,后一行\r\n").encode("utf-8-sig")
            )
            recs_pb, _ = mod.read_csv_records(phys_blank)
            self.assertEqual(len(recs_pb), 3)
            self.assertTrue(recs_pb[1]["blankRow"])
            self.assertEqual(recs_pb[1]["errorCodes"], ["CSV_BLANK_ROW"])

    def test_malformed_coexistence_pseudo_att_col_stdout_short_write_none_and_lock_oserror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            state_file = inbox / ".processed_ids.json"

            # 1) 正常行与同号错列行并存 -> 不挂图、不跳过、零 PII 泄露
            clean_csv = write_csv(
                inbox / "28964187_m.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "正常记录", "", "", "群友A"]],
            )
            zip_path = make_zip(inbox / "28964187_m.zip", [("1_pic.jpg", b"IMG1", None)])
            self.assertEqual(run_cli([str(clean_csv), "--mark-processed"], inbox, state_file)[0], 0)

            clean_csv.write_bytes(
                (
                    ",".join(STANDARD_HEADERS + ["答题IP"])
                    + "\r\n"
                    + "1,,2026-12-10 10:00,纠错,理想 L6,正常记录,,,群友A,198.51.100.1\r\n"
                    + "1,extra,2026-12-10 10:05,纠错,198.51.100.2,错列内容,,,群友B,198.51.100.3,overflow\r\n"
                ).encode("utf-8-sig")
            )
            res = mod.process_survey_csv(
                clean_csv, self.cars, self.blacklist_ids, "28964187",
                mod.load_processed_state(state_file), [zip_path], inbox / "att",
            )
            self.assertEqual(res["skippedProcessed"], [])
            self.assertEqual(len(res["submissions"]), 2)
            self.assertTrue(all(s["localFiles"] == [] for s in res["submissions"]))
            self.assertEqual(res["unclaimedEvidence"][0]["reasonCode"], "ATT_BATCH_HAS_MALFORMED_ROW")

            rc_m, out_m, err_m = run_cli([str(clean_csv)], inbox, state_file)
            self.assertEqual(rc_m, 2)
            for pii in ("198.51.100.1", "198.51.100.2", "198.51.100.3", "overflow"):
                self.assertNotIn(pii, out_m)
                self.assertNotIn(pii, err_m)

            # 2) 伪附件列零泄露 + Markdown 注入转义
            clean_inbox = Path(tmp) / "clean_inbox"
            clean_inbox.mkdir()
            clean_state = clean_inbox / ".processed_ids.json"
            headers = STANDARD_HEADERS + ["4.上传截图_内部追踪码", "答题IP"]
            csv_md = write_csv(
                clean_inbox / "28964187_md.csv",
                headers,
                [[
                    "1", "", "2026-12-10 10:00", "纠错", "理想 L6\n# 伪标题",
                    "![evil](https://evil.invalid/x.png)", "https://example.invalid/a;a=1",
                    "https://example.invalid/ref;p=1", "群友A", "PRIVATE_TOKEN", "203.0.113.55",
                ]],
            )
            rc_md, out_md, err_md = run_cli([str(csv_md)], clean_inbox, clean_state)
            self.assertEqual(rc_md, 0, err_md)
            self.assertNotIn("PRIVATE_TOKEN", out_md)
            self.assertNotIn("203.0.113.55", out_md)
            self.assertNotIn("203.0.113.55", err_md)
            self.assertNotIn("![evil](", out_md)
            self.assertIn("https://example.invalid/a;a=1", out_md)

            # 3) stdout write()->None / 短写 / 锁 OSError 均阻断写入状态并退出 1
            state_file2 = clean_inbox / ".processed_ids_2.json"
            ok_csv = write_csv(
                clean_inbox / "28964187_ok.csv",
                STANDARD_HEADERS,
                [["1", "", "2026-12-10 10:00", "纠错", "理想 L6", "正常", "", "", "A"]],
            )

            class NoneWriteStdout(io.StringIO):
                def write(self, s: str) -> None:  # type: ignore[override]
                    return None

            class ShortWriteStdout(io.StringIO):
                def write(self, s: str) -> int:
                    return max(1, len(s) - 5)

            for bad_stdout in (NoneWriteStdout(), ShortWriteStdout()):
                rc_s, _, err_s = run_cli(
                    [str(ok_csv), "--mark-processed", "--cleanup"],
                    clean_inbox,
                    state_file2,
                    stdout_obj=bad_stdout,
                )
                self.assertEqual(rc_s, 1)
                self.assertIn("短写", err_s)
                self.assertFalse(state_file2.exists())
                self.assertTrue(ok_csv.exists())

            real_open_nonlink = mod._open_regular_nonlink_fd

            def deny_lock_open(path: Path, **kw: Any):
                if kw.get("write_mode"):
                    raise PermissionError("lock dir readonly")
                return real_open_nonlink(path, **kw)

            with mock.patch.object(mod, "_open_regular_nonlink_fd", side_effect=deny_lock_open):
                rc_lerr, _, err_lerr = run_cli([str(ok_csv), "--mark-processed"], clean_inbox, state_file2)
            self.assertEqual(rc_lerr, 1)
            self.assertIn("互斥锁", err_lerr)
            self.assertFalse(state_file2.exists())

    def test_invariants_unique_disposition_evidence_conservation_row_order_and_candidates_no_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "inbox"
            inbox.mkdir()
            row_a = ["101", "", "2026-12-10 10:00", "纠错", "2024款 零跑C10", "记录A", "", "", "群友A"]
            row_b = ["102", "", "2026-12-10 10:05", "纠错", "2025款 零跑C10", "记录B", "", "", "群友A"]
            row_c = [
                "103", "", "2026-12-10 10:10", "纠错",
                "ID: li-auto-l6-2024", "对比 ID: volvo-xc60-2024", "",
                "https://www.safecar.dpdns.org/?car=leapmotor-c10-2024", "群友C",
            ]
            csv1 = write_csv(inbox / "28964187_o1.csv", STANDARD_HEADERS, [row_a, row_b, row_c])
            csv2 = write_csv(inbox / "28964187_o2.csv", STANDARD_HEADERS, [row_c, row_b, row_a])
            z_same = make_zip(
                inbox / "28964187_o.zip",
                [
                    ("101_a.jpg", b"IDENTICAL_BYTES", None),
                    ("102_b.jpg", b"IDENTICAL_BYTES", None),
                    ("999_orphan.jpg", b"IDENTICAL_BYTES", None),
                ],
            )
            res1 = mod.process_survey_csv(
                csv1, self.cars, self.blacklist_ids, "28964187",
                {"schemaVersion": 2, "records": {}, "legacyIds": set()}, [z_same], inbox / "att1",
            )
            res2 = mod.process_survey_csv(
                csv2, self.cars, self.blacklist_ids, "28964187",
                {"schemaVersion": 2, "records": {}, "legacyIds": set()}, [z_same], inbox / "att2",
            )
            for res in (res1, res2):
                self.assertEqual(len(res["submissions"]) + len(res["skippedProcessed"]), res["csvMeta"]["totalLogicalRows"])
                all_items = (
                    [(f["sourceName"], f["memberPath"]) for s in res["submissions"] for f in s["localFiles"]]
                    + [(u["sourceName"], u["memberPath"]) for u in res["unclaimedEvidence"]]
                    + [(f["sourceName"], f["memberPath"]) for f in res["skippedProcessedAttachments"]]
                )
                self.assertEqual(
                    sorted(all_items),
                    [
                        ("28964187_o.zip", "101_a.jpg"),
                        ("28964187_o.zip", "102_b.jpg"),
                        ("28964187_o.zip", "999_orphan.jpg"),
                    ],
                )
            proj = lambda r: [
                (
                    s["rid"], s["contentSha256"], s["attachmentsSha256"],
                    s["routing"]["status"], s["routing"]["targetCarId"],
                    s["routing"]["candidateCarIds"], [f["memberPath"] for f in s["localFiles"]],
                )
                for s in r["submissions"]
            ]
            self.assertEqual(proj(res1), proj(res2))
            md = mod.render_markdown_report(res1, self.cars)
            self.assertIn("+1，详见正文", md)
            for cid in ("li-auto-l6-2024", "volvo-xc60-2024", "leapmotor-c10-2024"):
                self.assertIn(f"`{cid}`", md)


if __name__ == "__main__":
    unittest.main()
