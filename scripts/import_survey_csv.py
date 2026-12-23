# /// script
# requires-python = ">=3.10"
# ///

from __future__ import annotations

import argparse
import contextlib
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
import time
import unicodedata
import zipfile
import zlib
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from external_paths import external_path, local_path

if os.name == "nt":
    import ctypes
    from ctypes import wintypes
    import msvcrt

    _WIN32_INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
    _WIN32_GENERIC_READ = 0x80000000
    _WIN32_GENERIC_WRITE = 0x40000000
    _WIN32_DELETE = 0x00010000
    _WIN32_CREATE_NEW = 1
    _WIN32_OPEN_EXISTING = 3
    _WIN32_FILE_SHARE_READ = 0x00000001
    _WIN32_FILE_SHARE_WRITE = 0x00000002
    _WIN32_FILE_SHARE_DELETE = 0x00000004
    _WIN32_FILE_ATTRIBUTE_DIRECTORY = 0x00000010
    _WIN32_FILE_ATTRIBUTE_NORMAL = 0x00000080
    _WIN32_FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
    _WIN32_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    _WIN32_FILE_RENAME_INFO_CLASS = 3
    _WIN32_FILE_DISPOSITION_INFO_CLASS = 4
    _WIN32_ERROR_FILE_NOT_FOUND = 2
    _WIN32_ERROR_FILE_EXISTS = 80

    class _Win32ByHandleFileInfo(ctypes.Structure):
        _fields_ = [
            ("dwFileAttributes", wintypes.DWORD),
            ("ftCreationTime", wintypes.FILETIME),
            ("ftLastAccessTime", wintypes.FILETIME),
            ("ftLastWriteTime", wintypes.FILETIME),
            ("dwVolumeSerialNumber", wintypes.DWORD),
            ("nFileSizeHigh", wintypes.DWORD),
            ("nFileSizeLow", wintypes.DWORD),
            ("nNumberOfLinks", wintypes.DWORD),
            ("nFileIndexHigh", wintypes.DWORD),
            ("nFileIndexLow", wintypes.DWORD),
        ]

    class _Win32FileDispositionInfo(ctypes.Structure):
        _fields_ = [("DeleteFile", ctypes.c_ubyte)]

    _win32_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _win32_kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    _win32_kernel32.CreateFileW.restype = wintypes.HANDLE
    _win32_kernel32.WriteFile.argtypes = [
        wintypes.HANDLE,
        wintypes.LPCVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    ]
    _win32_kernel32.WriteFile.restype = wintypes.BOOL
    _win32_kernel32.FlushFileBuffers.argtypes = [wintypes.HANDLE]
    _win32_kernel32.FlushFileBuffers.restype = wintypes.BOOL
    _win32_kernel32.GetFileInformationByHandle.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_Win32ByHandleFileInfo),
    ]
    _win32_kernel32.GetFileInformationByHandle.restype = wintypes.BOOL
    _win32_kernel32.SetFileInformationByHandle.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    _win32_kernel32.SetFileInformationByHandle.restype = wintypes.BOOL
    _win32_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _win32_kernel32.CloseHandle.restype = wintypes.BOOL

    def _win32_build_rename_info(dst_abs: str, replace_if_exists: bool = True) -> tuple[Any, int]:
        utf16 = dst_abs.encode("utf-16-le")
        n_wchars = len(utf16) // 2 + 1

        class _Win32FileRenameInfo(ctypes.Structure):
            _fields_ = [
                ("ReplaceIfExists", ctypes.c_ubyte),
                ("RootDirectory", wintypes.HANDLE),
                ("FileNameLength", wintypes.DWORD),
                ("FileName", wintypes.WCHAR * n_wchars),
            ]

        buf = _Win32FileRenameInfo()
        buf.ReplaceIfExists = 1 if replace_if_exists else 0
        buf.RootDirectory = None
        buf.FileNameLength = len(utf16)
        buf.FileName = dst_abs
        return buf, ctypes.sizeof(buf)
else:
    import fcntl

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
LINKS_TS = ROOT / "src" / "config" / "links.ts"
BLACKLIST_JSON = ROOT / "scripts" / "discontinued_blacklist.json"
INBOX_DIR = ROOT.parent / ".safecar-atlas-survey-inbox"
PROCESSED_IDS_FILE = INBOX_DIR / ".processed_ids.json"
FALLBACK_SURVEY_ID = "28964187"

STATE_SCHEMA_VERSION = 2
SURVEY_ID_RE = re.compile(r"^[0-9]{1,32}$")
CSV_SURVEY_PREFIX_RE = re.compile(r"^([0-9]{1,32})_")

# 仅允许精确分卷后缀（严禁任意 _b / -2 等异批后缀自动挂接）
SPLIT_VOLUME_SUFFIX_RE = re.compile(
    r"^(?:_part\d+|\.part\d+|_vol\d+|\(\d+\))$",
    re.IGNORECASE,
)

# 仅允许读取的精确业务列白名单（严禁输出 IP / UA / 设备 / 微信 OpenID 等隐私列）
COL_RID = "编号"
COL_START_TIME = "开始答题时间"
COL_END_TIME = "结束答题时间"
COL_SUBMIT_TYPE = "1.提交类型"
COL_CAR_RAW = "2.品牌、车型及具体年款配置"
COL_CONTENT = "3.核心资料或纠错说明"
COL_REF_LINK = "5.官方报告或参考链接"
COL_NICK = "6.群内昵称（用于网站贡献者署名）"

REQUIRED_CSV_HEADERS = (COL_RID, COL_CAR_RAW, COL_CONTENT)
ALLOWED_BUSINESS_HEADERS = frozenset(
    {
        COL_RID,
        COL_START_TIME,
        COL_END_TIME,
        COL_SUBMIT_TYPE,
        COL_CAR_RAW,
        COL_CONTENT,
        COL_REF_LINK,
        COL_NICK,
    }
)

# 精确附件列白名单（拒绝任意带后缀如“4.上传截图_内部追踪码”的伪附件列）
ALLOWED_ATTACHMENT_HEADERS = frozenset(
    {
        "4.上传截图",
        "4.上传截图（可选）",
        "4.上传截图（选填）",
        "4.上传图片",
        "4.上传附件",
        "4.上传证据图",
        "上传截图",
    }
)
ALLOWED_ATTACHMENT_SUBQ_RE = re.compile(r"^4\.\d+\s*\.?\s*上传截图$")

# URL 边界：允许 `,`、`;`、`'`、成对 `[...]` 与 IPv6 `[...]`，在空白、双引号、尖括号或中文标点处终止
_URL_STOP_NO_BRACKET = r"\s<>\"\[\]）】），；。！？"
_URL_PIECE = rf"(?:\[[^{_URL_STOP_NO_BRACKET}]*\]|[^{_URL_STOP_NO_BRACKET}])"
_URL_HOST_START = rf"(?:\[[0-9a-fA-F:.]+(?:\])?|[^{_URL_STOP_NO_BRACKET}/])"
HYPERLINK_FINDALL_RE = re.compile(
    r'=Hyperlink\(\s*"([^"]+)"\s*[,，]\s*"([^"]*)"\s*\)',
    re.IGNORECASE,
)
URL_TOKEN_RE = re.compile(
    rf"https?://{_URL_HOST_START}{_URL_PIECE}*",
    re.IGNORECASE,
)

# 精确 car ID 格式（与 src/data/cars.json 一致）
VALID_CAR_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)+$")

# 显式 ID token 边界：捕获完整 token，绝不截断 toyota-corolla-2019_extra
_ID_TOKEN_CHARS = r"[^\s|｜,，;；)\]）】}>\"'`。、！？]+"
CLIPBOARD_TAG_PREFIX_RE = re.compile(
    rf"\[车安图鉴纠错\]\s*ID\s*[:：]\s*({_ID_TOKEN_CHARS})?",
    re.IGNORECASE,
)
SPECIFIC_CAR_ID_DECL_RE = re.compile(
    rf"(?<![a-zA-Z0-9_])(?:car[_\s-]?id|车型\s*id|车辆\s*id|图鉴\s*id)\s*[:：=][ \t]*({_ID_TOKEN_CHARS})?",
    re.IGNORECASE,
)
BARE_ID_DECL_RE = re.compile(
    rf"(?:^|[\s|｜,，;；:：、/(\[（【])id\s*[:：=][ \t]*({_ID_TOKEN_CHARS})?",
    re.IGNORECASE,
)
NEXT_EXPLICIT_MARKER_RE = re.compile(
    r"(?:\[车安图鉴纠错\]"
    r"|(?<![a-zA-Z0-9_])(?:car[_\s-]?id|车型\s*id|车辆\s*id|图鉴\s*id)\s*[:：=]"
    r"|(?:^|[\s|｜,，;；:：、/(\[（【])id\s*[:：=]"
    r"|https?://)",
    re.IGNORECASE,
)

# 完整 URL / 协议相对 URL / 站内链接划分（先整体屏蔽 URL，避免站外 URL 触发 ID 声明或单引号截断）
SITE_ALLOWED_HOSTS = frozenset({"safecar.dpdns.org", "www.safecar.dpdns.org"})
SITE_URL_OR_REL_RE = re.compile(
    rf"(?P<full>[a-zA-Z][a-zA-Z0-9+.-]*://{_URL_HOST_START}{_URL_PIECE}*)"
    rf"|(?P<proto_rel>(?<![a-zA-Z0-9+.-/])//{_URL_HOST_START}{_URL_PIECE}*)"
    rf"|(?P<bare>(?:^|(?<=[\s(\[（【<\"'，,；;：:]))(?:www\.)?safecar\.dpdns\.org(?:/{_URL_PIECE}*)?(?:\?{_URL_PIECE}+)?)"
    rf"|(?P<rel>(?:^|(?<=[\s(\[（【<\"'，,；;：:]))/?\?{_URL_PIECE}+)",
    re.IGNORECASE,
)

# 显式年款提取（仅 2010–2035，且必须处于明确年款语境）
EXPLICIT_YEAR_4_RE = re.compile(r"(?<!\d)(20(?:1\d|2\d|3[0-5]))\s*(?:款|年款)")
EXPLICIT_YEAR_MY4_RE = re.compile(r"(?<![a-zA-Z0-9])MY\s*(20(?:1\d|2\d|3[0-5]))(?![\d])", re.IGNORECASE)
EXPLICIT_YEAR_2_RE = re.compile(r"(?<!\d)(1\d|2\d|3[0-5])\s*(?:款|年款)")
EXPLICIT_YEAR_MY2_RE = re.compile(r"(?<![a-zA-Z0-9])MY\s*(1\d|2\d|3[0-5])(?![\d])", re.IGNORECASE)
LEADING_YEAR_CAR_RE = re.compile(r"^\s*(20(?:1\d|2\d|3[0-5]))(?=\s+[^\d元块万年月日\-/\.])")

# 文件系统与 ZIP 安全防线
WINDOWS_RESERVED_DEVICE_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
WINDOWS_ILLEGAL_CHARS = frozenset('<>:"|?*')
DEFAULT_MAX_ZIP_FILES = 500
DEFAULT_MAX_ZIP_ENTRIES = 2000
DEFAULT_MAX_ZIP_ARCHIVE_BYTES = 200 * 1024 * 1024
DEFAULT_MAX_ZIP_TOTAL_BYTES = 200 * 1024 * 1024
DEFAULT_MAX_ZIP_SINGLE_FILE_BYTES = 50 * 1024 * 1024
BASENAME_RID_PREFIX_RE = re.compile(r"^(\d+)_")

# 父子品牌兼容映射
COMPATIBLE_BRAND_GROUPS: dict[str, frozenset[str]] = {
    "吉利": frozenset({"吉利", "吉利银河"}),
    "吉利银河": frozenset({"吉利", "吉利银河"}),
    "长安": frozenset({"长安", "长安启源"}),
    "长安启源": frozenset({"长安", "长安启源"}),
}

# 结构化阻断原因码
BLOCK_CATALOG_BLACKLIST_OVERLAP = "CATALOG_BLACKLIST_OVERLAP"
BLOCK_CSV_NO_VALID_RECORDS = "CSV_NO_VALID_RECORDS"
BLOCK_ROW_ANOMALY_ISOLATED = "ROW_ANOMALY_ISOLATED"
BLOCK_UNCLAIMED_EVIDENCE = "UNCLAIMED_EVIDENCE"
BLOCK_ATT_SECURITY_ISSUE = "ATT_SECURITY_ISSUE"
BLOCK_ATT_NAME_CONFLICT = "ATT_NAME_CONFLICT"
BLOCK_ATT_EMPTY_ARCHIVE = "ATT_EMPTY_ARCHIVE"
BLOCK_UNCONFIRMED_BATCH_ZIP = "UNCONFIRMED_BATCH_ZIP"
BLOCK_STATE_CONCURRENT_DRIFT = "STATE_CONCURRENT_DRIFT"


class SurveyImportError(RuntimeError):
    """问卷导入基础异常。"""


class CsvParseError(SurveyImportError):
    """CSV 读取、编码、语法或表头校验异常。"""


class StateFileError(SurveyImportError):
    """已处理状态文件损坏、结构异常、重复键或并发锁异常。"""


class StateConflictError(StateFileError):
    """并发状态冲突或已跳过记录摘要漂移（退出码 2）。"""


class AttachmentError(SurveyImportError):
    """附件源读取、跨问卷拒绝、目录遍历权限或解压异常。"""


class InputDriftError(SurveyImportError):
    """锁内 TOCTOU 复核发现输入文件或同目录批次集合发生漂移。"""


def state_lock_path(state_file: Path) -> Path:
    return state_file.parent / f"{state_file.name}.lock"


def protected_internal_paths(state_file: Path) -> tuple[Path, ...]:
    return (state_file, state_lock_path(state_file))


def validate_survey_id(survey_id: str | None) -> str:
    """严格校验问卷 ID（仅允许 1–32 位纯数字，拒绝空串、空白、冒号及非法字符）。"""
    if not isinstance(survey_id, str) or not SURVEY_ID_RE.fullmatch(survey_id):
        raise SurveyImportError(
            f"无效的 --survey-id（必须为纯数字且不含空白或冒号）：{survey_id!r}"
        )
    return survey_id


def load_default_survey_id(links_ts: Path | None = None) -> str:
    target = links_ts if links_ts is not None else LINKS_TS
    if target.exists():
        m = re.search(r"/s2/(\d+)/", target.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    return FALLBACK_SURVEY_ID


def load_catalog_cars(cars_json: Path | None = None) -> list[dict[str, Any]]:
    target = cars_json if cars_json is not None else CARS_JSON
    return list(json.loads(target.read_text(encoding="utf-8")).get("cars", []))


def load_blacklist_car_ids(blacklist_json: Path | None = None) -> set[str]:
    target = blacklist_json if blacklist_json is not None else BLACKLIST_JSON
    if not target.exists():
        return set()
    data = json.loads(target.read_text(encoding="utf-8"))
    return {str(cid).strip().lower() for cid in data.get("carIds", []) if str(cid).strip()}


def is_whitelisted_attachment_column(header: str) -> bool:
    """精确白名单校验附件列，绝不放行带未知后缀的伪附件列。"""
    if not isinstance(header, str):
        return False
    h = header.strip()
    if not h or h in ALLOWED_BUSINESS_HEADERS:
        return False
    return h in ALLOWED_ATTACHMENT_HEADERS or bool(ALLOWED_ATTACHMENT_SUBQ_RE.fullmatch(h))


def _canonical_abs_path(path: Path) -> str:
    return os.path.realpath(path)


def _normcase_realpath(path: Path) -> str:
    return os.path.normcase(os.path.realpath(path))


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        if os.path.islink(path):
            return True
        if hasattr(os.path, "isjunction") and os.path.isjunction(path):
            return True
        st = os.lstat(path)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if reparse_flag and (getattr(st, "st_file_attributes", 0) & reparse_flag):
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return False


def _checked_external_path(
    path: Path, error_type: type[SurveyImportError], label: str = "问卷输入路径",
) -> Path:
    """保留原始拼写逐段检查链接，允许从仓库根目录访问同级收件目录。"""
    try:
        return external_path(path, ROOT, allow_parent_steps=True)
    except ValueError as exc:
        raise error_type(str(exc)) from exc
    except OSError as exc:
        raise error_type(f"{label}无法安全核对") from exc


def _check_input_parent(path: Path, error_type: type[SurveyImportError]) -> None:
    """先排除共享路径和父级跳转中的链接，再沿用末级文件的专用错误提示。"""
    try:
        local_path(path.parent, allow_parent_steps=True)
    except ValueError as exc:
        raise error_type(str(exc)) from exc
    except OSError as exc:
        raise error_type("问卷输入目录无法安全核对") from exc


def _validate_output_directory(directory: Path, error_type: type[SurveyImportError]) -> None:
    """保留原路径逐级检查链接，禁止问卷输出经默认路径或显式覆盖写回仓库。"""
    directory = _checked_external_path(directory, error_type, "问卷输出目录")
    for part in (*reversed(directory.parents), directory):
        if _is_reparse_or_symlink(part):
            raise error_type(f"问卷输出目录含符号链接/重解析点，拒绝使用：{part}")


def _paths_refer_to_same_file(path_a: Path, path_b: Path) -> bool:
    try:
        if _normcase_realpath(path_a) == _normcase_realpath(path_b):
            return True
        if path_a.exists() and path_b.exists():
            return os.path.samefile(path_a, path_b)
    except OSError:
        return False
    return False


def _stream_file_sha256(path: Path) -> tuple[str, int]:
    """流式分块计算文件 SHA-256 与字节长度。"""
    with open(path, "rb") as fh:
        hasher = hashlib.sha256()
        total = 0
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            total += len(chunk)
            hasher.update(chunk)
    return hasher.hexdigest(), total


def _read_file_bounded_bytes(path: Path, max_bytes: int | None = None) -> tuple[bytes, dict[str, Any]]:
    """
    单次打开并流式分块读入受限不可变 bytes（超限立即中止），同时用同一句柄生成快照与 SHA-256。
    """
    if _is_reparse_or_symlink(path):
        raise AttachmentError(f"拒绝符号链接/目录联接文件：{path.name}")
    with open(path, "rb") as fh:
        st = os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise AttachmentError(f"目标不是普通文件：{path.name}")
        if max_bytes is not None and st.st_size > max_bytes:
            raise AttachmentError(
                f"文件体积超过安全上限（{st.st_size} > {max_bytes} 字节）：{path.name}"
            )
        hasher = hashlib.sha256()
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if max_bytes is not None and total > max_bytes:
                raise AttachmentError(
                    f"流式读取体积超过安全上限（>{max_bytes} 字节）：{path.name}"
                )
            hasher.update(chunk)
            chunks.append(chunk)
    raw_bytes = b"".join(chunks)
    snap = {
        "path": path,
        "name": path.name,
        "canonicalPath": _canonical_abs_path(path),
        "realpath": _normcase_realpath(path),
        "st_dev": st.st_dev,
        "st_ino": st.st_ino,
        "size": len(raw_bytes),
        "sha256": hasher.hexdigest(),
    }
    return raw_bytes, snap


def _verify_file_snapshot(snap: dict[str, Any]) -> bool:
    path: Path = snap["path"]
    if not path.exists() or not path.is_file() or _is_reparse_or_symlink(path):
        return False
    try:
        if _normcase_realpath(path) != snap["realpath"]:
            return False
        with open(path, "rb") as fh:
            st = os.fstat(fh.fileno())
            if st.st_dev != snap["st_dev"] or st.st_ino != snap["st_ino"] or st.st_size != snap["size"]:
                return False
            hasher = hashlib.sha256()
            total = 0
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > snap["size"]:
                    return False
                hasher.update(chunk)
        return total == snap["size"] and hasher.hexdigest() == snap["sha256"]
    except OSError:
        return False


def validate_csv_input_path(
    csv_path: Path,
    survey_id: str,
    state_file: Path | None = None,
) -> None:
    """校验输入 CSV 路径合法性：仅允许 .csv，拒绝符号链接（含悬空链接）、内部状态文件别名及跨问卷前缀。"""
    validate_survey_id(survey_id)
    _check_input_parent(csv_path, CsvParseError)
    if _is_reparse_or_symlink(csv_path):
        raise CsvParseError(f"拒绝符号链接/目录联接 CSV 路径：{csv_path.name}")
    if not csv_path.exists() or not csv_path.is_file():
        raise CsvParseError(f"找不到 CSV 文件：{csv_path}")
    if csv_path.suffix.lower() != ".csv":
        raise CsvParseError(f"输入文件必须为 .csv 扩展名，拒绝：{csv_path.name}")

    target_state = state_file if state_file is not None else PROCESSED_IDS_FILE
    for protected in protected_internal_paths(target_state):
        if _paths_refer_to_same_file(csv_path, protected):
            raise CsvParseError(f"输入路径与内部状态文件重叠，已拒绝：{csv_path.name}")

    _checked_external_path(csv_path, CsvParseError)
    m_prefix = CSV_SURVEY_PREFIX_RE.match(csv_path.name)
    if m_prefix and m_prefix.group(1) != survey_id:
        raise SurveyImportError(
            f"CSV 文件名前缀问卷 ID（{m_prefix.group(1)}）与目标 --survey-id（{survey_id}）不一致，"
            "已阻断以防跨问卷状态与附件污染"
        )


def _decode_csv_bytes(raw_bytes: bytes, csv_path: Path) -> tuple[str, str]:
    last_err: Exception | None = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            text = raw_bytes.decode(enc)
            if "\x00" in text:
                raise CsvParseError(f"CSV 包含非法 NUL 字节：{csv_path.name}")
            return text, enc
        except CsvParseError:
            raise
        except UnicodeDecodeError as exc:
            last_err = exc
    raise CsvParseError(f"无法解码 CSV（编码不受支持或含非法字节）{csv_path.name}: {last_err}")


def read_csv_records(csv_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    严格读取 CSV（csv.reader(..., strict=True)）：
    - 拦截未闭引号、EOF 未闭引号与闭引号后非法字符；
    - 拒绝空表头、重复表头与缺失必需表头；
    - 准确捕获引号外的物理空行与全空单元格行并隔离为 CSV_BLANK_ROW；
    - 错列（多列/少列）行仅保留行号与错误码，零单元格读取/存储/回显。
    """
    _checked_external_path(csv_path, CsvParseError)
    try:
        raw_bytes, file_snap = _read_file_bounded_bytes(csv_path)
    except (AttachmentError, OSError) as exc:
        raise CsvParseError(f"无法读取 CSV 文件 {csv_path.name}: {exc}") from exc

    file_sha256 = file_snap["sha256"]
    batch_key = f"{csv_path.name}:{file_sha256[:12]}"
    text, encoding_used = _decode_csv_bytes(raw_bytes, csv_path)

    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        try:
            raw_fieldnames = next(reader)
        except StopIteration:
            raise CsvParseError(f"CSV 缺少有效表头：{csv_path.name}")

        if not raw_fieldnames:
            raise CsvParseError(f"CSV 缺少有效表头：{csv_path.name}")

        stripped_headers: list[str] = []
        for idx, h in enumerate(raw_fieldnames, 1):
            if not isinstance(h, str) or not h.strip():
                raise CsvParseError(f"CSV 第 {idx} 列表头为空，拒绝解析：{csv_path.name}")
            stripped_headers.append(h.strip())

        seen_headers: set[str] = set()
        duplicate_headers: list[str] = []
        for h in stripped_headers:
            if h in seen_headers and h not in duplicate_headers:
                duplicate_headers.append(h)
            seen_headers.add(h)
        if duplicate_headers:
            raise CsvParseError(f"CSV 存在重复表头：{', '.join(duplicate_headers)}")

        missing_required = [h for h in REQUIRED_CSV_HEADERS if h not in seen_headers]
        if missing_required:
            raise CsvParseError(f"CSV 缺少必需表头：{', '.join(missing_required)}")

        expected_cols = len(stripped_headers)
        attachment_columns = [h for h in stripped_headers if is_whitelisted_attachment_column(h)]
        whitelisted_indices = [
            (i, h)
            for i, h in enumerate(stripped_headers)
            if h in ALLOWED_BUSINESS_HEADERS or is_whitelisted_attachment_column(h)
        ]

        records: list[dict[str, Any]] = []
        for logical_idx, raw_values in enumerate(reader, 1):
            if len(raw_values) == 0 or (
                len(raw_values) == expected_cols and all(not v.strip() for v in raw_values)
            ):
                records.append(
                    {
                        "internalKey": (batch_key, logical_idx),
                        "batchKey": batch_key,
                        "logicalRowIndex": logical_idx,
                        "rawRid": "",
                        "rid": "",
                        "row": {},
                        "malformedRow": False,
                        "blankRow": True,
                        "errorCodes": ["CSV_BLANK_ROW"],
                        "extraColumnCount": 0,
                        "missingColumnCount": 0,
                        "rowAnomalies": [
                            f"行 {logical_idx} 为空数据行（错误码 CSV_BLANK_ROW），已强制隔离，禁止静默忽略"
                        ],
                    }
                )
                continue

            if len(raw_values) != expected_cols:
                extra_cnt = max(0, len(raw_values) - expected_cols)
                missing_cnt = max(0, expected_cols - len(raw_values))
                error_codes: list[str] = []
                row_anomalies: list[str] = []
                if extra_cnt > 0:
                    error_codes.append("CSV_EXTRA_COLUMNS")
                    row_anomalies.append(
                        f"行 {logical_idx} 存在列数溢出（错误码 CSV_EXTRA_COLUMNS，多出 {extra_cnt} 列），"
                        "已彻底隔离且禁止回显或路由该行内容"
                    )
                if missing_cnt > 0:
                    error_codes.append("CSV_MISSING_COLUMNS")
                    row_anomalies.append(
                        f"行 {logical_idx} 存在列数不足（错误码 CSV_MISSING_COLUMNS，缺失 {missing_cnt} 列），"
                        "已彻底隔离且禁止回显或路由该行内容"
                    )
                records.append(
                    {
                        "internalKey": (batch_key, logical_idx),
                        "batchKey": batch_key,
                        "logicalRowIndex": logical_idx,
                        "rawRid": "",
                        "rid": "",
                        "row": {},
                        "malformedRow": True,
                        "blankRow": False,
                        "errorCodes": error_codes,
                        "extraColumnCount": extra_cnt,
                        "missingColumnCount": missing_cnt,
                        "rowAnomalies": row_anomalies,
                    }
                )
                continue

            normalized_row = {col_name: raw_values[i] for i, col_name in whitelisted_indices}
            raw_rid = normalized_row.get(COL_RID, "")
            records.append(
                {
                    "internalKey": (batch_key, logical_idx),
                    "batchKey": batch_key,
                    "logicalRowIndex": logical_idx,
                    "rawRid": raw_rid,
                    "rid": raw_rid.strip(),
                    "row": normalized_row,
                    "malformedRow": False,
                    "blankRow": False,
                    "errorCodes": [],
                    "extraColumnCount": 0,
                    "missingColumnCount": 0,
                    "rowAnomalies": [],
                }
            )
    except CsvParseError:
        raise
    except csv.Error as exc:
        raise CsvParseError(f"CSV 语法解析失败（strict 模式拦截）{csv_path.name}: {exc}") from exc

    meta = {
        "batchKey": batch_key,
        "fileSha256": file_sha256,
        "fileSnapshot": file_snap,
        "encoding": encoding_used,
        "attachmentColumns": attachment_columns,
        "totalLogicalRows": len(records),
    }
    return records, meta


def parse_hyperlinks(row: dict[str, Any]) -> list[dict[str, str]]:
    """从精确白名单附件列解析 =Hyperlink 与完整 http(s) URL（保留合法 `,`/`;`/`'` 与 IPv6）。"""
    attachments: list[dict[str, str]] = []
    for raw_k, raw_v in row.items():
        if not isinstance(raw_k, str) or not isinstance(raw_v, str):
            continue
        col_name = raw_k.strip()
        if not is_whitelisted_attachment_column(col_name):
            continue
        cell = raw_v.strip()
        if not cell:
            continue

        for line in cell.splitlines():
            line_text = line.strip()
            if not line_text:
                continue
            matches = list(HYPERLINK_FINDALL_RE.finditer(line_text))
            if matches:
                last_end = 0
                for m in matches:
                    prefix = line_text[last_end : m.start()].strip(" ;；，")
                    for url_m in URL_TOKEN_RE.finditer(prefix):
                        attachments.append(
                            {"column": col_name, "url": url_m.group(0).strip(), "filename": ""}
                        )
                    attachments.append(
                        {"column": col_name, "url": m.group(1).strip(), "filename": m.group(2).strip()}
                    )
                    last_end = m.end()
                suffix = line_text[last_end:].strip(" ;；，")
                for url_m in URL_TOKEN_RE.finditer(suffix):
                    attachments.append(
                        {"column": col_name, "url": url_m.group(0).strip(), "filename": ""}
                    )
            else:
                for url_m in URL_TOKEN_RE.finditer(line_text):
                    attachments.append(
                        {"column": col_name, "url": url_m.group(0).strip(), "filename": ""}
                    )
    return attachments


def normalize_nick_display(raw_nick: str | None) -> str:
    cleaned = str(raw_nick or "").strip()
    return cleaned if cleaned else "匿名群友"


def format_nick_handle(display_nick: str) -> str:
    if display_nick == "匿名群友":
        return "匿名群友"
    return display_nick if display_nick.startswith("@") else f"@{display_nick}"


def compute_attachments_fingerprint(local_files: list[dict[str, Any]]) -> str:
    """计算本地附件多重集（来源类型、来源名、成员路径、内容 SHA-256）的确定性摘要。"""
    multiset = sorted(
        [
            [
                str(f.get("sourceKind", "")),
                str(f.get("sourceName", "")),
                str(f.get("memberPath", "")),
                str(f.get("sha256", "")),
            ]
            for f in local_files
        ]
    )
    canonical = json.dumps(multiset, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_submission_fingerprint(
    survey_id: str,
    rid: str,
    submit_type: str,
    car_raw: str,
    content: str,
    ref_link: str,
    nick_raw: str,
    submitted_at: str,
    hyperlink_attachments: list[dict[str, str]],
    raw_attachment_cells: dict[str, str] | None = None,
) -> str:
    """基于白名单业务字段原始文本与 Q4 原始附件单元格计算内容 SHA-256 指纹。"""
    payload = {
        "surveyId": survey_id,
        "rid": rid,
        "submitType": submit_type,
        "carRaw": car_raw,
        "content": content,
        "refLink": ref_link,
        "nickRaw": nick_raw,
        "submittedAt": submitted_at,
        "rawAttachmentCells": dict(sorted((raw_attachment_cells or {}).items())),
        "hyperlinkAttachments": [
            {"column": a.get("column", ""), "filename": a.get("filename", ""), "url": a.get("url", "")}
            for a in hyperlink_attachments
        ],
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_sha256_hex(val: Any) -> bool:
    return (
        isinstance(val, str)
        and len(val) == 64
        and all(ch in "0123456789abcdef" for ch in val.lower())
    )


def _no_dup_json_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise StateFileError(f"JSON 状态文件存在重复键：{k}")
        obj[k] = v
    return obj


def _validate_nonlink_regular_path(
    path: Path,
    label: str,
    allow_missing: bool = True,
) -> os.stat_result | None:
    """基于 os.lstat 严格校验路径：拦截悬空/有效符号链接、Windows 重解析点、非普通文件及硬链接（st_nlink != 1）。"""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        if allow_missing:
            return None
        raise StateFileError(f"{label} 不存在：{path.name}")
    except OSError as exc:
        raise StateFileError(f"无法检查 {label} 属性 {path.name}: {exc}") from exc

    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    is_reparse = bool(reparse_flag and (getattr(st, "st_file_attributes", 0) & reparse_flag))
    is_junc = bool(hasattr(os.path, "isjunction") and os.path.isjunction(path))
    if stat.S_ISLNK(st.st_mode) or is_reparse or is_junc:
        raise StateFileError(f"{label} 为符号链接/重解析点，拒绝访问：{path.name}")
    if not stat.S_ISREG(st.st_mode):
        raise StateFileError(f"{label} 不是普通文件，拒绝访问：{path.name}")
    if st.st_nlink != 1:
        raise StateFileError(f"{label} 存在硬链接（st_nlink={st.st_nlink}），拒绝访问：{path.name}")
    return st


def _open_regular_nonlink_fd(
    path: Path,
    *,
    write_mode: bool,
    create_if_missing: bool,
    label: str,
) -> int | None:
    """
    安全打开状态/锁文件并返回 Python fd：
    - Windows：使用 CreateFileW(..., FILE_FLAG_OPEN_REPARSE_POINT) 禁止内核跟随符号链接/重解析点，
      并调用 GetFileInformationByHandle 核验非重解析点、非目录、nNumberOfLinks == 1，
      且比对打开前/后 os.lstat 的文件身份与内核句柄一致后，再转为 fd；
    - POSIX：使用 os.O_NOFOLLOW 打开并比对打开前/后 os.lstat 与 os.fstat 的 (st_dev, st_ino, S_ISREG, st_nlink==1)。
    """
    pre_st = _validate_nonlink_regular_path(path, label, allow_missing=True)
    if pre_st is None and not create_if_missing:
        return None

    if os.name == "nt":
        access = (_WIN32_GENERIC_READ | _WIN32_GENERIC_WRITE) if write_mode else _WIN32_GENERIC_READ
        share = (
            (_WIN32_FILE_SHARE_READ | _WIN32_FILE_SHARE_WRITE)
            if write_mode
            else (_WIN32_FILE_SHARE_READ | _WIN32_FILE_SHARE_WRITE | _WIN32_FILE_SHARE_DELETE)
        )
        flags = _WIN32_FILE_ATTRIBUTE_NORMAL | _WIN32_FILE_FLAG_OPEN_REPARSE_POINT
        h: int | None = None
        fd: int | None = None
        try:
            if pre_st is None:
                h_raw = _win32_kernel32.CreateFileW(
                    str(path), access, share, None, _WIN32_CREATE_NEW, flags, None
                )
                if h_raw == _WIN32_INVALID_HANDLE_VALUE:
                    err = ctypes.get_last_error()
                    if err == _WIN32_ERROR_FILE_EXISTS:
                        pre_st = _validate_nonlink_regular_path(path, label, allow_missing=False)
                        h_raw = _win32_kernel32.CreateFileW(
                            str(path), access, share, None, _WIN32_OPEN_EXISTING, flags, None
                        )
                        if h_raw == _WIN32_INVALID_HANDLE_VALUE:
                            err2 = ctypes.get_last_error()
                            raise StateFileError(f"无法安全打开 {label} {path.name}: WinError {err2}")
                    else:
                        raise StateFileError(f"无法安全创建 {label} {path.name}: WinError {err}")
                h = int(h_raw)
            else:
                h_raw = _win32_kernel32.CreateFileW(
                    str(path), access, share, None, _WIN32_OPEN_EXISTING, flags, None
                )
                if h_raw == _WIN32_INVALID_HANDLE_VALUE:
                    err = ctypes.get_last_error()
                    if err == _WIN32_ERROR_FILE_NOT_FOUND and not create_if_missing:
                        return None
                    raise StateFileError(f"无法安全打开 {label} {path.name}: WinError {err}")
                h = int(h_raw)

            info = _Win32ByHandleFileInfo()
            if not _win32_kernel32.GetFileInformationByHandle(h, ctypes.byref(info)):
                err = ctypes.get_last_error()
                raise StateFileError(f"无法查询 {label} 句柄信息 {path.name}: WinError {err}")
            if (info.dwFileAttributes & _WIN32_FILE_ATTRIBUTE_REPARSE_POINT) != 0:
                raise StateFileError(f"{label} 为符号链接/重解析点（内核句柄拦截），拒绝访问：{path.name}")
            if (info.dwFileAttributes & _WIN32_FILE_ATTRIBUTE_DIRECTORY) != 0:
                raise StateFileError(f"{label} 为目录而非普通文件，拒绝访问：{path.name}")
            if info.nNumberOfLinks != 1:
                raise StateFileError(
                    f"{label} 存在硬链接（nNumberOfLinks={info.nNumberOfLinks}），拒绝访问：{path.name}"
                )

            handle_ino = (int(info.nFileIndexHigh) << 32) | int(info.nFileIndexLow)
            if pre_st is not None and handle_ino != pre_st.st_ino:
                raise StateFileError(
                    f"{label} 在打开期间发生身份漂移（pre_ino={pre_st.st_ino} != handle_ino={handle_ino}），已拒绝：{path.name}"
                )
            post_st = _validate_nonlink_regular_path(path, label, allow_missing=False)
            assert post_st is not None
            if post_st.st_ino != handle_ino or (pre_st is not None and post_st.st_dev != pre_st.st_dev):
                raise StateFileError(f"{label} 打开后路径身份与句柄不一致，已拒绝：{path.name}")

            osf_flags = (os.O_RDWR if write_mode else os.O_RDONLY) | os.O_BINARY
            fd = msvcrt.open_osfhandle(h, osf_flags)
            h = None  # fd 已接管句柄所有权
            fst = os.fstat(fd)
            if not stat.S_ISREG(fst.st_mode) or fst.st_nlink != 1 or fst.st_ino != handle_ino:
                raise StateFileError(f"{label} 文件描述符属性校验失败，已拒绝：{path.name}")
            ret_fd = fd
            fd = None
            return ret_fd
        except StateFileError:
            raise
        except OSError as exc:
            raise StateFileError(f"无法安全打开 {label} {path.name}: {exc}") from exc
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            elif h is not None:
                _win32_kernel32.CloseHandle(h)

    # POSIX 回退：O_NOFOLLOW + 打开前后 lstat/fstat 一致性校验
    fd_posix: int | None = None
    try:
        flags_base = (os.O_RDWR if write_mode else os.O_RDONLY) | getattr(os, "O_NOFOLLOW", 0)
        if pre_st is None:
            try:
                fd_posix = os.open(str(path), flags_base | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                pre_st = _validate_nonlink_regular_path(path, label, allow_missing=False)
                fd_posix = os.open(str(path), flags_base, 0o600)
        else:
            try:
                fd_posix = os.open(str(path), flags_base, 0o600)
            except FileNotFoundError:
                if not create_if_missing:
                    return None
                raise

        fst = os.fstat(fd_posix)
        if not stat.S_ISREG(fst.st_mode) or fst.st_nlink != 1:
            raise StateFileError(
                f"{label} 不是独立普通文件（st_nlink={fst.st_nlink}），拒绝访问：{path.name}"
            )
        if pre_st is not None and (fst.st_dev != pre_st.st_dev or fst.st_ino != pre_st.st_ino):
            raise StateFileError(f"{label} 在打开期间发生身份漂移，已拒绝：{path.name}")
        post_st = _validate_nonlink_regular_path(path, label, allow_missing=False)
        assert post_st is not None
        if post_st.st_dev != fst.st_dev or post_st.st_ino != fst.st_ino:
            raise StateFileError(f"{label} 打开后路径身份与描述符不一致，已拒绝：{path.name}")
        ret_fd = fd_posix
        fd_posix = None
        return ret_fd
    except StateFileError:
        raise
    except OSError as exc:
        raise StateFileError(f"无法安全打开 {label} {path.name}: {exc}") from exc
    finally:
        if fd_posix is not None:
            try:
                os.close(fd_posix)
            except OSError:
                pass


def _atomic_write_json_win32(target: Path, serialized_bytes: bytes) -> None:
    """
    Windows 内核句柄级原子提交（全路径零 unlink）：
    1) CreateFileW(CREATE_NEW, dwShareMode=0, FILE_FLAG_OPEN_REPARSE_POINT) 独占创建，阻止任何外部打开/写入/替换/删除；
    2) WriteFile + FlushFileBuffers 落盘；
    3) SetFileInformationByHandle(FileRenameInfo, ReplaceIfExists=True) 按句柄原子替换目标；
    4) 任一步失败均用 SetFileInformationByHandle(FileDispositionInfo, DeleteFile=True) 仅销毁该独占句柄对象。
    """
    dst_abs = os.path.abspath(str(target))
    flags = _WIN32_FILE_ATTRIBUTE_NORMAL | _WIN32_FILE_FLAG_OPEN_REPARSE_POINT
    access = _WIN32_GENERIC_READ | _WIN32_GENERIC_WRITE | _WIN32_DELETE
    h: int | None = None
    tmp_path: Path | None = None

    for _ in range(16):
        cand = target.parent / f".{target.name}.{os.urandom(8).hex()}.tmp"
        h_raw = _win32_kernel32.CreateFileW(
            str(cand), access, 0, None, _WIN32_CREATE_NEW, flags, None
        )
        if h_raw != _WIN32_INVALID_HANDLE_VALUE:
            h = int(h_raw)
            tmp_path = cand
            break
        err = ctypes.get_last_error()
        if err != _WIN32_ERROR_FILE_EXISTS:
            raise StateFileError(f"无法独占创建状态临时文件 {cand.name}: WinError {err}")

    if h is None or tmp_path is None:
        raise StateFileError(f"无法独占创建状态临时文件（重试超限）：{target.name}")

    committed = False
    try:
        info = _Win32ByHandleFileInfo()
        if not _win32_kernel32.GetFileInformationByHandle(h, ctypes.byref(info)):
            raise StateFileError(f"无法校验状态临时文件句柄信息：WinError {ctypes.get_last_error()}")
        if (
            (info.dwFileAttributes & (_WIN32_FILE_ATTRIBUTE_REPARSE_POINT | _WIN32_FILE_ATTRIBUTE_DIRECTORY)) != 0
            or info.nNumberOfLinks != 1
        ):
            raise StateFileError(f"状态临时文件句柄属性异常：{tmp_path.name}")

        view = memoryview(serialized_bytes)
        offset = 0
        total = len(serialized_bytes)
        while offset < total:
            chunk = bytes(view[offset : offset + 65536])
            written = wintypes.DWORD(0)
            ok = _win32_kernel32.WriteFile(h, chunk, len(chunk), ctypes.byref(written), None)
            if not ok or written.value <= 0:
                raise StateFileError(f"写入状态临时文件失败：WinError {ctypes.get_last_error()}")
            offset += int(written.value)

        if not _win32_kernel32.FlushFileBuffers(h):
            raise StateFileError(f"状态临时文件刷盘失败（FlushFileBuffers）：WinError {ctypes.get_last_error()}")

        _validate_nonlink_regular_path(target, "内部状态文件", allow_missing=True)
        rbuf, rsz = _win32_build_rename_info(dst_abs, replace_if_exists=True)
        if not _win32_kernel32.SetFileInformationByHandle(
            h, _WIN32_FILE_RENAME_INFO_CLASS, ctypes.byref(rbuf), rsz
        ):
            raise StateFileError(
                f"按句柄原子提交状态文件失败（FileRenameInfo）：WinError {ctypes.get_last_error()}"
            )
        committed = True
    except Exception:
        if not committed:
            disp = _Win32FileDispositionInfo(1)
            ok_disp = _win32_kernel32.SetFileInformationByHandle(
                h, _WIN32_FILE_DISPOSITION_INFO_CLASS, ctypes.byref(disp), ctypes.sizeof(disp)
            )
            if not ok_disp:
                disp_err = ctypes.get_last_error()
                try:
                    print(
                        f"警告：状态写入失败且按句柄回滚临时文件 {tmp_path.name} 失败（WinError {disp_err}），"
                        "可能残留未提交临时文件，但原状态文件与外部文件未受影响。",
                        file=sys.stderr,
                    )
                except OSError:
                    pass
        raise
    finally:
        _win32_kernel32.CloseHandle(h)


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    _validate_output_directory(target.parent, StateFileError)
    _validate_nonlink_regular_path(target, "内部状态文件", allow_missing=True)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    serialized_bytes = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    if os.name == "nt":
        _atomic_write_json_win32(target, serialized_bytes)
        return

    # POSIX 回退：0o700 私有暂存目录 + O_CREAT|O_EXCL|O_NOFOLLOW + fsync + lstat/fstat 校验，绝不盲目 unlink
    stage_dir = Path(tempfile.mkdtemp(prefix=".state-stage-", dir=str(target.parent)))
    os.chmod(stage_dir, 0o700)
    tmp_path = stage_dir / f".{target.name}.tmp"
    expected_size = len(serialized_bytes)
    fd: int | None = None
    try:
        flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(str(tmp_path), flags, 0o600)
        view = memoryview(serialized_bytes)
        offset = 0
        while offset < expected_size:
            n = os.write(fd, view[offset:])
            if n <= 0:
                raise StateFileError(f"写入状态临时文件异常：{tmp_path.name}")
            offset += n
        os.fsync(fd)
        own_st = os.fstat(fd)
        os.close(fd)
        fd = None
        if not stat.S_ISREG(own_st.st_mode) or own_st.st_nlink != 1 or own_st.st_size != expected_size:
            raise StateFileError(f"状态临时文件属性异常，已保留现场并中止：{tmp_path.name}")
        lst = os.lstat(tmp_path)
        if (
            stat.S_ISLNK(lst.st_mode)
            or not stat.S_ISREG(lst.st_mode)
            or lst.st_nlink != 1
            or lst.st_dev != own_st.st_dev
            or lst.st_ino != own_st.st_ino
            or lst.st_size != expected_size
        ):
            raise StateFileError(f"状态临时文件身份不符，已保留现场并中止：{tmp_path.name}")
        _validate_nonlink_regular_path(target, "内部状态文件", allow_missing=True)
        os.replace(tmp_path, target)
        try:
            stage_dir.rmdir()
        except OSError:
            pass
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


def _validate_v2_state_payload(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("schemaVersion") != STATE_SCHEMA_VERSION:
        raise StateFileError(f"不支持的已处理状态文件版本：{data.get('schemaVersion')}")
    extra_top = set(data.keys()) - {"schemaVersion", "records", "legacyIds"}
    if extra_top:
        raise StateFileError(f"已处理状态文件包含未知顶层字段：{', '.join(sorted(extra_top))}")

    raw_records = data.get("records")
    if not isinstance(raw_records, dict):
        raise StateFileError("已处理状态文件缺少有效 records 字典")
    records: dict[str, dict[str, Any]] = {}
    for key, entry in raw_records.items():
        if not isinstance(key, str) or not isinstance(entry, dict):
            raise StateFileError("已处理状态文件 records 条目结构损坏")
        sid = entry.get("surveyId")
        rid = entry.get("rid")
        fp = entry.get("contentSha256")
        att_fp = entry.get("attachmentsSha256")
        if not (
            isinstance(sid, str)
            and SURVEY_ID_RE.fullmatch(sid)
            and isinstance(rid, str)
            and rid.strip() == rid
            and bool(rid)
            and _is_sha256_hex(fp)
        ):
            raise StateFileError(f"已处理状态文件记录字段异常：{key}")
        if key != f"{sid}:{rid}":
            raise StateFileError(f"已处理状态文件键与字段不一致：{key}")
        if att_fp is not None:
            if not _is_sha256_hex(att_fp):
                raise StateFileError(f"已处理状态文件附件摘要格式异常：{key}")
            att_fp = att_fp.lower()

        records[key] = {
            "surveyId": sid,
            "rid": rid,
            "contentSha256": fp.lower(),
            "attachmentsSha256": att_fp,
        }

    raw_legacy = data.get("legacyIds", [])
    if not isinstance(raw_legacy, list) or not all(isinstance(x, str) for x in raw_legacy):
        raise StateFileError("已处理状态文件 legacyIds 字段结构损坏")
    return {
        "schemaVersion": STATE_SCHEMA_VERSION,
        "records": records,
        "legacyIds": {x.strip() for x in raw_legacy if x.strip()},
    }


def load_processed_state(state_file: Path | None = None) -> dict[str, Any]:
    target = state_file if state_file is not None else PROCESSED_IDS_FILE
    _validate_output_directory(target.parent, StateFileError)
    fd = _open_regular_nonlink_fd(
        target, write_mode=False, create_if_missing=False, label="已处理状态文件"
    )
    if fd is None:
        return {"schemaVersion": STATE_SCHEMA_VERSION, "records": {}, "legacyIds": set()}

    try:
        try:
            chunks: list[bytes] = []
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                chunks.append(chunk)
        finally:
            os.close(fd)
        raw_text = b"".join(chunks).decode("utf-8")
        data = json.loads(raw_text, object_pairs_hook=_no_dup_json_pairs_hook)
    except StateFileError:
        raise
    except Exception as exc:
        raise StateFileError(f"已处理状态文件损坏，拒绝继续：{target.name} ({exc})") from exc

    if isinstance(data, list):
        if not all(isinstance(x, str) for x in data):
            raise StateFileError(f"旧版已处理状态列表包含非字符串项：{target.name}")
        return {
            "schemaVersion": STATE_SCHEMA_VERSION,
            "records": {},
            "legacyIds": {x.strip() for x in data if x.strip()},
        }

    if isinstance(data, dict):
        if "schemaVersion" in data:
            return _validate_v2_state_payload(data)
        if set(data.keys()) == {"ids"} and isinstance(data["ids"], list) and all(
            isinstance(x, str) for x in data["ids"]
        ):
            return {
                "schemaVersion": STATE_SCHEMA_VERSION,
                "records": {},
                "legacyIds": {x.strip() for x in data["ids"] if x.strip()},
            }
        if all(
            isinstance(k, str) and (v is None or isinstance(v, (bool, str, int)))
            for k, v in data.items()
        ):
            return {
                "schemaVersion": STATE_SCHEMA_VERSION,
                "records": {},
                "legacyIds": {k.strip() for k in data.keys() if k.strip()},
            }
        raise StateFileError(f"无法识别的已处理状态文件结构：{target.name}")

    raise StateFileError(f"已处理状态文件根节点类型无效：{target.name}")


def save_processed_state(state: dict[str, Any], state_file: Path | None = None) -> None:
    target = state_file if state_file is not None else PROCESSED_IDS_FILE
    payload: dict[str, Any] = {
        "schemaVersion": STATE_SCHEMA_VERSION,
        "records": dict(sorted(state.get("records", {}).items())),
    }
    legacy_ids = sorted(state.get("legacyIds", set()))
    if legacy_ids:
        payload["legacyIds"] = legacy_ids
    _validate_v2_state_payload(payload)
    _atomic_write_json(target, payload)


class StateFileLock:
    """跨进程互斥文件锁（严格拦截悬空/有效符号链接、重解析点与硬链接，不向锁文件写入字节，异常必关 fd）。"""

    def __init__(
        self,
        state_file: Path,
        timeout_seconds: float = 10.0,
        create_if_missing: bool = True,
    ) -> None:
        self.state_file = state_file
        self.lock_path = state_lock_path(state_file)
        self.timeout_seconds = timeout_seconds
        self.create_if_missing = create_if_missing
        self._fd: int | None = None

    def __enter__(self) -> StateFileLock:
        fd: int | None = None
        try:
            _validate_output_directory(self.state_file.parent, StateFileError)
            if self.create_if_missing:
                self.state_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = _open_regular_nonlink_fd(
                self.lock_path,
                write_mode=True,
                create_if_missing=self.create_if_missing,
                label="状态互斥锁文件",
            )
            if fd is None:
                return self

            deadline = time.monotonic() + self.timeout_seconds
            while True:
                try:
                    if os.name == "nt":
                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    else:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fst_locked = os.fstat(fd)
                    post_locked = _validate_nonlink_regular_path(
                        self.lock_path, "状态互斥锁文件", allow_missing=False
                    )
                    assert post_locked is not None
                    if (
                        not stat.S_ISREG(fst_locked.st_mode)
                        or fst_locked.st_nlink != 1
                        or post_locked.st_ino != fst_locked.st_ino
                        or post_locked.st_dev != fst_locked.st_dev
                    ):
                        raise StateFileError(f"获取互斥锁后锁文件身份发生漂移：{self.lock_path.name}")
                    self._fd = fd
                    fd = None
                    return self
                except OSError:
                    if time.monotonic() >= deadline:
                        raise StateFileError(f"获取状态文件互斥锁超时：{self.lock_path.name}")
                    time.sleep(0.02)
        except StateFileError:
            raise
        except OSError as exc:
            raise StateFileError(f"无法打开或创建状态互斥锁 {self.lock_path.name}: {exc}") from exc
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._fd is not None:
            try:
                if os.name == "nt":
                    os.lseek(self._fd, 0, os.SEEK_SET)
                    msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(self._fd, fcntl.LOCK_UN)
            except OSError:
                pass
            finally:
                try:
                    os.close(self._fd)
                except OSError:
                    pass
                self._fd = None


def extract_model_years(text: str, allow_leading_year: bool = False) -> list[int]:
    if not text:
        return []
    found: list[tuple[int, int]] = []
    occupied_spans: list[tuple[int, int]] = []

    def _overlaps(s: int, e: int) -> bool:
        return any(not (e <= os_ or s >= oe_) for os_, oe_ in occupied_spans)

    for pattern, is_two_digit in (
        (EXPLICIT_YEAR_4_RE, False),
        (EXPLICIT_YEAR_MY4_RE, False),
        (EXPLICIT_YEAR_2_RE, True),
        (EXPLICIT_YEAR_MY2_RE, True),
    ):
        for m in pattern.finditer(text):
            s, e = m.span(1)
            if _overlaps(s, e):
                continue
            val = int(m.group(1)) + (2000 if is_two_digit else 0)
            if 2010 <= val <= 2035:
                found.append((s, val))
                occupied_spans.append((s, e))

    if allow_leading_year:
        m = LEADING_YEAR_CAR_RE.match(text)
        if m:
            s, e = m.span(1)
            if not _overlaps(s, e):
                val = int(m.group(1))
                if 2010 <= val <= 2035:
                    found.append((s, val))

    found.sort(key=lambda item: item[0])
    result: list[int] = []
    for _, yr in found:
        if yr not in result:
            result.append(yr)
    return result


_EMPTY_BRACKETS_RE = re.compile(r"(?:\(\s*\)|（\s*）|\[\s*\]|【\s*】)")


def _strip_explicit_years_for_lookup(text: str) -> str:
    s = EXPLICIT_YEAR_4_RE.sub(" ", text or "")
    s = EXPLICIT_YEAR_MY4_RE.sub(" ", s)
    s = EXPLICIT_YEAR_2_RE.sub(" ", s)
    s = EXPLICIT_YEAR_MY2_RE.sub(" ", s)
    s = LEADING_YEAR_CAR_RE.sub(" ", s)
    prev: str | None = None
    while prev != s:
        prev = s
        s = _EMPTY_BRACKETS_RE.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def _is_cjk(ch: str) -> bool:
    return ("\u4e00" <= ch <= "\u9fff") or ("\u3400" <= ch <= "\u4dbf")


def _is_non_cjk_word(ch: str) -> bool:
    return ch.isalnum() and not _is_cjk(ch)


def _is_model_modifier(ch: str) -> bool:
    return ch in ("+", "#")


def _normalize_label(text: str) -> str:
    s = (text or "").replace("（", "(").replace("）", ")")
    s = re.sub(r"\s+\+", "+", s)
    return re.sub(r"\s+", " ", s).strip().casefold()


def _compact_norm(text: str) -> str:
    s = (text or "").replace("（", "(").replace("）", ")")
    return re.sub(r"\s+", "", s).casefold()


def _strip_parenthesized_suffix(model_name: str) -> str:
    s = re.sub(r"[（(][^）)]*[）)]", "", model_name or "")
    return re.sub(r"\s+", " ", s).strip()


def _normalize_search_text(text: str) -> str:
    s = (text or "").replace("（", " (").replace("）", ") ")
    s = re.sub(r"[\t\r\n]+", " ", s)
    s = re.sub(r"\s+\+", "+", s)
    return re.sub(r"\s+", " ", s).strip().casefold()


def _token_matches_with_boundary(
    haystack: str,
    token: str,
    allowed_cjk_prefixes: tuple[str, ...] = (),
) -> bool:
    """非 ASCII + ASCII 双重词边界匹配，防 eπ007 误中 007、L90 误中 L9、GL8 误中 L8、P7+ 误中 P7。"""
    if not token or not haystack:
        return False
    tok = re.sub(r"\s+\+", "+", token.casefold())
    hay = re.sub(r"\s+\+", "+", haystack.casefold())
    tok_compact = re.sub(r"\s+", "", tok)
    if not tok_compact:
        return False

    parts = [re.escape(part) for part in tok.split() if part]
    if not parts:
        return False
    pattern = re.compile(r"\s*".join(parts))

    starts_non_cjk_word = _is_non_cjk_word(tok_compact[0])
    ends_non_cjk_word = _is_non_cjk_word(tok_compact[-1])
    pure_non_cjk = all(not _is_cjk(ch) for ch in tok_compact)

    for m in pattern.finditer(hay):
        start, end = m.start(), m.end()
        if start > 0:
            prev_ch = hay[start - 1]
            if starts_non_cjk_word:
                if _is_non_cjk_word(prev_ch) or _is_model_modifier(prev_ch):
                    continue
                if pure_non_cjk and _is_cjk(prev_ch):
                    before_text = hay[:start]
                    if not any(p and before_text.endswith(p.casefold()) for p in allowed_cjk_prefixes):
                        continue
            elif _is_cjk(tok_compact[0]) and _is_model_modifier(prev_ch):
                continue

        if end < len(hay):
            next_ch = hay[end]
            if ends_non_cjk_word:
                if _is_non_cjk_word(next_ch) or _is_model_modifier(next_ch):
                    continue
            elif _is_model_modifier(tok_compact[-1]) and (
                _is_non_cjk_word(next_ch) or _is_model_modifier(next_ch)
            ):
                continue
        return True
    return False


def _compile_prefix_patterns(candidates: set[str]) -> list[tuple[re.Pattern[str], int]]:
    compiled: list[tuple[re.Pattern[str], int]] = []
    seen_compact: set[str] = set()
    for raw in sorted(candidates, key=lambda x: (-len(_compact_norm(x)), x)):
        norm = _normalize_label(raw)
        comp = _compact_norm(norm)
        if not comp or comp in seen_compact:
            continue
        seen_compact.add(comp)
        parts = [re.escape(p) for p in norm.split() if p]
        compiled.append((re.compile(r"^" + r"\s*".join(parts)), len(comp)))
    return compiled


def build_catalog_index(
    cars: list[dict[str, Any]],
    blacklist_ids: set[str] | None = None,
) -> dict[str, Any]:
    bl_ids = {str(x).strip().lower() for x in (blacklist_ids or set()) if str(x).strip()}
    cars_by_id: dict[str, dict[str, Any]] = {}
    all_brands_set: set[str] = set()
    kw_freq: dict[str, int] = {}

    for c in cars:
        cars_by_id[c["id"]] = c
        if c.get("brand"):
            all_brands_set.add(c["brand"])
        seen_kw: set[str] = set()
        for kw in c.get("keywords", []):
            kn = _compact_norm(str(kw))
            if kn and kn not in seen_kw:
                seen_kw.add(kn)
                kw_freq[kn] = kw_freq.get(kn, 0) + 1

    all_brands = sorted(all_brands_set, key=lambda b: (-len(b), b))
    brand_norms = {_compact_norm(b) for b in all_brands}
    overlap = sorted(set(cars_by_id.keys()) & bl_ids)

    entries: list[dict[str, Any]] = []
    for c in cars:
        brand = c["brand"]
        model = c["model"]
        model_base_raw = _strip_parenthesized_suffix(model)
        model_full = _compact_norm(model)
        model_base = _compact_norm(model_base_raw)
        brand_norm = _compact_norm(brand)
        full_with_brand = model_full if model_full.startswith(brand_norm) else brand_norm + model_full
        base_with_brand = model_base if model_base.startswith(brand_norm) else brand_norm + model_base
        unique_kws = {
            _compact_norm(str(kw))
            for kw in c.get("keywords", [])
            if _compact_norm(str(kw))
            and _compact_norm(str(kw)) not in brand_norms
            and kw_freq.get(_compact_norm(str(kw)), 0) == 1
        }
        own_tag_forms = {f"{brand} {model}", f"{brand}{model}", model}
        all_tag_forms = set(own_tag_forms)
        if model_base_raw and model_base_raw != model:
            all_tag_forms.update({f"{brand} {model_base_raw}", f"{brand}{model_base_raw}", model_base_raw})

        entries.append(
            {
                "car": c,
                "id": c["id"],
                "brand": brand,
                "model": model,
                "modelBaseRaw": model_base_raw,
                "modelFull": model_full,
                "modelBase": model_base,
                "fullWithBrand": full_with_brand,
                "baseWithBrand": base_with_brand,
                "exactKeys": frozenset({model_full, model_base, full_with_brand, base_with_brand}),
                "catalogModelYears": extract_model_years(model, allow_leading_year=False),
                "uniqueKeywords": unique_kws,
                "ownTagPatterns": _compile_prefix_patterns(own_tag_forms),
                "allTagPatterns": _compile_prefix_patterns(all_tag_forms),
            }
        )

    return {
        "cars": list(cars),
        "carsById": cars_by_id,
        "blacklistIds": bl_ids,
        "catalogBlacklistOverlap": overlap,
        "allBrands": all_brands,
        "brandNorms": brand_norms,
        "kwFreq": kw_freq,
        "entries": entries,
    }


def detect_brands_in_text(text: str, all_brands_sorted: list[str]) -> list[str]:
    if not text:
        return []
    hay = _normalize_search_text(text)
    occupied: list[tuple[int, int]] = []
    detected: list[str] = []

    def _overlaps(s: int, e: int) -> bool:
        return any(not (e <= os_ or s >= oe_) for os_, oe_ in occupied)

    for brand in all_brands_sorted:
        b_norm = brand.casefold()
        if not b_norm:
            continue
        is_ascii_word = all(not _is_cjk(ch) for ch in b_norm)
        for m in re.finditer(re.escape(b_norm), hay):
            s, e = m.start(), m.end()
            if _overlaps(s, e):
                continue
            if is_ascii_word:
                if s > 0 and _is_non_cjk_word(hay[s - 1]):
                    continue
                if e < len(hay) and _is_non_cjk_word(hay[e]):
                    continue
            occupied.append((s, e))
            if brand not in detected:
                detected.append(brand)
            break
    return detected


def _brands_compatible(brand_a: str, brand_b: str) -> bool:
    if brand_a == brand_b:
        return True
    compat = COMPATIBLE_BRAND_GROUPS.get(brand_a)
    return bool(compat and brand_b in compat)


def _safe_urlsplit(url: str) -> Any | None:
    try:
        parsed = urlsplit(url)
        _ = parsed.hostname
        _ = parsed.port
        return parsed
    except ValueError:
        return None


def _extract_site_urls_and_mask_text(
    text: str,
    field: str,
) -> tuple[list[dict[str, Any]], str]:
    """
    先划分完整 URL（含 http(s)://、协议相对 //...、站内域名与相对路径，保留 `,`/`;`/`'` 与 IPv6），
    提取站内 `?car=` 参数，并将全部 URL 区间屏蔽为空格，防止站外 URL 触发 ID 声明或单引号截断。
    """
    mentions: list[dict[str, Any]] = []
    if not text:
        return mentions, ""

    role = "direct_target" if field == "Q2" else ("link_target" if field == "Q5" else "body_reference")
    masked_chars = list(text)

    for m in SITE_URL_OR_REL_RE.finditer(text):
        full_url = m.group("full")
        proto_rel = m.group("proto_rel")
        bare_url = m.group("bare")
        rel_url = m.group("rel")
        s, e = m.span(0)
        for idx in range(s, e):
            if masked_chars[idx] not in ("\r", "\n"):
                masked_chars[idx] = " "

        query_str = ""
        if full_url:
            parsed = _safe_urlsplit(full_url)
            if parsed is None or parsed.scheme.lower() not in ("http", "https"):
                continue
            if (parsed.hostname or "").lower() not in SITE_ALLOWED_HOSTS:
                continue
            query_str = parsed.query
        elif proto_rel:
            parsed = _safe_urlsplit("https:" + proto_rel)
            if parsed is None or (parsed.hostname or "").lower() not in SITE_ALLOWED_HOSTS:
                continue
            query_str = parsed.query
        elif bare_url:
            parsed = _safe_urlsplit("https://" + bare_url)
            if parsed is None or (parsed.hostname or "").lower() not in SITE_ALLOWED_HOSTS:
                continue
            query_str = parsed.query
        elif rel_url:
            parsed = _safe_urlsplit(rel_url)
            if parsed is None:
                continue
            query_str = parsed.query

        if not query_str:
            continue
        car_values = parse_qs(query_str, keep_blank_values=True).get("car")
        if not car_values:
            continue

        for raw_val in car_values:
            token = raw_val.strip()
            norm = token.lower()
            valid = bool(token and VALID_CAR_ID_RE.fullmatch(norm))
            mentions.append(
                {
                    "id": norm if token else "<empty-car-param>",
                    "rawToken": token if token else "<empty-car-param>",
                    "field": field,
                    "role": role,
                    "sourceKind": "site_url",
                    "validFormat": valid,
                    "tagLabel": None,
                    "matchSpan": (s, e),
                }
            )

    return mentions, "".join(masked_chars)


def _extract_tag_label_after(text: str, pos: int) -> tuple[str | None, int]:
    m_pipe = re.match(r"[ \t]*[|｜][ \t]*", text[pos:])
    if not m_pipe:
        return None, pos
    label_start = pos + m_pipe.end()
    line_end = text.find("\n", label_start)
    if line_end == -1:
        line_end = len(text)
    segment = text[label_start:line_end].rstrip("\r")
    next_m = NEXT_EXPLICIT_MARKER_RE.search(segment)
    if next_m:
        segment = segment[: next_m.start()]
    return segment.strip(), label_start + len(segment)


def extract_explicit_car_ids(
    car_raw: str,
    content: str,
    ref_link: str,
) -> list[dict[str, Any]]:
    """先完整屏蔽 URL，再按 Q2 -> Q3 -> Q5 提取全部显式 car ID。"""
    mentions: list[dict[str, Any]] = []

    for field, text in (("Q2", car_raw or ""), ("Q3", content or ""), ("Q5", ref_link or "")):
        if not text:
            continue
        role = "direct_target" if field == "Q2" else ("link_target" if field == "Q5" else "body_reference")
        url_mentions, masked_text = _extract_site_urls_and_mask_text(text, field)
        occupied_id_spans: list[tuple[int, int]] = []

        def _in_spans(s: int, e: int) -> bool:
            return any(os_ <= s and e <= oe_ for os_, oe_ in occupied_id_spans)

        for m in CLIPBOARD_TAG_PREFIX_RE.finditer(masked_text):
            raw_token = (m.group(1) or "").strip()
            norm = raw_token.lower()
            valid = bool(raw_token and VALID_CAR_ID_RE.fullmatch(norm))
            tag_label, label_end = _extract_tag_label_after(masked_text, m.end())
            occupied_id_spans.append(m.span(0))
            mentions.append(
                {
                    "id": norm if raw_token else "<empty-explicit-id>",
                    "rawToken": raw_token if raw_token else "<empty-explicit-id>",
                    "field": field,
                    "role": role,
                    "sourceKind": "clipboard_tag",
                    "validFormat": valid,
                    "tagLabel": tag_label,
                    "matchSpan": (m.start(), label_end),
                }
            )

        for decl_re in (SPECIFIC_CAR_ID_DECL_RE, BARE_ID_DECL_RE):
            for m in decl_re.finditer(masked_text):
                s, e = m.span(0)
                if _in_spans(s, e):
                    continue
                raw_token = (m.group(1) or "").strip()
                norm = raw_token.lower()
                valid = bool(raw_token and VALID_CAR_ID_RE.fullmatch(norm))
                occupied_id_spans.append((s, e))
                mentions.append(
                    {
                        "id": norm if raw_token else "<empty-explicit-id>",
                        "rawToken": raw_token if raw_token else "<empty-explicit-id>",
                        "field": field,
                        "role": role,
                        "sourceKind": "explicit_decl",
                        "validFormat": valid,
                        "tagLabel": None,
                        "matchSpan": (s, e),
                    }
                )

        mentions.extend(url_mentions)

    return mentions


def _match_longest_prefix(
    norm_tag_label: str,
    patterns: list[tuple[re.Pattern[str], int]],
) -> tuple[int, int]:
    """返回 (compact_len, end_pos)；仅在合法词边界/修饰符边界匹配。"""
    best_comp = 0
    best_end = 0
    for pat, comp_len in patterns:
        if comp_len < best_comp:
            break
        m = pat.match(norm_tag_label)
        if not m:
            continue
        rest = norm_tag_label[m.end() :]
        if rest and (_is_non_cjk_word(rest[0]) or _is_model_modifier(rest[0])):
            continue
        if comp_len > best_comp or (comp_len == best_comp and m.end() > best_end):
            best_comp = comp_len
            best_end = m.end()
    return best_comp, best_end


def _validate_single_clipboard_tag_label(
    tag_label: str | None,
    car: dict[str, Any],
    field: str,
    catalog_index: dict[str, Any],
) -> tuple[bool, str, str, list[str]]:
    """
    先对完整标签执行全目录最长车型前缀匹配：
    若命中其他更长/更具体车型（如 `哈弗 哈弗 大狗 PLUS` 命中 `haval-big-dog-plus-2026`），直接判冲突。
    """
    if tag_label is None:
        return True, "", "", []
    norm_tag_label = _normalize_label(tag_label)
    if not norm_tag_label:
        return False, "", f"{field} 标准标签车型声明为空，与 ID `{car['id']}` 不一致", []

    target_id = car["id"]
    own_best_comp = 0
    own_best_end = 0
    other_best_comp = 0
    other_best_ids: list[str] = []

    for entry in catalog_index["entries"]:
        if entry["id"] == target_id:
            own_best_comp, own_best_end = _match_longest_prefix(
                norm_tag_label, entry["ownTagPatterns"]
            )
            continue
        comp_len, _ = _match_longest_prefix(norm_tag_label, entry["allTagPatterns"])
        if comp_len > other_best_comp:
            other_best_comp = comp_len
            other_best_ids = [entry["id"]]
        elif comp_len > 0 and comp_len == other_best_comp:
            other_best_ids.append(entry["id"])

    if other_best_comp > own_best_comp:
        other_desc = ", ".join(
            f"`{cid}`({catalog_index['carsById'][cid]['model']})" for cid in other_best_ids
        )
        return (
            False,
            tag_label,
            f"{field} 标准标签车型声明“{tag_label}”优先命中更具体车型 {other_desc}，与 ID `{target_id}`（{car['brand']} {car['model']}）冲突",
            other_best_ids,
        )

    if own_best_comp == 0:
        return (
            False,
            tag_label,
            f"{field} 标准标签车型声明“{tag_label}”与 ID `{target_id}` 对应车型“{car['brand']} {car['model']}”不一致",
            other_best_ids,
        )

    trailing_supplement = norm_tag_label[own_best_end:].strip(" |｜/／,，;；-")
    return True, trailing_supplement, "", []


def _strip_target_own_model_mentions_boundary_safe(
    text: str,
    target_car: dict[str, Any],
) -> str:
    """仅按词边界剥离目标车型自身完整名称，绝不从更长车名中挖子串。"""
    brand = target_car["brand"]
    model_full = target_car["model"]
    model_base = _strip_parenthesized_suffix(model_full)
    candidates = sorted(
        {
            p
            for p in (
                f"{brand} {model_full}",
                f"{brand}{model_full}",
                f"{brand} {model_base}",
                f"{brand}{model_base}",
                model_full,
                model_base,
            )
            if p and p.strip()
        },
        key=len,
        reverse=True,
    )
    out = text
    for cand in candidates:
        cand_compact = _compact_norm(cand)
        if not cand_compact:
            continue
        pat = re.compile(r"\s*".join(re.escape(part) for part in cand.split() if part), re.IGNORECASE)
        starts_non_cjk = _is_non_cjk_word(cand_compact[0])
        ends_non_cjk = _is_non_cjk_word(cand_compact[-1])

        def _repl(m: re.Match[str]) -> str:
            s, e = m.start(), m.end()
            if s > 0:
                prev_ch = out[s - 1]
                if starts_non_cjk and (_is_non_cjk_word(prev_ch) or _is_model_modifier(prev_ch)):
                    return m.group(0)
            if e < len(out):
                next_ch = out[e]
                if ends_non_cjk and (_is_non_cjk_word(next_ch) or _is_model_modifier(next_ch)):
                    return m.group(0)
                if _is_model_modifier(cand_compact[-1]) and (
                    _is_non_cjk_word(next_ch) or _is_model_modifier(next_ch)
                ):
                    return m.group(0)
            return " "

        out = pat.sub(_repl, out)
    return re.sub(r"\s+", " ", out).strip()


def _find_conflicting_other_models(
    text: str,
    target_car: dict[str, Any],
    catalog_index: dict[str, Any],
) -> list[dict[str, Any]]:
    """双向长短车名冲突检测（长名配短 ID + 短父名配长 ID）。"""
    if not text:
        return []
    cleaned_all = _strip_explicit_years_for_lookup(text)
    if not cleaned_all:
        return []

    target_id = target_car["id"]
    target_brand = target_car["brand"]
    target_model_base = _compact_norm(_strip_parenthesized_suffix(target_car["model"]))
    target_full_base = _compact_norm(target_brand + _strip_parenthesized_suffix(target_car["model"]))

    conflicts: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _entry_matches(hay: str, entry: dict[str, Any], same_brand: bool) -> bool:
        other = entry["car"]
        other_model_base = entry["modelBaseRaw"]
        other_model_compact = entry["modelBase"]
        if same_brand:
            allowed_prefixes = (other["brand"], target_brand)
            return _token_matches_with_boundary(
                hay, other_model_base, allowed_cjk_prefixes=allowed_prefixes
            ) or _token_matches_with_boundary(
                hay, f"{other['brand']} {other_model_base}", allowed_cjk_prefixes=allowed_prefixes
            )
        has_cjk = any(_is_cjk(ch) for ch in other_model_compact)
        has_non_ascii_non_cjk = any(ord(ch) > 127 and not _is_cjk(ch) for ch in other_model_compact)
        if (
            (has_cjk and len(other_model_compact) >= 2)
            or has_non_ascii_non_cjk
            or (not has_cjk and len(other_model_compact) >= 5)
        ):
            return _token_matches_with_boundary(
                hay, other_model_base, allowed_cjk_prefixes=(other["brand"],)
            )
        return False

    shorter_same_brand_entries: list[dict[str, Any]] = []
    for entry in catalog_index["entries"]:
        other = entry["car"]
        if other["id"] == target_id:
            continue
        other_model_compact = entry["modelBase"]
        if not other_model_compact or other_model_compact == target_model_base:
            continue
        same_brand = _brands_compatible(other["brand"], target_brand)
        is_substr_of_target = (
            other_model_compact in target_model_base or other_model_compact in target_full_base
        )
        if is_substr_of_target:
            if same_brand:
                shorter_same_brand_entries.append(entry)
            continue
        if _entry_matches(cleaned_all, entry, same_brand) and other["id"] not in seen_ids:
            seen_ids.add(other["id"])
            conflicts.append(other)

    if shorter_same_brand_entries:
        cleaned_without_target = _strip_target_own_model_mentions_boundary_safe(cleaned_all, target_car)
        if cleaned_without_target:
            for entry in shorter_same_brand_entries:
                other = entry["car"]
                if other["id"] not in seen_ids and _entry_matches(
                    cleaned_without_target, entry, same_brand=True
                ):
                    seen_ids.add(other["id"])
                    conflicts.append(other)

    return conflicts


def route_submission(
    car_raw: str,
    content: str,
    ref_link: str,
    cars: list[dict[str, Any]],
    blacklist_ids: set[str] | None = None,
    catalog_index: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """分层路由（精确 ID 优先 + 全字段最长标准标签与跨品牌短名/双向车名/年款冲突隔离 + 安全回退）。"""
    idx = catalog_index if catalog_index is not None else build_catalog_index(cars, blacklist_ids)
    cars_by_id = idx["carsById"]
    bl_ids = idx["blacklistIds"]
    all_brands = idx["allBrands"]

    mentions = extract_explicit_car_ids(car_raw, content, ref_link)
    if mentions:
        unique_ids: list[str] = []
        malformed_ids: list[str] = []
        for m in mentions:
            mid = m["id"]
            if mid not in unique_ids:
                unique_ids.append(mid)
            if not m["validFormat"] and mid not in malformed_ids:
                malformed_ids.append(mid)

        if len(unique_ids) >= 2:
            source_desc = ", ".join(f"{m['field']}({m['role']}):`{m['id']}`" for m in mentions)
            return {
                "status": "id_conflict",
                "targetCarId": None,
                "candidateCarIds": unique_ids,
                "extractedMentions": mentions,
                "flags": [f"单条提交提取到多个不同显式 car ID（{source_desc}），已置空目标 ID 并强制人工审核"],
                "advisories": [],
            }

        single_id = unique_ids[0]
        if malformed_ids:
            return {
                "status": "id_not_found",
                "targetCarId": None,
                "candidateCarIds": [single_id],
                "extractedMentions": mentions,
                "flags": [f"显式 car ID 格式异常或为空（`{single_id}`），禁止截断或回退模糊匹配，需人工核对"],
                "advisories": [],
            }

        if single_id not in cars_by_id:
            msg = (
                f"显式 car ID `{single_id}` 命中已停售黑名单（discontinued_blacklist.json），禁止回退模糊匹配，需人工核对"
                if single_id in bl_ids
                else f"显式 car ID `{single_id}` 不在当前车型库中，禁止回退模糊匹配，需人工核对"
            )
            return {
                "status": "id_not_found",
                "targetCarId": None,
                "candidateCarIds": [single_id],
                "extractedMentions": mentions,
                "flags": [msg],
                "advisories": [],
            }

        car = cars_by_id[single_id]
        conflict_reasons: list[str] = []
        extra_candidates: list[str] = []
        advisories: list[str] = []
        if single_id in bl_ids:
            conflict_reasons.append(f"ID `{single_id}` 同时存在于目录与停售黑名单中，禁止自动路由")

        field_texts = {"Q2": car_raw or "", "Q3": content or "", "Q5": ref_link or ""}
        tag_spans_by_field: dict[str, list[tuple[int, int]]] = {"Q2": [], "Q3": [], "Q5": []}
        trailing_by_field: dict[str, list[str]] = {"Q2": [], "Q3": [], "Q5": []}

        for m in mentions:
            if m["sourceKind"] == "clipboard_tag":
                ok, trailing_supp, err_msg, tag_conflict_ids = _validate_single_clipboard_tag_label(
                    m.get("tagLabel"), car, m["field"], idx
                )
                if not ok and err_msg:
                    conflict_reasons.append(err_msg)
                for cid in tag_conflict_ids:
                    if cid not in extra_candidates:
                        extra_candidates.append(cid)
                tag_spans_by_field[m["field"]].append(m["matchSpan"])
                if trailing_supp:
                    trailing_by_field[m["field"]].append(trailing_supp)

        def _strip_field_tags_and_urls(field_name: str) -> str:
            raw_t = field_texts[field_name]
            spans = sorted(tag_spans_by_field[field_name])
            if spans:
                parts: list[str] = []
                cursor = 0
                for s, e in spans:
                    if s > cursor:
                        parts.append(raw_t[cursor:s])
                    cursor = max(cursor, e)
                if cursor < len(raw_t):
                    parts.append(raw_t[cursor:])
                outside = " ".join(p.strip() for p in parts if p.strip())
                combined = " ".join(p for p in (*trailing_by_field[field_name], outside) if p)
            else:
                combined = raw_t
            _, masked = _extract_site_urls_and_mask_text(combined, field_name)
            cleaned = SPECIFIC_CAR_ID_DECL_RE.sub(" ", masked)
            cleaned = BARE_ID_DECL_RE.sub(" ", cleaned)
            return re.sub(r"\s+", " ", cleaned).strip()

        q2_supp = _strip_field_tags_and_urls("Q2")
        q3_full_supp = _strip_field_tags_and_urls("Q3")
        q5_full_supp = _strip_field_tags_and_urls("Q5")

        q3_check_text = q3_full_supp if tag_spans_by_field["Q3"] else ""
        q5_check_text = q5_full_supp if tag_spans_by_field["Q5"] else ""
        for label_src, check_text in (
            ("Q2", q2_supp),
            ("Q3标签后", q3_check_text),
            ("Q5标签后", q5_check_text),
        ):
            if not check_text:
                continue
            conflicting_brands = [
                b for b in detect_brands_in_text(check_text, all_brands) if not _brands_compatible(b, car["brand"])
            ]
            if conflicting_brands:
                conflict_reasons.append(
                    f"{label_src} 文本提及与 ID `{single_id}`（{car['brand']}）冲突的品牌：{', '.join(conflicting_brands)}"
                )
            other_model_conflicts = _find_conflicting_other_models(check_text, car, idx)
            if other_model_conflicts:
                other_desc = ", ".join(f"`{c['id']}`({c['model']})" for c in other_model_conflicts)
                conflict_reasons.append(
                    f"{label_src} 文本提及与 ID `{single_id}`（{car['model']}）冲突的其他车型：{other_desc}"
                )
                for c in other_model_conflicts:
                    if c["id"] not in extra_candidates:
                        extra_candidates.append(c["id"])

        # K-2：Q2 独立填写短名在目录中直接命中其他品牌/车型（如 Q2="007" -> zeekr-007-2024 vs ID: dongfeng-epi-007-2024）
        if q2_supp:
            q2_lookup_compact = _compact_norm(_strip_explicit_years_for_lookup(q2_supp))
            if q2_lookup_compact:
                q2_exact_matches = [
                    e["car"] for e in idx["entries"] if q2_lookup_compact in e["exactKeys"]
                ]
                if q2_exact_matches and all(c["id"] != single_id for c in q2_exact_matches):
                    unreported = [c for c in q2_exact_matches if c["id"] not in extra_candidates]
                    if unreported:
                        other_desc = ", ".join(f"`{c['id']}`({c['brand']} {c['model']})" for c in unreported)
                        conflict_reasons.append(
                            f"Q2 独立短名“{q2_supp}”直接命中与 ID `{single_id}`（{car['brand']} {car['model']}）冲突的其他车型：{other_desc}"
                        )
                        for c in unreported:
                            extra_candidates.append(c["id"])

        catalog_model_years = extract_model_years(car["model"], allow_leading_year=False)
        all_supp_years = sorted(
            set(
                extract_model_years(q2_supp, allow_leading_year=True)
                + extract_model_years(q3_full_supp, allow_leading_year=False)
                + extract_model_years(q5_full_supp, allow_leading_year=False)
            )
        )
        if catalog_model_years:
            mismatched_all = sorted({y for y in all_supp_years if y not in catalog_model_years})
            if mismatched_all:
                conflict_reasons.append(
                    f"提交提及年款 {', '.join(f'{y}款' for y in mismatched_all)} "
                    f"与目标车型名显式年款 {', '.join(f'{y}款' for y in catalog_model_years)} 冲突"
                )
        elif all_supp_years:
            advisories.append(
                f"提交提及年款 {', '.join(f'{y}款' for y in all_supp_years)}，"
                "库内车名未标注具体年款（不以 ID 尾缀年份为准），请人工核对适用年款"
            )

        if conflict_reasons:
            candidates = [single_id] + [cid for cid in extra_candidates if cid != single_id]
            return {
                "status": "exact_id_conflict",
                "targetCarId": None,
                "candidateCarIds": candidates,
                "extractedMentions": mentions,
                "flags": [f"高优先级冲突：{r}" for r in conflict_reasons],
                "advisories": advisories,
            }

        if all(m["role"] == "body_reference" for m in mentions):
            advisories.append("精确 ID 提取自正文（Q3），请确认非交叉引用他车")
        return {
            "status": "exact_id",
            "targetCarId": single_id,
            "candidateCarIds": [single_id],
            "extractedMentions": mentions,
            "flags": [],
            "advisories": advisories,
        }

    # --- 无显式 ID 时的安全回退 ---
    raw_q = (car_raw or "").strip()
    if not raw_q:
        return {
            "status": "unmatched",
            "targetCarId": None,
            "candidateCarIds": [],
            "extractedMentions": [],
            "flags": ["问卷未填写车型名称，无法路由"],
            "advisories": [],
        }

    submitted_years = sorted(
        set(
            extract_model_years(raw_q, allow_leading_year=True)
            + extract_model_years(content or "", allow_leading_year=False)
        )
    )
    cleaned_q = _strip_explicit_years_for_lookup(raw_q)
    cleaned_q_compact = _compact_norm(cleaned_q)
    cleaned_q_search = _normalize_search_text(cleaned_q)
    detected_brands = detect_brands_in_text(cleaned_q, all_brands)

    eligible_entries = (
        [e for e in idx["entries"] if any(_brands_compatible(b, e["brand"]) for b in detected_brands)]
        if detected_brands
        else idx["entries"]
    )

    exact_entries = [e for e in eligible_entries if cleaned_q_compact in e["exactKeys"]]
    if len(exact_entries) == 1:
        entry = exact_entries[0]
        car = entry["car"]
        if car["id"] in bl_ids:
            return {
                "status": "ambiguous",
                "targetCarId": None,
                "candidateCarIds": [car["id"]],
                "extractedMentions": [],
                "flags": [f"命中车型 `{car['id']}` 同时存在于黑名单中，禁止自动归属"],
                "advisories": [],
            }
        catalog_model_years = entry["catalogModelYears"]
        if catalog_model_years and submitted_years:
            mismatched = [y for y in submitted_years if y not in catalog_model_years]
            if mismatched:
                return {
                    "status": "year_mismatch_candidate",
                    "targetCarId": None,
                    "candidateCarIds": [car["id"]],
                    "extractedMentions": [],
                    "flags": [
                        f"提交年款 {', '.join(f'{y}款' for y in mismatched)} 与候选车型 "
                        f"`{car['id']}`（{car['model']}）显式年款冲突，仅作候选供人工审核"
                    ],
                    "advisories": [],
                }
        advisories = []
        if submitted_years and not catalog_model_years:
            advisories.append(
                f"提交提及年款 {', '.join(f'{y}款' for y in submitted_years)}，"
                "库内车名未标注具体年款（不以 ID 尾缀年份为准），请人工核对适用年款"
            )
        return {
            "status": "exact_name",
            "targetCarId": car["id"],
            "candidateCarIds": [car["id"]],
            "extractedMentions": [],
            "flags": [],
            "advisories": advisories,
        }

    if len(exact_entries) > 1:
        ids = [e["id"] for e in exact_entries]
        return {
            "status": "ambiguous",
            "targetCarId": None,
            "candidateCarIds": ids,
            "extractedMentions": [],
            "flags": [f"车名命中多台候选车型（共 {len(ids)} 台），不自动定归属，请人工确认"],
            "advisories": [],
        }

    kw_entries = [e for e in eligible_entries if cleaned_q_compact in e["uniqueKeywords"]]
    if kw_entries:
        return {
            "status": "keyword_candidate",
            "targetCarId": None,
            "candidateCarIds": [e["id"] for e in kw_entries],
            "extractedMentions": [],
            "flags": ["仅通过搜索关键词命中（非精确车名，可能涉及老款/经典版/跨代际），不自动定归属，请人工核对"],
            "advisories": [],
        }

    partial_entries: list[dict[str, Any]] = []
    for entry in eligible_entries:
        brand = entry["brand"]
        model_base = entry["modelBaseRaw"]
        if not model_base:
            continue
        allowed_prefixes = tuple(COMPATIBLE_BRAND_GROUPS.get(brand, frozenset({brand})))
        matched = _token_matches_with_boundary(
            cleaned_q_search, model_base, allowed_cjk_prefixes=allowed_prefixes
        )
        if not matched:
            brand_model = (
                model_base
                if entry["modelBase"].startswith(_compact_norm(brand))
                else f"{brand} {model_base}"
            )
            matched = _token_matches_with_boundary(
                cleaned_q_search, brand_model, allowed_cjk_prefixes=allowed_prefixes
            )
        if not matched:
            q_without_brand = cleaned_q_search
            for b in detected_brands:
                q_without_brand = re.sub(re.escape(b.casefold()), " ", q_without_brand).strip()
            if len(_compact_norm(q_without_brand)) >= 2:
                matched = _token_matches_with_boundary(
                    _normalize_search_text(model_base),
                    q_without_brand,
                    allowed_cjk_prefixes=allowed_prefixes,
                )
        if matched:
            partial_entries.append(entry)

    if partial_entries:
        ids = [e["id"] for e in partial_entries]
        return {
            "status": "ambiguous" if len(ids) > 1 else "partial_candidate",
            "targetCarId": None,
            "candidateCarIds": ids,
            "extractedMentions": [],
            "flags": [
                f"子串候选命中多台车型（共 {len(ids)} 台），不自动定归属，请人工确认"
                if len(ids) > 1
                else "仅通过车名子串/配置后缀匹配，不自动定归属，请人工核对具体车系与年款"
            ],
            "advisories": [],
        }

    return {
        "status": "unmatched",
        "targetCarId": None,
        "candidateCarIds": [],
        "extractedMentions": [],
        "flags": [],
        "advisories": [],
    }


def detect_ambiguities(
    text: str,
    routing: dict[str, Any],
    submit_type: str,
) -> list[str]:
    flags: list[str] = list(routing.get("flags", [])) + list(routing.get("advisories", []))
    if routing.get("status") in ("malformed_row", "blank_row"):
        return flags

    has_match = bool(routing.get("targetCarId")) or bool(routing.get("candidateCarIds"))
    if routing.get("status") == "unmatched" and "新增" not in submit_type:
        flags.append("库内未命中，请确认是否为新增或停售车型")
    if "预紧" in text and "dlt" not in text.lower() and "动态锁舌" not in text:
        flags.append("未明确 DLT 动态锁舌状态（须标 unknown）")
    if "新增" in submit_type or not has_match:
        if "万" not in text and not re.search(r"\d+\.\d+", text):
            flags.append("未提供指导价区间")
        if "aeb" not in text.lower() and "主动刹车" not in text:
            flags.append("未明确 AEB 是否全系标配")
    if "气囊" in text and "短气帘" not in text and "纸尿裤" not in text and "侧气帘" not in text:
        flags.append("提及气囊但未明确是否带完整贯穿侧气帘")
    return flags


def _is_windows_reserved_segment(seg: str) -> bool:
    stem_raw = seg.split(".", 1)[0].rstrip(" ")
    if stem_raw.upper() in WINDOWS_RESERVED_DEVICE_NAMES:
        return True
    return unicodedata.normalize("NFKC", stem_raw).rstrip(" ").upper() in WINDOWS_RESERVED_DEVICE_NAMES


def _validate_zip_member_path(member: zipfile.ZipInfo) -> tuple[list[str] | None, str | None]:
    """校验 ZIP 条目路径与属性（filename/orig_filename、NUL、符号链接、Zip Slip、Windows 非法字符与保留名）。"""
    raw_name = member.filename
    orig_name = getattr(member, "orig_filename", raw_name)
    mode = member.external_attr >> 16
    if stat.S_ISLNK(mode):
        return None, f"拒绝符号链接条目：{raw_name!r}"
    if mode and (
        stat.S_ISFIFO(mode) or stat.S_ISCHR(mode) or stat.S_ISBLK(mode) or stat.S_ISSOCK(mode)
    ):
        return None, f"拒绝特殊设备文件条目：{raw_name!r}"

    if not raw_name or "\x00" in raw_name or (isinstance(orig_name, str) and "\x00" in orig_name):
        return None, f"拒绝含空路径或 NUL 字节的条目：{orig_name!r}"
    if isinstance(orig_name, str) and orig_name != raw_name:
        return None, f"拒绝原始文件名与解析名不一致的异常条目：{orig_name!r}"
    if raw_name.startswith(("/", "\\")):
        return None, f"拒绝绝对路径或 UNC 路径条目：{raw_name!r}"
    if re.match(r"^[a-zA-Z]:", raw_name):
        return None, f"拒绝含 Windows 盘符的条目：{raw_name!r}"

    segments = re.split(r"[/\\]", raw_name)
    if any(seg == "" for seg in segments):
        return None, f"拒绝含空路径段的异常条目：{raw_name!r}"

    for seg in segments:
        if seg in (".", ".."):
            return None, f"拒绝路径穿越条目（Zip Slip）：{raw_name!r}"
        if any(ch in WINDOWS_ILLEGAL_CHARS for ch in seg):
            return None, f"拒绝含 Windows 非法字符（<>:\"|?*）的条目：{raw_name!r}"
        if seg.endswith(".") or seg.endswith(" "):
            return None, f"拒绝含尾点或尾空格的 Windows 高危路径条目：{raw_name!r}"
        if any(ord(ch) < 32 for ch in seg):
            return None, f"拒绝含控制字符的条目：{raw_name!r}"
        if _is_windows_reserved_segment(seg):
            return None, f"拒绝 Windows 保留设备名条目：{raw_name!r}"

    return segments, None


def _safe_extract_dir_prefix(zip_path: Path, sha256_hex: str) -> str:
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", zip_path.stem).strip("._ ")
    if not safe_stem or _is_windows_reserved_segment(safe_stem):
        safe_stem = "archive"
    return f"{safe_stem}-{sha256_hex[:8]}-"


def _allocate_non_colliding_relpath(
    segments: list[str],
    used_relpaths_ci: set[str],
    extract_dir: Path | None,
) -> tuple[list[str], bool]:
    parent_segs = segments[:-1]
    orig_name = segments[-1]
    rel_key = "/".join(segments).casefold()
    if rel_key not in used_relpaths_ci and (
        extract_dir is None or not extract_dir.joinpath(*segments).exists()
    ):
        used_relpaths_ci.add(rel_key)
        return segments, False

    p = Path(orig_name)
    dup_idx = 1
    while True:
        new_segs = parent_segs + [f"{p.stem}__dup{dup_idx}{p.suffix}"]
        new_key = "/".join(new_segs).casefold()
        if new_key not in used_relpaths_ci and (
            extract_dir is None or not extract_dir.joinpath(*new_segs).exists()
        ):
            used_relpaths_ci.add(new_key)
            return new_segs, True
        dup_idx += 1


def _write_exclusive_member_file(
    segments: list[str],
    used_relpaths_ci: set[str],
    extract_dir: Path,
    resolved_root: Path,
    member_chunks: list[bytes],
    member_name: str,
    max_retries: int = 128,
) -> tuple[Path, list[str], bool, os.stat_result]:
    """
    使用独占创建模式（'xb' / O_CREAT|O_EXCL）落盘 ZIP 成员，绝不覆盖并发抢先创建的同名外部文件。
    """
    for _ in range(max_retries):
        alloc_segs, was_renamed = _allocate_non_colliding_relpath(
            segments, used_relpaths_ci, extract_dir
        )
        target = extract_dir.joinpath(*alloc_segs)
        cur = extract_dir
        for part in alloc_segs[:-1]:
            cur = cur / part
            if cur.exists() and _is_reparse_or_symlink(cur):
                raise AttachmentError(f"解压目录内存在符号链接/目录联接子目录，已拒绝：{member_name!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.parent.resolve().is_relative_to(resolved_root):
            raise AttachmentError(f"路径逃逸解压根目录，已拒绝：{member_name!r}")
        if _is_reparse_or_symlink(target):
            continue
        try:
            with open(target, "xb") as dst_stream:
                for chunk in member_chunks:
                    dst_stream.write(chunk)
                dst_stream.flush()
                fst = os.fstat(dst_stream.fileno())
            if not target.resolve().is_relative_to(resolved_root):
                raise AttachmentError(f"路径逃逸解压根目录，已拒绝：{member_name!r}")
            return target, alloc_segs, was_renamed, fst
        except FileExistsError:
            continue
    raise AttachmentError(f"无法独占创建解压文件（并发抢占重试超限）：{member_name!r}")


def _stem_competes_with_other_csv(zip_stem_cf: str, other_csv_stems_cf: set[str]) -> bool:
    for other in other_csv_stems_cf:
        if zip_stem_cf == other:
            return True
        if zip_stem_cf.startswith(other):
            rem = zip_stem_cf[len(other) :]
            if rem and rem[0] in ("_", "-", ".", "("):
                return True
    return False


def _zip_matches_csv_batch_strict(
    zip_path: Path,
    csv_path: Path,
    other_csv_stems_cf: set[str],
) -> bool:
    """仅接受精确同 stem 或明确分卷后缀（_partN/.partN/_volN/(N)）且无其他 CSV 竞争的 ZIP。"""
    z_stem = zip_path.stem.casefold()
    c_stem = csv_path.stem.casefold()
    if _stem_competes_with_other_csv(z_stem, other_csv_stems_cf):
        return False
    if z_stem == c_stem:
        return True
    if z_stem.startswith(c_stem):
        return bool(SPLIT_VOLUME_SUFFIX_RE.fullmatch(z_stem[len(c_stem) :]))
    return False


def _scan_parent_batch_dir(
    csv_dir: Path,
    survey_id: str,
) -> tuple[list[Path], list[Path], dict[str, Any]]:
    """
    使用 os.scandir 严格遍历 CSV 所在父目录，捕获 PermissionError/OSError 直接阻断中止（绝不静默当无附件继续）。
    同时捕获全部同目录 *.csv 与 <survey_id>_*.zip 快照以防锁外新增竞争 CSV/ZIP。
    """
    prefix_cf = f"{survey_id}_".casefold()
    csv_files: list[Path] = []
    same_survey_zips: list[Path] = []
    csv_snap: list[list[Any]] = []
    zip_snap: list[list[Any]] = []

    try:
        with os.scandir(csv_dir) as it:
            entries = list(it)
    except OSError as exc:
        raise AttachmentError(f"无法遍历 CSV 所在目录 {csv_dir}: {exc}") from exc

    for entry in entries:
        name_cf = entry.name.casefold()
        is_csv = name_cf.endswith(".csv")
        is_zip = name_cf.startswith(prefix_cf) and name_cf.endswith(".zip")
        if not is_csv and not is_zip:
            continue
        p = Path(entry.path)
        try:
            st = os.lstat(p)
            is_reg_or_link = stat.S_ISREG(st.st_mode) or _is_reparse_or_symlink(p)
        except OSError as exc:
            raise AttachmentError(f"无法读取目录项元信息 {entry.name}: {exc}") from exc
        if not is_reg_or_link:
            continue
        real = _normcase_realpath(p)
        if is_csv:
            csv_files.append(p)
            csv_snap.append([real, entry.name, st.st_size])
        elif is_zip:
            same_survey_zips.append(p)
            zip_snap.append([real, entry.name, st.st_size])

    csv_files.sort(key=lambda p: p.name.casefold())
    same_survey_zips.sort(key=lambda p: p.name.casefold())
    csv_snap.sort()
    zip_snap.sort()
    return csv_files, same_survey_zips, {"csvFiles": csv_snap, "sameSurveyZips": zip_snap}


def snapshot_parent_batch_dir(csv_dir: Path, survey_id: str) -> dict[str, Any]:
    validate_survey_id(survey_id)
    _, _, snap = _scan_parent_batch_dir(csv_dir, survey_id)
    return snap


def resolve_attachments_sources(
    csv_path: Path,
    attachments_arg: Path | None,
    survey_id: str,
) -> tuple[list[Path], list[Path]]:
    """
    严格定位同批附件源：
    - 显式 --attachments：校验存在、非符号链接/目录联接与问卷 ID 前缀；
    - 省略 --attachments：使用 os.scandir 遍历父目录（遇权限/IO 异常直接阻断），仅自动接受精确同 stem 或明确分卷且无竞争 CSV 的 ZIP。
    """
    validate_survey_id(survey_id)
    if attachments_arg is not None:
        _check_input_parent(attachments_arg, AttachmentError)
        if not attachments_arg.exists():
            raise AttachmentError(f"指定的附件路径不存在：{attachments_arg}")
        if _is_reparse_or_symlink(attachments_arg):
            raise AttachmentError(f"拒绝符号链接或目录联接附件路径：{attachments_arg}")
        _checked_external_path(attachments_arg, AttachmentError)
        if attachments_arg.is_file() and attachments_arg.suffix.lower() == ".zip":
            m_prefix = CSV_SURVEY_PREFIX_RE.match(attachments_arg.name)
            if m_prefix and m_prefix.group(1) != survey_id:
                raise AttachmentError(
                    f"显式附件 ZIP 文件名前缀问卷 ID（{m_prefix.group(1)}）与目标 --survey-id（{survey_id}）不一致，已拒绝挂载"
                )
        return [attachments_arg], []

    _checked_external_path(csv_path, AttachmentError)
    csv_files, same_survey_zips, _ = _scan_parent_batch_dir(csv_path.parent, survey_id)
    if not same_survey_zips:
        return [], []

    other_csv_stems_cf = {
        p.stem.casefold() for p in csv_files if not _paths_refer_to_same_file(p, csv_path)
    }

    matched: list[Path] = []
    unconfirmed: list[Path] = []
    for zp in same_survey_zips:
        if _zip_matches_csv_batch_strict(zp, csv_path, other_csv_stems_cf):
            # 自动匹配的链接仍由附件安全报告阻断，不当作普通文件读取。
            if not _is_reparse_or_symlink(zp):
                _checked_external_path(zp, AttachmentError)
            matched.append(zp)
        else:
            unconfirmed.append(zp)
    return matched, unconfirmed


def scan_explicit_directory_manifest(source: Path) -> tuple[list[list[Any]], list[str]]:
    """严格扫描显式附件目录成员清单；遇 PermissionError/OSError 直接阻断中止。"""
    resolved_dir = _checked_external_path(source, AttachmentError)
    members: list[list[Any]] = []
    security_issues: list[str] = []

    def _on_walk_error(exc: OSError) -> None:
        raise AttachmentError(f"显式附件目录扫描权限/IO 失败（{source.name}）：{exc}") from exc

    for dirpath, dirnames, filenames in os.walk(source, followlinks=False, onerror=_on_walk_error):
        current_dir = Path(dirpath)
        safe_dirnames: list[str] = []
        for d in sorted(dirnames):
            sub = current_dir / d
            if _is_reparse_or_symlink(sub):
                security_issues.append(f"[{source.name}] 跳过符号链接/目录联接子目录：{sub.relative_to(source)}")
            else:
                _checked_external_path(sub, AttachmentError)
                safe_dirnames.append(d)
        dirnames[:] = safe_dirnames

        for fn in sorted(filenames):
            fp = current_dir / fn
            if _is_reparse_or_symlink(fp):
                security_issues.append(f"[{source.name}] 跳过符号链接文件：{fp.relative_to(source)}")
                continue
            try:
                if not fp.is_file():
                    continue
                if not _checked_external_path(fp, AttachmentError).is_relative_to(resolved_dir):
                    security_issues.append(f"[{source.name}] 跳过越界文件：{fp.name}")
                    continue
                file_sha, file_size = _stream_file_sha256(fp)
            except OSError as exc:
                raise AttachmentError(f"读取显式附件目录文件失败（{fp.name}）：{exc}") from exc
            members.append([fp.relative_to(source).as_posix(), file_size, file_sha])

    members.sort()
    return members, security_issues


def extract_or_scan_attachments(
    sources: list[Path],
    extract_root: Path,
    max_zip_files: int = DEFAULT_MAX_ZIP_FILES,
    max_zip_entries: int = DEFAULT_MAX_ZIP_ENTRIES,
    max_zip_archive_bytes: int = DEFAULT_MAX_ZIP_ARCHIVE_BYTES,
    max_zip_total_bytes: int = DEFAULT_MAX_ZIP_TOTAL_BYTES,
    max_zip_single_file_bytes: int = DEFAULT_MAX_ZIP_SINGLE_FILE_BYTES,
    extract_to_disk: bool = True,
) -> dict[str, Any]:
    """
    单次不可变读包算哈希、安全校验与解压（根除 A->B->A 竞态，全流程零删除用户/解压文件）：
    - 每个 ZIP 先检查符号链接与体积上限，单次流式分块读入受限不可变 bytes；
    - 对同一份不可变 bytes 计算 SHA-256、经 io.BytesIO 打开 ZipFile 完成全部安全检查与流式解压；
    - extract_to_disk=False 时纯内存完成核验（单 --cleanup 零落盘）；
    - extract_to_disk=True 时以独占创建模式（'xb' / O_EXCL）写入 extract_root 下的全新 mkdtemp 子目录并记录目录与成员身份。
    """
    extracted_files: list[dict[str, Any]] = []
    extract_dirs: list[Path] = []
    extract_dir_records: list[dict[str, Any]] = []
    source_snapshots: dict[Path, dict[str, Any]] = {}
    dir_manifests: dict[Path, list[list[Any]]] = {}
    security_issues: list[str] = []
    collision_issues: list[str] = []
    empty_archives: list[str] = []

    for source in sources:
        if _is_reparse_or_symlink(source):
            security_issues.append(f"拒绝符号链接/目录联接附件源：{source.name}")
            continue

        _checked_external_path(source, AttachmentError)
        source_real = _normcase_realpath(source)

        if source.is_file() and source.suffix.lower() == ".zip":
            try:
                raw_zip_bytes, zip_snap = _read_file_bounded_bytes(
                    source, max_bytes=max_zip_archive_bytes
                )
            except AttachmentError as exc:
                security_issues.append(str(exc))
                continue
            except OSError as exc:
                raise AttachmentError(f"无法读取附件 ZIP {source.name}: {exc}") from exc

            zip_sha256 = zip_snap["sha256"]
            source_snapshots[source] = zip_snap
            source_id = f"zip:{source_real}"

            try:
                zf = zipfile.ZipFile(io.BytesIO(raw_zip_bytes), "r")
            except (zipfile.BadZipFile, UnicodeError, NotImplementedError, EOFError) as exc:
                raise AttachmentError(f"附件 ZIP 文件损坏：{source.name} ({exc})") from exc

            extract_dir: Path | None = None
            resolved_root: Path | None = None
            extract_dir_rec: dict[str, Any] | None = None
            used_relpaths_ci: set[str] = set()
            by_orig_key_ci: dict[str, list[dict[str, Any]]] = {}
            file_count = 0
            total_bytes = 0

            with zf:
                members = zf.infolist()
                if len(members) > max_zip_entries:
                    security_issues.append(
                        f"[{source.name}] 归档条目总数（{len(members)}）超过安全上限（{max_zip_entries}），已拒绝解压"
                    )
                    members = []

                for member in members:
                    if member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or member.flag_bits & 1:
                        security_issues.append(f"[{source.name}] 仅接受未加密的存储或 DEFLATE 条目，已拒绝：{member.filename!r}")
                        continue
                    # P1-7：先校验 ZIP_STORED 长度一致性（覆盖目录条目与普通文件条目）
                    if member.compress_type == zipfile.ZIP_STORED and member.compress_size != member.file_size:
                        security_issues.append(
                            f"[{source.name}] 未压缩条目声明体积（{member.file_size}）与存储体积（{member.compress_size}）不一致，已拒绝：{member.filename!r}"
                        )
                        continue

                    is_dir_entry = member.is_dir() or member.filename.endswith(("/", "\\"))
                    if is_dir_entry:
                        dir_name = member.filename.rstrip("/\\")
                        if dir_name:
                            fake = zipfile.ZipInfo(dir_name)
                            fake.orig_filename = getattr(member, "orig_filename", member.filename).rstrip("/\\")
                            fake.external_attr = member.external_attr
                            _, err = _validate_zip_member_path(fake)
                            if err:
                                security_issues.append(f"[{source.name}] {err}")
                        has_payload = member.file_size > 0 or (
                            member.compress_type == zipfile.ZIP_STORED and member.compress_size > 0
                        )
                        if not has_payload:
                            dir_stream_info = copy.copy(member)
                            if member.compress_type != zipfile.ZIP_STORED:
                                dir_stream_info.file_size = 65536
                            try:
                                with zf.open(dir_stream_info, "r") as ds:
                                    if len(ds.read(1)) > 0:
                                        has_payload = True
                            except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError):
                                has_payload = True
                        if has_payload:
                            security_issues.append(
                                f"[{source.name}] 拒绝携带隐藏数据负载的目录条目（声明 {member.file_size} 字节）：{member.filename!r}"
                            )
                        continue

                    segments, err = _validate_zip_member_path(member)
                    if err or segments is None:
                        security_issues.append(f"[{source.name}] {err}")
                        continue

                    file_count += 1
                    if file_count > max_zip_files:
                        security_issues.append(
                            f"[{source.name}] 文件数量超过安全上限（{max_zip_files} 个），已中止继续解压"
                        )
                        break

                    if member.file_size > max_zip_single_file_bytes:
                        security_issues.append(
                            f"[{source.name}] 单文件声明体积超过上限：{member.filename!r}"
                        )
                        continue
                    if total_bytes + member.file_size > max_zip_total_bytes:
                        security_issues.append(
                            f"[{source.name}] 解压总字节数超过安全上限（{max_zip_total_bytes} 字节），已中止继续解压"
                        )
                        break

                    # 对压缩流不轻信头内声明 file_size，真实按流式解压上限校验并先在内存中完成边界检查（零半成品落盘）
                    stream_info = copy.copy(member)
                    remaining_total_budget = max_zip_total_bytes - total_bytes
                    effective_member_cap = min(max_zip_single_file_bytes, remaining_total_budget)
                    if member.compress_type != zipfile.ZIP_STORED:
                        stream_info.file_size = max(member.file_size, effective_member_cap + 65536)

                    member_hasher = hashlib.sha256()
                    member_chunks: list[bytes] = []
                    written = 0
                    exceeded = False
                    try:
                        with zf.open(stream_info, "r") as src_stream:
                            while True:
                                rem_single = max_zip_single_file_bytes - written
                                rem_total = max_zip_total_bytes - (total_bytes + written)
                                read_cap = min(65536, max(1, min(rem_single, rem_total) + 1))
                                chunk = src_stream.read(read_cap)
                                if not chunk:
                                    break
                                written += len(chunk)
                                if written > max_zip_single_file_bytes or (
                                    total_bytes + written > max_zip_total_bytes
                                ):
                                    exceeded = True
                                    break
                                member_hasher.update(chunk)
                                member_chunks.append(chunk)
                    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
                        raise AttachmentError(
                            f"附件 ZIP 条目损坏（{source.name}:{member.filename!r}）：{exc}"
                        ) from exc

                    if exceeded:
                        security_issues.append(
                            f"[{source.name}] 实际流式解压字节数超过安全上限，已中止：{member.filename!r}"
                        )
                        break

                    if written != member.file_size:
                        security_issues.append(
                            f"[{source.name}] 条目实际解压字节（{written}）与 ZIP 头声明（{member.file_size}）不一致，已拒绝：{member.filename!r}"
                        )
                        continue

                    orig_key_ci = "/".join(segments).casefold()
                    file_sha = member_hasher.hexdigest()

                    if extract_to_disk:
                        if extract_dir is None:
                            _validate_output_directory(extract_root, AttachmentError)
                            extract_root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                            extract_root.mkdir(mode=0o700, exist_ok=True)
                            extract_dir = Path(
                                tempfile.mkdtemp(
                                    prefix=_safe_extract_dir_prefix(source, zip_sha256),
                                    dir=str(extract_root),
                                )
                            )
                            resolved_root = extract_dir.resolve()
                            dir_st = os.lstat(extract_dir)
                            extract_dir_rec = {
                                "path": extract_dir,
                                "canonicalPath": _canonical_abs_path(extract_dir),
                                "extractRootReal": _normcase_realpath(extract_root),
                                "st_dev": dir_st.st_dev,
                                "st_ino": dir_st.st_ino,
                                "members": {},
                                "subdirs": set(),
                            }
                            extract_dirs.append(extract_dir)
                            extract_dir_records.append(extract_dir_rec)

                        assert resolved_root is not None and extract_dir_rec is not None
                        target, alloc_segs, was_renamed, fst = _write_exclusive_member_file(
                            segments=segments,
                            used_relpaths_ci=used_relpaths_ci,
                            extract_dir=extract_dir,
                            resolved_root=resolved_root,
                            member_chunks=member_chunks,
                            member_name=member.filename,
                        )
                        rel_posix = "/".join(alloc_segs)
                        extract_dir_rec["members"][os.path.normcase(rel_posix)] = {
                            "st_dev": fst.st_dev,
                            "st_ino": fst.st_ino,
                            "size": written,
                            "sha256": file_sha,
                        }
                        for depth in range(1, len(alloc_segs)):
                            extract_dir_rec["subdirs"].add(os.path.normcase("/".join(alloc_segs[:depth])))
                    else:
                        alloc_segs, was_renamed = _allocate_non_colliding_relpath(
                            segments, used_relpaths_ci, None
                        )
                        target = Path(f"<in-memory>/{source.name}/{'/'.join(alloc_segs)}")

                    total_bytes += written
                    orig_basename = segments[-1]
                    m_rid = BASENAME_RID_PREFIX_RE.match(orig_basename)
                    rec = {
                        "sourceId": source_id,
                        "sourceName": source.name,
                        "sourcePath": source,
                        "sourceKind": "zip",
                        "memberPath": member.filename,
                        "origBasename": orig_basename,
                        "path": target,
                        "basename": alloc_segs[-1],
                        "ridPrefix": m_rid.group(1) if m_rid else None,
                        "sha256": file_sha,
                        "size": written,
                        "renamedCollision": was_renamed,
                        "sameNameContentConflict": False,
                    }
                    extracted_files.append(rec)
                    by_orig_key_ci.setdefault(orig_key_ci, []).append(rec)

            if file_count == 0 and not security_issues:
                empty_archives.append(source.name)

            by_basename_ci: dict[str, list[dict[str, Any]]] = {}
            for item_list in by_orig_key_ci.values():
                for item in item_list:
                    by_basename_ci.setdefault(item["origBasename"].casefold(), []).append(item)

            reported_base_keys: set[str] = set()
            for group in by_orig_key_ci.values():
                if len(group) > 1 and len({item["sha256"] for item in group}) > 1:
                    for item in group:
                        item["sameNameContentConflict"] = True
                    reported_base_keys.add(group[0]["origBasename"].casefold())
                    collision_issues.append(
                        f"[{source.name}] 存在同名/大小写碰撞异内容条目（{group[0]['origBasename']}，"
                        f"共 {len(group)} 份，均已改名保留并转入待认领证据）"
                    )
            for base_key, group in by_basename_ci.items():
                if (
                    len(group) > 1
                    and base_key not in reported_base_keys
                    and len({item["sha256"] for item in group}) > 1
                ):
                    for item in group:
                        item["sameNameContentConflict"] = True
                    collision_issues.append(
                        f"[{source.name}] 不同子目录存在同名/大小写碰撞异内容文件（{group[0]['origBasename']}，"
                        f"共 {len(group)} 份，均已保留并转入待认领证据）"
                    )

        elif source.is_dir():
            source_id = f"dir:{source_real}"
            members_list, dir_sec = scan_explicit_directory_manifest(source)
            security_issues.extend(dir_sec)
            dir_manifests[source] = members_list
            dir_files_by_base: dict[str, list[dict[str, Any]]] = {}

            for rel_posix, file_size, file_sha in members_list:
                fp = source / Path(*rel_posix.split("/"))
                m_rid = BASENAME_RID_PREFIX_RE.match(fp.name)
                rec = {
                    "sourceId": source_id,
                    "sourceName": source.name,
                    "sourcePath": source,
                    "sourceKind": "dir",
                    "memberPath": rel_posix,
                    "origBasename": fp.name,
                    "path": fp,
                    "basename": fp.name,
                    "ridPrefix": m_rid.group(1) if m_rid else None,
                    "sha256": file_sha,
                    "size": file_size,
                    "renamedCollision": False,
                    "sameNameContentConflict": False,
                }
                extracted_files.append(rec)
                dir_files_by_base.setdefault(fp.name.casefold(), []).append(rec)

            for group in dir_files_by_base.values():
                if len(group) > 1 and len({item["sha256"] for item in group}) > 1:
                    for item in group:
                        item["sameNameContentConflict"] = True
                    collision_issues.append(
                        f"[{source.name}] 显式目录不同子目录存在同名/大小写碰撞异内容文件（{group[0]['origBasename']}，"
                        f"共 {len(group)} 份，均已转入待认领证据）"
                    )
        else:
            raise AttachmentError(f"不支持的附件源类型（仅支持 .zip 或目录）：{source}")

    return {
        "files": extracted_files,
        "extractDirs": extract_dirs,
        "extractDirRecords": extract_dir_records,
        "sourceSnapshots": source_snapshots,
        "dirManifests": dir_manifests,
        "securityIssues": security_issues,
        "collisionIssues": collision_issues,
        "emptyArchives": empty_archives,
    }


def _rid_sort_key(rid: str) -> tuple[int, int, int, str]:
    if not rid:
        return (2, 0, 0, "")
    if rid.isdigit():
        return (0, int(rid), len(rid), rid)
    return (1, 0, len(rid), rid)


def _check_attachment_consistency(
    rid: str,
    local_files: list[dict[str, Any]],
    hyperlinks: list[dict[str, str]],
) -> list[str]:
    notes: list[str] = []
    if hyperlinks and not local_files:
        return [f"存在 {len(hyperlinks)} 条未落地本地的问卷附件链接"]
    if local_files and not hyperlinks:
        return [f"配对到 {len(local_files)} 个本地附件，但 CSV 白名单附件列无对应超链接"]
    if not local_files and not hyperlinks:
        return notes

    if len(local_files) != len(hyperlinks):
        notes.append(
            f"本地附件（{len(local_files)} 个）与 CSV 超链接附件（{len(hyperlinks)} 条）数量不一致，请逐项核对"
        )

    local_names = [f["origBasename"].casefold() for f in local_files]
    local_stripped = [
        (
            f["origBasename"][len(rid) + 1 :].casefold()
            if rid and f["origBasename"].startswith(f"{rid}_")
            else f["origBasename"].casefold()
        )
        for f in local_files
    ]
    unmatched_hl_names: list[str] = []
    matched_local_indices: set[int] = set()
    for hl in hyperlinks:
        hl_name = (hl.get("filename") or "").strip()
        if not hl_name:
            continue
        hl_cf = hl_name.casefold()
        found_idx: int | None = None
        for idx, (ln, ls) in enumerate(zip(local_names, local_stripped)):
            if idx in matched_local_indices:
                continue
            if hl_cf == ln or hl_cf == ls or ls.endswith(f"_{hl_cf}"):
                found_idx = idx
                break
        if found_idx is None:
            unmatched_hl_names.append(hl_name)
        else:
            matched_local_indices.add(found_idx)

    if unmatched_hl_names:
        notes.append(
            f"本地附件与问卷超链接文件名不一致（未匹配文件名：{', '.join(unmatched_hl_names)}），请逐项核对"
        )
    return notes


def _analyze_global_attachments(
    all_files: list[dict[str, Any]],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str], list[dict[str, Any]]]:
    """先全局汇总所有来源冲突再分派（按规范化真实路径 sourceId 区分不同目录同名 ZIP）。"""
    by_rid: dict[str, list[dict[str, Any]]] = {}
    unclaimed: list[dict[str, Any]] = []

    for f_rec in all_files:
        rid_prefix = f_rec["ridPrefix"]
        if not rid_prefix:
            unclaimed.append(
                {
                    **f_rec,
                    "reasonCode": "ATT_NO_RID_PREFIX",
                    "reason": "文件名不符合 `<编号>_*` 前缀约定，无法自动归属",
                }
            )
            continue
        by_rid.setdefault(rid_prefix, []).append(f_rec)

    clean_by_rid: dict[str, list[dict[str, Any]]] = {}
    rid_conflict_reasons: dict[str, str] = {}

    for rid_prefix, group in sorted(by_rid.items(), key=lambda kv: _rid_sort_key(kv[0])):
        distinct_source_ids = sorted({str(f.get("sourceId") or f["sourceName"]) for f in group})
        has_internal_conflict = any(f["sameNameContentConflict"] for f in group)

        by_base_ci: dict[str, set[str]] = {}
        for f in group:
            by_base_ci.setdefault(f["origBasename"].casefold(), set()).add(f["sha256"])
        has_global_base_conflict = any(len(hashes) > 1 for hashes in by_base_ci.values())

        conflict_parts: list[str] = []
        if len(distinct_source_ids) > 1:
            source_labels = sorted(
                {str(f.get("sourcePath") or f.get("sourceId") or f["sourceName"]) for f in group}
            )
            conflict_parts.append(f"编号 `{rid_prefix}` 同时出现在多个附件来源（{', '.join(source_labels)}）")
        if has_internal_conflict or has_global_base_conflict:
            conflict_parts.append(f"编号 `{rid_prefix}` 存在同名/大小写碰撞异内容冲突")

        if conflict_parts:
            reason = "；".join(conflict_parts) + "，该编号整组附件已全部转入待认领证据"
            rid_conflict_reasons[rid_prefix] = reason
            for f_rec in group:
                unclaimed.append({**f_rec, "reasonCode": "ATT_RID_CONFLICT", "reason": reason})
        else:
            clean_by_rid[rid_prefix] = sorted(
                group,
                key=lambda x: (str(x.get("sourceId") or x["sourceName"]), x["memberPath"], x["sha256"]),
            )

    return clean_by_rid, rid_conflict_reasons, unclaimed


def process_survey_csv(
    csv_path: Path,
    cars: list[dict[str, Any]],
    blacklist_ids: set[str],
    survey_id: str,
    processed_state: dict[str, Any],
    attachments_sources: list[Path],
    extract_root: Path,
    unconfirmed_batch_zips: list[Path] | None = None,
    attachments_mode: str = "auto",
    parent_batch_snapshot: dict[str, Any] | None = None,
    max_zip_files: int = DEFAULT_MAX_ZIP_FILES,
    max_zip_entries: int = DEFAULT_MAX_ZIP_ENTRIES,
    max_zip_archive_bytes: int = DEFAULT_MAX_ZIP_ARCHIVE_BYTES,
    max_zip_total_bytes: int = DEFAULT_MAX_ZIP_TOTAL_BYTES,
    max_zip_single_file_bytes: int = DEFAULT_MAX_ZIP_SINGLE_FILE_BYTES,
    extract_to_disk: bool = True,
) -> dict[str, Any]:
    """执行逐条独立解析、精确路由、证据配对、全批错列隔离与状态/附件双摘要核验。"""
    validate_survey_id(survey_id)
    catalog_index = build_catalog_index(cars, blacklist_ids)
    raw_records, csv_meta = read_csv_records(csv_path)

    att_result = extract_or_scan_attachments(
        attachments_sources,
        extract_root=extract_root,
        max_zip_files=max_zip_files,
        max_zip_entries=max_zip_entries,
        max_zip_archive_bytes=max_zip_archive_bytes,
        max_zip_total_bytes=max_zip_total_bytes,
        max_zip_single_file_bytes=max_zip_single_file_bytes,
        extract_to_disk=extract_to_disk,
    )
    clean_att_by_rid, att_conflict_by_rid, unclaimed_evidence = _analyze_global_attachments(
        att_result["files"]
    )
    parent_snap = (
        parent_batch_snapshot
        if parent_batch_snapshot is not None
        else snapshot_parent_batch_dir(csv_path.parent, survey_id)
    )

    batch_has_malformed_row = any(rec["malformedRow"] for rec in raw_records)
    rid_counts: dict[str, int] = {}
    for rec in raw_records:
        if not rec["malformedRow"] and not rec["blankRow"] and rec["rid"]:
            rid_counts[rec["rid"]] = rid_counts.get(rec["rid"], 0) + 1
    duplicate_rids = {rid for rid, cnt in rid_counts.items() if cnt > 1}

    v2_records = processed_state.get("records", {})
    legacy_ids = processed_state.get("legacyIds", set())

    submissions: list[dict[str, Any]] = []
    skipped_processed: list[dict[str, Any]] = []
    skipped_processed_attachments: list[dict[str, Any]] = []
    consumed_clean_rids: set[str] = set()
    anomalous_rids: set[str] = set()

    for rec in raw_records:
        if rec["malformedRow"] or rec["blankRow"]:
            status_tag = "malformed_row" if rec["malformedRow"] else "blank_row"
            submissions.append(
                {
                    "internalKey": rec["internalKey"],
                    "logicalRowIndex": rec["logicalRowIndex"],
                    "rawRid": "",
                    "rid": "",
                    "submitType": "",
                    "carRaw": "",
                    "carRawExact": "",
                    "content": "",
                    "contentExact": "",
                    "refLink": "",
                    "refLinkExact": "",
                    "nickRaw": "",
                    "nickDisplay": "匿名群友",
                    "submittedAt": "",
                    "contentSha256": "",
                    "attachmentsSha256": compute_attachments_fingerprint([]),
                    "hyperlinkAttachments": [],
                    "localFiles": [],
                    "attachmentNotes": [],
                    "routing": {
                        "status": status_tag,
                        "targetCarId": None,
                        "candidateCarIds": [],
                        "extractedMentions": [],
                        "flags": [],
                        "advisories": [],
                    },
                    "anomalies": list(rec["rowAnomalies"]),
                    "errorCodes": list(rec["errorCodes"]),
                    "stateNotice": None,
                    "anomalyIsolated": True,
                    "emptyRid": True,
                    "duplicateRid": False,
                    "malformedRow": rec["malformedRow"],
                    "blankRow": rec["blankRow"],
                    "fingerprintMismatch": False,
                    "missingAttachmentDigest": False,
                    "legacyReview": False,
                    "eligibleForMarkProcessed": False,
                }
            )
            continue

        row = rec["row"]
        rid = rec["rid"]
        is_empty_rid = not rid
        is_dup_rid = bool(rid and rid in duplicate_rids)

        car_raw_exact = str(row.get(COL_CAR_RAW, ""))
        content_exact = str(row.get(COL_CONTENT, ""))
        ref_link_exact = str(row.get(COL_REF_LINK, ""))
        nick_raw_exact = str(row.get(COL_NICK, ""))
        submit_type_exact = str(row.get(COL_SUBMIT_TYPE, ""))
        submitted_at_exact = str(row.get(COL_END_TIME) or row.get(COL_START_TIME) or "")
        raw_att_cells = {k: str(v) for k, v in row.items() if is_whitelisted_attachment_column(k)}

        car_raw = car_raw_exact.strip()
        content = content_exact.strip()
        ref_link = ref_link_exact.strip()
        nick_display = normalize_nick_display(nick_raw_exact)
        submit_type = submit_type_exact.strip()
        submitted_at = submitted_at_exact.strip()
        hyperlinks = parse_hyperlinks(row)

        content_fp = compute_submission_fingerprint(
            survey_id=survey_id,
            rid=rid,
            submit_type=submit_type_exact,
            car_raw=car_raw_exact,
            content=content_exact,
            ref_link=ref_link_exact,
            nick_raw=nick_raw_exact,
            submitted_at=submitted_at_exact,
            hyperlink_attachments=hyperlinks,
            raw_attachment_cells=raw_att_cells,
        )

        anomalies: list[str] = []
        error_codes: list[str] = []
        if is_empty_rid:
            error_codes.append("EMPTY_RID")
            anomalies.append("答卷编号为空，已强制隔离（禁止自动挂本地附件与写入已处理记录）")
        if is_dup_rid:
            error_codes.append("DUPLICATE_RID")
            anomalies.append(
                f"答卷编号 `{rid}` 在当前 CSV 中重复出现（共 {rid_counts[rid]} 条），"
                "首条及后续所有条均强制隔离（禁止自动挂本地附件与写入已处理记录）"
            )

        has_att_conflict = bool(rid and rid in att_conflict_by_rid)
        candidate_local_files: list[dict[str, Any]] = []
        att_notes: list[str] = []
        if batch_has_malformed_row:
            att_notes.append("同批 CSV 存在错列/少列行，无法证明编号唯一性，全批禁止自动挂本地图与跳过")
        elif has_att_conflict:
            att_notes.append(att_conflict_by_rid[rid])
            error_codes.append("ATT_RID_CONFLICT")
        elif not is_empty_rid and not is_dup_rid and rid in clean_att_by_rid:
            candidate_local_files = list(clean_att_by_rid[rid])

        att_fp = compute_attachments_fingerprint(candidate_local_files)
        state_notice: str | None = None
        fingerprint_mismatch = False
        missing_att_digest = False
        legacy_review = False

        if not batch_has_malformed_row and not is_empty_rid and not is_dup_rid and not has_att_conflict:
            state_key = f"{survey_id}:{rid}"
            if state_key in v2_records:
                prev = v2_records[state_key]
                prev_content_fp = prev["contentSha256"]
                prev_att_fp = prev.get("attachmentsSha256")
                if prev_att_fp is None:
                    missing_att_digest = True
                    error_codes.append("STATE_MISSING_ATTACHMENT_DIGEST")
                    anomalies.append(
                        f"编号 `{rid}` 的旧版已处理状态缺少附件摘要，无法证明本地附件未变更，已强制保留供人工复核"
                    )
                elif prev_content_fp == content_fp and prev_att_fp == att_fp:
                    skipped_processed.append(
                        {
                            "internalKey": rec["internalKey"],
                            "rid": rid,
                            "contentSha256": content_fp,
                            "attachmentsSha256": att_fp,
                        }
                    )
                    if candidate_local_files:
                        skipped_processed_attachments.extend(candidate_local_files)
                        consumed_clean_rids.add(rid)
                    continue
                else:
                    fingerprint_mismatch = True
                    error_codes.append("PROCESSED_FINGERPRINT_MISMATCH")
                    diff_parts: list[str] = []
                    if prev_content_fp != content_fp:
                        diff_parts.append("CSV 提交内容指纹")
                    if prev_att_fp != att_fp:
                        diff_parts.append("本地附件来源/成员/内容摘要（新增、删除或修改）")
                    anomalies.append(
                        f"编号 `{rid}` 已存在于已处理记录（问卷 {survey_id}），但{'与'.join(diff_parts)}发生变更，"
                        "禁止静默跳过或推进状态，需人工复核"
                    )
            elif rid in legacy_ids:
                legacy_review = True
                state_notice = (
                    f"编号 `{rid}` 命中旧版裸编号已处理状态（无问卷范围、内容指纹与附件摘要），"
                    "保守保留供人工复核；仅在无阻断项时可通过 --mark-processed 迁移为 v2"
                )

        is_anomaly_isolated = bool(
            is_empty_rid
            or is_dup_rid
            or fingerprint_mismatch
            or missing_att_digest
            or has_att_conflict
        )
        if is_anomaly_isolated or batch_has_malformed_row:
            if is_anomaly_isolated and rid:
                anomalous_rids.add(rid)
            assigned_local_files: list[dict[str, Any]] = []
        else:
            assigned_local_files = candidate_local_files
            if assigned_local_files and rid:
                consumed_clean_rids.add(rid)

        routing = route_submission(
            car_raw=car_raw,
            content=content,
            ref_link=ref_link,
            cars=cars,
            blacklist_ids=blacklist_ids,
            catalog_index=catalog_index,
        )

        submissions.append(
            {
                "internalKey": rec["internalKey"],
                "logicalRowIndex": rec["logicalRowIndex"],
                "rawRid": rec["rawRid"],
                "rid": rid,
                "submitType": submit_type,
                "carRaw": car_raw,
                "carRawExact": car_raw_exact,
                "content": content,
                "contentExact": content_exact,
                "refLink": ref_link,
                "refLinkExact": ref_link_exact,
                "nickRaw": nick_raw_exact,
                "nickDisplay": nick_display,
                "submittedAt": submitted_at,
                "contentSha256": content_fp,
                "attachmentsSha256": att_fp,
                "hyperlinkAttachments": hyperlinks,
                "localFiles": assigned_local_files,
                "attachmentNotes": att_notes,
                "routing": routing,
                "anomalies": anomalies,
                "errorCodes": error_codes,
                "stateNotice": state_notice,
                "anomalyIsolated": is_anomaly_isolated,
                "emptyRid": is_empty_rid,
                "duplicateRid": is_dup_rid,
                "malformedRow": False,
                "blankRow": False,
                "fingerprintMismatch": fingerprint_mismatch,
                "missingAttachmentDigest": missing_att_digest,
                "legacyReview": legacy_review,
                "eligibleForMarkProcessed": not is_anomaly_isolated and not batch_has_malformed_row,
            }
        )

    for rid_prefix, f_list in sorted(clean_att_by_rid.items(), key=lambda kv: _rid_sort_key(kv[0])):
        if rid_prefix in consumed_clean_rids:
            continue
        if batch_has_malformed_row:
            reason_code, reason = (
                "ATT_BATCH_HAS_MALFORMED_ROW",
                "同批 CSV 存在错列/少列行，无法证明编号唯一性，禁止自动挂图",
            )
        elif rid_prefix in duplicate_rids or rid_prefix in anomalous_rids:
            reason_code, reason = (
                "ATT_ANOMALOUS_RID",
                f"对应编号 `{rid_prefix}` 存在重复编号或异常隔离，严禁自动配对",
            )
        else:
            reason_code, reason = (
                "ATT_UNMATCHED_RID",
                f"未在当前 CSV 中找到匹配的答卷编号 `{rid_prefix}`",
            )
        for f_rec in f_list:
            unclaimed_evidence.append({**f_rec, "reasonCode": reason_code, "reason": reason})

    for sub in submissions:
        if not sub["malformedRow"] and not sub["blankRow"]:
            sub["attachmentNotes"].extend(
                _check_attachment_consistency(sub["rid"], sub["localFiles"], sub["hyperlinkAttachments"])
            )
        sub["ambiguities"] = (
            list(sub["anomalies"])
            + ([sub["stateNotice"]] if sub["stateNotice"] else [])
            + list(sub["attachmentNotes"])
            + detect_ambiguities(sub["content"], sub["routing"], sub["submitType"])
        )

    submissions.sort(
        key=lambda s: (_rid_sort_key(s["rid"]), s["submittedAt"], s["contentSha256"], s["logicalRowIndex"])
    )
    unclaimed_evidence.sort(
        key=lambda e: (str(e.get("sourceId") or e["sourceName"]), e["memberPath"], e["sha256"], e["basename"])
    )

    blocking_codes: list[str] = []
    blocking_reasons: list[str] = []

    def _add_block(code: str, reason: str) -> None:
        if code not in blocking_codes:
            blocking_codes.append(code)
        blocking_reasons.append(reason)

    if catalog_index["catalogBlacklistOverlap"]:
        _add_block(
            BLOCK_CATALOG_BLACKLIST_OVERLAP,
            f"目录与停售黑名单存在交集：{', '.join(catalog_index['catalogBlacklistOverlap'])}",
        )
    valid_record_count = sum(
        1 for s in submissions if not s["malformedRow"] and not s["blankRow"]
    ) + len(skipped_processed)
    if valid_record_count == 0:
        _add_block(BLOCK_CSV_NO_VALID_RECORDS, "当前 CSV 不含任何有效业务记录")

    anomaly_count = sum(1 for s in submissions if s["anomalyIsolated"])
    if anomaly_count > 0:
        _add_block(
            BLOCK_ROW_ANOMALY_ISOLATED,
            f"存在 {anomaly_count} 条异常隔离记录（空编号/重复编号/错列/全空行/指纹变更/附件冲突）",
        )
    if unclaimed_evidence:
        _add_block(BLOCK_UNCLAIMED_EVIDENCE, f"存在 {len(unclaimed_evidence)} 份未归属或冲突的待认领证据")
    if att_result["securityIssues"]:
        _add_block(BLOCK_ATT_SECURITY_ISSUE, f"附件提取拦截 {len(att_result['securityIssues'])} 项安全异常")
    if any(f["sameNameContentConflict"] for f in att_result["files"]):
        _add_block(BLOCK_ATT_NAME_CONFLICT, "附件源存在同名/大小写碰撞异内容冲突")
    if att_result["emptyArchives"]:
        _add_block(
            BLOCK_ATT_EMPTY_ARCHIVE,
            f"附件包为空（0 个有效文件）：{', '.join(att_result['emptyArchives'])}",
        )
    unconfirmed_zips = list(unconfirmed_batch_zips or [])
    if unconfirmed_zips:
        _add_block(
            BLOCK_UNCONFIRMED_BATCH_ZIP,
            f"同目录存在未确认批次归属的同问卷 ZIP（{', '.join(p.name for p in unconfirmed_zips)}），"
            "请显式使用 --attachments 指定对应附件包",
        )

    return {
        "csvPath": csv_path,
        "csvMeta": csv_meta,
        "surveyId": survey_id,
        "attachmentsMode": attachments_mode,
        "attachmentsSources": list(attachments_sources),
        "unconfirmedBatchZips": unconfirmed_zips,
        "parentBatchSnapshot": parent_snap,
        "extractDirs": att_result["extractDirs"],
        "extractDirRecords": att_result["extractDirRecords"],
        "sourceSnapshots": att_result["sourceSnapshots"],
        "dirManifests": att_result["dirManifests"],
        "securityIssues": att_result["securityIssues"],
        "collisionIssues": att_result["collisionIssues"],
        "emptyArchives": att_result["emptyArchives"],
        "catalogBlacklistOverlap": catalog_index["catalogBlacklistOverlap"],
        "submissions": submissions,
        "skippedProcessed": skipped_processed,
        "skippedProcessedAttachments": skipped_processed_attachments,
        "unclaimedEvidence": unclaimed_evidence,
        "blockingCodes": blocking_codes,
        "blockingReasons": blocking_reasons,
        "canAdvanceState": len(blocking_codes) == 0,
    }


def _format_md_code(text: str) -> str:
    """CommonMark 无损多反引号代码跨度：完整保留反引号等字符，同时折叠换行防止 Markdown 注入。"""
    cleaned = (text or "").replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    max_run = max((len(m.group(0)) for m in re.finditer(r"`+", cleaned)), default=0)
    fence = "`" * (max_run + 1)
    if cleaned and (cleaned.startswith(("`", " ")) or cleaned.endswith(("`", " "))):
        return f"{fence} {cleaned} {fence}"
    return f"{fence}{cleaned}{fence}"


def _escape_md_text(text: str) -> str:
    s = (text or "").replace("\r\n", " / ").replace("\n", " / ").replace("\r", " / ")
    for ch in ("\\", "`", "|", "!", "[", "]", "#", "<", ">"):
        s = s.replace(ch, "\\" + ch)
    return s.strip()


def _format_routing_table_cell(
    routing: dict[str, Any],
    cars_by_id: dict[str, dict[str, Any]],
) -> str:
    status = routing["status"]
    if status == "malformed_row":
        return "[错列隔离·未路由]"
    if status == "blank_row":
        return "[全空行·未路由]"

    target_id = routing["targetCarId"]
    candidates = routing["candidateCarIds"]

    def _fmt_id(cid: str) -> str:
        car = cars_by_id.get(cid)
        return f"`{cid}` ({car['verificationStatus']})" if car else _format_md_code(cid)

    if status == "exact_id" and target_id:
        return f"[精确ID] {_fmt_id(target_id)}"
    if status == "exact_name" and target_id:
        return f"[精确车名] {_fmt_id(target_id)}"
    if not candidates:
        return "未命中（疑新增）"

    prefix_map = {
        "id_conflict": "[ID冲突·待审]",
        "id_not_found": "[无效/未知ID·待审]",
        "exact_id_conflict": "[ID与文本冲突·待审]",
        "year_mismatch_candidate": "[年款冲突·仅候选]",
        "keyword_candidate": "[关键词·仅候选]",
        "partial_candidate": "[子串·仅候选]",
        "ambiguous": "[多车候选·待审]",
    }
    prefix = prefix_map.get(status, "[候选·待审]")
    shown = ", ".join(_fmt_id(cid) for cid in candidates[:2])
    if len(candidates) > 2:
        shown += f" 等（+{len(candidates) - 2}，详见正文）"
    return f"{prefix} {shown}"


def render_markdown_report(
    result: dict[str, Any],
    cars: list[dict[str, Any]],
) -> str:
    cars_by_id = {c["id"]: c for c in cars}
    lines: list[str] = []
    csv_path: Path = result["csvPath"]
    submissions: list[dict[str, Any]] = result["submissions"]
    skipped_processed: list[dict[str, Any]] = result["skippedProcessed"]
    unclaimed: list[dict[str, Any]] = result["unclaimedEvidence"]
    att_sources: list[Path] = result["attachmentsSources"]
    unconfirmed_zips: list[Path] = result.get("unconfirmedBatchZips", [])

    anomaly_cnt = sum(1 for s in submissions if s["anomalyIsolated"])
    legacy_cnt = sum(1 for s in submissions if s["legacyReview"])

    lines.append(f"# 腾讯问卷纠错/补录待审核清单（源：{_escape_md_text(csv_path.name)}）")
    lines.append(f"- 问卷 ID：`{result['surveyId']}` | 模式：逐条独立展示（禁止自动跨行合并）")
    if att_sources:
        src_names = ", ".join(_escape_md_text(p.name) for p in att_sources)
        lines.append(f"- 附件源：{src_names}（仅精确按 basename `<编号>_` 前缀配对）")
    if unconfirmed_zips:
        uz_names = ", ".join(_escape_md_text(p.name) for p in unconfirmed_zips)
        lines.append(f"- 未确认批次 ZIP：{uz_names}（已拒绝自动挂载，请显式使用 `--attachments`）")
    elif not att_sources:
        lines.append("- 附件源：未匹配到当批附件包（未回退扫描无关 ZIP）")
    lines.append(
        f"- 逻辑记录：{result['csvMeta']['totalLogicalRows']} 条 | "
        f"跳过已处理：{len(skipped_processed)} 条 | "
        f"待审核独立记录：{len(submissions)} 条 | "
        f"异常隔离：{anomaly_cnt} 条 | "
        f"旧状态裸编号复核：{legacy_cnt} 条 | "
        f"待认领证据：{len(unclaimed)} 份"
    )
    if result["skippedProcessedAttachments"]:
        lines.append(
            f"- 已处理编号对应本地附件：{len(result['skippedProcessedAttachments'])} 份（已随记录跳过）"
        )
    if result.get("catalogBlacklistOverlap"):
        lines.append(
            f"\n> [!WARNING] 目录与停售黑名单交集：{', '.join(result['catalogBlacklistOverlap'])}"
        )
    if result["securityIssues"]:
        lines.append("\n> [!WARNING] 附件提取安全拦截")
        for issue in result["securityIssues"]:
            lines.append(f"> - {_escape_md_text(issue)}")
    if result["collisionIssues"]:
        lines.append("\n> [!WARNING] 附件重名/碰撞提醒")
        for issue in result["collisionIssues"]:
            lines.append(f"> - {_escape_md_text(issue)}")
    if result.get("emptyArchives"):
        lines.append("\n> [!WARNING] 检测到空附件包")
        for name in result["emptyArchives"]:
            lines.append(f"> - {_escape_md_text(name)}（0 个有效文件）")

    lines.append("")
    lines.append("| 编号 | 行号 | 提交人 | 提交类型 | 问卷车型（原样） | 路由状态与候选 ID | 证据附件/链接 | 异常与歧义提醒 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")

    for sub in submissions:
        if sub["malformedRow"]:
            rid_label, nick_cell, type_cell = f"错列隔离(行{sub['logicalRowIndex']})", "-", "-"
            car_cell = f"[错误码: {', '.join(sub['errorCodes'])}]"
        elif sub["blankRow"]:
            rid_label, nick_cell, type_cell, car_cell = (
                f"全空行(行{sub['logicalRowIndex']})",
                "-",
                "-",
                "[CSV_BLANK_ROW]",
            )
        else:
            rid_label = sub["rid"] if sub["rid"] else f"空编号(行{sub['logicalRowIndex']})"
            nick_cell = _escape_md_text(format_nick_handle(sub["nickDisplay"]))
            type_cell = _escape_md_text(sub["submitType"] or "-")
            car_cell = _escape_md_text(sub["carRaw"] or "-")

        route_desc = _format_routing_table_cell(sub["routing"], cars_by_id)
        att_parts = [f"本地图 {len(sub['localFiles'])} 张", f"超链接 {len(sub['hyperlinkAttachments'])} 条"]
        if sub["refLink"]:
            att_parts.append("参考外链 1 条")
        alerts_text = (
            "; ".join(_escape_md_text(a) for a in sub["ambiguities"]) if sub["ambiguities"] else "无明显歧义"
        )
        lines.append(
            f"| {_escape_md_text(rid_label)} | {sub['logicalRowIndex']} | {nick_cell} | "
            f"{type_cell} | {car_cell} | {route_desc} | {' / '.join(att_parts)} | {alerts_text} |"
        )

    lines.append("\n## 逐条独立审核明细")
    if not submissions:
        lines.append("\n（当前无待审核独立记录）")
    for sub in submissions:
        if sub["malformedRow"] or sub["blankRow"]:
            lines.append(
                f"\n### 异常隔离行（行 {sub['logicalRowIndex']}） · 错误码：{', '.join(sub['errorCodes'])}"
            )
            for item in sub["ambiguities"]:
                lines.append(f"- 提醒：{_escape_md_text(item)}")
            continue

        rid_title = sub["rid"] if sub["rid"] else f"空编号·行{sub['logicalRowIndex']}"
        nick_handle = format_nick_handle(sub["nickDisplay"])
        lines.append(
            f"\n### 编号 {_escape_md_text(rid_title)}（行 {sub['logicalRowIndex']}） · "
            f"{_escape_md_text(sub['carRaw'] or '未填车型')}（{_escape_md_text(nick_handle)}）"
        )
        lines.append(
            f"- 提交时间：{_escape_md_text(sub['submittedAt'] or '未知')} | "
            f"提交类型：{_escape_md_text(sub['submitType'] or '未填')}"
        )
        target_id = sub["routing"]["targetCarId"]
        lines.append(
            f"- 路由状态：`{sub['routing']['status']}` | 目标 ID：{f'`{target_id}`' if target_id else '无（需人工确认）'}"
        )
        if sub["routing"]["candidateCarIds"]:
            all_cands = ", ".join(_format_md_code(cid) for cid in sub["routing"]["candidateCarIds"])
            lines.append(f"- 全部候选 ID（共 {len(sub['routing']['candidateCarIds'])} 个）：{all_cands}")
        lines.append(f"- 正文：{_escape_md_text(sub['content'])}" if sub["content"] else "- 正文：（空）")
        if sub["refLink"]:
            lines.append(f"- 参考外链：{_escape_md_text(sub['refLink'])}")

        for lf in sub["localFiles"]:
            lines.append(
                f"- 本地证据图：[{_escape_md_text(lf['sourceName'])}] {_format_md_code(str(lf['path']))} "
                f"(原条目: {_format_md_code(lf['memberPath'])}, sha256: `{lf['sha256'][:12]}`)"
            )
        for hl in sub["hyperlinkAttachments"]:
            fname = _escape_md_text(hl["filename"] or "未命名附件")
            lines.append(
                f"- 问卷超链接附件（{_escape_md_text(hl['column'])}）：{fname} -> {_format_md_code(hl['url'])}"
            )
        if not sub["localFiles"] and not sub["hyperlinkAttachments"]:
            lines.append("- 证据附件：无")
        for item in sub["ambiguities"]:
            lines.append(f"- 提醒：{_escape_md_text(item)}")

    if unclaimed:
        lines.append("\n## 待认领证据（无法唯一归属，已完整保留来源）")
        for item in unclaimed:
            lines.append(
                f"- [{_escape_md_text(item['sourceName'])}] "
                f"{_format_md_code(item['memberPath'])} -> {_format_md_code(str(item['path']))} "
                f"(sha256: `{item['sha256'][:12]}`) | 原因：{_escape_md_text(item['reason'])}"
            )

    return "\n".join(lines) + "\n"


def _reverify_all_inputs_toctou(
    result: dict[str, Any],
    attachments_arg: Path | None = None,
) -> None:
    """锁内二次复核源 CSV、已消费 ZIP、显式目录清单及父目录完整 CSV/ZIP 批次归属集合。"""
    for path in (result["csvPath"], *result.get("sourceSnapshots", {}), *result.get("dirManifests", {})):
        _checked_external_path(path, InputDriftError)
    if not _verify_file_snapshot(result["csvMeta"]["fileSnapshot"]):
        raise InputDriftError(
            f"TOCTOU 复核失败：输入 CSV {result['csvPath'].name} 身份或内容已变化"
        )

    for src, zsnap in result.get("sourceSnapshots", {}).items():
        if not _verify_file_snapshot(zsnap):
            raise InputDriftError(f"TOCTOU 复核失败：附件 ZIP {src.name} 消失或内容已变化")

    for dpath, orig_members in result.get("dirManifests", {}).items():
        if not dpath.exists() or not dpath.is_dir() or _is_reparse_or_symlink(dpath):
            raise InputDriftError(f"TOCTOU 复核失败：显式附件目录 {dpath.name} 已变化")
        cur_members, cur_sec = scan_explicit_directory_manifest(dpath)
        if cur_sec or cur_members != orig_members:
            raise InputDriftError(f"TOCTOU 复核失败：显式附件目录 {dpath.name} 成员或内容已变化")

    cur_parent_snap = snapshot_parent_batch_dir(result["csvPath"].parent, result["surveyId"])
    if cur_parent_snap != result["parentBatchSnapshot"]:
        raise InputDriftError(
            "TOCTOU 复核失败：父目录 CSV 或同问卷 ZIP 批次集合已发生变化（疑似新增竞争 CSV 或增删改附件包），已中止"
        )

    cur_matched, cur_unconfirmed = resolve_attachments_sources(
        result["csvPath"], attachments_arg, result["surveyId"]
    )
    orig_matched = [_normcase_realpath(p) for p in result["attachmentsSources"]]
    orig_unconfirmed = [_normcase_realpath(p) for p in result["unconfirmedBatchZips"]]
    if (
        [_normcase_realpath(p) for p in cur_matched] != orig_matched
        or [_normcase_realpath(p) for p in cur_unconfirmed] != orig_unconfirmed
    ):
        raise InputDriftError("TOCTOU 复核失败：当批附件归属解析结果已发生变化，已中止")


def _verify_extract_dir_record(rec: dict[str, Any]) -> str:
    """
    出清单前严格重验本次创建的独占解压子目录：
    非符号链接/重解析点/目录联接、身份 (st_dev, st_ino) 未变、仍在 extract_root 内、
    且不包含任何外部新增文件（如 keep.txt）或未知子目录，所有自建成员身份与摘要一致。
    """
    ext_dir: Path = rec["path"]
    try:
        st = os.lstat(ext_dir)
    except OSError as exc:
        raise InputDriftError(f"解压目录核验失败（无法访问 {ext_dir.name}）：{exc}") from exc

    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    is_reparse = bool(reparse_flag and (getattr(st, "st_file_attributes", 0) & reparse_flag))
    is_junc = bool(hasattr(os.path, "isjunction") and os.path.isjunction(ext_dir))
    if stat.S_ISLNK(st.st_mode) or is_reparse or is_junc or not stat.S_ISDIR(st.st_mode):
        raise InputDriftError(f"解压目录已变为符号链接/目录联接或非目录，禁止列入清理清单：{ext_dir.name}")
    if st.st_dev != rec["st_dev"] or st.st_ino != rec["st_ino"]:
        raise InputDriftError(f"解压目录身份（dev/ino）已发生变化，禁止列入清理清单：{ext_dir.name}")
    if _normcase_realpath(ext_dir.parent) != rec["extractRootReal"]:
        raise InputDriftError(f"解压目录已越出原始 extract_root 边界，禁止列入清理清单：{ext_dir.name}")
    try:
        if not ext_dir.resolve().is_relative_to(Path(rec["extractRootReal"]).resolve()):
            raise InputDriftError(f"解压目录解析路径越出 extract_root，禁止列入清理清单：{ext_dir.name}")
    except OSError as exc:
        raise InputDriftError(f"解压目录路径解析失败：{exc}") from exc

    expected_members: dict[str, dict[str, Any]] = rec["members"]
    expected_subdirs: set[str] = rec["subdirs"]
    seen_members: set[str] = set()

    def _on_walk_err(exc: OSError) -> None:
        raise InputDriftError(f"遍历解压目录失败（{ext_dir.name}）：{exc}") from exc

    for dirpath, dirnames, filenames in os.walk(ext_dir, followlinks=False, onerror=_on_walk_err):
        cur_dir = Path(dirpath)
        for d in dirnames:
            sub = cur_dir / d
            if _is_reparse_or_symlink(sub):
                raise InputDriftError(f"解压目录内出现符号链接/目录联接子目录，禁止列入清理清单：{sub.relative_to(ext_dir)}")
            rel_d = sub.relative_to(ext_dir).as_posix()
            if os.path.normcase(rel_d) not in expected_subdirs:
                raise InputDriftError(f"解压目录内出现非本次创建的未知子目录，禁止列入清理清单：{rel_d}")
        for fn in filenames:
            fp = cur_dir / fn
            if _is_reparse_or_symlink(fp):
                raise InputDriftError(f"解压目录内出现符号链接文件，禁止列入清理清单：{fp.relative_to(ext_dir)}")
            rel_f = fp.relative_to(ext_dir).as_posix()
            rel_key = os.path.normcase(rel_f)
            exp = expected_members.get(rel_key)
            if exp is None:
                raise InputDriftError(f"解压目录内混入外部文件（如 {rel_f}），禁止列入清理清单")
            try:
                fst = os.lstat(fp)
                if (
                    not stat.S_ISREG(fst.st_mode)
                    or fst.st_nlink != 1
                    or fst.st_dev != exp["st_dev"]
                    or fst.st_ino != exp["st_ino"]
                    or fst.st_size != exp["size"]
                ):
                    raise InputDriftError(f"解压目录内自建成员身份已变化，禁止列入清理清单：{rel_f}")
                cur_sha, cur_size = _stream_file_sha256(fp)
            except InputDriftError:
                raise
            except OSError as exc:
                raise InputDriftError(f"读取解压目录成员失败（{rel_f}）：{exc}") from exc
            if cur_size != exp["size"] or cur_sha != exp["sha256"]:
                raise InputDriftError(f"解压目录内自建成员内容已变化，禁止列入清理清单：{rel_f}")
            seen_members.add(rel_key)

    if seen_members != set(expected_members.keys()):
        raise InputDriftError(f"解压目录内自建成员数量缺失或不一致，禁止列入清理清单：{ext_dir.name}")
    return _canonical_abs_path(ext_dir)


def build_manual_cleanup_checklist(
    result: dict[str, Any],
    state_file: Path,
    browser_downloads: Path | None = None,
) -> dict[str, Any]:
    """只读生成待人工确认清理清单（绝不删除任何文件或目录；对解压子目录与 --browser-downloads 执行严格校验）。"""
    csv_snap = result["csvMeta"]["fileSnapshot"]
    csv_path: Path = result["csvPath"]

    consumed_zips = [
        {"path": zsnap["canonicalPath"], "name": zsnap["name"], "size": zsnap["size"], "sha256": zsnap["sha256"]}
        for _, zsnap in sorted(result.get("sourceSnapshots", {}).items(), key=lambda kv: kv[1]["realpath"])
    ]
    extract_dirs = sorted(
        {_verify_extract_dir_record(rec) for rec in result.get("extractDirRecords", [])}
    )

    browser_copies: list[dict[str, Any]] = []
    notes: list[str] = []

    if browser_downloads is not None:
        if _is_reparse_or_symlink(browser_downloads):
            raise AttachmentError(f"拒绝符号链接或目录联接的 --browser-downloads 目录：{browser_downloads}")
        try:
            dl_st = os.lstat(browser_downloads)
        except OSError as exc:
            raise AttachmentError(f"无法访问 --browser-downloads 目录 {browser_downloads}: {exc}") from exc
        if not stat.S_ISDIR(dl_st.st_mode):
            raise AttachmentError(f"--browser-downloads 不是有效目录：{browser_downloads}")
        try:
            with os.scandir(browser_downloads) as it:
                for _ in it:
                    break
        except OSError as exc:
            raise AttachmentError(f"无法遍历 --browser-downloads 目录 {browser_downloads}: {exc}") from exc

        dl_dir_real = _normcase_realpath(browser_downloads)
        source_dir_reals = {_normcase_realpath(csv_path.parent)} | {
            _normcase_realpath(src.parent) for src in result.get("sourceSnapshots", {})
        }
        protected_files = list(protected_internal_paths(state_file)) + [csv_path] + list(
            result.get("sourceSnapshots", {}).keys()
        )
        if dl_dir_real in source_dir_reals:
            notes.append("指定的 --browser-downloads 与源目录重合，已排除以免重复列出源文件")
        else:
            resolved_dl = browser_downloads.resolve()
            targets: list[tuple[str, int, str]] = [
                (z["name"], z["size"], z["sha256"]) for z in consumed_zips
            ] + [(csv_path.name, csv_snap["size"], csv_snap["sha256"])]
            seen_copy_reals: set[str] = set()
            for fname, exp_size, exp_sha in targets:
                cand = browser_downloads / fname
                try:
                    cst = os.lstat(cand)
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    raise AttachmentError(f"无法访问浏览器下载目录候选文件 {cand.name}：{exc}") from exc
                if _is_reparse_or_symlink(cand) or not stat.S_ISREG(cst.st_mode):
                    continue
                if not cand.resolve().is_relative_to(resolved_dl):
                    continue
                if any(_paths_refer_to_same_file(cand, pf) for pf in protected_files):
                    continue
                cand_real = _normcase_realpath(cand)
                if cand_real in seen_copy_reals:
                    continue
                try:
                    cur_sha, cur_size = _stream_file_sha256(cand)
                except OSError as exc:
                    raise AttachmentError(f"无法读取浏览器下载目录候选文件 {cand.name}：{exc}") from exc
                if cur_size == exp_size and cur_sha == exp_sha:
                    seen_copy_reals.add(cand_real)
                    browser_copies.append(
                        {
                            "path": _canonical_abs_path(cand),
                            "pathObj": cand,
                            "name": cand.name,
                            "sha256": cur_sha,
                            "size": cur_size,
                            "st_dev": cst.st_dev,
                            "st_ino": cst.st_ino,
                            "realpath": cand_real,
                        }
                    )
                else:
                    notes.append(f"跳过浏览器下载目录同名异内容文件：{cand.name}")

    return {
        "csv": {"path": csv_snap["canonicalPath"], "name": csv_snap["name"], "sha256": csv_snap["sha256"]},
        "consumedZips": consumed_zips,
        "extractDirs": extract_dirs,
        "browserDownloadCopies": browser_copies,
        "notes": notes,
    }


def _reverify_checklist_targets(
    result: dict[str, Any],
    checklist: dict[str, Any],
    attachments_arg: Path | None,
) -> None:
    """发清单前最后核验全部输入源、本次解压子目录及下载目录候选副本身份均未漂移。"""
    _reverify_all_inputs_toctou(result, attachments_arg=attachments_arg)
    for rec in result.get("extractDirRecords", []):
        _verify_extract_dir_record(rec)
    for cp in checklist.get("browserDownloadCopies", []):
        snap = {
            "path": cp["pathObj"],
            "name": cp["name"],
            "realpath": cp["realpath"],
            "st_dev": cp["st_dev"],
            "st_ino": cp["st_ino"],
            "size": cp["size"],
            "sha256": cp["sha256"],
        }
        if not _verify_file_snapshot(snap):
            raise InputDriftError(f"TOCTOU 复核失败：下载目录候选副本 {cp['name']} 已发生变化")


def render_manual_cleanup_checklist(checklist: dict[str, Any], state_file: Path) -> str:
    lines: list[str] = [
        "",
        "## 待人工确认清理清单（已停用自动删除，以下文件未被删除，请核对后手工清理）",
        f"- 当批源 CSV：{_format_md_code(checklist['csv']['path'])} (sha256: `{checklist['csv']['sha256'][:12]}`)",
    ]
    if checklist["consumedZips"]:
        for z in checklist["consumedZips"]:
            lines.append(f"- 当批已消费 ZIP：{_format_md_code(z['path'])} (sha256: `{z['sha256'][:12]}`)")
    else:
        lines.append("- 当批已消费 ZIP：无")
    for ed in checklist["extractDirs"]:
        lines.append(f"- 本次独占解压目录（审阅完毕可按需手工清理）：{_format_md_code(ed)}")
    if checklist["browserDownloadCopies"]:
        for cp in checklist["browserDownloadCopies"]:
            lines.append(
                f"- 浏览器下载目录同 SHA-256 候选副本：{_format_md_code(cp['path'])} (sha256: `{cp['sha256'][:12]}`)"
            )
    for note in checklist["notes"]:
        lines.append(f"- 备注：{_escape_md_text(note)}")
    lines.append(
        f"- 状态保护：已完整保留 {_format_md_code(_canonical_abs_path(state_file))} 及上述全部文件，本脚本未执行任何删除。"
    )
    return "\n".join(lines) + "\n"


def _write_all_stdout(text: str) -> None:
    """完整写出 stdout，write() 返回 None 或非正/短写一律视为失败。"""
    if not text:
        return
    written = sys.stdout.write(text)
    if not isinstance(written, int) or written <= 0 or written != len(text):
        raise OSError(f"stdout 写入异常或短写（期望 {len(text)} 字符，返回 {written!r}）")
    sys.stdout.flush()


def build_arg_parser(default_survey_id: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="解析腾讯问卷原始导出 CSV，逐条独立生成防误合并待审核纠错清单"
    )
    parser.add_argument(
        "csv_path",
        nargs="?",
        type=Path,
        default=None,
        help="腾讯问卷导出的原始 CSV 文件路径（仅接受 .csv）",
    )
    parser.add_argument(
        "--attachments",
        type=Path,
        default=None,
        help="腾讯问卷导出的附件 ZIP 或解压目录（省略时仅自动匹配同目录精确同 stem 或明确分卷且无竞争的 <survey_id>_*.zip）",
    )
    parser.add_argument(
        "--inbox-dir",
        type=Path,
        help="仓外收件目录，统一存放解压附件、处理状态和锁（默认在仓库同级的 .safecar-atlas-survey-inbox）",
    )
    parser.add_argument(
        "--mark-processed",
        action="store_true",
        help="在跨进程互斥锁内二次复核全部输入与状态并写入带内容指纹与附件摘要的 v2 状态",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="已停用自动删除；仅在当批记录核验通过且已记入状态后，只读输出待人工确认清理清单",
    )
    parser.add_argument(
        "--survey-id",
        type=str,
        default=default_survey_id,
        help=f"指定纯数字问卷 ID（须与 CSV 及显式 ZIP 文件名前缀一致，默认：{default_survey_id}）",
    )
    parser.add_argument(
        "--browser-downloads",
        type=Path,
        default=None,
        help="可选：配合 --cleanup 只读列出浏览器下载目录中与当批同 SHA-256 的候选副本路径（不执行删除）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """
    统一退出码契约：
    - 0：成功（预览无阻断项，或 --mark-processed / 只读 --cleanup 清单核验通过）
    - 1：输入/路径/问卷ID/CSV/状态/附件/目录遍历权限/锁/输出（含短写或 None）或 TOCTOU 漂移错误
    - 2：策略安全阻断（预览或写入遇阻断项如重复号/空行/错列/待认领/异批 ZIP/空包；并发状态漂移/冲突；
         未标记记录或未迁移旧裸编号执行 --cleanup；或 --cleanup 未提供 csv_path）
    """
    parser = build_arg_parser(load_default_survey_id())
    args = parser.parse_args(argv)

    if args.csv_path is None:
        if args.cleanup:
            print(
                "错误：为确保准确核验当批状态，--cleanup 必须指定本次已审核确认的 csv_path。",
                file=sys.stderr,
            )
            return 2
        parser.error("请提供 csv_path。")

    use_state_lock = bool(args.mark_processed or args.cleanup)
    with contextlib.ExitStack() as lock_stack:
        try:
            survey_id = validate_survey_id(args.survey_id)
            inbox_dir, state_file = INBOX_DIR, PROCESSED_IDS_FILE
            if args.inbox_dir is not None:
                _validate_output_directory(args.inbox_dir, StateFileError)
                inbox_dir = args.inbox_dir.resolve()
                state_file = inbox_dir / PROCESSED_IDS_FILE.name
            validate_csv_input_path(args.csv_path, survey_id, state_file)
            # P1-4：M / M+C 与已有锁文件的单 C 在首次读状态前即进入同一连续 StateFileLock 并持续至最终写出完成；
            # 缺少锁文件的单 C（create_if_missing=False）保持零落盘，纯预览模式不建锁。
            if use_state_lock:
                lock_stack.enter_context(
                    StateFileLock(state_file, create_if_missing=bool(args.mark_processed))
                )
            processed_state = load_processed_state(state_file)
            cars = load_catalog_cars(CARS_JSON)
            blacklist_ids = load_blacklist_car_ids(BLACKLIST_JSON)

            parent_snap = snapshot_parent_batch_dir(args.csv_path.parent, survey_id)
            att_sources, unconfirmed_zips = resolve_attachments_sources(
                args.csv_path, args.attachments, survey_id
            )
            attachments_mode = "explicit" if args.attachments is not None else "auto"

            readonly_cleanup_only = bool(args.cleanup and not args.mark_processed)
            result = process_survey_csv(
                csv_path=args.csv_path,
                cars=cars,
                blacklist_ids=blacklist_ids,
                survey_id=survey_id,
                processed_state=processed_state,
                attachments_sources=att_sources,
                extract_root=inbox_dir / "attachments",
                unconfirmed_batch_zips=unconfirmed_zips,
                attachments_mode=attachments_mode,
                parent_batch_snapshot=parent_snap,
                extract_to_disk=not readonly_cleanup_only,
            )
        except SurveyImportError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"错误：处理失败（{type(exc).__name__}）", file=sys.stderr)
            return 1

        report_text = render_markdown_report(result, cars)

        try:
            _write_all_stdout(report_text)
        except OSError as exc:
            try:
                print(f"错误：输出审核清单失败，已中止后续操作：{exc}", file=sys.stderr)
            except OSError:
                pass
            return 1

        # 模式 A：纯预览模式（只读，不修改 .processed_ids.json）
        if not args.mark_processed and not args.cleanup:
            if not result["canAdvanceState"]:
                codes = ", ".join(result["blockingCodes"])
                reasons = "；".join(result["blockingReasons"])
                print(f"提示：预览检测到阻断项 [{codes}]（{reasons}）。", file=sys.stderr)
                return 2
            return 0

        # 模式 B：状态写入与/或只读 --cleanup 手工清理清单核验（复用首次读状态前已取得的同一连续 StateFileLock）
        if not result["canAdvanceState"]:
            codes = ", ".join(result["blockingCodes"])
            reasons = "；".join(result["blockingReasons"])
            print(
                f"错误：检测到阻断项 [{codes}]（{reasons}），已拒绝写入 {state_file} 或输出清理清单。",
                file=sys.stderr,
            )
            return 2

        marked_count = 0
        state_committed = False
        cleanup_checklist: dict[str, Any] | None = None

        def _verify_disk_state_records(disk_records: dict[str, dict[str, Any]], *, check_submissions: bool) -> list[str]:
            for skipped in result["skippedProcessed"]:
                skey = f"{survey_id}:{skipped['rid']}"
                cur_rec = disk_records.get(skey)
                if (
                    cur_rec is None
                    or cur_rec["contentSha256"] != skipped["contentSha256"]
                    or cur_rec.get("attachmentsSha256") != skipped["attachmentsSha256"]
                ):
                    raise StateConflictError(
                        f"[{BLOCK_STATE_CONCURRENT_DRIFT}] 计划跳过的编号 `{skipped['rid']}` "
                        "在最新磁盘状态中已缺失或内容/附件摘要发生漂移，已中止写入与清理清单输出"
                    )
            if not check_submissions:
                return []
            unmarked_list: list[str] = []
            for sub in result["submissions"]:
                rec = disk_records.get(f"{survey_id}:{sub['rid']}")
                if (
                    rec is None
                    or rec["contentSha256"] != sub["contentSha256"]
                    or rec.get("attachmentsSha256") != sub["attachmentsSha256"]
                ):
                    unmarked_list.append(sub["rid"] or f"行{sub['logicalRowIndex']}")
            return unmarked_list

        try:
            _reverify_all_inputs_toctou(result, attachments_arg=args.attachments)
            latest_state = load_processed_state(state_file)
            latest_records = latest_state["records"]
            _verify_disk_state_records(latest_records, check_submissions=False)

            if args.mark_processed:
                merged_records = dict(latest_records)
                remaining_legacy = set(latest_state["legacyIds"])
                for sub in result["submissions"]:
                    if not sub["eligibleForMarkProcessed"] or not sub["rid"]:
                        continue
                    skey = f"{survey_id}:{sub['rid']}"
                    existing = merged_records.get(skey)
                    if existing is not None:
                        if existing.get("attachmentsSha256") is None:
                            raise StateConflictError(
                                f"状态文件中 {skey} 缺少附件摘要，请先重新预览复核"
                            )
                        if (
                            existing["contentSha256"] != sub["contentSha256"]
                            or existing["attachmentsSha256"] != sub["attachmentsSha256"]
                        ):
                            raise StateConflictError(
                                f"并发状态冲突：编号 `{sub['rid']}` 已被并发写入不同内容或附件摘要，已中止写入"
                            )
                        continue
                    merged_records[skey] = {
                        "surveyId": survey_id,
                        "rid": sub["rid"],
                        "contentSha256": sub["contentSha256"],
                        "attachmentsSha256": sub["attachmentsSha256"],
                    }
                    remaining_legacy.discard(sub["rid"])
                    marked_count += 1

                next_state = {
                    "schemaVersion": STATE_SCHEMA_VERSION,
                    "records": merged_records,
                    "legacyIds": remaining_legacy,
                }
                need_save = (
                    marked_count > 0
                    or remaining_legacy != latest_state["legacyIds"]
                    or _validate_nonlink_regular_path(
                        state_file, "已处理状态文件", allow_missing=True
                    )
                    is None
                )
                if need_save:
                    save_processed_state(next_state, state_file)

                # P0-2：落盘后在同一锁内强制重读磁盘状态并核验全部记录（含历史保留与新记录双摘要）真实落盘
                reloaded_state = load_processed_state(state_file)
                reloaded_records = reloaded_state["records"]
                if (
                    reloaded_records != next_state["records"]
                    or reloaded_state["legacyIds"] != next_state["legacyIds"]
                ):
                    raise StateFileError(
                        "状态写入后重读磁盘校验失败：落盘内容与预期不一致，已中止后续操作并取消清理清单"
                    )
                for sub in result["submissions"]:
                    if sub["eligibleForMarkProcessed"] and sub["rid"]:
                        srec = reloaded_records.get(f"{survey_id}:{sub['rid']}")
                        if (
                            srec is None
                            or srec["contentSha256"] != sub["contentSha256"]
                            or srec.get("attachmentsSha256") != sub["attachmentsSha256"]
                        ):
                            raise StateFileError(
                                f"状态落盘重读校验失败：编号 `{sub['rid']}` 未正确写入磁盘"
                            )
                state_committed = True

            if args.cleanup:
                disk_state = load_processed_state(state_file)
                unmarked = _verify_disk_state_records(disk_state["records"], check_submissions=True)
                if unmarked:
                    if state_committed:
                        raise StateFileError(
                            f"状态写入后重读缺失 {len(unmarked)} 条记录，已取消清理清单"
                        )
                    print(
                        f"错误：尚有 {len(unmarked)} 条记录未完整写入当前内容与附件摘要（含未迁移旧裸编号），"
                        "已阻断输出清理清单（请先审核并附带 --mark-processed）。",
                        file=sys.stderr,
                    )
                    return 2

                # P1-2 / P1-4 / P2：锁内复核全部输入、解压子目录与 --browser-downloads
                _reverify_all_inputs_toctou(result, attachments_arg=args.attachments)
                cleanup_checklist = build_manual_cleanup_checklist(
                    result=result,
                    state_file=state_file,
                    browser_downloads=args.browser_downloads,
                )
                _reverify_checklist_targets(result, cleanup_checklist, args.attachments)

                # 最终落盘状态与双摘要二次复核（同时保护无锁单 C 场景）
                final_disk_state = load_processed_state(state_file)
                final_unmarked = _verify_disk_state_records(
                    final_disk_state["records"], check_submissions=True
                )
                if final_unmarked:
                    if state_committed:
                        raise StateFileError(
                            f"输出清理清单前重读状态发现 {len(final_unmarked)} 条记录缺失或摘要漂移，已取消清理清单"
                        )
                    raise StateConflictError(
                        f"[{BLOCK_STATE_CONCURRENT_DRIFT}] 输出清理清单前重读状态发现记录缺失或摘要漂移，已取消清理清单"
                    )

            # 锁内合并最终输出并 flush()，仅在完整写出后才随 lock_stack 释放互斥锁
            tail_parts: list[str] = []
            if args.mark_processed:
                tail_parts.append(
                    f"\n已记录 {marked_count} 条已处理记录（含问卷 ID、内容指纹与附件摘要）至 {state_file}。\n"
                )
            if cleanup_checklist is not None:
                tail_parts.append(render_manual_cleanup_checklist(cleanup_checklist, state_file))
            if tail_parts:
                try:
                    _write_all_stdout("".join(tail_parts))
                except OSError as exc:
                    try:
                        print(f"错误：操作已完成但回显输出失败：{exc}", file=sys.stderr)
                    except OSError:
                        pass
                    return 1
        except StateConflictError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        except (StateFileError, InputDriftError, AttachmentError, OSError) as exc:
            if state_committed and args.cleanup:
                print(
                    f"错误：状态已写入但源文件或清理目标在输出前发生漂移/异常，已取消清理清单：{exc}",
                    file=sys.stderr,
                )
            else:
                print(f"错误：{exc}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
