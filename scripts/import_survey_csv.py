#!/usr/bin/env python3
"""腾讯问卷原始导出 CSV 解析与防误合并审核清单生成器（纯标准库精简版）。"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import unicodedata
import zipfile
import zlib
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from external_paths import external_path

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON, LINKS_TS = ROOT / "src" / "data" / "cars.json", ROOT / "src" / "config" / "links.ts"
BLACKLIST_JSON = ROOT / "scripts" / "discontinued_blacklist.json"
INBOX_DIR = ROOT.parent / ".safecar-atlas-survey-inbox"
PROCESSED_IDS_FILE = INBOX_DIR / ".processed_ids.json"
FALLBACK_SURVEY_ID, STATE_SCHEMA_VERSION = "28964187", 2
SURVEY_ID_RE, CSV_SURVEY_PREFIX_RE = re.compile(r"^[0-9]{1,32}$"), re.compile(r"^([0-9]{1,32})_")
SPLIT_VOLUME_RE = re.compile(r"^(?:_part\d+|\.part\d+|_vol\d+|\(\d+\))$", re.I)

# 精确业务列与附件列白名单（严禁读取或回显 IP / UA / 设备 / 微信 OpenID 等隐私列）
COL_RID, COL_START, COL_END = "编号", "开始答题时间", "结束答题时间"
COL_TYPE, COL_CAR, COL_CONTENT = "1.提交类型", "2.品牌、车型及具体年款配置", "3.核心资料或纠错说明"
COL_REF, COL_NICK = "5.官方报告或参考链接", "6.群内昵称（用于网站贡献者署名）"
REQUIRED_CSV_HEADERS = (COL_RID, COL_CAR, COL_CONTENT)
ALLOWED_BUSINESS_HEADERS = frozenset({COL_RID, COL_START, COL_END, COL_TYPE, COL_CAR, COL_CONTENT, COL_REF, COL_NICK})
ALLOWED_ATTACHMENT_HEADERS = frozenset({"4.上传截图", "4.上传截图（可选）", "4.上传截图（选填）", "4.上传图片", "4.上传附件", "4.上传证据图", "上传截图"})
ALLOWED_ATTACHMENT_SUBQ_RE = re.compile(r"^4\.\d+\s*\.?\s*上传截图$")

_URL_STOP = r"\s<>\"\[\]）】），；。！？"
_URL_PIECE = rf"(?:\[[^{_URL_STOP}]*\]|[^{_URL_STOP}])"
_URL_HOST = rf"(?:\[[0-9a-fA-F:.]+(?:\])?|[^{_URL_STOP}/])"
HYPERLINK_RE = re.compile(r'=Hyperlink\(\s*"([^"]+)"\s*[,，]\s*"([^"]*)"\s*\)', re.I)
URL_TOKEN_RE = re.compile(rf"https?://{_URL_HOST}{_URL_PIECE}*", re.I)

VALID_CAR_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)+$")
_ID_TOK = r"[^\s|｜,，;；)\]）】}>\"'`。、！？]+"
CLIPBOARD_TAG_RE = re.compile(rf"\[车安图鉴纠错\]\s*ID\s*[:：]\s*({_ID_TOK})?", re.I)
EXPLICIT_ID_RE = re.compile(
    rf"(?:(?<![a-zA-Z0-9_])(?:car[_\s-]?id|车型\s*id|车辆\s*id|图鉴\s*id)"
    rf"|(?:^|[\s|｜,，;；:：、/(\[（【])id)\s*[:：=][ \t]*({_ID_TOK})?",
    re.I,
)
SITE_ALLOWED_HOSTS = frozenset({"safecar.dpdns.org", "www.safecar.dpdns.org"})
# 路由时按括号层次整段遮蔽 URL。附件 URL 仍按 v2 规则分词。
ROUTE_URL_START_RE = re.compile(
    rf"(?P<full>[a-zA-Z][a-zA-Z0-9+.-]*://{_URL_HOST})"
    rf"|(?P<proto_rel>(?<![a-zA-Z0-9+.-/])//{_URL_HOST})"
    r"|(?P<bare>(?:^|(?<=[\s(\[（【<\"'，,；;：:]))(?:www\.)?safecar\.dpdns\.org[/?])"
    r"|(?P<rel>(?:^|(?<=[\s(\[（【<\"'，,；;：:]))/?\?(?=\S))",
    re.I,
)
URL_BRACKETS = {"[": "]", "(": ")", "{": "}", "（": "）", "【": "】", "“": "”"}
CORRECTED_MODEL_RE = re.compile(
    r"(?:实际为|实际是|应为|应是|更正为|修正为)\s*[:：]?\s*([a-zA-Z][a-zA-Z0-9]{1,7}[+#]?)(?![a-zA-Z0-9_+#-])"
)
YEAR_PATTERNS = (
    (re.compile(r"(?<!\d)(20(?:1\d|2\d|3[0-5]))\s*(?:款|年款)|(?<![a-zA-Z0-9])MY\s*(20(?:1\d|2\d|3[0-5]))(?!\d)", re.I), False),
    (re.compile(r"(?<!\d)(1\d|2\d|3[0-5])\s*(?:款|年款)|(?<![a-zA-Z0-9])MY\s*(1\d|2\d|3[0-5])(?!\d)", re.I), True),
)
LEADING_YEAR_RE = re.compile(r"^\s*(20(?:1\d|2\d|3[0-5]))(?=\s+[^\d元块万年月日\-/\.])")
EMPTY_BRACKETS_RE = re.compile(r"(?:\(\s*\)|（\s*）|\[\s*\]|【\s*】)")

WINDOWS_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}
)
WINDOWS_ILLEGAL_CHARS = frozenset('<>:"|?*')
MAX_ZIP_FILES, MAX_ZIP_ENTRIES = 500, 2000
MAX_ZIP_ARCHIVE_BYTES = MAX_ZIP_TOTAL_BYTES = 200 * 1024 * 1024
MAX_ZIP_SINGLE_BYTES = 50 * 1024 * 1024
BASENAME_RID_RE = re.compile(r"^(\d+)_")
COMPATIBLE_BRANDS = {
    "吉利": frozenset({"吉利", "吉利银河"}), "吉利银河": frozenset({"吉利", "吉利银河"}),
    "长安": frozenset({"长安", "长安启源"}), "长安启源": frozenset({"长安", "长安启源"}),
}


class SurveyImportError(RuntimeError): ...
class CsvParseError(SurveyImportError): ...
class StateFileError(SurveyImportError): ...
class AttachmentError(SurveyImportError): ...


def validate_survey_id(survey_id: str | None) -> str:
    if not isinstance(survey_id, str) or not SURVEY_ID_RE.fullmatch(survey_id):
        raise SurveyImportError(f"无效的 --survey-id（必须为纯数字）：{survey_id!r}")
    return survey_id


def load_default_survey_id(links_ts: Path | None = None) -> str:
    t = links_ts or LINKS_TS
    m = re.search(r"/s2/(\d+)/", t.read_text(encoding="utf-8")) if t.exists() else None
    return m.group(1) if m else FALLBACK_SURVEY_ID


def load_catalog_cars(cars_json: Path | None = None) -> list[dict[str, Any]]:
    return list(json.loads((cars_json or CARS_JSON).read_text(encoding="utf-8")).get("cars", []))


def load_blacklist_car_ids(blacklist_json: Path | None = None) -> set[str]:
    t = blacklist_json or BLACKLIST_JSON
    return {str(c).strip().lower() for c in json.loads(t.read_text(encoding="utf-8")).get("carIds", []) if str(c).strip()} if t.exists() else set()


def is_whitelisted_attachment_column(header: str) -> bool:
    h = header.strip() if isinstance(header, str) else ""
    return bool(h) and h not in ALLOWED_BUSINESS_HEADERS and (h in ALLOWED_ATTACHMENT_HEADERS or bool(ALLOWED_ATTACHMENT_SUBQ_RE.fullmatch(h)))


# --- 路径安全、受限读文件与原子状态文件 ---

def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(stat.S_ISLNK(st.st_mode) or (reparse and getattr(st, "st_file_attributes", 0) & reparse) or (hasattr(os.path, "isjunction") and os.path.isjunction(path)))


def _validate_output_directory(directory: Path, error_type: type[SurveyImportError]) -> Path:
    """拒绝仓内路径与含符号链接/重解析点的路径，绝不隐式建目录。"""
    try:
        return external_path(directory, ROOT, allow_parent_steps=True)
    except (ValueError, OSError) as exc:
        raise error_type(str(exc)) from exc


def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _read_file_hash(path: Path, max_bytes: int | None = None, *, keep_bytes: bool = True) -> tuple[bytes, str, int]:
    if _is_reparse_or_symlink(path):
        raise AttachmentError(f"拒绝符号链接/目录联接文件：{path.name}")
    with open(path, "rb") as fh:
        st = os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode) or (max_bytes is not None and st.st_size > max_bytes):
            raise AttachmentError(f"文件不是普通文件或体积超限：{path.name}")
        digest, chunks, total = hashlib.sha256(), [], 0
        while chunk := fh.read(65536):
            total += len(chunk)
            if max_bytes is not None and total > max_bytes:
                raise AttachmentError(f"流式读取超限（>{max_bytes}）：{path.name}")
            digest.update(chunk)
            if keep_bytes:
                chunks.append(chunk)
    return (b"".join(chunks) if keep_bytes else b""), digest.hexdigest(), total


def validate_csv_input_path(csv_path: Path, survey_id: str, state_file: Path | None = None) -> None:
    validate_survey_id(survey_id)
    _validate_output_directory(csv_path, CsvParseError)
    if _is_reparse_or_symlink(csv_path) or not csv_path.is_file() or csv_path.suffix.lower() != ".csv":
        raise CsvParseError(f"无效的 .csv 文件或为符号链接：{csv_path}")
    if _same_path(csv_path, state_file or PROCESSED_IDS_FILE):
        raise CsvParseError(f"输入路径与内部状态文件重叠：{csv_path.name}")
    if (m := CSV_SURVEY_PREFIX_RE.match(csv_path.name)) and m.group(1) != survey_id:
        raise SurveyImportError(f"CSV 文件名前缀问卷 ID（{m.group(1)}）与 --survey-id（{survey_id}）不一致")


def _is_sha256(val: Any) -> bool:
    return isinstance(val, str) and len(val) == 64 and all(c in "0123456789abcdef" for c in val.lower())


def load_processed_state(state_file: Path | None = None) -> dict[str, Any]:
    target = state_file or PROCESSED_IDS_FILE
    _validate_output_directory(target.parent, StateFileError)
    if _is_reparse_or_symlink(target):
        raise StateFileError(f"拒绝符号链接/重解析点状态文件：{target.name}")
    if not target.exists():
        return {"schemaVersion": STATE_SCHEMA_VERSION, "records": {}, "legacyIds": set()}
    if not target.is_file():
        raise StateFileError(f"状态路径不是普通文件：{target.name}")
    def _no_dup(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        if len({k for k, _ in pairs}) != len(pairs):
            raise StateFileError(f"JSON 状态文件存在重复键：{target.name}")
        return dict(pairs)
    try:
        data = json.loads(target.read_text(encoding="utf-8"), object_pairs_hook=_no_dup)
    except StateFileError:
        raise
    except Exception as exc:
        raise StateFileError(f"状态文件损坏：{target.name} ({exc})") from exc
    if isinstance(data, list) and all(isinstance(x, str) for x in data):
        return {"schemaVersion": STATE_SCHEMA_VERSION, "records": {}, "legacyIds": {x.strip() for x in data if x.strip()}}
    if isinstance(data, dict) and "schemaVersion" not in data:
        if set(data.keys()) == {"ids"} and isinstance(data["ids"], list) and all(isinstance(x, str) for x in data["ids"]):
            return {"schemaVersion": STATE_SCHEMA_VERSION, "records": {}, "legacyIds": {x.strip() for x in data["ids"] if x.strip()}}
        if all(isinstance(k, str) and (v is None or isinstance(v, (bool, str, int))) for k, v in data.items()):
            return {"schemaVersion": STATE_SCHEMA_VERSION, "records": {}, "legacyIds": {k.strip() for k in data if k.strip()}}
        raise StateFileError(f"无法识别的已处理状态文件结构：{target.name}")
    if not isinstance(data, dict) or data.get("schemaVersion") != STATE_SCHEMA_VERSION or set(data) - {"schemaVersion", "records", "legacyIds"} or not isinstance(data.get("records"), dict):
        raise StateFileError(f"状态文件版本或结构无效：{target.name}")
    records: dict[str, dict[str, Any]] = {}
    for key, e in data["records"].items():
        if not isinstance(key, str) or not isinstance(e, dict):
            raise StateFileError("状态文件 records 条目损坏")
        sid, rid, fp, att_fp = e.get("surveyId"), e.get("rid"), e.get("contentSha256"), e.get("attachmentsSha256")
        if not (isinstance(sid, str) and SURVEY_ID_RE.fullmatch(sid) and isinstance(rid, str) and rid and rid.strip() == rid and _is_sha256(fp) and key == f"{sid}:{rid}") or (att_fp is not None and not _is_sha256(att_fp)):
            raise StateFileError(f"状态文件记录字段异常：{key}")
        records[key] = {"surveyId": sid, "rid": rid, "contentSha256": fp.lower(), "attachmentsSha256": att_fp.lower() if att_fp else None}
    raw_legacy = data.get("legacyIds", [])
    if not isinstance(raw_legacy, list) or not all(isinstance(x, str) for x in raw_legacy):
        raise StateFileError("状态文件 legacyIds 字段损坏")
    return {"schemaVersion": STATE_SCHEMA_VERSION, "records": records, "legacyIds": {x.strip() for x in raw_legacy if x.strip()}}


def save_processed_state(state: dict[str, Any], state_file: Path | None = None) -> None:
    target = state_file or PROCESSED_IDS_FILE
    _validate_output_directory(target.parent, StateFileError)
    if _is_reparse_or_symlink(target):
        raise StateFileError(f"拒绝写入符号链接/重解析点状态文件：{target.name}")
    payload: dict[str, Any] = {"schemaVersion": STATE_SCHEMA_VERSION, "records": dict(sorted(state.get("records", {}).items()))}
    if legacy := sorted(state.get("legacyIds", set())):
        payload["legacyIds"] = legacy
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
    except OSError as exc:
        raise StateFileError(f"写入状态文件失败 {target.name}: {exc}") from exc
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


# --- 严格 CSV 读取、超链接解析与内容指纹 ---

def read_csv_records(csv_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """strict=True 读取 CSV，仅提取白名单列；空行与错列行强制隔离且对错列行零单元格回显。"""
    _validate_output_directory(csv_path, CsvParseError)
    try:
        raw_bytes, file_sha, file_size = _read_file_hash(csv_path)
    except (AttachmentError, OSError) as exc:
        raise CsvParseError(f"无法读取 CSV 文件 {csv_path.name}: {exc}") from exc
    text = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None or "\x00" in text:
        raise CsvParseError(f"CSV 编码不受支持或含非法 NUL 字节：{csv_path.name}")
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        raw_headers = next(reader, None)
        if not raw_headers:
            raise CsvParseError(f"CSV 缺少有效表头：{csv_path.name}")
        headers = [h.strip() if isinstance(h, str) else "" for h in raw_headers]
        if any(not h for h in headers) or len(set(headers)) != len(headers):
            raise CsvParseError(f"CSV 存在空表头或重复表头：{csv_path.name}")
        if missing := [h for h in REQUIRED_CSV_HEADERS if h not in headers]:
            raise CsvParseError(f"CSV 缺少必需表头：{', '.join(missing)}")
        expected = len(headers)
        wl_cols = [(i, h) for i, h in enumerate(headers) if h in ALLOWED_BUSINESS_HEADERS or is_whitelisted_attachment_column(h)]
        records = []
        for ridx, vals in enumerate(reader, 1):
            if not vals or (len(vals) == expected and all(not v.strip() for v in vals)):
                records.append({"logicalRowIndex": ridx, "rid": "", "row": {}, "kind": "blank", "errorCodes": ["CSV_BLANK_ROW"], "rowAnomalies": [f"行 {ridx} 为空数据行（CSV_BLANK_ROW），已隔离"]})
            elif len(vals) != expected:
                code = "CSV_EXTRA_COLUMNS" if len(vals) > expected else "CSV_MISSING_COLUMNS"
                records.append({"logicalRowIndex": ridx, "rid": "", "row": {}, "kind": "malformed", "errorCodes": [code], "rowAnomalies": [f"行 {ridx} 列数异常（{code}），已隔离且禁止回显"]})
            else:
                row = {col: vals[i] for i, col in wl_cols}
                records.append({"logicalRowIndex": ridx, "rid": row.get(COL_RID, "").strip(), "row": row, "kind": "ok", "errorCodes": [], "rowAnomalies": []})
    except CsvParseError:
        raise
    except csv.Error as exc:
        raise CsvParseError(f"CSV 语法错误（strict 模式拦截）{csv_path.name}: {exc}") from exc
    return records, {"fileSha256": file_sha, "fileSize": file_size, "canonicalPath": os.path.realpath(csv_path), "totalLogicalRows": len(records)}


def parse_hyperlinks(row: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for k, v in row.items():
        if isinstance(k, str) and isinstance(v, str) and is_whitelisted_attachment_column(k):
            col = k.strip()
            for line in (ln.strip() for ln in v.strip().splitlines() if ln.strip()):
                pos = 0
                for m in HYPERLINK_RE.finditer(line):
                    prefix = line[pos : m.start()].strip(" ;；，")
                    out.extend({"column": col, "url": u.group(0).strip(), "filename": ""} for u in URL_TOKEN_RE.finditer(prefix))
                    out.append({"column": col, "url": m.group(1).strip(), "filename": m.group(2).strip()})
                    pos = m.end()
                # 兼容 v2 指纹。只有与公式混排时才剥离分隔符，纯 URL 可以分号结尾。
                suffix = line[pos:].strip(" ;；，") if pos else line
                out.extend({"column": col, "url": u.group(0).strip(), "filename": ""} for u in URL_TOKEN_RE.finditer(suffix))
    return out


def compute_attachments_fingerprint(local_files: list[dict[str, Any]]) -> str:
    items = sorted([[str(f.get(k, "")) for k in ("sourceKind", "sourceName", "memberPath", "sha256")] for f in local_files])
    return hashlib.sha256(json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def compute_submission_fingerprint(survey_id: str, rid: str, row: dict[str, Any], hyperlinks: list[dict[str, str]]) -> str:
    payload = {
        "surveyId": survey_id, "rid": rid, "submitType": str(row.get(COL_TYPE, "")), "carRaw": str(row.get(COL_CAR, "")),
        "content": str(row.get(COL_CONTENT, "")), "refLink": str(row.get(COL_REF, "")), "nickRaw": str(row.get(COL_NICK, "")),
        "submittedAt": str(row.get(COL_END) or row.get(COL_START) or ""),
        "rawAttachmentCells": {k: str(v) for k, v in sorted(row.items()) if is_whitelisted_attachment_column(k)},
        "hyperlinkAttachments": [{"column": a["column"], "filename": a["filename"], "url": a["url"]} for a in hyperlinks],
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


# --- 车型路由引擎（精确 ID 优先 + URL 屏蔽 + 标签/跨品牌短名/双向车名/显式年款冲突检测） ---

def _is_cjk(c: str) -> bool: return ("\u4e00" <= c <= "\u9fff") or ("\u3400" <= c <= "\u4dbf")
def _is_nc(c: str) -> bool: return c.isalnum() and not _is_cjk(c)
def _compact(t: str) -> str: return re.sub(r"\s+", "", (t or "").replace("（", "(").replace("）", ")")).casefold()
def _strip_parens(t: str) -> str: return re.sub(r"\s+", " ", re.sub(r"[（(][^）)]*[）)]", "", t or "")).strip()
def _brands_ok(a: str, b: str) -> bool: return a == b or b in COMPATIBLE_BRANDS.get(a, frozenset())
def _norm_space(t: str, *, pad: bool = False) -> str:
    s = (t or "").replace("（", " (" if pad else "(").replace("）", ") " if pad else ")")
    return re.sub(r"\s+", " ", re.sub(r"\s+\+", "+", re.sub(r"[\t\r\n]+", " ", s))).strip().casefold()


def extract_model_years(text: str, allow_leading_year: bool = False) -> list[int]:
    found, occ = [], []
    for pat, two_digit in YEAR_PATTERNS if text else ():
        for m in pat.finditer(text):
            grp = 1 if m.group(1) else 2
            s, e = m.span(grp)
            yr = int(m.group(grp)) + (2000 if two_digit else 0)
            if 2010 <= yr <= 2035 and not any(not (e <= os_ or s >= oe_) for os_, oe_ in occ):
                found.append((s, yr))
                occ.append((s, e))
    if text and allow_leading_year and (m := LEADING_YEAR_RE.match(text)):
        s, e = m.span(1)
        if 2010 <= int(m.group(1)) <= 2035 and not any(not (e <= os_ or s >= oe_) for os_, oe_ in occ):
            found.append((s, int(m.group(1))))
    return list(dict.fromkeys(yr for _, yr in sorted(found)))


def _strip_years(text: str) -> str:
    s = LEADING_YEAR_RE.sub(" ", text or "")
    for pat, _ in YEAR_PATTERNS:
        s = pat.sub(" ", s)
    while (nxt := EMPTY_BRACKETS_RE.sub(" ", s)) != s:
        s = nxt
    return re.sub(r"\s+", " ", s).strip()


def _token_matches_with_boundary(haystack: str, token: str, cjk_prefixes: tuple[str, ...] = ()) -> bool:
    if not token or not haystack:
        return False
    tok, hay = re.sub(r"\s+\+", "+", token.casefold()), re.sub(r"\s+\+", "+", haystack.casefold())
    tok_c, parts = re.sub(r"\s+", "", tok), [re.escape(p) for p in tok.split() if p]
    if not tok_c or not parts:
        return False
    s_nc, e_nc, pure_nc = _is_nc(tok_c[0]), _is_nc(tok_c[-1]), all(not _is_cjk(c) for c in tok_c)
    for m in re.finditer(r"\s*".join(parts), hay):
        s, e = m.start(), m.end()
        if s > 0:
            prev = hay[s - 1]
            if s_nc and (_is_nc(prev) or prev in "+#" or (pure_nc and _is_cjk(prev) and not any(p and hay[:s].endswith(p.casefold()) for p in cjk_prefixes))):
                continue
            if _is_cjk(tok_c[0]) and prev in "+#":
                continue
        if e < len(hay) and (e_nc or tok_c[-1] in "+#") and (_is_nc(hay[e]) or hay[e] in "+#"):
            continue
        return True
    return False


def _match_longest_tag(norm_label: str, forms: tuple[str, ...]) -> tuple[int, int]:
    best_c = best_e = 0
    for form in forms:
        comp = _compact(form)
        if comp and len(comp) >= best_c and (m := re.match(r"^" + r"\s*".join(re.escape(p) for p in _norm_space(form).split() if p), norm_label)):
            rest = norm_label[m.end() :]
            if (not rest or not (_is_nc(rest[0]) or rest[0] in "+#")) and (len(comp) > best_c or (len(comp) == best_c and m.end() > best_e)):
                best_c, best_e = len(comp), m.end()
    return best_c, best_e


def build_catalog_index(cars: list[dict[str, Any]], blacklist_ids: set[str] | None = None) -> dict[str, Any]:
    bl_ids = {str(x).strip().lower() for x in (blacklist_ids or set()) if str(x).strip()}
    cars_by_id = {c["id"]: c for c in cars}
    kw_freq: dict[str, int] = {}
    for c in cars:
        for kn in {_compact(str(kw)) for kw in c.get("keywords", []) if _compact(str(kw))}:
            kw_freq[kn] = kw_freq.get(kn, 0) + 1
    all_brands = sorted({c["brand"] for c in cars if c.get("brand")}, key=lambda b: (-len(b), b))
    bnorms = {_compact(b) for b in all_brands}
    entries = []
    for c in cars:
        b, m = c["brand"], c["model"]
        base, mf, mb = _strip_parens(m), _compact(m), _compact(_strip_parens(m))
        ek = {mf, mb}
        for cb in COMPATIBLE_BRANDS.get(b, frozenset({b})):
            cbn = _compact(cb)
            ek.update({mf if mf.startswith(cbn) else cbn + mf, mb if mb.startswith(cbn) else cbn + mb})
        own = tuple(sorted({f"{b} {m}", f"{b}{m}", m}, key=lambda x: -len(_compact(x))))
        all_f = tuple(sorted(set(own) | ({f"{b} {base}", f"{b}{base}", base} if base and base != m else set()), key=lambda x: -len(_compact(x))))
        entries.append({
            "car": c, "id": c["id"], "brand": b, "model": m, "baseRaw": base, "base": mb,
            "exactKeys": frozenset(ek), "years": extract_model_years(m), "ownForms": own, "allForms": all_f,
            "uniqueKws": {_compact(str(k)) for k in c.get("keywords", []) if _compact(str(k)) not in bnorms and kw_freq.get(_compact(str(k)), 0) == 1},
        })
    return {"carsById": cars_by_id, "blacklistIds": bl_ids, "overlap": sorted(set(cars_by_id) & bl_ids), "allBrands": all_brands, "entries": entries}


def detect_brands_in_text(text: str, all_brands: list[str]) -> list[str]:
    hay, occ, found = _norm_space(text, pad=True), [], []
    for b in all_brands if text else []:
        is_ascii = all(not _is_cjk(c) for c in b)
        for m in re.finditer(re.escape(b.casefold()), hay):
            s, e = m.start(), m.end()
            if not any(not (e <= os_ or s >= oe_) for os_, oe_ in occ) and (not is_ascii or not ((s > 0 and _is_nc(hay[s - 1])) or (e < len(hay) and _is_nc(hay[e])))):
                occ.append((s, e))
                found.append(b)
                break
    return found


def _route_url_end(text: str, pos: int) -> int:
    """嵌套查询值可含括号、空格和标点。只在最外层恢复正文，绝不跨行。"""
    closing: list[str] = []
    punctuation = None
    while pos < len(text) and text[pos] not in "\r\n":
        ch = text[pos]
        if ch in URL_BRACKETS:
            closing.append(URL_BRACKETS[ch])
        elif closing and ch == closing[-1]:
            closing.pop()
        elif not closing:
            if ch.isspace() or ch in "<>":
                break
            if ch in "?&#=":
                punctuation = None  # 标点后仍有参数，整段属于 URL。
            elif ch in '"])}）】”，；。！？' and punctuation is None:
                punctuation = pos
                if text.startswith(("http://", "https://", "//"), pos + 1):
                    break
        pos += 1
    return pos if punctuation is None else punctuation


def _extract_explicit_ids(car_raw: str, content: str, ref_link: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
    mentions, masked_by_field = [], {}
    for field, role, text in (("Q2", "direct_target", car_raw or ""), ("Q3", "body_reference", content or ""), ("Q5", "link_target", ref_link or "")):
        chars, url_m = list(text), []
        e = 0
        while m := ROUTE_URL_START_RE.search(text, e):
            s, e = m.start(), _route_url_end(text, m.end())
            for i in range(s, e):
                if chars[i] not in ("\r", "\n"):
                    chars[i] = " "
            raw_url = {"proto_rel": "https:", "bare": "https://"}.get(m.lastgroup, "") + text[s:e]
            try:
                p = urlsplit(raw_url)
                _ = (p.hostname, p.port)
            except ValueError:
                continue
            if m.lastgroup == "rel" or (p.scheme.lower() in ("http", "https") and (p.hostname or "").lower() in SITE_ALLOWED_HOSTS):
                for val in parse_qs(p.query, keep_blank_values=True).get("car", []):
                    tok = val.strip().lower()
                    url_m.append({"id": tok or "<empty-car-param>", "field": field, "role": role, "kind": "site_url", "valid": bool(tok and VALID_CAR_ID_RE.fullmatch(tok)), "label": None, "span": (s, e)})
        masked, occ = "".join(chars), []
        masked_by_field[field] = masked
        for m in CLIPBOARD_TAG_RE.finditer(masked):
            tok, label, end_pos = (m.group(1) or "").strip().lower(), None, m.end()
            if mp := re.match(r"[ \t]*[|｜][ \t]*", masked[m.end() :]):
                ls = m.end() + mp.end()
                seg = masked[ls : (len(masked) if (le := masked.find("\n", ls)) == -1 else le)].rstrip("\r")
                if nm := re.search(r"\[车安图鉴纠错\]|https?://|(?<![a-zA-Z0-9+.-/])//", seg, re.I):
                    seg = seg[: nm.start()]
                label, end_pos = seg.strip(), ls + len(seg)
            occ.append(m.span(0))
            mentions.append({"id": tok or "<empty-explicit-id>", "field": field, "role": role, "kind": "clipboard_tag", "valid": bool(tok and VALID_CAR_ID_RE.fullmatch(tok)), "label": label, "span": (m.start(), end_pos)})
        for m in EXPLICIT_ID_RE.finditer(masked):
            if not any(os_ <= m.start() and m.end() <= oe_ for os_, oe_ in occ):
                tok = (m.group(1) or "").strip().lower()
                occ.append(m.span(0))
                mentions.append({"id": tok or "<empty-explicit-id>", "field": field, "role": role, "kind": "explicit_decl", "valid": bool(tok and VALID_CAR_ID_RE.fullmatch(tok)), "label": None, "span": m.span(0)})
        mentions.extend(url_m)
    return mentions, masked_by_field


def _find_conflicting_models(text: str, target: dict[str, Any], idx: dict[str, Any]) -> list[dict[str, Any]]:
    cleaned = _strip_years(text)
    if not cleaned:
        return []
    tid, tb, mb = target["id"], target["brand"], _strip_parens(target["model"])
    tmb, tfb = _compact(mb), _compact(tb + mb)
    conflicts, seen, shorter = [], set(), []
    def _hit(hay: str, e: dict[str, Any], same: bool) -> bool:
        o, omb, omc = e["car"], e["baseRaw"], e["base"]
        if same:
            return _token_matches_with_boundary(hay, omb, (o["brand"], tb)) or _token_matches_with_boundary(hay, f"{o['brand']} {omb}", (o["brand"], tb))
        return ((any(_is_cjk(c) for c in omc) and len(omc) >= 2) or (all(not _is_cjk(c) for c in omc) and len(omc) >= 5)) and _token_matches_with_boundary(hay, omb, (o["brand"],))
    for e in idx["entries"]:
        if e["id"] != tid and e["base"] and e["base"] != tmb:
            same = _brands_ok(e["brand"], tb)
            if e["base"] in tmb or e["base"] in tfb:
                if same:
                    shorter.append(e)
            elif _hit(cleaned, e, same) and e["id"] not in seen:
                seen.add(e["id"])
                conflicts.append(e["car"])
    if shorter:
        without = cleaned
        for cand in sorted({f"{tb} {target['model']}", f"{tb}{target['model']}", f"{tb} {mb}", f"{tb}{mb}", target["model"], mb}, key=len, reverse=True):
            if cc := _compact(cand):
                pat, s_nc, e_nc = re.compile(r"\s*".join(re.escape(p) for p in cand.split() if p), re.I), _is_nc(cc[0]), _is_nc(cc[-1])
                without = pat.sub(lambda m: m.group(0) if (m.start() > 0 and s_nc and (_is_nc(without[m.start() - 1]) or without[m.start() - 1] in "+#")) or (m.end() < len(without) and (e_nc or cc[-1] in "+#") and (_is_nc(without[m.end()]) or without[m.end()] in "+#")) else " ", without)
        without = re.sub(r"\s+", " ", without).strip()
        for e in shorter:
            if without and e["id"] not in seen and _hit(without, e, True):
                seen.add(e["id"])
                conflicts.append(e["car"])
    return conflicts


def route_submission(
    car_raw: str, content: str, ref_link: str, cars: list[dict[str, Any]],
    blacklist_ids: set[str] | None = None, catalog_index: dict[str, Any] | None = None,
) -> dict[str, Any]:
    idx = catalog_index or build_catalog_index(cars, blacklist_ids)
    cars_by_id, bl_ids, all_brands = idx["carsById"], idx["blacklistIds"], idx["allBrands"]
    def _ret(status: str, target: str | None, cands: list[str], flags: list[str], adv: list[str] | None = None) -> dict[str, Any]:
        return {"status": status, "targetCarId": target, "candidateCarIds": cands, "flags": flags, "advisories": adv or []}
    mentions, masked = _extract_explicit_ids(car_raw, content, ref_link)
    if mentions:
        uniq = list(dict.fromkeys(m["id"] for m in mentions))
        if len(uniq) >= 2:
            return _ret("id_conflict", None, uniq, [f"提取到多个不同显式 car ID（{', '.join(uniq)}），已置空目标 ID"])
        sid = uniq[0]
        if any(not m["valid"] for m in mentions) or sid not in cars_by_id:
            why = "格式异常" if any(not m["valid"] for m in mentions) else ("命中停售黑名单" if sid in bl_ids else "不在车型库中")
            return _ret("id_not_found", None, [sid], [f"显式 car ID `{sid}` {why}，禁止回退模糊匹配"])
        car = cars_by_id[sid]
        conflicts, extra_cands, advisories = ([f"ID `{sid}` 同时在目录与黑名单中"] if sid in bl_ids else []), [], []
        own_forms = next(e["ownForms"] for e in idx["entries"] if e["id"] == sid)
        tag_spans_by_field: dict[str, list[tuple[int, int]]] = {"Q2": [], "Q3": [], "Q5": []}
        trailing_by_field: dict[str, list[str]] = {"Q2": [], "Q3": [], "Q5": []}
        for m in [x for x in mentions if x["kind"] == "clipboard_tag"]:
            s, e_pos, supp = m["span"][0], m["span"][1], ""
            if m["label"] is not None:
                nl = _norm_space(m["label"])
                own_c, own_e = _match_longest_tag(nl, own_forms) if nl else (0, 0)
                oth_c, oth_ids = 0, []
                for entry in idx["entries"]:
                    if entry["id"] != sid and nl and (cl := _match_longest_tag(nl, entry["allForms"])[0]) > 0:
                        oth_c, oth_ids = (cl, [entry["id"]]) if cl > oth_c else (oth_c, oth_ids + ([entry["id"]] if cl == oth_c else []))
                if not nl or (own_c == 0 and oth_c == 0):
                    conflicts.append(f"{m['field']} 标准标签“{m['label']}”与 ID `{sid}`（{car['brand']} {car['model']}）不一致")
                elif oth_c > own_c:
                    conflicts.append(f"{m['field']} 标准标签“{m['label']}”优先命中更具体车型 {', '.join(oth_ids)}，与 ID `{sid}` 冲突")
                    extra_cands.extend(c for c in oth_ids if c not in extra_cands)
                else:
                    supp = nl[own_e:].strip(" |｜/／,，;；-")
            tag_spans_by_field[m["field"]].append((s, e_pos))
            if supp:
                trailing_by_field[m["field"]].append(supp)

        def _strip_field_tags_and_urls(fn: str) -> str:
            raw_t = masked[fn]
            spans = sorted(tag_spans_by_field[fn])
            if spans:
                parts, cursor = [], 0
                for s_pos, e_pos in spans:
                    if s_pos > cursor:
                        parts.append(raw_t[cursor:s_pos])
                    cursor = max(cursor, e_pos)
                if cursor < len(raw_t):
                    parts.append(raw_t[cursor:])
                outside = " ".join(p.strip() for p in parts if p.strip())
                combined = " ".join(p for p in (*trailing_by_field[fn], outside) if p)
            else:
                combined = raw_t
            return re.sub(r"\s+", " ", EXPLICIT_ID_RE.sub(" ", combined)).strip()

        q2_s, q3_s, q5_s = (_strip_field_tags_and_urls(fn) for fn in ("Q2", "Q3", "Q5"))
        # 只在明确纠错语境下识别省略品牌的短代码。正文中引用其他车型不能单独触发冲突。
        corrected = {
            m[1].casefold() for field in (q2_s, q3_s, q5_s)
            for m in CORRECTED_MODEL_RE.finditer(field) if any(c.isdigit() for c in m[1])
        }
        if corrected:
            corrected.discard(_compact(_strip_parens(car["model"])).removeprefix(_compact(car["brand"])))
            hits = [
                e["id"] for e in idx["entries"] if _brands_ok(e["brand"], car["brand"])
                and e["base"].removeprefix(_compact(e["brand"])) in corrected
            ]
            if hits:
                conflicts.append(f"纠错短名与 ID {sid} 冲突，命中车型 {', '.join(hits)}")
                extra_cands.extend(cid for cid in hits if cid not in extra_cands)
        q3_check = q3_s if tag_spans_by_field["Q3"] else ""
        q5_check = q5_s if tag_spans_by_field["Q5"] else ""
        for label_src, check_txt in (("Q2", q2_s), ("Q3标签后", q3_check), ("Q5标签后", q5_check)):
            if not check_txt:
                continue
            if bad_b := [b for b in detect_brands_in_text(check_txt, all_brands) if not _brands_ok(b, car["brand"])]:
                conflicts.append(f"{label_src} 文本提及与 ID `{sid}` 冲突的品牌：{', '.join(bad_b)}")
            if others := _find_conflicting_models(check_txt, car, idx):
                conflicts.append("{} 文本提及与 ID `{}` 冲突的其他车型：{}".format(label_src, sid, ", ".join(f"`{c['id']}`({c['model']})" for c in others)))
                extra_cands.extend(c["id"] for c in others if c["id"] not in extra_cands)
        if q2_s and (q2_comp := _compact(_strip_years(q2_s))):
            q2_hits = [e["car"] for e in idx["entries"] if q2_comp in e["exactKeys"]]
            if q2_hits and all(c["id"] != sid for c in q2_hits) and (unrep := [c for c in q2_hits if c["id"] not in extra_cands]):
                conflicts.append("Q2 独立短名“{}”直接命中冲突车型：{}".format(q2_s, ", ".join(f"`{c['id']}`({c['brand']} {c['model']})" for c in unrep)))
                extra_cands.extend(c["id"] for c in unrep)
        cat_yrs, supp_yrs = extract_model_years(car["model"]), sorted(set(extract_model_years(q2_s, True) + extract_model_years(q3_s) + extract_model_years(q5_s)))
        if cat_yrs and (bad_y := [y for y in supp_yrs if y not in cat_yrs]):
            conflicts.append(f"提交年款 {', '.join(f'{y}款' for y in bad_y)} 与车型名显式年款冲突")
        elif supp_yrs and not cat_yrs:
            advisories.append(f"提交提及年款 {', '.join(f'{y}款' for y in supp_yrs)}，库内车名未标注年款，请人工核对")
        if conflicts:
            return _ret("exact_id_conflict", None, [sid] + [c for c in extra_cands if c != sid], [f"高优先级冲突：{r}" for r in conflicts], advisories)
        if all(m["role"] == "body_reference" for m in mentions):
            advisories.append("精确 ID 提取自正文（Q3），请确认非交叉引用他车")
        return _ret("exact_id", sid, [sid], [], advisories)
    if not (raw_q := masked["Q2"].strip()):
        return _ret("unmatched", None, [], ["问卷未填写车型名称，无法路由"])
    sub_yrs, cleaned_q = sorted(set(extract_model_years(raw_q, True) + extract_model_years(masked["Q3"]))), _strip_years(raw_q)
    q_comp, q_search = _compact(cleaned_q), _norm_space(cleaned_q, pad=True)
    det_brands = detect_brands_in_text(cleaned_q, all_brands)
    eligible = [e for e in idx["entries"] if any(_brands_ok(b, e["brand"]) for b in det_brands)] if det_brands else idx["entries"]
    exact = [e for e in eligible if q_comp in e["exactKeys"]]
    if len(exact) == 1:
        e = exact[0]
        if e["years"] and sub_yrs and (bad := [y for y in sub_yrs if y not in e["years"]]):
            return _ret("year_mismatch_candidate", None, [e["id"]], [f"提交年款 {', '.join(f'{y}款' for y in bad)} 与 `{e['id']}` 显式年款冲突，仅作候选"])
        return _ret("exact_name", e["id"], [e["id"]], [], [f"提交提及年款 {', '.join(f'{y}款' for y in sub_yrs)}，请人工核对"] if sub_yrs and not e["years"] else [])
    if len(exact) > 1:
        return _ret("ambiguous", None, [e["id"] for e in exact], [f"车名命中多台候选车型（{len(exact)} 台），请人工确认"])
    if kw_hits := [e["id"] for e in eligible if q_comp in e["uniqueKws"]]:
        return _ret("keyword_candidate", None, kw_hits, ["仅通过关键词命中，请人工核对"])
    q_nb = q_search
    for b in det_brands:
        q_nb = re.sub(re.escape(b.casefold()), " ", q_nb).strip()
    partial = [
        e["id"] for e in eligible if e["baseRaw"] and (
            _token_matches_with_boundary(q_search, e["baseRaw"], tuple(COMPATIBLE_BRANDS.get(e["brand"], frozenset({e["brand"]}))))
            or _token_matches_with_boundary(q_search, f"{e['brand']} {e['baseRaw']}", tuple(COMPATIBLE_BRANDS.get(e["brand"], frozenset({e["brand"]}))))
            or (len(_compact(q_nb)) >= 2 and _token_matches_with_boundary(_norm_space(e["baseRaw"], pad=True), q_nb, tuple(COMPATIBLE_BRANDS.get(e["brand"], frozenset({e["brand"]})))))
        )
    ]
    return _ret("ambiguous" if len(partial) > 1 else "partial_candidate", None, partial, ["子串候选命中，请人工核对"]) if partial else _ret("unmatched", None, [], [])


def detect_ambiguities(text: str, routing: dict[str, Any], submit_type: str) -> list[str]:
    flags = list(routing.get("flags", [])) + list(routing.get("advisories", []))
    if routing.get("status") in ("malformed_row", "blank_row"):
        return flags
    is_new_or_miss = "新增" in submit_type or not (routing.get("targetCarId") or routing.get("candidateCarIds"))
    for cond, msg in (
        (routing.get("status") == "unmatched" and "新增" not in submit_type, "库内未命中，请确认是否为新增或停售车型"),
        ("预紧" in text and "dlt" not in text.lower() and "动态锁舌" not in text, "未明确 DLT 动态锁舌状态（须标 unknown）"),
        (is_new_or_miss and "万" not in text and not re.search(r"\d+\.\d+", text), "未提供指导价区间"),
        (is_new_or_miss and "aeb" not in text.lower() and "主动刹车" not in text, "未明确 AEB 是否全系标配"),
        ("气囊" in text and not any(k in text for k in ("短气帘", "纸尿裤", "侧气帘")), "提及气囊但未明确是否带完整贯穿侧气帘"),
    ):
        if cond:
            flags.append(msg)
    return flags


# --- ZIP 安全校验、同批定位与独占解压预览 ---

def _is_windows_reserved(seg: str) -> bool:
    stem = seg.split(".", 1)[0].rstrip(" ")
    return stem.upper() in WINDOWS_RESERVED or unicodedata.normalize("NFKC", stem).rstrip(" ").upper() in WINDOWS_RESERVED


def _validate_zip_member_path(member: zipfile.ZipInfo) -> tuple[list[str] | None, str | None]:
    raw, orig, mode = member.filename, getattr(member, "orig_filename", member.filename), member.external_attr >> 16
    if stat.S_ISLNK(mode) or (mode and (stat.S_ISFIFO(mode) or stat.S_ISCHR(mode) or stat.S_ISBLK(mode) or stat.S_ISSOCK(mode))):
        return None, f"拒绝符号链接或特殊设备条目：{raw!r}"
    if not raw or "\x00" in raw or (isinstance(orig, str) and ("\x00" in orig or orig != raw)) or raw.startswith(("/", "\\")) or re.match(r"^[a-zA-Z]:", raw):
        return None, f"拒绝空路径、绝对路径或异常条目：{orig!r}"
    segs = re.split(r"[/\\]", raw)
    if any(not s or s in (".", "..") for s in segs):
        return None, f"拒绝路径穿越（Zip Slip）或空段条目：{raw!r}"
    if any(any(c in WINDOWS_ILLEGAL_CHARS or ord(c) < 32 for c in s) or s.endswith((".", " ")) or _is_windows_reserved(s) for s in segs):
        return None, f"拒绝含 Windows 非法字符或保留设备名条目：{raw!r}"
    return segs, None


def resolve_attachments_sources(csv_path: Path, attachments_arg: Path | None, survey_id: str) -> tuple[list[Path], list[Path]]:
    validate_survey_id(survey_id)
    if attachments_arg is not None:
        if not attachments_arg.exists() or _is_reparse_or_symlink(attachments_arg):
            raise AttachmentError(f"指定的附件路径不存在或为符号链接：{attachments_arg}")
        _validate_output_directory(attachments_arg, AttachmentError)
        if attachments_arg.is_file() and attachments_arg.suffix.lower() == ".zip":
            if (m := CSV_SURVEY_PREFIX_RE.match(attachments_arg.name)) and m.group(1) != survey_id:
                raise AttachmentError(f"显式附件 ZIP 问卷 ID（{m.group(1)}）与 --survey-id（{survey_id}）不一致")
        return [attachments_arg], []
    _validate_output_directory(csv_path, AttachmentError)
    prefix_cf, csv_files, same_zips = f"{survey_id}_".casefold(), [], []
    try:
        entries = list(os.scandir(csv_path.parent))
    except OSError as exc:
        raise AttachmentError(f"无法遍历 CSV 目录 {csv_path.parent}: {exc}") from exc
    for entry in entries:
        ncf, p = entry.name.casefold(), Path(entry.path)
        if (ncf.endswith(".csv") or (ncf.startswith(prefix_cf) and ncf.endswith(".zip"))) and (stat.S_ISREG(os.lstat(p).st_mode) or _is_reparse_or_symlink(p)):
            (csv_files if ncf.endswith(".csv") else same_zips).append(p)
    other_stems, c_stem = {p.stem.casefold() for p in csv_files if not _same_path(p, csv_path)}, csv_path.stem.casefold()
    matched, unconfirmed = [], []
    for zp in sorted(same_zips, key=lambda p: p.name.casefold()):
        zs = zp.stem.casefold()
        competes = any(zs == o or (zs.startswith(o) and zs[len(o) : len(o) + 1] in ("_", "-", ".", "(")) for o in other_stems)
        if not competes and (zs == c_stem or (zs.startswith(c_stem) and bool(SPLIT_VOLUME_RE.fullmatch(zs[len(c_stem) :])))):
            if not _is_reparse_or_symlink(zp):
                _validate_output_directory(zp, AttachmentError)
            matched.append(zp)
        else:
            unconfirmed.append(zp)
    return matched, unconfirmed


def _validate_zip_member(
    source_name: str, m: zipfile.ZipInfo, sec_issues: list[str], zf: zipfile.ZipFile | None = None
) -> list[str] | None:
    if m.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or m.flag_bits & 1:
        sec_issues.append(f"[{source_name}] 仅接受未加密 STORED/DEFLATED 条目：{m.filename!r}")
        return None
    if m.compress_type == zipfile.ZIP_STORED and m.compress_size != m.file_size:
        sec_issues.append(f"[{source_name}] 未压缩条目体积不一致：{m.filename!r}")
        return None
    if m.is_dir() or m.filename.endswith(("/", "\\")):
        if dname := m.filename.rstrip("/\\"):
            fake = zipfile.ZipInfo(dname)
            fake.orig_filename, fake.external_attr = getattr(m, "orig_filename", m.filename).rstrip("/\\"), m.external_attr
            if derr := _validate_zip_member_path(fake)[1]:
                sec_issues.append(f"[{source_name}] {derr}")
        has_payload = m.file_size > 0 or (m.compress_type == zipfile.ZIP_STORED and m.compress_size > 0)
        if not has_payload and zf is not None:
            dir_info = copy.copy(m)
            if m.compress_type != zipfile.ZIP_STORED:
                dir_info.file_size = 65536
            try:
                with zf.open(dir_info, "r") as ds:
                    if len(ds.read(1)) > 0:
                        has_payload = True
            except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError):
                has_payload = True
        if has_payload:
            sec_issues.append(f"[{source_name}] 拒绝携带隐藏数据负载的目录条目（声明 {m.file_size} 字节）：{m.filename!r}")
        return None
    segs, err = _validate_zip_member_path(m)
    if err or segs is None:
        sec_issues.append(f"[{source_name}] {err}")
        return None
    return segs


def extract_or_scan_attachments(
    sources: list[Path], extract_root: Path, *,
    max_zip_files: int = MAX_ZIP_FILES, max_zip_entries: int = MAX_ZIP_ENTRIES,
    max_zip_archive_bytes: int = MAX_ZIP_ARCHIVE_BYTES, max_zip_total_bytes: int = MAX_ZIP_TOTAL_BYTES,
    max_zip_single_file_bytes: int = MAX_ZIP_SINGLE_BYTES, extract_to_disk: bool = True,
) -> dict[str, Any]:
    files, extract_dirs, consumed_zips, sec_issues, empty_zips = [], [], [], [], []
    def _rec(sid: str, sn: str, sk: str, mp: str, ob: str, path: Path, bn: str, sha: str, sz: int) -> dict[str, Any]:
        return {"sourceId": sid, "sourceName": sn, "sourceKind": sk, "memberPath": mp, "origBasename": ob, "path": path, "basename": bn, "ridPrefix": m.group(1) if (m := BASENAME_RID_RE.match(ob)) else None, "sha256": sha, "size": sz}

    for source in sources:
        if _is_reparse_or_symlink(source):
            sec_issues.append(f"拒绝符号链接/目录联接附件源：{source.name}")
            continue
        _validate_output_directory(source, AttachmentError)
        source_real = os.path.normcase(os.path.realpath(source))
        if source.is_file() and source.suffix.lower() == ".zip":
            try:
                raw_zip, zip_sha, zip_size = _read_file_hash(source, max_bytes=max_zip_archive_bytes)
                zf = zipfile.ZipFile(io.BytesIO(raw_zip), "r")
            except AttachmentError as exc:
                sec_issues.append(str(exc))
                continue
            except (OSError, zipfile.BadZipFile, UnicodeError, NotImplementedError, EOFError) as exc:
                raise AttachmentError(f"无法读取或打开附件 ZIP {source.name}: {exc}") from exc
            consumed_zips.append({"path": os.path.realpath(source), "pathObj": source, "name": source.name, "size": zip_size, "sha256": zip_sha})
            extract_dir, resolved_root, used_ci, file_count, total_bytes = None, None, set(), 0, 0
            with zf:
                members = zf.infolist()
                if len(members) > max_zip_entries:
                    sec_issues.append(f"[{source.name}] 归档条目数超限（{len(members)} > {max_zip_entries}）")
                    members = []
                for m in members:
                    if (segs := _validate_zip_member(source.name, m, sec_issues, zf=zf)) is None:
                        continue
                    file_count += 1
                    if file_count > max_zip_files or m.file_size > max_zip_single_file_bytes or total_bytes + m.file_size > max_zip_total_bytes:
                        sec_issues.append(f"[{source.name}] 文件数量或体积超过安全上限：{m.filename!r}")
                        if file_count > max_zip_files or total_bytes + m.file_size > max_zip_total_bytes:
                            break
                        continue
                    sinfo, remain = copy.copy(m), max_zip_total_bytes - total_bytes
                    if m.compress_type != zipfile.ZIP_STORED:
                        sinfo.file_size = max(m.file_size, min(max_zip_single_file_bytes, remain) + 65536)
                    digest, chunks, written, exceeded = hashlib.sha256(), [], 0, False
                    try:
                        with zf.open(sinfo, "r") as src_s:
                            while chunk := src_s.read(min(65536, max(1, min(max_zip_single_file_bytes - written, remain - written) + 1))):
                                written += len(chunk)
                                if written > max_zip_single_file_bytes or written > remain:
                                    exceeded = True
                                    break
                                digest.update(chunk)
                                chunks.append(chunk)
                    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
                        raise AttachmentError(f"ZIP 条目损坏（{source.name}:{m.filename!r}）：{exc}") from exc
                    if exceeded or written != m.file_size:
                        sec_issues.append(f"[{source.name}] 条目解压字节超限或与声明不一致：{m.filename!r}")
                        if exceeded:
                            break
                        continue
                    alloc, p_last, dup_n = segs, Path(segs[-1]), 0
                    while (k := "/".join(alloc).casefold()) in used_ci or (extract_to_disk and extract_dir is not None and extract_dir.joinpath(*alloc).exists()):
                        dup_n += 1
                        alloc = segs[:-1] + [f"{p_last.stem}__dup{dup_n}{p_last.suffix}"]
                    used_ci.add(k)
                    if extract_to_disk:
                        if extract_dir is None:
                            _validate_output_directory(extract_root, AttachmentError)
                            extract_root.mkdir(parents=True, exist_ok=True)
                            stem = re.sub(r"[^A-Za-z0-9._-]+", "_", source.stem).strip("._ ")
                            extract_dir = Path(tempfile.mkdtemp(prefix=f"{stem if stem and not _is_windows_reserved(stem) else 'archive'}-{zip_sha[:8]}-", dir=str(extract_root)))
                            resolved_root = extract_dir.resolve()
                            extract_dirs.append(extract_dir)
                        target = extract_dir.joinpath(*alloc)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        if not target.parent.resolve().is_relative_to(resolved_root) or _is_reparse_or_symlink(target):
                            raise AttachmentError(f"解压路径越界或含符号链接：{m.filename!r}")
                        with open(target, "xb") as fh:
                            fh.writelines(chunks)
                    else:
                        target = Path(f"<in-memory>/{source.name}/{'/'.join(alloc)}")
                    total_bytes += written
                    files.append(_rec(f"zip:{source_real}", source.name, "zip", m.filename, segs[-1], target, alloc[-1], digest.hexdigest(), written))
            if file_count == 0 and not sec_issues:
                empty_zips.append(source.name)
        elif source.is_dir():
            resolved_dir = _validate_output_directory(source, AttachmentError)
            for dirpath, dirnames, filenames in os.walk(source, followlinks=False, onerror=lambda e: (_ for _ in ()).throw(AttachmentError(f"目录扫描失败：{e}"))):
                cur = Path(dirpath)
                safe_dirs: list[str] = []
                for d in sorted(dirnames):
                    sub = cur / d
                    if _is_reparse_or_symlink(sub):
                        sec_issues.append(f"[{source.name}] 跳过符号链接/目录联接子目录：{sub.relative_to(source)}")
                    else:
                        _validate_output_directory(sub, AttachmentError)
                        safe_dirs.append(d)
                dirnames[:] = safe_dirs
                for fn in sorted(filenames):
                    fp = cur / fn
                    if _is_reparse_or_symlink(fp):
                        sec_issues.append(f"[{source.name}] 跳过符号链接文件：{fp.relative_to(source)}")
                    elif fp.is_file() and _validate_output_directory(fp, AttachmentError).is_relative_to(resolved_dir):
                        _, fsha, fsize = _read_file_hash(fp, keep_bytes=False)
                        files.append(_rec(f"dir:{source_real}", source.name, "dir", fp.relative_to(source).as_posix(), fp.name, fp, fp.name, fsha, fsize))
        else:
            raise AttachmentError(f"不支持的附件源类型：{source}")
    return {"files": files, "extractDirs": extract_dirs, "consumedZips": consumed_zips, "securityIssues": sec_issues, "emptyArchives": empty_zips}


def _rid_sort_key(rid: str) -> tuple[int, int, int, str]:
    return (2, 0, 0, "") if not rid else ((0, int(rid), len(rid), rid) if rid.isdigit() else (1, 0, len(rid), rid))


def _check_attachment_consistency(
    rid: str, local_files: list[dict[str, Any]], hyperlinks: list[dict[str, str]],
) -> tuple[list[str], bool]:
    notes: list[str] = []
    if hyperlinks and not local_files:
        return [f"存在 {len(hyperlinks)} 条未落地本地的问卷附件链接"], False
    if local_files and not hyperlinks:
        return [f"配对到 {len(local_files)} 个本地附件，但 CSV 附件列无对应超链接"], False
    if not local_files and not hyperlinks:
        return notes, False
    if len(local_files) != len(hyperlinks):
        notes.append(f"本地附件（{len(local_files)} 个）与超链接（{len(hyperlinks)} 条）数量不一致，请逐项核对")
    available = Counter(f["origBasename"].casefold() for f in local_files)
    pending: dict[int, tuple[str, str, str]] = {}
    for i, hl in enumerate(hyperlinks):
        name = (hl.get("filename") or "").strip().casefold()
        if not name:
            continue
        # 附加前缀只认该白名单列自身的题号，如 4 或 4.1。任意下划线后缀不构成匹配。
        column = hl.get("column", "").strip()
        question = re.match(r"4(?:\.[0-9]+)?", column) if is_whitelisted_attachment_column(column) else None
        pending[i] = (name, f"{rid}_{name}", f"{rid}_{question[0]}_{name}" if question else "")
    # 分三轮统一分配，先保留全体原名，再匹配编号前缀、题号前缀。双向均须唯一。
    ambiguous: list[int] = []
    for level in range(3):
        requests = Counter(names[level] for names in pending.values())
        for i, names in list(pending.items()):
            expected = names[level]
            if not expected or not available[expected]:
                continue
            if requests[expected] != 1 or available[expected] != 1:
                ambiguous.append(i)
            else:
                del available[expected]
            del pending[i]
    unmatched = sorted(hyperlinks[i]["filename"] for i in (*pending, *ambiguous))
    if unmatched:
        notes.append(f"本地附件与问卷超链接文件名不一致或有歧义（未唯一匹配：{', '.join(unmatched)}），需人工复核")
        return notes, True
    if len(local_files) > len(hyperlinks) and any(hl.get("filename") for hl in hyperlinks):
        notes.append("仍有本地附件无法逐一对应问卷链接，需人工复核")
        return notes, True
    return notes, False


def _analyze_attachments(all_files: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str], list[dict[str, Any]], list[str]]:
    by_rid: dict[str, list[dict[str, Any]]] = {}
    unclaimed, collisions = [], []
    for rec in all_files:
        by_rid.setdefault(rec["ridPrefix"], []).append(rec) if rec["ridPrefix"] else unclaimed.append({**rec, "reasonCode": "ATT_NO_RID_PREFIX", "reason": "文件名不符合 `<编号>_*` 前缀约定"})
    clean, conflicts = {}, {}
    for rid, grp in sorted(by_rid.items(), key=lambda kv: _rid_sort_key(kv[0])):
        by_base: dict[str, set[str]] = {}
        for f in grp:
            by_base.setdefault(f["origBasename"].casefold(), set()).add(f["sha256"])
        parts = ([] if len({f["sourceId"] for f in grp}) <= 1 else [f"编号 `{rid}` 出现在多个附件来源"]) + ([f"编号 `{rid}` 存在同名/大小写碰撞异内容冲突"] if any(len(h) > 1 for h in by_base.values()) else [])
        if any(len(h) > 1 for h in by_base.values()):
            collisions.append(f"编号 `{rid}` 存在同名异内容文件，已转入待认领证据")
        if parts:
            reason = "；".join(parts) + "，已整组转入待认领证据"
            conflicts[rid] = reason
            unclaimed.extend({**f, "reasonCode": "ATT_RID_CONFLICT", "reason": reason} for f in grp)
        else:
            clean[rid] = sorted(grp, key=lambda x: (x["sourceId"], x["memberPath"], x["sha256"]))
    return clean, conflicts, unclaimed, collisions


# --- 核心批处理、Markdown 报告、只读清理清单与 CLI ---

def process_survey_csv(
    csv_path: Path, cars: list[dict[str, Any]], blacklist_ids: set[str], survey_id: str,
    processed_state: dict[str, Any], attachments_sources: list[Path], extract_root: Path,
    unconfirmed_batch_zips: list[Path] | None = None, extract_to_disk: bool = True, **zip_limits: Any,
) -> dict[str, Any]:
    validate_survey_id(survey_id)
    idx = build_catalog_index(cars, blacklist_ids)
    raw_records, csv_meta = read_csv_records(csv_path)
    att_res = extract_or_scan_attachments(attachments_sources, extract_root=extract_root, extract_to_disk=extract_to_disk, **zip_limits)
    clean_att, att_conflicts, unclaimed, col_issues = _analyze_attachments(att_res["files"])
    batch_malformed = any(r["kind"] == "malformed" for r in raw_records)
    rid_counts: dict[str, int] = {}
    for r in raw_records:
        if r["kind"] == "ok" and r["rid"]:
            rid_counts[r["rid"]] = rid_counts.get(r["rid"], 0) + 1
    dup_rids = {rid for rid, cnt in rid_counts.items() if cnt > 1}
    v2_recs, legacy_ids = processed_state.get("records", {}), processed_state.get("legacyIds", set())
    submissions, skipped, consumed, anomalous_rids = [], [], set(), set()

    for rec in raw_records:
        if rec["kind"] != "ok":
            submissions.append({
                "logicalRowIndex": rec["logicalRowIndex"], "rid": "", "kind": rec["kind"], "submittedAt": "", "contentSha256": "",
                "routing": {"status": f"{rec['kind']}_row", "targetCarId": None, "candidateCarIds": [], "flags": [], "advisories": []},
                "errorCodes": list(rec["errorCodes"]), "ambiguities": list(rec["rowAnomalies"]),
                "localFiles": [], "hyperlinkAttachments": [], "anomalyIsolated": True, "eligibleForMarkProcessed": False,
            })
            continue
        row, rid = rec["row"], rec["rid"]
        empty_rid, dup_rid, has_ac = not rid, rid in dup_rids, rid in att_conflicts
        hyperlinks = parse_hyperlinks(row)
        content_fp = compute_submission_fingerprint(survey_id, rid, row, hyperlinks)
        anomalies = (["答卷编号为空，已隔离"] if empty_rid else []) + ([f"答卷编号 `{rid}` 重复（共 {rid_counts[rid]} 条），已隔离"] if dup_rid else [])
        codes = (["EMPTY_RID"] if empty_rid else []) + (["DUPLICATE_RID"] if dup_rid else [])
        cand_files, att_notes = [], []
        if batch_malformed:
            att_notes.append("同批 CSV 存在错列行，全批禁止自动挂本地图与跳过")
        elif has_ac:
            att_notes.append(att_conflicts[rid])
            codes.append("ATT_RID_CONFLICT")
        elif not empty_rid and not dup_rid and rid in clean_att:
            cand_files = list(clean_att[rid])
        att_fp, fp_mismatch = compute_attachments_fingerprint(cand_files), False
        if not batch_malformed and not empty_rid and not dup_rid and not has_ac:
            if (prev := v2_recs.get(f"{survey_id}:{rid}")) is not None:
                if prev["contentSha256"] == content_fp and prev.get("attachmentsSha256") == att_fp:
                    skipped.append({"rid": rid, "contentSha256": content_fp, "attachmentsSha256": att_fp})
                    if cand_files:
                        consumed.add(rid)
                    continue
                fp_mismatch = True
                codes.append("PROCESSED_FINGERPRINT_MISMATCH")
                anomalies.append(f"编号 `{rid}` 已存在于已处理记录，但内容或附件摘要发生变更，禁止跳过")
            elif rid in legacy_ids:
                att_notes.append(f"编号 `{rid}` 命中旧版裸编号状态，保留供复核；无阻断时可用 --mark-processed 迁移为 v2")
        isolated = empty_rid or dup_rid or fp_mismatch or has_ac
        assigned_files = [] if (isolated or batch_malformed) else cand_files
        if isolated and rid:
            anomalous_rids.add(rid)
        elif assigned_files and rid:
            consumed.add(rid)
        cons_notes, filename_mismatch = _check_attachment_consistency(rid, assigned_files, hyperlinks)
        att_notes.extend(cons_notes)
        if filename_mismatch:
            codes.append("ATT_FILENAME_MISMATCH")
        car_raw, content, ref, stype = (str(row.get(k, "")).strip() for k in (COL_CAR, COL_CONTENT, COL_REF, COL_TYPE))
        routing = route_submission(car_raw, content, ref, cars, blacklist_ids, idx)
        submissions.append({
            "logicalRowIndex": rec["logicalRowIndex"], "rid": rid, "kind": "ok", "submitType": stype, "carRaw": car_raw,
            "content": content, "refLink": ref, "nickDisplay": str(row.get(COL_NICK, "")).strip() or "匿名群友",
            "submittedAt": str(row.get(COL_END) or row.get(COL_START) or "").strip(), "contentSha256": content_fp,
            "attachmentsSha256": att_fp, "hyperlinkAttachments": hyperlinks, "localFiles": assigned_files, "routing": routing,
            "errorCodes": codes, "ambiguities": anomalies + att_notes + detect_ambiguities(content, routing, stype),
            "anomalyIsolated": isolated, "eligibleForMarkProcessed": not isolated and not batch_malformed and not filename_mismatch,
        })

    for rid_p, flist in sorted(clean_att.items(), key=lambda kv: _rid_sort_key(kv[0])):
        if rid_p not in consumed:
            rc, msg = (
                ("ATT_BATCH_HAS_MALFORMED_ROW", "同批 CSV 存在错列行，禁止自动挂图") if batch_malformed
                else (("ATT_ANOMALOUS_RID", f"对应编号 `{rid_p}` 存在重复或异常隔离") if rid_p in dup_rids or rid_p in anomalous_rids else ("ATT_UNMATCHED_RID", f"未在 CSV 中找到编号 `{rid_p}`"))
            )
            unclaimed.extend({**f, "reasonCode": rc, "reason": msg} for f in flist)
    submissions.sort(key=lambda s: (_rid_sort_key(s["rid"]), s["submittedAt"], s["contentSha256"], s["logicalRowIndex"]))
    unclaimed.sort(key=lambda e: (e["sourceId"], e["memberPath"], e["sha256"], e["basename"]))
    unconfirmed = list(unconfirmed_batch_zips or [])
    fn_mismatch_count = sum(1 for s in submissions if "ATT_FILENAME_MISMATCH" in s.get("errorCodes", ()))
    blocks = [b for b in (
        ("CATALOG_BLACKLIST_OVERLAP", f"目录与黑名单存在交集：{', '.join(idx['overlap'])}") if idx["overlap"] else None,
        ("CSV_NO_VALID_RECORDS", "当前 CSV 不含任何有效业务记录") if sum(1 for s in submissions if s["kind"] == "ok") + len(skipped) == 0 else None,
        ("ROW_ANOMALY_ISOLATED", f"存在 {sum(1 for s in submissions if s['anomalyIsolated'])} 条异常隔离记录") if any(s["anomalyIsolated"] for s in submissions) else None,
        ("ATT_FILENAME_MISMATCH", f"存在 {fn_mismatch_count} 条记录的本地附件与超链接文件名错配，需人工复核") if fn_mismatch_count else None,
        ("UNCLAIMED_EVIDENCE", f"存在 {len(unclaimed)} 份待认领证据") if unclaimed else None,
        ("ATT_SECURITY_ISSUE", f"附件提取拦截 {len(att_res['securityIssues'])} 项安全异常") if att_res["securityIssues"] else None,
        ("ATT_NAME_CONFLICT", "附件源存在同名异内容冲突") if col_issues else None,
        ("ATT_EMPTY_ARCHIVE", f"附件包为空：{', '.join(att_res['emptyArchives'])}") if att_res["emptyArchives"] else None,
        ("UNCONFIRMED_BATCH_ZIP", f"同目录存在未确认批次 ZIP：{', '.join(p.name for p in unconfirmed)}") if unconfirmed else None,
    ) if b]
    return {
        "csvPath": csv_path, "csvMeta": csv_meta, "surveyId": survey_id, "attachmentsSources": list(attachments_sources),
        "unconfirmedBatchZips": unconfirmed, "extractDirs": att_res["extractDirs"], "consumedZips": att_res["consumedZips"],
        "securityIssues": att_res["securityIssues"], "collisionIssues": col_issues, "emptyArchives": att_res["emptyArchives"],
        "submissions": submissions, "skippedProcessed": skipped, "unclaimedEvidence": unclaimed,
        "blockingCodes": [c for c, _ in blocks], "blockingReasons": [r for _, r in blocks], "canAdvanceState": not blocks,
    }


def _md_code(text: str) -> str:
    c = (text or "").replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    f = "`" * (max((len(m.group(0)) for m in re.finditer(r"`+", c)), default=0) + 1)
    return f"{f} {c} {f}" if c and (c.startswith(("`", " ")) or c.endswith(("`", " "))) else f"{f}{c}{f}"


def _md_esc(text: str) -> str:
    s = (text or "").replace("\r\n", " / ").replace("\n", " / ").replace("\r", " / ")
    for ch in ("\\", "`", "|", "!", "[", "]", "#", "<", ">"):
        s = s.replace(ch, "\\" + ch)
    return s.strip()


def render_markdown_report(result: dict[str, Any], cars: list[dict[str, Any]]) -> str:
    cars_by_id = {c["id"]: c for c in cars}
    subs, skipped, unclaimed = result["submissions"], result["skippedProcessed"], result["unclaimedEvidence"]
    fmt_id = lambda cid: f"`{cid}` ({cars_by_id[cid]['verificationStatus']})" if cid in cars_by_id else _md_code(cid)
    fmt_nick = lambda n: n if n == "匿名群友" or n.startswith("@") else f"@{n}"
    labels = {"id_conflict": "[ID冲突]", "id_not_found": "[无效/未知ID]", "exact_id_conflict": "[ID与文本冲突]", "year_mismatch_candidate": "[年款冲突]", "keyword_candidate": "[关键词]", "partial_candidate": "[子串]", "ambiguous": "[多车候选]"}

    def _route(r: dict[str, Any]) -> str:
        st, tid, cands = r["status"], r["targetCarId"], r["candidateCarIds"]
        if st in ("malformed_row", "blank_row"):
            return "[错列隔离]" if st == "malformed_row" else "[全空行]"
        if st in ("exact_id", "exact_name") and tid:
            return f"[{'精确ID' if st == 'exact_id' else '精确车名'}] {fmt_id(tid)}"
        return "未命中（疑新增）" if not cands else f"{labels.get(st, '[候选]')} {', '.join(fmt_id(c) for c in cands[:2])}{' 等' if len(cands) > 2 else ''}"

    lines = [
        f"# 腾讯问卷纠错/补录待审核清单（源：{_md_esc(result['csvPath'].name)}）",
        f"- 问卷 ID：`{result['surveyId']}` | 附件源：{', '.join(_md_esc(p.name) for p in result['attachmentsSources']) or '无'} | 逻辑行：{result['csvMeta']['totalLogicalRows']} | 跳过已处理：{len(skipped)} 条 | 待审核：{len(subs)} 条 | 待认领：{len(unclaimed)} 份",
    ]
    if result["unconfirmedBatchZips"]:
        lines.append(f"- 未确认批次 ZIP：{', '.join(_md_esc(p.name) for p in result['unconfirmedBatchZips'])}（请显式使用 `--attachments`）")
    for title, items in (("附件安全拦截", result["securityIssues"]), ("附件冲突提醒", result["collisionIssues"]), ("空附件包", result["emptyArchives"])):
        if items:
            lines.extend([f"\n> [!WARNING] {title}"] + [f"> - {_md_esc(i)}" for i in items])
    lines.extend(["", "| 编号 | 行号 | 提交人 | 问卷车型 | 路由结果 | 附件 | 提醒 |", "| --- | --- | --- | --- | --- | --- | --- |"])
    for s in subs:
        ok = s["kind"] == "ok"
        rid_c = (s["rid"] or f"空编号(行{s['logicalRowIndex']})") if ok else f"{'错列隔离' if s['kind'] == 'malformed' else '全空行'}(行{s['logicalRowIndex']})"
        lines.append(f"| {_md_esc(rid_c)} | {s['logicalRowIndex']} | {_md_esc(fmt_nick(s['nickDisplay'])) if ok else '-'} | {_md_esc(s['carRaw'] or '-') if ok else '[' + ', '.join(s['errorCodes']) + ']'} | {_route(s['routing'])} | 本地{len(s['localFiles'])}/超链{len(s['hyperlinkAttachments'])} | {'; '.join(_md_esc(a) for a in s['ambiguities']) or '无'} |")
    lines.append("\n## 逐条明细")
    for s in subs:
        if s["kind"] != "ok":
            lines.append(f"- 行 {s['logicalRowIndex']} [{', '.join(s['errorCodes'])}]：{'; '.join(_md_esc(a) for a in s['ambiguities'])}")
            continue
        lines.append(f"\n### 编号 {_md_esc(s['rid'] or '空编号')}（行 {s['logicalRowIndex']}） · {_md_esc(s['carRaw'] or '未填车型')}（{_md_esc(fmt_nick(s['nickDisplay']))}）")
        lines.append(f"- 正文：{_md_esc(s['content']) if s['content'] else '（空）'}" + (f" | 外链：{_md_esc(s['refLink'])}" if s["refLink"] else ""))
        lines.extend(f"- 本地图：[{_md_esc(lf['sourceName'])}] {_md_code(str(lf['path']))} (`{lf['sha256'][:12]}`)" for lf in s["localFiles"])
        lines.extend(f"- 超链接（{_md_esc(hl['column'])}）：{_md_esc(hl['filename'] or '未命名')} -> {_md_code(hl['url'])}" for hl in s["hyperlinkAttachments"])
        lines.extend(f"- 提醒：{_md_esc(a)}" for a in s["ambiguities"])
    if unclaimed:
        lines.extend(["\n## 待认领证据"] + [f"- [{_md_esc(i['sourceName'])}] {_md_code(i['memberPath'])} -> {_md_code(str(i['path']))} (`{i['sha256'][:12]}`) | {_md_esc(i['reason'])}" for i in unclaimed])
    return "\n".join(lines) + "\n"


def build_manual_cleanup_checklist(result: dict[str, Any], state_file: Path, browser_downloads: Path | None = None) -> dict[str, Any]:
    """只读生成待人工确认清理清单（绝不删除任何源文件、解压目录或下载副本）。"""
    csv_path, csv_meta = result["csvPath"], result["csvMeta"]
    zips = sorted(result.get("consumedZips", []), key=lambda z: os.path.normcase(os.path.realpath(z["pathObj"])))
    copies, notes = [], []
    if browser_downloads is not None:
        if _is_reparse_or_symlink(browser_downloads) or not browser_downloads.is_dir():
            raise AttachmentError(f"--browser-downloads 无效或为符号链接：{browser_downloads}")
        src_dirs = {os.path.normcase(os.path.realpath(csv_path.parent))} | {os.path.normcase(os.path.realpath(z["pathObj"].parent)) for z in zips}
        protected = [state_file, csv_path] + [z["pathObj"] for z in zips]
        if os.path.normcase(os.path.realpath(browser_downloads)) in src_dirs:
            notes.append("指定的 --browser-downloads 与源目录重合，已排除")
        else:
            rdl = browser_downloads.resolve()
            for fname, esize, esha in [(z["name"], z["size"], z["sha256"]) for z in zips] + [(csv_path.name, csv_meta["fileSize"], csv_meta["fileSha256"])]:
                cand = browser_downloads / fname
                if cand.is_file() and not _is_reparse_or_symlink(cand) and cand.resolve().is_relative_to(rdl) and not any(_same_path(cand, p) for p in protected):
                    _, csha, csize = _read_file_hash(cand, keep_bytes=False)
                    copies.append({"path": os.path.realpath(cand), "name": cand.name, "sha256": csha}) if (csize == esize and csha == esha) else notes.append(f"跳过下载目录同名异内容文件：{cand.name}")
    return {"csv": {"path": csv_meta["canonicalPath"], "name": csv_path.name, "sha256": csv_meta["fileSha256"]}, "consumedZips": zips, "extractDirs": sorted({os.path.realpath(d) for d in result.get("extractDirs", [])}), "browserDownloadCopies": copies, "notes": notes}


def render_manual_cleanup_checklist(checklist: dict[str, Any], state_file: Path) -> str:
    return "\n".join([
        "", "## 待人工确认清理清单（已停用自动删除，以下文件未被删除，请核对后手工清理）",
        f"- 当批源 CSV：{_md_code(checklist['csv']['path'])} (sha256: `{checklist['csv']['sha256'][:12]}`)",
        *([f"- 当批已消费 ZIP：{_md_code(z['path'])} (sha256: `{z['sha256'][:12]}`)" for z in checklist["consumedZips"]] or ["- 当批已消费 ZIP：无"]),
        *(f"- 本次独占解压目录（审阅完毕可按需手工清理）：{_md_code(d)}" for d in checklist["extractDirs"]),
        *(f"- 浏览器下载目录同 SHA-256 候选副本：{_md_code(c['path'])} (sha256: `{c['sha256'][:12]}`)" for c in checklist["browserDownloadCopies"]),
        *(f"- 备注：{_md_esc(n)}" for n in checklist["notes"]),
        f"- 状态保护：已完整保留 {_md_code(os.path.realpath(state_file))} 及上述全部文件，本脚本未执行任何删除。",
    ]) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="解析腾讯问卷原始导出 CSV，逐条独立生成防误合并待审核纠错清单")
    p.add_argument("csv_path", nargs="?", type=Path, default=None, help="腾讯问卷原始导出 CSV 路径")
    p.add_argument("--attachments", type=Path, default=None, help="附件 ZIP 或解压目录")
    p.add_argument("--inbox-dir", type=Path, help="仓外收件目录（默认仓库同级 .safecar-atlas-survey-inbox）")
    p.add_argument("--mark-processed", action="store_true", help="将当批无阻断记录写入 v2 状态文件")
    p.add_argument("--cleanup", action="store_true", help="只读输出待人工确认清理清单（绝不删除文件）")
    p.add_argument("--survey-id", type=str, default=load_default_survey_id(), help="纯数字问卷 ID")
    p.add_argument("--browser-downloads", type=Path, default=None, help="配合 --cleanup 只读列出同 SHA-256 下载副本")
    args = p.parse_args(argv)
    if args.csv_path is None:
        if args.cleanup:
            print("错误：--cleanup 必须指定本次已审核确认的 csv_path。", file=sys.stderr)
            return 2
        p.error("请提供 csv_path。")
    try:
        survey_id = validate_survey_id(args.survey_id)
        inbox_dir = _validate_output_directory(args.inbox_dir, StateFileError) if args.inbox_dir is not None else INBOX_DIR
        state_file = inbox_dir / PROCESSED_IDS_FILE.name
        validate_csv_input_path(args.csv_path, survey_id, state_file)
        cars, blacklist_ids = load_catalog_cars(CARS_JSON), load_blacklist_car_ids(BLACKLIST_JSON)
        att_sources, unconfirmed_zips = resolve_attachments_sources(args.csv_path, args.attachments, survey_id)
        state = load_processed_state(state_file)
        result = process_survey_csv(
            args.csv_path, cars, blacklist_ids, survey_id, state, att_sources, inbox_dir / "attachments",
            unconfirmed_batch_zips=unconfirmed_zips, extract_to_disk=not (args.cleanup and not args.mark_processed),
        )
        sys.stdout.write(render_markdown_report(result, cars))
        sys.stdout.flush()
        if not result["canAdvanceState"]:
            print(f"{'提示：预览' if not (args.mark_processed or args.cleanup) else '错误：'}检测到阻断项 [{', '.join(result['blockingCodes'])}]（{'；'.join(result['blockingReasons'])}）。", file=sys.stderr)
            return 2
        if args.mark_processed:
            prev_legacy = set(state["legacyIds"])
            merged, rem_legacy, marked = dict(state["records"]), set(prev_legacy), 0
            for sub in result["submissions"]:
                if sub["eligibleForMarkProcessed"] and sub["rid"] and (skey := f"{survey_id}:{sub['rid']}") not in merged:
                    merged[skey] = {"surveyId": survey_id, "rid": sub["rid"], "contentSha256": sub["contentSha256"], "attachmentsSha256": sub["attachmentsSha256"]}
                    rem_legacy.discard(sub["rid"])
                    marked += 1
            state = {"schemaVersion": STATE_SCHEMA_VERSION, "records": merged, "legacyIds": rem_legacy}
            if marked > 0 or rem_legacy != prev_legacy or not state_file.exists():
                save_processed_state(state, state_file)
            sys.stdout.write(f"\n已记录 {marked} 条已处理记录至 {state_file}。\n")
        if args.cleanup:
            recs = state["records"]
            if any((r := recs.get(f"{survey_id}:{s['rid']}")) is None or r["contentSha256"] != s["contentSha256"] or r.get("attachmentsSha256") != s["attachmentsSha256"] for s in result["submissions"]):
                print("错误：尚有记录未完整写入状态（请先使用 --mark-processed）。", file=sys.stderr)
                return 2
            sys.stdout.write(render_manual_cleanup_checklist(build_manual_cleanup_checklist(result, state_file, args.browser_downloads), state_file))
        sys.stdout.flush()
        return 0
    except (SurveyImportError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"错误：处理失败（{type(exc).__name__}）", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
