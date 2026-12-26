"""Apply a sanitized SafeCarTeamReviewV1 change order from outside the repo to src/data/cars.json.

Stdlib only. Enforces validation parity with teamContract.ts / teamReportCorrection.ts, supports
--dry-run preview, atomic same-directory replacement, safe conditional rollback, and automatic
verification via scripts/validate_cars.py and scripts/catalog_guard.py compare.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any, Iterable, Iterator
import unicodedata
from urllib.parse import parse_qsl, unquote, urlsplit

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import catalog_guard as guard
from external_paths import external_path
import shared_rules
import validate_cars as validator

MAX_PATCH_BYTES = 65536
NEW_CAR_EXPORT_TARGET = "new-car-proposal"
LEGACY_TEMP_CAR_ID_RE = re.compile(r"^car-[0-9a-f]{32}$")
PUBLIC_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,80}$")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
IP_LITERAL_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$|^\[.*\]$")
SENSITIVE_PARAMS = frozenset({
    "token", "access_token", "auth", "apikey", "api_key", "key",
    "secret", "password", "sig", "signature", "session", "cookie",
})
GAC_TOYOTA_PREFIX = "https://www.gac-toyota.com.cn/"
GAC_TOYOTA_NUM_RE = re.compile(r"^https://www\.gac-toyota\.com\.cn/specs/[1-9][0-9]{0,5}$")
GAC_TOYOTA_CAR_RE = re.compile(r"^https://www\.gac-toyota\.com\.cn/specs\?car=([^&#?\s]+)$")
GAC_TOYOTA_MODEL_RE = re.compile(r"^[A-Za-z0-9\u3400-\u9fff][A-Za-z0-9\u3400-\u9fff +.-]{0,39}$")
VERSION_SOURCE_RE = re.compile(r"^https://([a-z0-9.-]+)/([^\s\\?#]+)$")
RATE_DECIMAL_RE = re.compile(r"^\d+(?:\.\d{1,4})?$")
EURO_TRADITIONAL_PROTOCOL_RE = re.compile(r"^202[345]版欧规五星规程$")

EDIT_FIELD_PATHS = frozenset({
    "price.msrpMin",
    "price.msrpMax",
    "price.note",
    "keywords",
    "dataSourceNote",
    "hardware.airbags.baseCount",
    "hardware.airbags.testedCount",
    "hardware.airbags.curtainStandard",
    "hardware.airbags.knee",
    "hardware.airbags.center",
    "hardware.airbags.rearSide",
    "hardware.airbags.curtainType",
    "hardware.airbags.note",
    "hardware.seatbelts.front.type",
    "hardware.seatbelts.rear.type",
    "hardware.bodyStructure.frontBumperMaterial",
    "hardware.activeSafety.aebStandard",
    "hardware.activeSafety.l2Standard",
    "groupAdvice.oneLiner",
    "groupAdvice.recommendedTrim",
    "safetyTags",
    "referenceLinks",
})
NEW_CAR_IDENTITY_PATHS = frozenset({"brand", "model", "energyType", "bodyType"})
INT_PATHS = frozenset({"hardware.airbags.baseCount", "hardware.airbags.testedCount"})
BOOL_PATHS = frozenset({
    "hardware.airbags.curtainStandard",
    "hardware.airbags.knee",
    "hardware.airbags.center",
    "hardware.airbags.rearSide",
    "hardware.activeSafety.aebStandard",
    "hardware.activeSafety.l2Standard",
})
MONEY_PATHS = frozenset({"price.msrpMin", "price.msrpMax"})
NEW_CAR_HARDWARE_PATHS = INT_PATHS | BOOL_PATHS
OFF_SALE_IN_CHINA = frozenset(shared_rules.SHARED_RULES["offSaleInChina"])

GRADES = ("G", "A", "M", "P", "N/A")
CIASI_GRADES = ("G+", *GRADES)
IIHS_AWARDS = ("TSP+", "TSP", "None")
CNCAP_STARS = (0, 1, 2, 3, 4, 5, 5.5)
EURONCAP_STARS = (0, 1, 2, 3, 4, 5)
CIASI_DETAIL_KEYS = (
    "driverSmallOverlap25",
    "passengerSmallOverlap25",
    "sideImpact",
    "roofStrength",
    "whiplashSeats",
    "aebCarToCar",
    "aebVulnerableRoadUsers",
)

DEFAULT_PLACEHOLDER_AIRBAG_NOTE = "气囊与主动安全未核实项暂按底表占位（0/否不代表未配备），待实车配置表核验"
DEFAULT_PLACEHOLDER_SOURCE_NOTE = "群友建档待核验（未核实项暂按底表占位，0/否不代表实际未配备）"


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _is_active_car(car: dict[str, Any]) -> bool:
    """Mirror src/utils/catalogVisibility.ts for the original, unmodified record."""
    return car["id"] not in OFF_SALE_IN_CHINA and (
        car.get("verificationStatus") == "community-verified"
        or bool(car.get("crashTests"))
        or car.get("verificationSource") == "community-submission"
    )


def _utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _has_lone_surrogate(text: str) -> bool:
    return any(0xD800 <= ord(ch) <= 0xDFFF for ch in text)


def _is_clean_text(value: Any, limit: int, *, required: bool = False) -> bool:
    return (
        isinstance(value, str)
        and not _has_lone_surrogate(value)
        and _utf16_len(value) <= limit
        and not CONTROL_CHAR_RE.search(value)
        and (not required or bool(value.strip()))
    )


def _is_finite_num(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _get_nested(obj: dict[str, Any], path: str) -> Any:
    cur: Any = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _set_nested(obj: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    cur = obj
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def _strict_decode_uri_component(encoded_text: str) -> str | None:
    try:
        raw_bytes = unquote(encoded_text, encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        return None
    # Reject incomplete or non-hex percent sequences (mirror JS decodeURIComponent).
    if re.search(r"%(?![0-9A-Fa-f]{2})", encoded_text):
        return None
    return raw_bytes


def _validate_reference_url_hint(raw_url: str) -> str | None:
    trimmed = raw_url.strip()
    if not trimmed:
        return "链接不能为空"
    if trimmed != raw_url:
        return "链接不能包含首尾空格"
    try:
        parsed = urlsplit(trimmed)
    except ValueError:
        return "链接格式无效，请输入完整 https:// 地址"
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return "仅支持加密官网链接（https:// 开头），不支持普通网页或本地地址"
    if parsed.username is not None or parsed.password is not None:
        return "链接不能包含内嵌账号密码"
    host = (parsed.hostname or "").lower()
    if (
        not host
        or host == "localhost"
        or host.endswith(".local")
        or host.endswith(".internal")
        or IP_LITERAL_RE.fullmatch(host)
    ):
        return "禁止填写 IP 地址或内网地址"
    try:
        port = parsed.port
    except ValueError:
        return "仅支持标准网站链接，请勿包含自定义端口号"
    if port is not None and port != 443:
        return "仅支持标准网站链接，请勿包含自定义端口号"
    if parsed.path in ("", "/"):
        return "请填写具体报告或参数页地址，不能仅填站点首页"
    for key, _ in parse_qsl(parsed.query, keep_blank_values=True):
        if key.lower() in SENSITIVE_PARAMS:
            return f"链接包含敏感参数 {key}，请清除后填写"
    return None


def _gac_toyota_spec_issue(url: str, link_type: str) -> str | None:
    if not url.startswith(GAC_TOYOTA_PREFIX):
        return None
    if link_type != "official-spec":
        return "广汽丰田配置页请选择「官方配置表」。"
    if GAC_TOYOTA_NUM_RE.fullmatch(url):
        return ""
    match = GAC_TOYOTA_CAR_RE.fullmatch(url)
    if match:
        decoded_model = _strict_decode_uri_component(match.group(1))
        if (
            decoded_model is not None
            and GAC_TOYOTA_MODEL_RE.fullmatch(decoded_model)
            and decoded_model == decoded_model.strip()
        ):
            return ""
    return "请从广汽丰田官网复制具体车型的配置表链接。保留 car 车型参数，去掉额外参数和井号。"


def _version_source_issue(raw: str, hosts: Iterable[str] | None) -> str:
    value = raw.strip()
    if not value:
        return ""
    match = VERSION_SOURCE_RE.fullmatch(value)
    if not match:
        return "请使用 HTTPS 详情页，域名用小写，不带端口、问号或井号。"
    host, raw_path = match.group(1), match.group(2)
    if hosts is not None and host not in hosts:
        return "该来源域名暂未收录，请换用支持的公开来源或联系站长。"
    decoded_path = _strict_decode_uri_component(raw_path)
    if decoded_path is None:
        return "请填写有效的公开详情页链接。"
    if (
        decoded_path.replace("/", "").strip()
        and not any(ch in "\\?#%" or unicodedata.category(ch).startswith("C") for ch in decoded_path)
        and not any(seg in (".", "..") for seg in decoded_path.split("/"))
    ):
        return ""
    return "请填写有效的公开详情页链接。"


def _validate_reference_link(link: Any, hosts: frozenset[str]) -> None:
    _require(
        isinstance(link, dict)
        and set(link) == {"type", "label", "url"}
        and link["type"] in validator.VALID_REF_TYPES
        and _is_clean_text(link["label"], 100, required=True)
        and _is_clean_text(link["url"], 1024, required=True),
        "新增 referenceLinks 条目格式无效",
    )
    url = link["url"]
    hint_issue = _validate_reference_url_hint(url)
    if hint_issue:
        raise ValueError(f"新增外链不合规：{hint_issue}")
    gac_issue = _gac_toyota_spec_issue(url, link["type"])
    issue = gac_issue if gac_issue is not None else _version_source_issue(url, hosts)
    _require(not issue, f"新增外链不合规：{issue}")


def _has_conflicting_standard_curtain_tag(airbags: dict[str, Any], safety_tags: list[str]) -> bool:
    if "standard-curtain-airbag" not in safety_tags:
        return False
    return (not airbags.get("curtainStandard")) or airbags.get("curtainType") == "short"


def _is_official_report(agency: Any, report_url: Any) -> bool:
    if not isinstance(agency, str) or agency not in shared_rules.REPORT_PATHS:
        return False
    if not isinstance(report_url, str) or not report_url:
        return False
    key = shared_rules.report_key({"agency": agency, "reportUrl": report_url})
    return not key.endswith(":missing-url") and ":url:" not in key


def _euro_protocol(report: dict[str, Any]) -> str:
    scores = report.get("ncapScores")
    if report.get("agency") != "Euro-NCAP" or not isinstance(scores, dict):
        return "unknown"
    details = report.get("details")
    note = details.get("additionalNotes", "") if isinstance(details, dict) and isinstance(details.get("additionalNotes"), str) else ""
    protocol = report.get("protocolVersion") if isinstance(report.get("protocolVersion"), str) else ""
    if EURO_TRADITIONAL_PROTOCOL_RE.fullmatch(protocol) and "新四维" not in note:
        return "traditional"
    if (
        protocol == "2026版欧规五星规程"
        and scores.get("childOccupantRate") is None
        and scores.get("overallRate") is None
        and all(k in note for k in ("2026 新四维规程", "碰撞防护", "撞后救援", "碰撞预防", "安全驾驶"))
    ):
        return "new"
    return "unknown"


def _allowed_report_fields(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}

    def add(subpath: str, input_kind: str, original: Any, choices: tuple[Any, ...] | None = None) -> None:
        rows["fix." + subpath] = {
            "subpath": subpath,
            "input": input_kind,
            "original": original,
            "choices": choices,
        }

    agency = report.get("agency")
    summary = report.get("summary")
    iihs = report.get("iihsSummary")
    scores = report.get("ncapScores")
    details = report.get("details")
    overseas = agency in ("IIHS", "Euro-NCAP")

    add("testedTrim", "text", report.get("testedTrim"))
    add("testYear", "year", report.get("testYear"))
    add("protocolVersion", "text", report.get("protocolVersion"))

    if agency == "C-IASI" and isinstance(summary, dict):
        for k in ("crashworthinessAndRepair", "occupantSafety", "pedestrianSafety", "safetyAssist"):
            add(f"summary.{k}", "grade", summary.get(k), CIASI_GRADES)

    if agency == "IIHS" and isinstance(iihs, dict):
        add("iihsSummary.award", "award", iihs.get("award"), IIHS_AWARDS)
        for k in ("smallOverlapFront", "moderateOverlapFront", "sideImpact", "crashPrevention", "headlights"):
            add(f"iihsSummary.{k}", "grade", iihs.get(k), GRADES)

    euro = _euro_protocol(report)
    if isinstance(scores, dict) and agency in ("C-NCAP", "Euro-NCAP"):
        add("ncapScores.stars", "stars", scores.get("stars"), CNCAP_STARS if agency == "C-NCAP" else EURONCAP_STARS)
        if agency == "C-NCAP":
            for k in ("overallRate", "occupantRate", "pedestrianRate", "activeSafetyRate"):
                add(f"ncapScores.{k}", "rate", scores.get(k))
        elif euro == "traditional":
            for k in ("occupantRate", "childOccupantRate", "pedestrianRate", "activeSafetyRate"):
                add(f"ncapScores.{k}", "rate", scores.get(k))
        elif euro == "new":
            for k in ("occupantRate", "pedestrianRate", "activeSafetyRate"):
                add(f"ncapScores.{k}", "rate", scores.get(k))

    if agency == "C-IASI" and isinstance(details, dict):
        for k in CIASI_DETAIL_KEYS:
            if details.get(k) is not None:
                add(f"details.{k}", "grade", details.get(k), GRADES)

    add("details.additionalNotes", "note", details.get("additionalNotes") if isinstance(details, dict) else None)
    add("trimWarning", "note", report.get("trimWarning"))
    if overseas:
        add("domesticDiffNote", "note", report.get("domesticDiffNote"))
    add("reportUrl", "url", report.get("reportUrl"))
    return rows


def _js_number_text(value: int | float) -> str:
    if isinstance(value, int):
        return str(value)
    if value.is_integer():
        return str(int(value))
    return repr(value)


def _validate_report_field_value(report: dict[str, Any], spec: dict[str, Any], value: Any) -> None:
    subpath = spec["subpath"]
    choices = spec["choices"]
    input_kind = spec["input"]

    if choices is not None:
        if any(
            type(value) is not bool and (value == choice if type(value) in (int, float) and type(choice) in (int, float) else value is choice or (type(value) is type(choice) and value == choice))
            for choice in choices
        ):
            return
        raise ValueError(f"{subpath} 取值不在允许列表 {choices!r} 中: {value!r}")

    if input_kind == "year":
        _require(type(value) is int and 1000 <= value <= 9999, f"{subpath} 须为四位整数")
        return

    if input_kind == "rate":
        _require(
            _is_finite_num(value) and 0 <= value <= 100 and bool(RATE_DECIMAL_RE.fullmatch(_js_number_text(value))),
            f"{subpath} 须为 0..100 的有限得分率（最多四位小数）",
        )
        return

    limit = 1024 if input_kind == "url" else (240 if input_kind == "text" else 600)
    _require(
        _is_clean_text(value, limit, required=True)
        and value == value.strip()
        and (input_kind == "note" or ("\n" not in value and "\r" not in value)),
        f"{subpath} 须为有效非空且无首尾空格的文本",
    )
    if input_kind == "url":
        _require(_is_official_report(report.get("agency"), value), f"{subpath} 须为同一机构的官方报告详情链接")


def load_patch(patch_path: Path, repo_root: Path) -> tuple[dict[str, Any], str]:
    checked = external_path(patch_path, repo_root)
    _require(checked.is_file(), "变更单文件不存在")
    with checked.open("rb") as fh:
        raw = fh.read(MAX_PATCH_BYTES + 1)
    _require(0 < len(raw) <= MAX_PATCH_BYTES, "变更单大小须在 1 B 至 64 KiB 之间")
    doc = guard.loads_strict(raw)
    _require(
        isinstance(doc, dict)
        and set(doc) == {"schema", "catalogSha256", "kind", "target", "fields"}
        and doc["schema"] == "SafeCarTeamReviewV1"
        and doc["kind"] in ("edit_car", "new_car", "report", "version")
        and isinstance(doc["catalogSha256"], str)
        and bool(re.fullmatch(r"[0-9a-f]{64}", doc["catalogSha256"]))
        and isinstance(doc["target"], str)
        and isinstance(doc["fields"], dict)
        and bool(doc["fields"]),
        "变更单格式无效（需要标准 SafeCarTeamReviewV1 JSON）",
    )
    return doc, sha256(raw).hexdigest()


def _validate_and_apply_car_fields(
    car: dict[str, Any],
    original: dict[str, Any],
    fields: dict[str, Any],
    *,
    is_new: bool,
    hosts: frozenset[str] = shared_rules.SOURCE_HOSTS,
) -> list[tuple[str, Any, Any]]:
    allowed = EDIT_FIELD_PATHS | (NEW_CAR_IDENTITY_PATHS if is_new else frozenset())
    unknown = sorted(set(fields) - allowed)
    _require(not unknown, f"包含不允许直接落盘的受限字段: {', '.join(unknown)}")
    diffs: list[tuple[str, Any, Any]] = []
    pending_safety_tags: Any = None
    has_safety_tags_field = "safetyTags" in fields

    for path, value in fields.items():
        if path == "safetyTags":
            pending_safety_tags = value
            continue
        before = _get_nested(original, path)
        if path in ("brand", "model"):
            _require(_is_clean_text(value, 500, required=True), f"{path} 须为非空文本")
            car[path] = value.strip()
        elif path == "energyType":
            _require(value in validator.VALID_ENERGY, f"非法能源类型: {value!r}")
            car[path] = value
        elif path == "bodyType":
            _require(value in validator.VALID_BODY, f"非法车身形式: {value!r}")
            car[path] = value
        elif path in MONEY_PATHS:
            _require(_is_finite_num(value) and 0 <= value <= 100000, f"{path} 须为 0..100000 有限数字")
            _set_nested(car, path, value)
        elif path in INT_PATHS:
            if value is None:
                if is_new:
                    continue
                raise ValueError(f"{path} 为未核实(null)，不能覆盖正式 cars.json 数值字段")
            _require(type(value) is int and 0 <= value <= 50, f"{path} 须为 0..50 整数")
            _set_nested(car, path, value)
        elif path in BOOL_PATHS:
            if value is None:
                if is_new:
                    continue
                raise ValueError(f"{path} 为未核实(null)，不能覆盖正式 cars.json 布尔字段")
            _require(type(value) is bool, f"{path} 须为布尔值")
            _set_nested(car, path, value)
        elif path == "hardware.airbags.curtainType":
            _require(value in validator.VALID_CURTAIN_TYPES, f"非法侧气帘形态: {value!r}")
            _set_nested(car, path, value)
        elif path in ("hardware.seatbelts.front.type", "hardware.seatbelts.rear.type"):
            _require(value in validator.VALID_SEATBELT_TYPES, f"非法安全带类型: {value!r}")
            _set_nested(car, path, value)
        elif path == "keywords":
            _require(
                isinstance(value, list) and len(value) <= 60 and all(_is_clean_text(w, 80, required=True) for w in value),
                "keywords 须为不超过 60 条的非空字符串数组",
            )
            car["keywords"] = value
        elif path == "dataSourceNote":
            if value is None:
                if not is_new:
                    car.pop("dataSourceNote", None)
            else:
                _require(_is_clean_text(value, 500), "dataSourceNote 格式非法")
                if not is_new or value.strip():
                    car["dataSourceNote"] = value
        elif path == "referenceLinks":
            old_links = original.get("referenceLinks", [])
            _require(
                isinstance(value, list)
                and len(old_links) <= len(value) <= len(old_links) + 10
                and value[:len(old_links)] == old_links,
                "referenceLinks 只允许在原列表末尾追加（最多 10 条），禁止删除或修改原有链接",
            )
            for link in value[len(old_links):]:
                _validate_reference_link(link, hosts)
            car["referenceLinks"] = value
        else:
            _require(_is_clean_text(value, 500), f"{path} 须为不超过 500 字的有效文本")
            if path == "hardware.bodyStructure.frontBumperMaterial":
                _require(bool(value.strip()), "frontBumperMaterial 不能为空白")
            if is_new and path in ("groupAdvice.oneLiner", "groupAdvice.recommendedTrim", "hardware.airbags.note") and not value.strip():
                continue
            _set_nested(car, path, value)

        after = _get_nested(car, path)
        if not guard._json_values_equal(before, after):
            diffs.append((path, before, after))

    ab = car["hardware"]["airbags"]
    if has_safety_tags_field:
        old_tags = original.get("safetyTags", [])
        _require(
            isinstance(pending_safety_tags, list)
            and all(t in validator.VALID_SAFETY_TAGS for t in pending_safety_tags),
            "非法 safetyTags",
        )
        _require(
            "standard-curtain-airbag" in old_tags
            and pending_safety_tags == [t for t in old_tags if t != "standard-curtain-airbag"]
            and _has_conflicting_standard_curtain_tag(ab, old_tags),
            "仅允许在存在气帘配置冲突时移除 standard-curtain-airbag 标签",
        )
        car["safetyTags"] = pending_safety_tags
        if old_tags != pending_safety_tags:
            diffs.append(("safetyTags", old_tags, pending_safety_tags))

    price = car["price"]
    _require(not price.get("msrpMax") or price["msrpMin"] <= price["msrpMax"], "指导价下限不能大于上限")
    if is_new and price.get("msrpMin", 0) == 0 and not (price.get("note") or "").strip():
        price["note"] = "指导价待核实"
    _require(
        not _has_conflicting_standard_curtain_tag(ab, car.get("safetyTags", [])),
        "侧气帘与 standard-curtain-airbag 标签冲突，请先移除冲突标签",
    )
    _require(
        not (ab.get("curtainStandard") is True and ab.get("curtainType") in ("none", "high-trim-only"))
        and not (ab.get("curtainType") == "full" and ab.get("curtainStandard") is not True),
        "请核对气帘形态和标配状态，完整气帘必须有明确的全系标配依据",
    )
    return diffs


def _default_public_code(public_id: str) -> str:
    tokens = re.sub(r"[^A-Za-z0-9]+", "-", public_id.upper()).strip("-")
    return ("SC-" + tokens)[:40]


def _new_car_skeleton(public_id: str, code: str) -> dict[str, Any]:
    return {
        "id": public_id,
        "brand": "",
        "model": "",
        "code": code,
        "imageUrl": None,
        "energyType": "ev",
        "bodyType": "sedan",
        "dataSourceType": "community-untested",
        "dataSourceNote": DEFAULT_PLACEHOLDER_SOURCE_NOTE,
        "verificationStatus": "unverified",
        "verificationSource": "community-submission",
        "price": {"msrpMin": 0, "msrpMax": 0, "note": "指导价待核实"},
        "safetyTags": [],
        "keywords": [],
        "crashTests": [],
        "hardware": {
            "airbags": {
                "baseCount": 0,
                "testedCount": 0,
                "curtainStandard": None,
                "curtainType": "unknown",
                "knee": False,
                "center": False,
                "rearSide": False,
                "note": DEFAULT_PLACEHOLDER_AIRBAG_NOTE,
            },
            "seatbelts": {
                "front": {"type": "待核实", "dlt": "unknown"},
                "rear": {"type": "待核实", "dlt": "unknown"},
            },
            "bodyStructure": {
                "highStrengthSteelRatio": None,
                "hotFormedSteelRatio": None,
                "frontBumperMaterial": "待核实",
            },
            "activeSafety": {"aebStandard": False, "l2Standard": False},
            "batterySafety": None,
        },
        "groupAdvice": {
            "oneLiner": "待核实（群友建档提案）",
            "consensusLevel": "pending-review",
            "recommendedTrim": "待核实",
            "highlights": [],
            "pitfalls": [],
        },
        "referenceLinks": [],
    }


def _apply_report_correction(car: dict[str, Any], fields: dict[str, Any]) -> list[tuple[str, Any, Any]]:
    idx = fields["reportIndex"]
    tests = car.get("crashTests", [])
    _require(type(idx) is int and 0 <= idx < len(tests), f"reportIndex 越界: {idx!r}")
    report = tests[idx]
    _require(
        fields.get("agency") == report.get("agency")
        and fields.get("reportUrl") == report.get("reportUrl")
        and _is_official_report(report.get("agency"), report.get("reportUrl")),
        "报告机构或原链接与当前目录不一致，拒绝错位修正",
    )
    allowed = _allowed_report_fields(report)
    diffs: list[tuple[str, Any, Any]] = []
    for key, value in fields.items():
        if key in ("agency", "reportUrl", "reportIndex"):
            continue
        _require(key in allowed, f"不允许修正该报告的字段: {key}")
        spec = allowed[key]
        _validate_report_field_value(report, spec, value)
        before = spec["original"]
        _require(not guard._json_values_equal(value, before), f"{spec['subpath']} 与原资料相同，拒绝无实际变化的虚假修正")
        _set_nested(report, spec["subpath"], value)
        diffs.append((f"crashTests[{idx}].{spec['subpath']}", before, value))
    _require(bool(diffs), "报告修正未包含任何有效的 fix.* 字段")
    return diffs


def apply_patch_to_catalog(
    catalog: dict[str, Any],
    doc: dict[str, Any],
    *,
    public_id: str | None = None,
    code: str | None = None,
    hosts: frozenset[str] = shared_rules.SOURCE_HOSTS,
) -> tuple[dict[str, Any], str, list[tuple[str, Any, Any]]]:
    updated = deepcopy(catalog)
    cars = updated["cars"]
    by_id = {c["id"]: i for i, c in enumerate(cars)}
    kind, target, fields = doc["kind"], doc["target"], doc["fields"]

    if kind in ("edit_car", "report"):
        _require(target in by_id, f"未在当前目录中找到车型: {target}")
        _require(_is_active_car(catalog["cars"][by_id[target]]), "该车已退出公开目录，请保留历史记录")

    if kind == "edit_car":
        _require(public_id is None, "edit_car 不需要 --public-id")
        idx = by_id[target]
        diffs = _validate_and_apply_car_fields(cars[idx], catalog["cars"][idx], fields, is_new=False, hosts=hosts)
        _require(bool(diffs), "变更单与当前目录相比没有实际字段变化")
        return updated, target, diffs

    if kind == "new_car":
        _require(
            target == NEW_CAR_EXPORT_TARGET and not LEGACY_TEMP_CAR_ID_RE.fullmatch(target),
            f"new_car 目标必须为脱敏占位标识 {NEW_CAR_EXPORT_TARGET!r}（禁止含内部申请 UUID）",
        )
        _require(
            bool(public_id)
            and bool(PUBLIC_ID_RE.fullmatch(public_id))
            and not LEGACY_TEMP_CAR_ID_RE.fullmatch(public_id)
            and public_id not in OFF_SALE_IN_CHINA
            and public_id not in by_id,
            "new_car 必须通过 --public-id 指定尚未占用的规范公开 ID（如 brand-model-2026）",
        )
        assert public_id is not None
        short_code = code.strip() if isinstance(code, str) and code.strip() else _default_public_code(public_id)
        _require(_is_clean_text(short_code, 40, required=True), "车型短代号无效")
        _require(
            all(k in fields for k in NEW_CAR_IDENTITY_PATHS),
            "new_car 变更单必须包含 brand / model / energyType / bodyType",
        )
        skeleton = _new_car_skeleton(public_id, short_code)
        car = deepcopy(skeleton)
        diffs = _validate_and_apply_car_fields(car, skeleton, fields, is_new=True, hosts=hosts)
        # Only after checking the proposal's actual tri-state value may we use
        # the legacy catalog's boolean placeholder for unknown coverage.
        if car["hardware"]["airbags"]["curtainStandard"] is None:
            car["hardware"]["airbags"]["curtainStandard"] = False
        unverified_hw = [p for p in sorted(NEW_CAR_HARDWARE_PATHS) if fields.get(p) is None]
        if unverified_hw:
            # Ensure unverified hardware placeholders are explicitly noted and never mistaken for verified absence.
            if not (car.get("dataSourceNote") or "").strip():
                car["dataSourceNote"] = DEFAULT_PLACEHOLDER_SOURCE_NOTE
            elif "占位" not in car["dataSourceNote"] and "待核实" not in car["dataSourceNote"] and "待核验" not in car["dataSourceNote"]:
                car["dataSourceNote"] = (car["dataSourceNote"].rstrip("。") + "；未核实配置项暂按底表占位（0/否不代表未配备）")[:500]
        cars.append(car)
        return updated, public_id, diffs

    if kind == "report":
        _require("reportIndex" in fields, "NEW_REPORT_LEAD")
        idx = by_id[target]
        diffs = _apply_report_correction(cars[idx], fields)
        return updated, target, diffs

    raise ValueError("VERSION_PATCH_SEPARATE")


def _verify_regular_catalog_path(repo_root: Path, cars_path: Path) -> None:
    resolved_root = repo_root.resolve()
    for rel in (Path("."), Path("src"), Path("src") / "data", Path("src") / "data" / "cars.json"):
        item = resolved_root / rel
        guard.regular(item)
    resolved_cars = cars_path.resolve()
    _require(
        resolved_cars == (resolved_root / "src" / "data" / "cars.json").resolve()
        and resolved_cars.is_file(),
        "目标目录文件不是仓库内的常规 src/data/cars.json 文件",
    )


@contextmanager
def _patch_lock(repo_root: Path) -> Iterator[None]:
    """Serialize patch writers across worktrees, including validation and rollback."""
    common = guard.git("-C", str(repo_root), "rev-parse", "--path-format=absolute", "--git-common-dir")
    path = Path(common.decode("utf-8").rstrip("\r\n")) / "safecar-team-patch.lock"
    if os.path.lexists(path):
        guard.regular(path)
    # Keep the same inode for all contenders. Closing the handle releases the
    # OS lock automatically, even if the previous writer exited abnormally.
    with path.open("a+b") as lock:
        guard.regular(path)
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("无法取得仓库补丁锁，请确认没有其他补丁进程正在运行后重试。") from exc
        yield


def _replace_if_unchanged(repo_root: Path, target: Path, *, expected: bytes, replacement: bytes) -> bool:
    _verify_regular_catalog_path(repo_root, target)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=target.parent, prefix=".cars.json.", suffix=".tmp", delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(replacement)
            fh.flush()
            os.fsync(fh.fileno())
        # Check *after* all potentially slow staging I/O, for both write and rollback.
        _verify_regular_catalog_path(repo_root, target)
        if target.read_bytes() != expected:
            return False
        os.replace(tmp_path, target)
        tmp_path = None
        return True
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _rollback_if_unchanged(
    repo_root: Path,
    cars_path: Path,
    *,
    expected_candidate: bytes,
    orig_bytes: bytes,
) -> None:
    try:
        restored = _replace_if_unchanged(repo_root, cars_path, expected=expected_candidate, replacement=orig_bytes)
    except (OSError, ValueError) as exc:
        print(f"[WARN] 无法安全恢复目标（{exc}），放弃自动回滚，请人工核对。", file=sys.stderr)
        return
    if not restored:
        print("[WARN] src/data/cars.json 已再次被外部修改，放弃自动回滚以免覆盖并发改动。", file=sys.stderr)
        return
    print("[ROLLBACK] 落地复核未通过，已安全恢复 src/data/cars.json 原内容。", file=sys.stderr)


def _validate_candidate_bytes(repo_root: Path, candidate_bytes: bytes) -> tuple[list[str], list[str]]:
    old_cars, old_pub, old_ev, old_bl = (
        validator.CARS_JSON, validator.PUBLIC_DIR, validator.EVIDENCE_DIR, validator.BLACKLIST_JSON
    )
    with tempfile.TemporaryDirectory(prefix="safecar-patch-val-") as tmp:
        tmp_cars = Path(tmp) / "cars.json"
        tmp_cars.write_bytes(candidate_bytes)
        try:
            validator.CARS_JSON = tmp_cars
            validator.PUBLIC_DIR = repo_root / "public"
            validator.EVIDENCE_DIR = repo_root / "public" / "images" / "evidence"
            validator.BLACKLIST_JSON = repo_root / "scripts" / "discontinued_blacklist.json"
            errors, warnings, _ = validator.validate()
            return errors, warnings
        finally:
            validator.CARS_JSON = old_cars
            validator.PUBLIC_DIR = old_pub
            validator.EVIDENCE_DIR = old_ev
            validator.BLACKLIST_JSON = old_bl


def run_apply(
    patch_path: Path,
    *,
    repo_root: Path,
    dry_run: bool = False,
    public_id: str | None = None,
    code: str | None = None,
    base_ref: str = "HEAD",
    allow_stale_catalog: bool = False,
) -> int:
    doc, patch_sha = load_patch(patch_path, repo_root)
    print(f"[apply_team_patch] 文件={patch_path.name} SHA-256={patch_sha}")
    print(f"[apply_team_patch] 类型={doc['kind']} 目标={doc['target']} 模式={'dry-run(仅预检)' if dry_run else 'apply(落盘)'}")
    preview_only = doc["kind"] == "version" or (doc["kind"] == "report" and "reportIndex" not in doc["fields"])
    with nullcontext() if dry_run or preview_only else _patch_lock(repo_root):
        return _apply_document(
            doc, repo_root, dry_run=dry_run, public_id=public_id, code=code,
            base_ref=base_ref, allow_stale_catalog=allow_stale_catalog,
        )


def _apply_document(
    doc: dict[str, Any],
    repo_root: Path,
    *,
    dry_run: bool,
    public_id: str | None,
    code: str | None,
    base_ref: str,
    allow_stale_catalog: bool,
) -> int:
    cars_path = repo_root / "src" / "data" / "cars.json"
    _verify_regular_catalog_path(repo_root, cars_path)
    orig_bytes = cars_path.read_bytes()
    eol = "\r\n" if b"\r\n" in orig_bytes else "\n"
    norm_sha = sha256(orig_bytes.replace(b"\r\n", b"\n")).hexdigest()

    if not allow_stale_catalog and doc["catalogSha256"] != norm_sha:
        print(
            f"[ERROR] 目录摘要不匹配：变更单基线={doc['catalogSha256'][:12]}，"
            f"当前 cars.json={norm_sha[:12]}。请先核对最新目录或显式加 --allow-stale-catalog。",
            file=sys.stderr,
        )
        return 1

    if doc["kind"] == "version":
        print("[INFO] kind=version 属于独立版本映射（src/data/versions.json 当前冻结），不修改 src/data/cars.json。")
        print("[INFO] 版本字段预览:", json.dumps(doc["fields"], ensure_ascii=False))
        return 0

    if doc["kind"] == "report" and "reportIndex" not in doc["fields"]:
        print("[INFO] 本变更单为新增碰撞报告线索（不含分项成绩），不自动写入 src/data/cars.json。")
        print("[INFO] 线索内容:", json.dumps(doc["fields"], ensure_ascii=False))
        return 0

    catalog = guard.loads_strict(orig_bytes)
    updated, target_id, diffs = apply_patch_to_catalog(catalog, doc, public_id=public_id, code=code)
    candidate_text = json.dumps(updated, ensure_ascii=False, indent=2) + "\n"
    candidate_bytes = candidate_text.replace("\n", eol).encode("utf-8")

    print(f"[DIFF] 目标车型={target_id}（共 {len(diffs)} 处字段变更）：")
    for path, before, after in diffs:
        print(f"  - {path}: {json.dumps(before, ensure_ascii=False)} -> {json.dumps(after, ensure_ascii=False)}")

    errors, warnings = _validate_candidate_bytes(repo_root, candidate_bytes)
    for w in warnings:
        print(f"[WARN] {w}")
    if errors:
        print(f"[ERROR] validate_cars 四组校验未通过（{len(errors)} 项），已中止写入：", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("[PASS] validate_cars 预检通过。")

    # Compare against trusted Git base_ref using catalog_guard.
    orig_cwd = Path.cwd()
    try:
        os.chdir(repo_root)
        base_snap = guard.read_snapshot(base_ref)
        cand_files = dict(guard.local_files(repo_root))
        cand_files[guard.CATALOG] = candidate_bytes
        cand_snap = guard.snapshot(cand_files, None)
        changes = guard.compare(base_snap, cand_snap)
    finally:
        os.chdir(orig_cwd)

    hard_redlines, manual_reviews = guard.classify_blocking_changes(changes)
    guard.display(base_snap, cand_snap, changes, False, allow_manual_review=False)

    if hard_redlines:
        codes = sorted({row["code"] for row in hard_redlines})
        print(f"[BLOCKED] 命中硬红线（{', '.join(codes)}），拒绝落盘。", file=sys.stderr)
        return 1

    if manual_reviews:
        codes = sorted({row["code"] for row in manual_reviews})
        print(
            f"[NOTICE] 包含人工复核项（{', '.join(codes)}）："
            f"发起数据 PR 后请核对 GitHub Job Summary，并添加 `{guard.HIGH_RISK_REVIEW_LABEL}` 标签放行。"
        )

    if dry_run:
        print("[DRY-RUN] 预检完成，未修改 src/data/cars.json。")
        return 0

    if not _replace_if_unchanged(repo_root, cars_path, expected=orig_bytes, replacement=candidate_bytes):
        print("[ERROR] 写入前检测到 src/data/cars.json 已被外部修改，已中止落盘以防覆盖并发变更。", file=sys.stderr)
        return 1

    try:
        print(f"[WRITTEN] 已原子写入 {cars_path.relative_to(repo_root).as_posix()}，正在执行落地复核…")
        val_proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(repo_root / "scripts" / "validate_cars.py")],
            cwd=str(repo_root),
        )
        result = val_proc.returncode
        if result == 0:
            guard_cmd = [sys.executable, "-B", "-X", "utf8", str(repo_root / "scripts" / "catalog_guard.py"), "compare", base_ref]
            if manual_reviews:
                guard_cmd.append("--allow-manual-review")
            result = subprocess.run(guard_cmd, cwd=str(repo_root)).returncode
    except BaseException:
        _rollback_if_unchanged(repo_root, cars_path, expected_candidate=candidate_bytes, orig_bytes=orig_bytes)
        raise
    if result:
        _rollback_if_unchanged(repo_root, cars_path, expected_candidate=candidate_bytes, orig_bytes=orig_bytes)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patch", type=Path, help="仓外 SafeCarTeamReviewV1 JSON 变更单路径")
    parser.add_argument("--dry-run", action="store_true", help="仅预检和展示前后差异，不写入 src/data/cars.json")
    parser.add_argument("--public-id", help="仅用于 new_car：指定新的公开车型 ID（如 brand-model-2026）")
    parser.add_argument("--code", help="仅用于 new_car：公开车型代号（可选，默认基于 --public-id 生成，绝不关联申请 UUID）")
    parser.add_argument("--base-ref", default="HEAD", help="catalog_guard 对比基线（默认 HEAD）")
    parser.add_argument("--allow-stale-catalog", action="store_true", help="目录已更新时显式允许人工复核后继续应用")
    parser.add_argument("--repo-root", type=Path, default=SCRIPTS_DIR.parent, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        return run_apply(
            args.patch,
            repo_root=args.repo_root.resolve(),
            dry_run=args.dry_run,
            public_id=args.public_id,
            code=args.code,
            base_ref=args.base_ref,
            allow_stale_catalog=args.allow_stale_catalog,
        )
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
