"""Stage 08 external AI extraction pre-classifier, stateless runner, and bundle packer.

Pure Python standard library (works under `python -I -B -X utf8`).
Never modifies repository catalog files, never stores API keys on disk, and
defaults to strictly offline replay/manual operation (`--allow-network` off).

Subcommands:
  prepare <run_dir>
      Validate external directory, dynamic baseline, manifest.jsonl and slices,
      classify page extractability (text_ok / visual_icon_table /
      scan_image_pdf / garbled_font_map), and emit isolated single-question
      stateless prompt files (`prompts/<questionId>.json`) for text_ok items.
  run <run_dir> --model NAME [--adapter replay|manual|gemini|openai]
      Execute single-question stateless extraction with per-question failure
      isolation (never aborts the batch on single-item failures; stops further
      network calls on RPM/RPD/HTTP_429 while preserving prior results).
  pack <run_dir> --out <bundle.json> [--car-id CAR_ID]
      Emit and independently verify a sanitized Stage08CandidateBundleV1 JSON.
  validate-bundle <bundle.json> [--car-id CAR_ID]
      Run standalone zero-trust verification on a Stage08CandidateBundleV1 file.
"""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib import error
from uuid import uuid4

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import trial_contract as contract
import trial_extract as extract
from trial_contract import load_json_strict, require, safe_text

ROOT = Path(__file__).resolve().parents[1]
PROMPT_VERSION = "stage08-v1"
BUNDLE_SCHEMA_VERSION = 1
BUNDLE_KIND = "stage08-ai-candidates"
MAX_BUNDLE_ITEMS = 200
MAX_BUNDLE_BYTES = 1024 * 1024  # 1 MiB

VALID_EXTRACTABILITY = (
    "text_ok",
    "visual_icon_table",
    "scan_image_pdf",
    "garbled_font_map",
)
VALID_ITEM_STATUS = ("ready", "manual_required", "manual_visual_required")
VALID_ADAPTER_MODES = ("replay", "manual", "gemini", "openai")
QUOTA_STOP_CODES = frozenset({"RPM", "RPD", "HTTP_429"})

SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
SHA64_RE = re.compile(r"^[0-9a-f]{64}$")
CAR_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,119}$")
ITEM_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,120}$")
QUESTION_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,60}$")
RULE_FLAG_RE = re.compile(r"^[A-Z0-9_]{1,64}$")
ISO_UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")

BUNDLE_KEYS = frozenset({
    "schemaVersion",
    "bundleKind",
    "baseCommit",
    "targetCarId",
    "generatedAt",
    "modelName",
    "promptVersion",
    "adapterMode",
    "items",
})

ITEM_KEYS = frozenset({
    "itemId",
    "questionId",
    "extractability",
    "status",
    "target",
    "appliesTo",
    "effectiveResult",
    "rawResult",
    "locator",
    "reportFacts",
    "ruleFlags",
    "conflictReasons",
    "review",
    "fallbackMessage",
})

STAGE08_PROMPT_TEMPLATE = (
    contract.DEFAULT_PROMPT_TEMPLATE
    + " 仅依据本题随附的单页切片独立作答，禁止借用其他页、其他车型或历史对话中的任何信息。"
)

# Private/sensitive input and output patterns beyond trial_extract defaults.
_PRIVATE_INPUT_RE = re.compile(
    r"(?i)[a-z]:[\\/]|/(?:users|home|private|tmp|etc|var|opt)/|(?:^|[\s:：])~/|"
    r"(?:^|[\s:：])\.\./|\\\\|https?://|file://|[\w.-]+@[\w.-]+|"
    r"api[_ -]?key|bearer\s|sk-[\w-]{10,}|AIza[\w-]{20,}|"
    r"credentials?|(?:password|secret|token)\s*[:=]|"
    r"密钥|密码|凭据|问卷|手机号|身份证|(?<!\d)1[3-9][0-9]{9}(?!\d)"
)
_PRIVATE_OUTPUT_RE = re.compile(
    r"(?i)sk-[\w-]{10,}|AIza[\w-]{20,}|api[_ -]?key\s*[:=]\s*\S+|"
    r"bearer\s+[\w.-]{8,}|(?:password|secret|credential)s?\s*[:=]\s*\S+"
)

# Page extractability classification patterns.
_PAGE_BOILERPLATE_RE = re.compile(
    r"(?i)(?:第\s*\d+\s*页(?:\s*/\s*共?\s*\d+\s*页)?|\bpage\s*\d+(?:\s*(?:of|/)\s*\d+)?\b|\b\d+\s*/\s*\d+\b)"
)
_CID_RE = re.compile(r"\(cid:\d+\)")
_LEGEND_HEADER_RE = re.compile(
    r"(?i)(?:safety\s+equipment|equipment\s+list|fitment|legend|"
    r"图例|装备表|配置表|参数表|规格表|参数配置|安全配置|安全装备|配置清单|装备清单|"
    r"长\s*[×xX]\s*宽\s*[×xX]\s*高)"
)
_LEGEND_OR_TITLE_LINE_RE = re.compile(
    r"(?i)(?:^\s*(?:图例|legend)\b|^\s*(?:注|说明|备注|key)\s*[:：]|"
    r"safety\s+equipment|equipment\s+list|fitment|"
    r"参数配置|参数表|规格表|安全配置表|安全装备表|装备表|配置表|配置清单|装备清单|"
    r"长\s*[×xX]\s*宽\s*[×xX]\s*高)"
)
_STATUS_TOKEN_PATTERNS = (
    ("std_en", re.compile(r"(?i)\b(?:standard|as\s+standard)\b")),
    ("fitted_en", re.compile(r"(?i)\bfitted\s+to\b")),
    ("opt_en", re.compile(r"(?i)\boptional\b")),
    ("na_en", re.compile(r"(?i)\b(?:not\s+available|not\s+applicable|not\s+fitted)\b")),
    ("std_zh", re.compile(r"标配|标准配置")),
    ("opt_zh", re.compile(r"选装|选配")),
    ("abs_zh", re.compile(r"未配备|不配备|不提供|无此配置")),
)
_EQUIPMENT_PATTERNS = (
    re.compile(r"(?i)\bfrontal\s+airbag"),
    re.compile(r"(?i)\bside\s+head\s+airbag|\bcurtain\s+airbag"),
    re.compile(r"(?i)\bside\s+chest\b|\bpelvis\s+airbag"),
    re.compile(r"(?i)\bknee\s+airbag"),
    re.compile(r"(?i)\bcentre\s+airbag|\bcenter\s+airbag"),
    re.compile(r"(?i)\bbelt\s+pretensioner|\bpretensioner"),
    re.compile(r"(?i)\bbelt\s+load\s*limiter|\bloadlimiter"),
    re.compile(r"(?i)\bseatbelt\s+reminder|\bbelt\s+reminder"),
    re.compile(r"(?i)\bisofix\b|\bi-size\b"),
    re.compile(r"(?i)\bairbag\s+cut[- ]?off"),
    re.compile(r"(?i)\baeb\b|\blane\s+support|\bspeed\s+assistance|\boccupant\s+status"),
    re.compile(r"主(?:/?副)?驾(?:驶)?(?:座)?(?:安全)?气囊|副驾(?:驶)?(?:座)?(?:安全)?气囊"),
    re.compile(r"前(?:/?后)?排侧气囊|后排侧气囊"),
    re.compile(r"侧气帘|头部气帘|前(?:/?后)?排头部气囊"),
    re.compile(r"膝部气囊|中央气囊|远端气囊"),
    re.compile(r"安全带预紧|安全带限力|预紧限力"),
    re.compile(r"主动刹车|自动紧急制动|车道保持|盲区监测|儿童座椅接口"),
)
_DATA_ROW_VALUE_RE = re.compile(
    r"(?i)[●○◎◆◇■□▲△√✓✔✕✗✘]|(?<![长宽高\d])×(?![长宽高\d])|"
    r"\t[—–-](?=\t|$)|(?:\s+|^)[—–-](?:\s+[—–-●○◎◆◇■□▲△√✓✔×✕✗✘])*$|"
    r"\b(?:standard|optional|not\s+available|not\s+applicable|not\s+fitted|fitted|yes|no|n/a|included)\b|"
    r"标配|标准配置|选装|选配|未配备|不配备|不提供|(?:^|[\s:：])无(?:$|[\s。])|"
    r"\d+(?:\.\d+)?%|(?:[\t:：]|\s{2,})\d+\s*(?:个|气囊|pts|points)(?=\s|$)"
)


def _expected_result_kind(target):
    field = target["fieldKey"]
    if field.startswith("crashTests"):
        return "report"
    if field.endswith("Count"):
        return "count"
    if field.endswith("curtainType"):
        return "shape"
    return "availability"


def _page_ref(page):
    if type(page) is int and page >= 1:
        return f"原件第{page}页"
    return "原件对应页"


def _extractability_fallback_message(mode, page=None):
    ref = _page_ref(page)
    if mode == "text_ok":
        return None
    if mode == "scan_image_pdf":
        return f"本页缺少可提取文本，疑为扫描图片页，已跳过纯文本提取，请打开{ref}人工看图核填"
    if mode == "garbled_font_map":
        return f"本页存在字体编码缺失或乱码，已跳过纯文本提取，请打开{ref}对照人工核填"
    if mode == "visual_icon_table":
        return f"本页为图标或色点装备表且缺少可解析符号映射，已跳过纯文本提取，请打开{ref}人工核填"
    raise ValueError("invalid extractability mode")


def _failure_fallback_message(code, page=None):
    ref = _page_ref(page)
    if code == "OFFLINE":
        return f"默认离线模式未开启外网提取，请改用离线回放或对照{ref}人工核填"
    if code == "NO_KEY":
        return f"未配置模型环境变量，已转为人工模式，请改用离线回放或对照{ref}人工核填"
    if code in QUOTA_STOP_CODES:
        return f"已达免费额度或频控上限，已停止后续外网请求，请改用离线回放或对照{ref}人工核填"
    if code in ("TIMEOUT", "NETWORK_FAILURE"):
        return f"外网提取超时或网络不可用，请对照{ref}人工核填"
    if code == "PRIVATE_INPUT":
        return f"输入切片触发隐私或路径安全拦截，已禁止外发，请脱敏后重试或对照{ref}人工核填"
    if code == "PRIVATE_OUTPUT":
        return f"返回内容触发敏感信息安全拦截，已丢弃该结果，请对照{ref}人工核填"
    if code == "MISSING_RESPONSE":
        return f"未找到该题离线回放结果文件，请补充回放结果或对照{ref}人工核填"
    if code == "INVALID_RESPONSE":
        return f"模型返回格式或字段校验未通过，已转为人工复核，请对照{ref}人工核填"
    safe_code = code if re.fullmatch(r"[A-Z0-9_]{1,40}", code) else "ADAPTER_FAILURE"
    return f"该题提取未完成（{safe_code}），请对照{ref}人工核填"


def _is_pua(ch):
    cp = ord(ch)
    return (
        0xE000 <= cp <= 0xF8FF
        or 0xF0000 <= cp <= 0xFFFFD
        or 0x100000 <= cp <= 0x10FFFD
    )


def _is_normal_readable(ch):
    cp = ord(ch)
    if 0x20 <= cp <= 0x7E:
        return True
    if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF:
        return True
    if 0x3000 <= cp <= 0x303F or 0xFF00 <= cp <= 0xFFEF:
        return True
    return ch in "●○◎◆◇■□▲△★☆✓✔✕✖✗✘—–−·•±≤≥≠≈°%€£¥§©®™“”‘’…《》【】（）"


def _is_legend_or_title_line(line):
    if _LEGEND_OR_TITLE_LINE_RE.search(line):
        return True
    if not any(pat.search(line) for pat in _EQUIPMENT_PATTERNS):
        if sum(1 for _, pat in _STATUS_TOKEN_PATTERNS if pat.search(line)) >= 2:
            return True
    return False


def _looks_like_visual_icon_table(text):
    status_hits = sum(1 for _, pat in _STATUS_TOKEN_PATTERNS if pat.search(text))
    has_legend_header = bool(_LEGEND_HEADER_RE.search(text))
    has_legend_cue = has_legend_header or status_hits >= 2
    if not has_legend_cue:
        return False

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) >= 3:
        item_lines = []
        distinct_equipment = set()
        valued_item_lines = 0
        for line in lines:
            if _is_legend_or_title_line(line):
                continue
            matched_patterns = [idx for idx, pat in enumerate(_EQUIPMENT_PATTERNS) if pat.search(line)]
            if matched_patterns:
                item_lines.append(line)
                distinct_equipment.update(matched_patterns)
                if _DATA_ROW_VALUE_RE.search(line):
                    valued_item_lines += 1
        item_count = max(len(item_lines), len(distinct_equipment))
        if item_count >= 3 and valued_item_lines == 0:
            return True
        if has_legend_header and status_hits >= 2 and item_count >= 2 and valued_item_lines == 0:
            return True
        return False

    # Fallback for single/two-line collapsed pdftotext equipment tables.
    distinct_items = sum(1 for pat in _EQUIPMENT_PATTERNS if pat.search(text))
    has_inline_assignment = bool(re.search(
        r"(?i)(?:airbag|气囊|气帘|aeb|isofix)[^.\n]{0,20}"
        r"(?:[:：=]\s*(?:standard|optional|标配|选装|未配备|\d+)|[●○◎◆◇■□▲△√✓✔✕✗✘])",
        text,
    ))
    return has_legend_header and status_hits >= 2 and distinct_items >= 3 and not has_inline_assignment


def classify_page_extractability(text, *, hint=None, page=None):
    """Classify a single page slice into one of 4 extractability modes.

    Returns (mode, fallback_message) where fallback_message is None for text_ok
    and a sanitized Chinese manual-review hint for non-text_ok modes.
    """
    require(isinstance(text, str), "slice text must be string")
    if hint is not None:
        require(isinstance(hint, str) and hint in VALID_EXTRACTABILITY, "invalid pageMode hint")
        return hint, _extractability_fallback_message(hint, page)

    non_ws = [ch for ch in text if not ch.isspace() and ch != "\f"]
    if not non_ws:
        return "scan_image_pdf", _extractability_fallback_message("scan_image_pdf", page)

    total = len(non_ws)
    pua_count = sum(1 for ch in non_ws if _is_pua(ch))
    repl_count = sum(1 for ch in non_ws if ch == "\ufffd")
    ctrl_count = sum(1 for ch in text if (ord(ch) < 32 and ch not in "\t\n\r\f\x0b") or 0x7F <= ord(ch) <= 0x9F)
    cid_count = len(_CID_RE.findall(text))
    weird_count = sum(1 for ch in non_ws if not _is_normal_readable(ch))
    latin1_ext_count = sum(1 for ch in non_ws if 0x00C0 <= ord(ch) <= 0x00FF)

    if (
        pua_count >= 5
        or (pua_count >= 2 and (pua_count / total) >= 0.03)
        or repl_count >= 2
        or (repl_count >= 1 and (repl_count / total) >= 0.02)
        or cid_count >= 3
        or ctrl_count >= 3
        or (ctrl_count >= 1 and (ctrl_count / total) >= 0.03)
        or (total >= 10 and (weird_count / total) >= 0.20)
        or (total >= 20 and (latin1_ext_count / total) >= 0.25)
    ):
        return "garbled_font_map", _extractability_fallback_message("garbled_font_map", page)

    stripped = _PAGE_BOILERPLATE_RE.sub("", text)
    stripped_compact = re.sub(r"\s+", "", stripped)
    meaningful = re.findall(r"[\u4e00-\u9fffA-Za-z]", stripped)
    if not stripped_compact or (len(meaningful) < 4 and len(stripped_compact) < 12) or len(meaningful) < 4:
        return "scan_image_pdf", _extractability_fallback_message("scan_image_pdf", page)

    if _looks_like_visual_icon_table(text):
        return "visual_icon_table", _extractability_fallback_message("visual_icon_table", page)

    return "text_ok", None


def validate_external_run_dir(run_dir, repo_root=None):
    return extract.validate_external_run_dir(run_dir, repo_root=ROOT if repo_root is None else repo_root)


def external_path(root, *parts, repo_root=None):
    base = validate_external_run_dir(root, repo_root=repo_root)
    for part in parts:
        require(isinstance(part, str) and not re.search(r"(?:^|[\\/])\.\.(?:[\\/]|$)", part), "path traversal")
    path = extract._plain_path(base.joinpath(*parts))
    require(path != base and path.is_relative_to(base), "invalid external file")
    return path


def validate_external_file(path, repo_root=None):
    require(not re.search(r"(?:^|[\\/])\.\.(?:[\\/]|$)", str(path)), "path traversal")
    resolved = extract._plain_path(Path(path))
    repo = Path(ROOT if repo_root is None else repo_root).resolve()
    require(
        not resolved.is_relative_to(repo) and not repo.is_relative_to(resolved),
        "output path must be outside repository",
    )
    require(not resolved.exists() or resolved.is_file(), "expected regular file")
    return resolved


def _write_bytes_safe(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    extract._plain_path(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(str(path), flags, 0o600)
    try:
        stream = os.fdopen(fd, "wb")
    except BaseException:
        os.close(fd)
        raise
    with stream:
        stream.write(data)


def _append_row_safe(root, name, obj, *, repo_root=None):
    target = external_path(root, name, repo_root=repo_root)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(str(target), flags, 0o600)
    try:
        stream = os.fdopen(fd, "ab")
    except BaseException:
        os.close(fd)
        raise
    with stream:
        stream.write(extract.encode(obj) + b"\n")


def _read_rows_safe(root, name, *, repo_root=None):
    target = external_path(root, name, repo_root=repo_root)
    if not target.exists():
        return []
    with target.open("rb") as stream:
        return [load_json_strict(line) for line in stream if line.strip()]


def _resolve_git_head(repo_root):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        out = subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(repo_root), "rev-parse", "HEAD"],
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("baseCommit required when git HEAD is unavailable") from exc
    sha = out.decode("utf-8").strip()
    require(bool(SHA40_RE.fullmatch(sha)) and sha != "0" * 40, "invalid git HEAD commit")
    return sha


def load_baseline(repo_root=None, *, base_commit=None, expected_catalog_sha256=None, catalog_path=None):
    """Build dynamic trusted baseline from current repo or explicit 40-char baseCommit."""
    repo = Path(ROOT if repo_root is None else repo_root).resolve()
    if base_commit is not None:
        require(
            type(base_commit) is str and bool(SHA40_RE.fullmatch(base_commit)) and base_commit != "0" * 40,
            "invalid baseCommit",
        )
        commit_sha = base_commit
    else:
        commit_sha = _resolve_git_head(repo)

    cat_file = Path(catalog_path).resolve() if catalog_path is not None else (repo / "src/data/cars.json")
    extract._plain_path(cat_file)
    snapshot = load_json_strict(cat_file.read_bytes())
    require(type(snapshot) is dict and isinstance(snapshot.get("cars"), list), "invalid catalog snapshot")
    catalog_sha256 = extract.digest(extract.encode(snapshot))
    if expected_catalog_sha256 is not None:
        require(
            type(expected_catalog_sha256) is str and bool(SHA64_RE.fullmatch(expected_catalog_sha256)),
            "invalid expected catalog SHA-256",
        )
        require(catalog_sha256 == expected_catalog_sha256, "baseline catalog SHA-256 mismatch")

    cars = {}
    for car in snapshot["cars"]:
        require(type(car) is dict and isinstance(car.get("id"), str) and car["id"] not in cars, "invalid car row")
        cars[car["id"]] = car
    return {
        "baseCommit": commit_sha,
        "catalogSha256": catalog_sha256,
        "cars": cars,
    }


def validate_stage08_manifest(run_dir, cars, *, repo_root=None):
    """Validate manifest.jsonl & slices, and classify page extractability for every row."""
    root = validate_external_run_dir(run_dir, repo_root=repo_root)
    manifest = _read_rows_safe(root, "manifest.jsonl", repo_root=repo_root)
    require(bool(manifest), "empty manifest")
    frozen = extract.digest(extract.encode(manifest))
    tasks = {}
    seen_ids = set()

    required_keys = {
        "questionId", "carId", "fieldFamily", "originalDigest", "sourceDigest",
        "page", "section", "kind", "credit", "market", "modelYear", "target", "appliesTo",
    }
    for task in manifest:
        require(type(task) is dict and required_keys <= task.keys(), "missing manifest fields")
        q = task["questionId"]
        require(
            type(q) is str and bool(QUESTION_ID_RE.fullmatch(q)) and q.casefold() not in seen_ids,
            "invalid or duplicate questionId",
        )
        seen_ids.add(q.casefold())
        require(task["carId"] in cars, "car absent from baseline snapshot")
        safe_text(task["fieldFamily"])
        for key in ("sourceDigest", "originalDigest"):
            require(type(task[key]) is str and bool(SHA64_RE.fullmatch(task[key])), "invalid digest")
        slice_path = external_path(root, "slices", task["sourceDigest"] + ".txt", repo_root=repo_root)
        blob = slice_path.read_bytes()
        require(extract.digest(blob) == task["sourceDigest"], "slice digest mismatch")
        text = blob.decode("utf-8")

        contract.v1._positive(task["page"])
        contract.v1._year(task["modelYear"])
        require(
            task["kind"] in ("manual", "spec", "notice", "photo", "crash")
            and task["credit"] in ("official", "anonymous", "agency"),
            "invalid source kind or credit",
        )
        for key in ("section", "region", "market", "factKey"):
            if key in task:
                safe_text(task[key])

        hint = task.get("pageMode")
        if "pageMode" in task and hint is not None:
            require(type(hint) is str and hint in VALID_EXTRACTABILITY, "invalid pageMode")
        extractability, fallback_message = classify_page_extractability(text, hint=hint, page=task["page"])
        if extractability == "text_ok":
            require(bool(text.strip()), "empty text_ok slice")
            for key in ("header", "row", "column", "legend"):
                if key in task:
                    require(
                        isinstance(task[key], str) and bool(task[key].strip()) and task[key] in text,
                        "unanchored table context",
                    )

        contract.check_def(task["target"], "target")
        report_key = task["target"].get("reportKey")
        if report_key is not None:
            safe_text(report_key)

        if task["appliesTo"] is not None:
            contract.check_def(task["appliesTo"], "subject")
            require("version" in task and "versionId" in task, "missing version for appliesTo")
            version = task["version"]
            require(type(version) is dict and "basisSourceIds" not in version, "version basis is local only")
            contract.check_def(dict(version, basisSourceIds=["s-basis"]), "version")
            contract.v1._subject(task["appliesTo"], {task["versionId"]: version})
            for name in version["trims"].values():
                safe_text(name)
            for package in version.get("packages", {}).values():
                safe_text(package["name"])
                contract.v1._refs(package["trimIds"], version["trims"])

        enriched = dict(
            task,
            text=text,
            manifestDigest=frozen,
            extractability=extractability,
            fallbackMessage=fallback_message,
        )
        tasks[q] = enriched
    return tasks


def _build_deidentified_task_context(task):
    return {
        k: deepcopy(task[k])
        for k in ("questionId", "target", "appliesTo", "page", "section", "region", "versionId", "version", "factKey")
        if k in task
    }


def _build_response_template(task):
    kind = _expected_result_kind(task["target"])
    locator = {"page": task["page"], "section": task["section"], "excerpt": "<连续逐字短摘录>"}
    if "region" in task:
        locator["region"] = task["region"]
    return {
        "prediction": {
            "target": deepcopy(task["target"]),
            "appliesTo": deepcopy(task["appliesTo"]),
            "result": {"kind": kind, "value": "unknown"},
            "locator": locator,
            "reportFacts": None,
            "review": {"status": "pending"},
        },
        "conflictReasons": ["<若结论为unknown则必填原因；否则为空数组>"],
    }


def build_stateless_prompt_payload(task):
    """Construct a completely isolated, single-question, de-identified prompt JSON."""
    return {
        "schemaVersion": 1,
        "promptVersion": PROMPT_VERSION,
        "questionId": task["questionId"],
        "extractability": "text_ok",
        "statelessRule": "仅依据本文件单题上下文与单份匿名切片独立输出闭合 JSON，禁止借用其他页、其他车型或对话历史信息。",
        "instructions": STAGE08_PROMPT_TEMPLATE,
        "responseTemplate": _build_response_template(task),
        "task": _build_deidentified_task_context(task),
        "slice": task["text"],
    }


def build_stateless_prompt_text(task, slice_text):
    prompt = _build_deidentified_task_context(task)
    prompt["slice"] = slice_text
    return STAGE08_PROMPT_TEMPLATE + "\n" + extract.encode(prompt).decode("utf-8")


def scan_private_input(text, *, secret_key=None):
    if (secret_key and secret_key in text) or _PRIVATE_INPUT_RE.search(text):
        raise extract.AdapterFailure("PRIVATE_INPUT")


def scan_private_output(raw_bytes, *, secret_key=None):
    if secret_key and secret_key.encode("utf-8") in raw_bytes:
        raise extract.AdapterFailure("PRIVATE_OUTPUT")
    decoded = raw_bytes.decode("utf-8", errors="ignore")
    if _PRIVATE_OUTPUT_RE.search(decoded):
        raise extract.AdapterFailure("PRIVATE_OUTPUT")


def prepare_run(run_dir, *, repo_root=None, base_commit=None, expected_catalog_sha256=None, catalog_path=None):
    """Validate manifest, classify pages, and emit isolated single-question prompts."""
    root = validate_external_run_dir(run_dir, repo_root=repo_root)
    base = load_baseline(
        repo_root=repo_root,
        base_commit=base_commit,
        expected_catalog_sha256=expected_catalog_sha256,
        catalog_path=catalog_path,
    )
    tasks = validate_stage08_manifest(root, base["cars"], repo_root=repo_root)
    prompts_dir = external_path(root, "prompts", repo_root=repo_root)
    prompts_dir.mkdir(exist_ok=True)

    counts = {mode: 0 for mode in VALID_EXTRACTABILITY}
    questions = []
    expected_prompt_names = set()
    for q, task in tasks.items():
        mode = task["extractability"]
        counts[mode] += 1
        prompt_rel = None
        prompt_file = external_path(root, "prompts", q + ".json", repo_root=repo_root)
        if mode == "text_ok":
            payload = build_stateless_prompt_payload(task)
            _write_bytes_safe(
                prompt_file,
                json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n",
            )
            prompt_rel = f"prompts/{q}.json"
            expected_prompt_names.add(prompt_file.name.casefold())
        elif prompt_file.exists():
            prompt_file.unlink()

        questions.append({
            "questionId": q,
            "carId": task["carId"],
            "extractability": mode,
            "status": "ready_for_extract" if mode == "text_ok" else "manual_visual_required",
            "promptFile": prompt_rel,
            "fallbackMessage": task["fallbackMessage"],
        })

    for existing in list(prompts_dir.iterdir()):
        if existing.suffix.lower() == ".json" and existing.name.casefold() not in expected_prompt_names:
            extract._plain_path(existing)
            existing.unlink()

    prepared = {
        "schemaVersion": 1,
        "promptVersion": PROMPT_VERSION,
        "baseCommit": base["baseCommit"],
        "catalogSha256": base["catalogSha256"],
        "manifestDigest": next(iter(tasks.values()))["manifestDigest"],
        "summary": {
            "total": len(tasks),
            "promptCount": counts["text_ok"],
            "manualVisualCount": len(tasks) - counts["text_ok"],
            "byExtractability": counts,
        },
        "questions": questions,
    }
    _write_bytes_safe(
        external_path(root, "prepared.json", repo_root=repo_root),
        json.dumps(prepared, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n",
    )
    return prepared


class Stage08OfflineAdapter(extract.Adapter):
    """Zero-key offline replay/manual adapter supporting flat or round-nested paths."""

    folder = "replay"

    def __init__(self, run_dir, *, round_no=None, repo_root=None):
        self.repo_root = ROOT if repo_root is None else repo_root
        self.root = validate_external_run_dir(run_dir, repo_root=self.repo_root)
        if round_no is not None:
            require(type(round_no) is int and round_no >= 1, "round must be positive integer")
        self.round_no = round_no

    def extract(self, task, slices):
        start = time.monotonic()
        qid = task["questionId"]
        if self.round_no is not None:
            candidates = [
                external_path(self.root, self.folder, str(self.round_no), qid + ".json", repo_root=self.repo_root),
            ]
        else:
            candidates = [
                external_path(self.root, self.folder, qid + ".json", repo_root=self.repo_root),
                external_path(self.root, self.folder, "1", qid + ".json", repo_root=self.repo_root),
            ]

        target = None
        for path in candidates:
            if path.exists():
                target = path
                break
        if target is None:
            raise extract.AdapterFailure("MISSING_RESPONSE")
        if target.stat().st_size > MAX_BUNDLE_BYTES:
            raise extract.AdapterFailure("INVALID_RESPONSE")
        raw = target.read_bytes()
        scan_private_output(raw)
        return raw, {}, int((time.monotonic() - start) * 1000)


class Stage08ManualAdapter(Stage08OfflineAdapter):
    folder = "manual"


class _Stage08NetworkMixin:
    """Stateless, fail-closed network execution reusing trial_extract adapters & quotas."""

    def __init__(
        self,
        run_dir,
        model,
        *,
        allow_network=False,
        max_rpm=1,
        max_rpd=20,
        endpoint=None,
        input_per_million=None,
        output_per_million=None,
        repo_root=None,
    ):
        self.repo_root = ROOT if repo_root is None else repo_root
        self.root = validate_external_run_dir(run_dir, repo_root=self.repo_root)
        self.model = model
        self.enabled = allow_network is True
        self.max_rpm, self.max_rpd = max_rpm, max_rpd
        self.endpoint = endpoint
        self.rates = (input_per_million, output_per_million)
        require(
            all(rate is None or (contract.number(rate) and rate >= 0) for rate in self.rates),
            "invalid token prices",
        )

    def reserve(self):
        now = time.time()
        calls = _read_rows_safe(self.root, "requests.jsonl", repo_root=self.repo_root)
        for limit, seconds, code in ((self.max_rpd, 86400, "RPD"), (self.max_rpm, 60, "RPM")):
            if type(limit) is not int or limit < 0 or sum(now - row["time"] < seconds for row in calls) >= limit:
                raise extract.AdapterFailure(code)
        _append_row_safe(self.root, "requests.jsonl", {"time": now}, repo_root=self.repo_root)

    def extract(self, task, slices):
        if not self.enabled or task.get("networkApproved") is not True:
            raise extract.AdapterFailure("OFFLINE")
        key = os.environ.get(self.key_variable)
        if not key:
            raise extract.AdapterFailure("NO_KEY")
        text = build_stateless_prompt_text(task, slices)
        scan_private_input(text, secret_key=key)
        try:
            req = self.make_request(text, key)
        except ValueError:
            raise extract.AdapterFailure("INVALID_CONFIG") from None
        self.reserve()
        start = time.monotonic()
        try:
            with extract.request.build_opener(extract._NoRedirect()).open(req, timeout=30) as reply:
                raw = reply.read(MAX_BUNDLE_BYTES + 1)
        except error.HTTPError as exc:
            exc.close()
            raise extract.AdapterFailure("HTTP_" + str(exc.code)) from None
        except TimeoutError:
            raise extract.AdapterFailure("TIMEOUT") from None
        except (OSError, ValueError, HTTPException):
            raise extract.AdapterFailure("NETWORK_FAILURE") from None

        if len(raw) > MAX_BUNDLE_BYTES:
            raise extract.AdapterFailure("INVALID_RESPONSE")
        scan_private_output(raw, secret_key=key)
        try:
            content, usage = self.unpack(load_json_strict(raw))
            content_bytes = content.encode("utf-8")
            scan_private_output(content_bytes, secret_key=key)
            scan_private_output(extract.encode(usage), secret_key=key)
            tokens = usage["tokenUsage"]
            contract.check_def(tokens, "usage")
            if None not in self.rates and None not in (tokens["input"], tokens["output"]):
                usage["estimatedCostUsd"] = (
                    tokens["input"] * self.rates[0] + tokens["output"] * self.rates[1]
                ) / 1_000_000
            return content_bytes, usage, int((time.monotonic() - start) * 1000)
        except extract.AdapterFailure:
            raise
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
            return raw, {"wireError": True}, int((time.monotonic() - start) * 1000)


class Stage08GeminiAdapter(_Stage08NetworkMixin, extract.GeminiFreeAdapter):
    key_variable = "GEMINI_API_KEY"


class Stage08OpenAIAdapter(_Stage08NetworkMixin, extract.OpenAICompatAdapter):
    key_variable = "OPENAI_API_KEY"


def _make_manual_item(item_id, task, *, status, code, fallback_message):
    kind = _expected_result_kind(task["target"])
    return {
        "itemId": item_id,
        "questionId": task["questionId"],
        "extractability": task["extractability"],
        "status": status,
        "target": deepcopy(task["target"]),
        "appliesTo": None,
        "effectiveResult": {"kind": kind, "value": "unknown"},
        "rawResult": None,
        "locator": None,
        "reportFacts": None,
        "ruleFlags": [],
        "conflictReasons": [code],
        "review": {"status": "pending"},
        "fallbackMessage": fallback_message,
    }


def _sanitize_failure_code(exc):
    if isinstance(exc, extract.AdapterFailure):
        code = str(exc)
        if re.fullmatch(r"[A-Z0-9_]{1,40}", code):
            return code
        return "ADAPTER_FAILURE"
    if isinstance(exc, FileNotFoundError):
        return "MISSING_RESPONSE"
    if isinstance(exc, OSError):
        return "IO_FAILURE"
    return "INVALID_RESPONSE"


def _enforce_effective_invariants(effective, pred, flags, reasons):
    """Apply Stage 06/V1 determinacy checks; downgrade conservatively if inconsistent."""
    if flags:
        effective["result"] = {"kind": pred["result"]["kind"], "value": "unknown"}
        effective["reportFacts"] = None
        return flags, effective, reasons

    try:
        scope = (effective["appliesTo"] or {}).get("scope", {"kind": "unknown"})
        contract.v1._result(effective["target"]["fieldKey"], effective["result"], scope)
        if contract.definite(effective):
            require(effective["locator"] is not None, "determinate prediction without locator")
            if "reportKey" not in effective["target"]:
                require(scope["kind"] != "unknown", "missing scope")
                if effective["result"]["value"] == "standard":
                    require(scope["kind"] == "all", "standard requires all trims")
                if effective["target"]["fieldKey"].endswith("baseCount"):
                    require(scope["kind"] == "entry", "baseCount requires entry trim")
    except (ValueError, KeyError, TypeError):
        flags = list(dict.fromkeys([*flags, "SCOPE_GAP"]))
        reasons = list(dict.fromkeys([*reasons, "SCOPE_GAP"]))
        effective["result"] = {"kind": pred["result"]["kind"], "value": "unknown"}
        effective["reportFacts"] = None
        effective["appliesTo"] = None
    return flags, effective, reasons


def run_pipeline(
    run_dir,
    adapter,
    model_name,
    *,
    adapter_mode="replay",
    question=None,
    repo_root=None,
    base_commit=None,
    expected_catalog_sha256=None,
    catalog_path=None,
):
    """Run stateless per-question extraction with strict failure isolation."""
    root = validate_external_run_dir(run_dir, repo_root=repo_root)
    safe_text(model_name, 120)
    require(adapter_mode in VALID_ADAPTER_MODES, "invalid adapterMode")
    base = load_baseline(
        repo_root=repo_root,
        base_commit=base_commit,
        expected_catalog_sha256=expected_catalog_sha256,
        catalog_path=catalog_path,
    )
    cars = base["cars"]
    tasks = validate_stage08_manifest(root, cars, repo_root=repo_root)
    require(question is None or question in tasks, "unknown questionId")

    raw_dir = external_path(root, "raw", repo_root=repo_root)
    raw_dir.mkdir(exist_ok=True)

    manifest_digest = next(iter(tasks.values()))["manifestDigest"]
    manifest_car_ids = list(dict.fromkeys(t["carId"] for t in tasks.values()))
    current_target_car_id = manifest_car_ids[0] if len(manifest_car_ids) == 1 else None

    state_path = external_path(root, "run_state.json", repo_root=repo_root)
    merged_by_q = None
    if question is not None and state_path.exists():
        prev_state = load_json_strict(state_path.read_bytes())
        require(type(prev_state) is dict, "invalid existing run_state.json")
        require(prev_state.get("schemaVersion") == 1, "incompatible run_state schemaVersion")
        require(prev_state.get("baseCommit") == base["baseCommit"], "run_state baseCommit mismatch")
        require(prev_state.get("catalogSha256") == base["catalogSha256"], "run_state catalogSha256 mismatch")
        require(prev_state.get("manifestDigest") == manifest_digest, "run_state manifestDigest mismatch")
        require(prev_state.get("modelName") == model_name, "run_state modelName mismatch")
        require(prev_state.get("promptVersion") == PROMPT_VERSION, "run_state promptVersion mismatch")
        require(prev_state.get("adapterMode") == adapter_mode, "run_state adapterMode mismatch")
        require(
            "targetCarId" in prev_state and prev_state.get("targetCarId") == current_target_car_id,
            "run_state targetCarId mismatch",
        )
        prev_records = prev_state.get("records")
        require(type(prev_records) is list, "invalid existing run_state records")
        merged_by_q = {}
        for row in prev_records:
            require(type(row) is dict and type(row.get("item")) is dict, "invalid existing run_state row")
            pq = row["item"].get("questionId")
            require(isinstance(pq, str) and pq in tasks and pq not in merged_by_q, "incompatible existing questionId")
            require(row.get("carId") == tasks[pq]["carId"], "run_state targetCarId mismatch")
            merged_by_q[pq] = deepcopy(row)

    records = []
    quota_stop_code = None
    manifest_pos = {qk: idx for idx, qk in enumerate(tasks, start=1)}

    for q, task in tasks.items():
        if question is not None and question != q:
            continue
        item_id = f"cand_{manifest_pos[q]:03d}"
        run_id = uuid4().hex

        log = {
            "runId": run_id,
            "itemId": item_id,
            "questionId": q,
            "carId": task["carId"],
            "fieldFamily": task["fieldFamily"],
            "sourceDigest": task["sourceDigest"],
            "manifestDigest": task["manifestDigest"],
            "extractability": task["extractability"],
            "modelName": model_name,
            "promptVersion": PROMPT_VERSION,
            "adapterMode": adapter_mode,
            "tokenUsage": None,
            "estimatedCostUsd": None,
            "latencyMs": 0,
        }

        # Redline: non-text_ok slices must NEVER be fed to a text model adapter.
        if task["extractability"] != "text_ok":
            code = task["extractability"].upper()
            item = _make_manual_item(
                item_id,
                task,
                status="manual_visual_required",
                code=code,
                fallback_message=task["fallbackMessage"],
            )
            log.update(status="manual_visual_required", failure=code, manualRequired=True)
            _append_row_safe(root, "usage.jsonl", log, repo_root=repo_root)
            records.append({"carId": task["carId"], "item": item})
            continue

        # Quota/rate-limit guard: halt further external calls once triggered, keep prior results.
        if quota_stop_code is not None:
            item = _make_manual_item(
                item_id,
                task,
                status="manual_required",
                code=quota_stop_code,
                fallback_message=_failure_fallback_message(quota_stop_code, task["page"]),
            )
            log.update(status="manual_required", failure=quota_stop_code, manualRequired=True)
            _append_row_safe(root, "usage.jsonl", log, repo_root=repo_root)
            records.append({"carId": task["carId"], "item": item})
            continue

        start = time.monotonic()
        try:
            raw, usage, elapsed = adapter.extract(task, task["text"])
            scan_private_output(raw)
            log.update(latencyMs=elapsed, rawDigest=extract.digest(raw))
            _write_bytes_safe(external_path(root, "raw", run_id + ".json", repo_root=repo_root), raw)
            require(not usage.get("wireError"), "bad provider response")
            log.update(tokenUsage=usage.get("tokenUsage"), estimatedCostUsd=usage.get("estimatedCostUsd"))

            response = load_json_strict(raw)
            contract.validate_response(response)
            pred = response["prediction"]
            flags, effective, reasons = contract.evaluate_prediction_rules(
                pred,
                task,
                raw_snippet=(pred["locator"] or {}).get("excerpt"),
                conflict_reasons=response["conflictReasons"],
                car=cars[task["carId"]],
            )
            if "TARGET_MISMATCH" in flags:
                target_flags = list(dict.fromkeys(flags))
                target_reasons = list(dict.fromkeys([*reasons, "TARGET_MISMATCH"]))
                item = _make_manual_item(
                    item_id,
                    task,
                    status="manual_required",
                    code="TARGET_MISMATCH",
                    fallback_message=(
                        f"模型返回目标字段与原题不符，已锁定原题目标并转为人工复核，请对照{_page_ref(task['page'])}人工核填"
                    ),
                )
                item["ruleFlags"] = target_flags
                item["conflictReasons"] = target_reasons
                log.update(
                    status="manual_required",
                    failure="TARGET_MISMATCH",
                    ruleFlags=target_flags,
                    manualRequired=True,
                )
            else:
                flags, effective, reasons = _enforce_effective_invariants(effective, pred, flags, reasons)
                fallback_msg = (
                    f"已触发规则降级，请对照{_page_ref(task['page'])}人工核对" if flags else None
                )
                item = {
                    "itemId": item_id,
                    "questionId": q,
                    "extractability": "text_ok",
                    "status": "ready",
                    "target": deepcopy(effective["target"]),
                    "appliesTo": deepcopy(effective["appliesTo"]),
                    "effectiveResult": deepcopy(effective["result"]),
                    "rawResult": deepcopy(pred["result"]),
                    "locator": deepcopy(effective["locator"]),
                    "reportFacts": deepcopy(effective["reportFacts"]),
                    "ruleFlags": flags,
                    "conflictReasons": reasons,
                    "review": {"status": "pending"},
                    "fallbackMessage": fallback_msg,
                }
                log.update(status="ready", ruleFlags=flags, manualRequired=bool(flags))
        except (extract.AdapterFailure, OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
            code = _sanitize_failure_code(exc)
            if code in QUOTA_STOP_CODES:
                quota_stop_code = code
            item = _make_manual_item(
                item_id,
                task,
                status="manual_required",
                code=code,
                fallback_message=_failure_fallback_message(code, task["page"]),
            )
            log.update(
                status="manual_required",
                failure=code,
                manualRequired=True,
                latencyMs=int((time.monotonic() - start) * 1000),
            )

        _append_row_safe(root, "usage.jsonl", log, repo_root=repo_root)
        records.append({"carId": task["carId"], "item": item})

    if merged_by_q is not None:
        for row in records:
            merged_by_q[row["item"]["questionId"]] = row
        final_records = []
        for q_key in tasks:
            if q_key in merged_by_q:
                merged_row = deepcopy(merged_by_q[q_key])
                merged_row["item"]["itemId"] = f"cand_{len(final_records) + 1:03d}"
                final_records.append(merged_row)
    else:
        final_records = records

    status_counts = {
        s: sum(1 for r in final_records if r["item"]["status"] == s)
        for s in VALID_ITEM_STATUS
    }
    state = {
        "schemaVersion": 1,
        "baseCommit": base["baseCommit"],
        "catalogSha256": base["catalogSha256"],
        "manifestDigest": manifest_digest,
        "targetCarId": current_target_car_id,
        "modelName": model_name,
        "promptVersion": PROMPT_VERSION,
        "adapterMode": adapter_mode,
        "statusCounts": status_counts,
        "records": final_records,
    }
    _write_bytes_safe(
        state_path,
        json.dumps(state, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n",
    )
    return state


def validate_stage08_bundle(bundle, *, expected_car_id=None, max_items=MAX_BUNDLE_ITEMS):
    """Independent zero-trust validator for Stage08CandidateBundleV1.

    Accepts either a parsed dict or raw JSON str/bytes (enforcing strict JSON
    parsing: no duplicate keys, no NaN/Inf, no lone surrogates, <= 1 MiB).
    Returns a validated deep copy of the bundle dict, or raises ValueError.
    """
    require(type(max_items) is int and 1 <= max_items <= MAX_BUNDLE_ITEMS, "invalid max_items")
    if isinstance(bundle, bytes):
        require(0 < len(bundle) <= MAX_BUNDLE_BYTES, "bundle exceeds size limit")
        obj = load_json_strict(bundle)
    elif isinstance(bundle, str):
        raw = bundle.encode("utf-8")
        require(0 < len(raw) <= MAX_BUNDLE_BYTES, "bundle exceeds size limit")
        obj = load_json_strict(raw)
    elif type(bundle) is dict:
        try:
            encoded = json.dumps(bundle, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ValueError("non-JSON or non-finite bundle value") from exc
        require(0 < len(encoded) <= MAX_BUNDLE_BYTES, "bundle exceeds size limit")
        obj = deepcopy(bundle)
    else:
        raise ValueError("bundle must be a JSON object")

    require(type(obj) is dict, "bundle must be an object")
    require(set(obj.keys()) == BUNDLE_KEYS, "bundle keys mismatch")

    require(type(obj["schemaVersion"]) is int and obj["schemaVersion"] == BUNDLE_SCHEMA_VERSION, "invalid schemaVersion")
    require(type(obj["bundleKind"]) is str and obj["bundleKind"] == BUNDLE_KIND, "invalid bundleKind")
    base_commit = obj["baseCommit"]
    require(
        type(base_commit) is str and bool(SHA40_RE.fullmatch(base_commit)) and base_commit != "0" * 40,
        "invalid baseCommit",
    )

    target_car_id = obj["targetCarId"]
    require(type(target_car_id) is str and bool(CAR_ID_RE.fullmatch(target_car_id)), "invalid targetCarId")
    safe_text(target_car_id, 120)
    if expected_car_id is not None:
        require(target_car_id == expected_car_id, "targetCarId mismatch")

    generated_at = obj["generatedAt"]
    require(type(generated_at) is str and bool(ISO_UTC_RE.fullmatch(generated_at)), "invalid generatedAt")
    datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ")

    safe_text(obj["modelName"], 120)
    safe_text(obj["promptVersion"], 120)
    require(type(obj["adapterMode"]) is str and obj["adapterMode"] in VALID_ADAPTER_MODES, "invalid adapterMode")

    items = obj["items"]
    require(type(items) is list and 1 <= len(items) <= max_items, "invalid items count")

    seen_item_ids = set()
    seen_question_ids = set()

    for idx, item in enumerate(items):
        prefix = f"items[{idx}]"
        require(type(item) is dict and set(item.keys()) == ITEM_KEYS, f"{prefix} keys mismatch")

        item_id = item["itemId"]
        require(
            type(item_id) is str and bool(ITEM_ID_RE.fullmatch(item_id)) and item_id.casefold() not in seen_item_ids,
            f"{prefix} invalid or duplicate itemId",
        )
        seen_item_ids.add(item_id.casefold())

        qid = item["questionId"]
        require(
            type(qid) is str and bool(QUESTION_ID_RE.fullmatch(qid)) and qid.casefold() not in seen_question_ids,
            f"{prefix} invalid or duplicate questionId",
        )
        seen_question_ids.add(qid.casefold())

        extractability = item["extractability"]
        require(type(extractability) is str and extractability in VALID_EXTRACTABILITY, f"{prefix} invalid extractability")

        status = item["status"]
        require(type(status) is str and status in VALID_ITEM_STATUS, f"{prefix} invalid status")

        if extractability != "text_ok":
            require(status == "manual_visual_required", f"{prefix} non-text_ok must be manual_visual_required")
        if status == "manual_visual_required":
            require(extractability != "text_ok", f"{prefix} manual_visual_required requires non-text_ok")

        # Strict pending-only review guard.
        review = item["review"]
        contract.check_def(review, "review", f"{prefix}.review")
        require(review == {"status": "pending"}, f"{prefix} review must be pending only")

        # Target & expected result kind.
        target = item["target"]
        contract.check_def(target, "target", f"{prefix}.target")
        if "reportKey" in target:
            safe_text(target["reportKey"], 120)
        expected_kind = _expected_result_kind(target)

        # appliesTo
        applies_to = item["appliesTo"]
        if applies_to is not None:
            contract.check_def(applies_to, "subject", f"{prefix}.appliesTo")

        # effectiveResult & rawResult
        eff = item["effectiveResult"]
        contract.check_def(eff, "result", f"{prefix}.effectiveResult")
        require(eff["kind"] == expected_kind, f"{prefix} effectiveResult kind mismatch")

        raw_res = item["rawResult"]
        if raw_res is not None:
            contract.check_def(raw_res, "result", f"{prefix}.rawResult")
            require(raw_res["kind"] == expected_kind, f"{prefix} rawResult kind mismatch")
        if status == "ready":
            require(raw_res is not None, f"{prefix} ready item requires rawResult")
        else:
            require(raw_res is None, f"{prefix} non-ready item must have null rawResult")

        # locator & reportFacts
        locator = item["locator"]
        if locator is not None:
            contract.check_def(locator, "locator", f"{prefix}.locator")
            contract._safe_locator(locator)

        facts = item["reportFacts"]
        if facts is not None:
            require("reportKey" in target, f"{prefix} reportFacts without reportKey")
            contract.check_def(facts, "facts", f"{prefix}.reportFacts")
            for text_val in (facts["sampleTrim"], facts["protocolVersion"], *facts["dimensions"]):
                safe_text(text_val, 120)

        # ruleFlags & conflictReasons
        rule_flags = item["ruleFlags"]
        require(type(rule_flags) is list, f"{prefix} ruleFlags must be list")
        seen_flags = set()
        for flag in rule_flags:
            require(type(flag) is str and bool(RULE_FLAG_RE.fullmatch(flag)) and flag not in seen_flags,
                    f"{prefix} invalid or duplicate ruleFlag")
            safe_text(flag, 64)
            seen_flags.add(flag)

        reasons = item["conflictReasons"]
        require(type(reasons) is list, f"{prefix} conflictReasons must be list")
        seen_reasons = set()
        for reason in reasons:
            require(type(reason) is str and reason not in seen_reasons, f"{prefix} invalid or duplicate conflictReason")
            safe_text(reason, 120)
            seen_reasons.add(reason)

        # fallbackMessage
        fallback_msg = item["fallbackMessage"]
        if fallback_msg is not None:
            safe_text(fallback_msg, 160)
        if status != "ready":
            require(isinstance(fallback_msg, str) and bool(fallback_msg), f"{prefix} non-ready requires fallbackMessage")

        # Mandatory downgrade & non-ready invariants.
        if "TARGET_MISMATCH" in rule_flags:
            require(status == "manual_required", f"{prefix} TARGET_MISMATCH must be manual_required")
        if rule_flags or status != "ready":
            require(eff["value"] == "unknown", f"{prefix} downgraded or non-ready item must be unknown")
            require(facts is None, f"{prefix} downgraded or non-ready item must not carry reportFacts")
        if status != "ready":
            require(locator is None and applies_to is None, f"{prefix} non-ready item must not carry locator/appliesTo")
        if eff["value"] == "unknown":
            require(bool(reasons) or bool(rule_flags), f"{prefix} unknown item requires conflictReasons or ruleFlags")

        # Validate effective prediction via trial_contract and determinacy rules.
        synth_pred = {
            "target": target,
            "appliesTo": applies_to,
            "result": eff,
            "locator": locator,
            "reportFacts": facts,
            "review": review,
        }
        contract.validate_prediction(synth_pred)
        scope = (applies_to or {}).get("scope", {"kind": "unknown"})
        contract.v1._result(target["fieldKey"], eff, scope)
        if contract.definite(synth_pred):
            require(locator is not None, f"{prefix} determinate item requires locator")
            if "reportKey" not in target:
                require(scope["kind"] != "unknown", f"{prefix} determinate domestic item requires scope")
                if eff["value"] == "standard":
                    require(scope["kind"] == "all", f"{prefix} standard requires all scope")
                if target["fieldKey"].endswith("baseCount"):
                    require(scope["kind"] == "entry", f"{prefix} baseCount requires entry scope")

    return obj


def pack_bundle(run_dir, out_path, *, car_id=None, generated_at=None, repo_root=None):
    """Build, validate, and write a sanitized Stage08CandidateBundleV1 JSON outside the repo."""
    root = validate_external_run_dir(run_dir, repo_root=repo_root)
    out_file = validate_external_file(out_path, repo_root=repo_root)
    state_path = external_path(root, "run_state.json", repo_root=repo_root)
    require(state_path.exists(), "missing run_state.json; run extraction first")
    state = load_json_strict(state_path.read_bytes())
    records = state.get("records")
    require(type(records) is list and bool(records), "empty run_state records")

    available_cars = list(dict.fromkeys(row["carId"] for row in records))
    if car_id is not None:
        target_car_id = car_id
        selected = [deepcopy(row["item"]) for row in records if row["carId"] == target_car_id]
    else:
        require(len(available_cars) == 1, "multiple cars in run_state; specify --car-id")
        target_car_id = available_cars[0]
        selected = [deepcopy(row["item"]) for row in records]

    require(bool(selected), "no items matched targetCarId")
    for idx, item in enumerate(selected, start=1):
        item["itemId"] = f"cand_{idx:03d}"

    timestamp = (
        generated_at
        if generated_at is not None
        else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    bundle = {
        "schemaVersion": BUNDLE_SCHEMA_VERSION,
        "bundleKind": BUNDLE_KIND,
        "baseCommit": state["baseCommit"],
        "targetCarId": target_car_id,
        "generatedAt": timestamp,
        "modelName": state["modelName"],
        "promptVersion": state["promptVersion"],
        "adapterMode": state["adapterMode"],
        "items": selected,
    }
    validated = validate_stage08_bundle(bundle, expected_car_id=target_car_id)
    _write_bytes_safe(
        out_file,
        json.dumps(validated, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n",
    )
    return validated


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("directory")
    p_prep.add_argument("--base-commit")
    p_prep.add_argument("--expected-catalog-sha256")

    p_run = sub.add_parser("run")
    p_run.add_argument("directory")
    p_run.add_argument("--model", required=True)
    p_run.add_argument("--adapter", choices=VALID_ADAPTER_MODES, default="replay")
    p_run.add_argument("--round", type=int, default=None)
    p_run.add_argument("--question")
    p_run.add_argument("--allow-network", action="store_true")
    p_run.add_argument("--endpoint")
    p_run.add_argument("--max-rpm", type=int, default=1)
    p_run.add_argument("--max-rpd", type=int, default=20)
    p_run.add_argument("--input-per-million", type=float)
    p_run.add_argument("--output-per-million", type=float)
    p_run.add_argument("--base-commit")
    p_run.add_argument("--expected-catalog-sha256")

    p_pack = sub.add_parser("pack")
    p_pack.add_argument("directory")
    p_pack.add_argument("--out", required=True)
    p_pack.add_argument("--car-id")
    p_pack.add_argument("--generated-at")

    p_val = sub.add_parser("validate-bundle")
    p_val.add_argument("bundle")
    p_val.add_argument("--car-id")

    args = parser.parse_args(argv)
    try:
        if args.action == "prepare":
            res = prepare_run(
                args.directory,
                base_commit=args.base_commit,
                expected_catalog_sha256=args.expected_catalog_sha256,
            )
            print(json.dumps(res["summary"], ensure_ascii=False))
            return 0

        if args.action == "run":
            if args.adapter == "replay":
                adapter = Stage08OfflineAdapter(args.directory, round_no=args.round)
            elif args.adapter == "manual":
                adapter = Stage08ManualAdapter(args.directory, round_no=args.round)
            elif args.adapter == "gemini":
                adapter = Stage08GeminiAdapter(
                    args.directory,
                    args.model,
                    allow_network=args.allow_network,
                    endpoint=args.endpoint,
                    max_rpm=args.max_rpm,
                    max_rpd=args.max_rpd,
                    input_per_million=args.input_per_million,
                    output_per_million=args.output_per_million,
                )
            else:
                adapter = Stage08OpenAIAdapter(
                    args.directory,
                    args.model,
                    allow_network=args.allow_network,
                    endpoint=args.endpoint,
                    max_rpm=args.max_rpm,
                    max_rpd=args.max_rpd,
                    input_per_million=args.input_per_million,
                    output_per_million=args.output_per_million,
                )
            state = run_pipeline(
                args.directory,
                adapter,
                args.model,
                adapter_mode=args.adapter,
                question=args.question,
                base_commit=args.base_commit,
                expected_catalog_sha256=args.expected_catalog_sha256,
            )
            counts = {s: sum(1 for r in state["records"] if r["item"]["status"] == s) for s in VALID_ITEM_STATUS}
            print(json.dumps({"total": len(state["records"]), "statusCounts": counts}, ensure_ascii=False))
            return 0

        if args.action == "pack":
            bundle = pack_bundle(args.directory, args.out, car_id=args.car_id, generated_at=args.generated_at)
            print(json.dumps({"targetCarId": bundle["targetCarId"], "items": len(bundle["items"])}, ensure_ascii=False))
            return 0

        if args.action == "validate-bundle":
            path = extract._plain_path(Path(args.bundle))
            require(path.is_file(), "bundle file not found")
            validated = validate_stage08_bundle(path.read_bytes(), expected_car_id=args.car_id)
            print(json.dumps({"valid": True, "targetCarId": validated["targetCarId"], "items": len(validated["items"])},
                             ensure_ascii=False))
            return 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        print("Stage 08 pipeline rejected invalid input or unsafe path.", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
