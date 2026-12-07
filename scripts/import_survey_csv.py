# /// script
# requires-python = ">=3.10"
# ///

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
LINKS_TS = ROOT / "src" / "config" / "links.ts"
INBOX_DIR = ROOT / "inbox"
PROCESSED_IDS_FILE = INBOX_DIR / ".processed_ids.json"
FALLBACK_SURVEY_ID = "28964187"


def load_default_survey_id() -> str:
    if LINKS_TS.exists():
        text = LINKS_TS.read_text(encoding="utf-8")
        m = re.search(r"/s2/(\d+)/", text)
        if m:
            return m.group(1)
    return FALLBACK_SURVEY_ID

HYPERLINK_RE = re.compile(
    r'^=Hyperlink\(\s*"([^"]+)"\s*[,，]\s*"([^"]*)"\s*\)$',
    re.IGNORECASE,
)


def read_csv_rows(csv_path: Path) -> list[dict[str, str]]:
    last_err: Exception | None = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            text = csv_path.read_text(encoding=enc)
            reader = csv.DictReader(text.splitlines())
            return [dict(row) for row in reader if any(str(v or "").strip() for v in row.values())]
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"无法解析 CSV {csv_path}: {last_err}")


def norm_car_name(raw: str) -> str:
    s = re.sub(r"\s+", "", raw or "").lower()
    s = re.sub(r"^(?:20)?(2[0-9])款?", "", s)
    return s


def parse_hyperlinks(row: dict[str, str]) -> list[dict[str, str]]:
    attachments: list[dict[str, str]] = []
    for k, v in row.items():
        if "上传截图" not in k and "附件" not in k:
            continue
        val = (v or "").strip()
        if not val:
            continue
        m = HYPERLINK_RE.match(val)
        if m:
            attachments.append({"url": m.group(1), "filename": m.group(2)})
        else:
            attachments.append({"url": val, "filename": ""})
    return attachments


def match_catalog_car(raw_name: str, cars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    q = norm_car_name(raw_name)
    if not q:
        return []
    exact: list[dict[str, Any]] = []
    partial: list[dict[str, Any]] = []
    for c in cars:
        model_norm = norm_car_name(c["model"])
        full_norm = norm_car_name(c["brand"] + c["model"])
        kw_norms = [norm_car_name(k) for k in c.get("keywords", [])]
        if q in (model_norm, full_norm, *kw_norms):
            exact.append(c)
        elif q in model_norm or q in full_norm or model_norm in q:
            partial.append(c)
    return exact if exact else partial


def detect_ambiguities(text: str, matches: list[dict[str, Any]], submit_type: str) -> list[str]:
    flags: list[str] = []
    if not matches and "新增" not in submit_type:
        flags.append("库内未命中，请确认是否为新增或停售车型")
    if len(matches) > 1:
        flags.append(f"命中多台相近车系({', '.join(m['id'] for m in matches[:3])})，需确认目标ID")
    if "预紧" in text and "dlt" not in text.lower() and "动态锁舌" not in text:
        flags.append("未明确 DLT 动态锁舌状态（须标 unknown）")
    if "新增" in submit_type or not matches:
        if "万" not in text and not re.search(r"\d+\.\d+", text):
            flags.append("未提供指导价区间")
        if "aeb" not in text.lower() and "主动刹车" not in text:
            flags.append("未明确 AEB 是否全系标配")
    if "气囊" in text and "短气帘" not in text and "纸尿裤" not in text and "侧气帘" not in text:
        flags.append("提及气囊但未明确是否带完整贯穿侧气帘")
    return flags


def load_processed_ids() -> set[str]:
    if not PROCESSED_IDS_FILE.exists():
        return set()
    try:
        return set(json.loads(PROCESSED_IDS_FILE.read_text(encoding="utf-8")))
    except Exception:
        return set()


def save_processed_ids(ids: set[str]) -> None:
    PROCESSED_IDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PROCESSED_IDS_FILE.write_text(
        json.dumps(sorted(ids), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def resolve_attachments_source(csv_path: Path, attachments_arg: Path | None) -> Path | None:
    if attachments_arg is not None:
        return attachments_arg
    survey_prefix = csv_path.name.split("_", 1)[0]
    candidates = sorted(
        csv_path.parent.glob(f"{survey_prefix}_*.zip") if survey_prefix.isdigit() else csv_path.parent.glob("*.zip"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        candidates = sorted(csv_path.parent.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None


def extract_or_scan_attachments(source: Path | None, extract_root: Path) -> dict[str, list[Path]]:
    by_rid: dict[str, list[Path]] = {}
    if source is None or not source.exists():
        return by_rid

    scan_dir = source
    if source.is_file() and source.suffix.lower() == ".zip":
        scan_dir = extract_root / source.stem
        scan_dir.mkdir(parents=True, exist_ok=True)
        resolved_root = scan_dir.resolve()
        with zipfile.ZipFile(source, "r") as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                target = (scan_dir / member.filename).resolve()
                if not target.is_relative_to(resolved_root):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, open(target, "wb") as dst:
                    dst.write(src.read())

    if scan_dir.is_dir():
        for fp in sorted(scan_dir.rglob("*")):
            if not fp.is_file():
                continue
            m = re.match(r"^(\d+)_", fp.name)
            if m:
                by_rid.setdefault(m.group(1), []).append(fp)
    return by_rid


def cleanup_inbox_and_downloads(browser_downloads: Path | None, survey_id: str) -> None:
    removed_files = 0
    removed_dirs = 0
    if INBOX_DIR.exists():
        att_dir = INBOX_DIR / "attachments"
        if att_dir.exists() and att_dir.is_dir():
            shutil.rmtree(att_dir)
            removed_dirs += 1
        for item in INBOX_DIR.iterdir():
            if item.name == ".processed_ids.json":
                continue
            if item.is_file() and item.suffix.lower() in (".csv", ".zip"):
                item.unlink()
                removed_files += 1
    if browser_downloads is not None and browser_downloads.exists() and browser_downloads.is_dir():
        for pattern in (f"{survey_id}_*.csv", f"{survey_id}_*.zip"):
            for fp in browser_downloads.glob(pattern):
                if fp.is_file():
                    fp.unlink()
                    removed_files += 1
    print(
        f"[cleanup] 已清理临时导出的原始 CSV/ZIP {removed_files} 个文件、{removed_dirs} 个解压目录；"
        f"已保留 {PROCESSED_IDS_FILE}。"
    )


def main() -> None:
    default_survey_id = load_default_survey_id()
    parser = argparse.ArgumentParser(description="解析腾讯问卷原始导出的 CSV 并自动去重生成待审核纠错清单")
    parser.add_argument("csv_path", nargs="?", type=Path, default=None, help="腾讯问卷导出的原始 CSV 文件路径")
    parser.add_argument(
        "--attachments",
        type=Path,
        default=None,
        help="腾讯问卷导出的附件 ZIP 或解压目录（省略时自动查找同目录下匹配的 .zip）",
    )
    parser.add_argument("--mark-processed", action="store_true", help="将本次编号写入 inbox/.processed_ids.json")
    parser.add_argument("--cleanup", action="store_true", help="审核入库完成后清理原始 CSV、ZIP 与解压附件，仅保留 .processed_ids.json")
    parser.add_argument(
        "--survey-id",
        type=str,
        default=default_survey_id,
        help=f"指定问卷 ID（用于 --browser-downloads 清理，默认从 src/config/links.ts 读取：{default_survey_id}）",
    )
    parser.add_argument(
        "--browser-downloads",
        type=Path,
        default=None,
        help=f"可选：同步清理浏览器下载目录中的临时 <survey_id>_*.csv/.zip（默认 {default_survey_id}）",
    )
    args = parser.parse_args()

    if args.csv_path is None:
        if args.cleanup:
            cleanup_inbox_and_downloads(args.browser_downloads, args.survey_id)
            return
        parser.error("请提供 csv_path，或单独传入 --cleanup 进行审核后清理。")

    if not args.csv_path.exists():
        print(f"找不到文件：{args.csv_path}", file=sys.stderr)
        sys.exit(1)

    att_source = resolve_attachments_source(args.csv_path, args.attachments)
    local_att_by_rid = extract_or_scan_attachments(att_source, INBOX_DIR / "attachments")

    cars = json.loads(CARS_JSON.read_text(encoding="utf-8"))["cars"]
    rows = read_csv_rows(args.csv_path)
    processed_ids = load_processed_ids()

    # 按 (规范化车型, 昵称) 归并同人多次提交/补图
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    skipped_processed: list[str] = []

    for row in rows:
        rid = str(row.get("编号") or "").strip()
        if rid and rid in processed_ids:
            skipped_processed.append(rid)
            continue
        car_raw = str(row.get("2.品牌、车型及具体年款配置") or "").strip()
        nick = str(row.get("6.群内昵称（用于网站贡献者署名）") or "匿名群友").strip()
        submit_type = str(row.get("1.提交类型") or "").strip()
        content = str(row.get("3.核心资料或纠错说明") or "").strip()
        ref_link = str(row.get("5.官方报告或参考链接") or "").strip()
        submitted_at = str(row.get("结束答题时间") or row.get("开始答题时间") or "").strip()
        attachments = parse_hyperlinks(row)
        local_files = local_att_by_rid.get(rid, []) if rid else []

        key = (norm_car_name(car_raw), nick)
        if key not in grouped:
            grouped[key] = {
                "ids": [rid] if rid else [],
                "car_raw": car_raw,
                "nick": nick,
                "submit_types": [submit_type] if submit_type else [],
                "contents": [content] if content else [],
                "ref_links": [ref_link] if ref_link else [],
                "attachments": attachments,
                "local_files": list(local_files),
                "times": [submitted_at] if submitted_at else [],
            }
        else:
            g = grouped[key]
            if rid:
                g["ids"].append(rid)
            if submit_type and submit_type not in g["submit_types"]:
                g["submit_types"].append(submit_type)
            if content:
                g["contents"].append(content)
            if ref_link:
                g["ref_links"].append(ref_link)
            g["attachments"].extend(attachments)
            for lf in local_files:
                if lf not in g["local_files"]:
                    g["local_files"].append(lf)
            if submitted_at:
                g["times"].append(submitted_at)

    print(f"# 腾讯问卷纠错/补录待审核清单（源：{args.csv_path.name}）")
    if att_source:
        print(f"- 附件包：{att_source.name}（已自动按答卷编号配对本地图片）")
    print(f"- 原始记录：{len(rows)} 条 | 跳过已入库编号：{len(skipped_processed)} 条 | 合并去重后：{len(grouped)} 组\n")
    print("| 合并编号 | 提交人 | 提交类型 | 问卷车型 | 匹配库内 ID | 证据附件/链接 | 歧义与缺项提醒 |")
    print("| --- | --- | --- | --- | --- | --- | --- |")

    new_ids: set[str] = set()
    for g in grouped.values():
        new_ids.update(g["ids"])
        matches = match_catalog_car(g["car_raw"], cars)
        match_desc = (
            ", ".join(f"`{m['id']}` ({m['verificationStatus']})" for m in matches[:2])
            if matches
            else "未命中（疑新增）"
        )
        merged_text = " / ".join(g["contents"])
        ambig = detect_ambiguities(merged_text, matches, "+".join(g["submit_types"]))
        img_cnt = len(g["local_files"]) if g["local_files"] else len(g["attachments"])
        local_tag = "（已落地本地）" if g["local_files"] else ""
        att_desc = f"图 {img_cnt} 张{local_tag}" + (f" / 链接 {len(g['ref_links'])} 条" if g["ref_links"] else "")
        print(
            f"| {','.join(g['ids']) or '-'} | @{g['nick']} | {'+'.join(g['submit_types'])} | "
            f"{g['car_raw']} | {match_desc} | {att_desc} | {'; '.join(ambig) or '无明显歧义'} |"
        )

    print("\n## 合并后正文摘录")
    for g in grouped.values():
        print(f"\n### 编号 {','.join(g['ids'])} · {g['car_raw']}（@{g['nick']}）")
        for idx, ctext in enumerate(g["contents"], 1):
            print(f"- 文本 {idx}：{ctext.replace(chr(10), ' / ')}")
        for link in g["ref_links"]:
            print(f"- 外链：{link}")
        if g["local_files"]:
            for lf in g["local_files"]:
                print(f"- 本地证据图：{lf}")
        else:
            for att in g["attachments"]:
                print(f"- 附件：{att['filename'] or '图片'} -> {att['url']}")

    if args.mark_processed and new_ids:
        save_processed_ids(processed_ids | new_ids)
        print(f"\n已记录 {len(new_ids)} 个已处理编号至 {PROCESSED_IDS_FILE}。")

    if args.cleanup:
        cleanup_inbox_and_downloads(args.browser_downloads, args.survey_id)


if __name__ == "__main__":
    main()
