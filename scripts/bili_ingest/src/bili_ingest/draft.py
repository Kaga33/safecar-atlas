"""草稿组装与落盘：合并抽取结果、补齐溯源元数据、校验后写入 data/drafts/。"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import DRAFTS_DIR, assert_writable
from .extract import SourceDocument
from .rules import check_id_conflicts, normalise_id
from .schema import (
    agencies,
    body_types,
    consensus_levels,
    empty_draft_skeleton,
    energy_types,
    grade_values,
    reference_link_types,
    safety_tag_ids,
    seatbelt_types,
)

log = logging.getLogger(__name__)

VALID_DLT = {"yes", "no", "unknown"}
UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|\s]+')


@dataclass
class DraftResult:
    """一次草稿生成的结果。"""

    path: Path
    payload: dict
    issues: list[str]
    conflicts: dict[str, str]


def safe_filename(value: str, *, fallback: str = "untitled", limit: int = 60) -> str:
    """把车型名转成安全的文件名片段。"""

    cleaned = UNSAFE_FILENAME_RE.sub("_", str(value or "")).strip("._-")
    cleaned = re.sub(r"_+", "_", cleaned)
    if not cleaned:
        cleaned = fallback
    return cleaned[:limit]


def _coerce_bool(value: Any) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "1", "是", "有", "支持", "标配"}:
            return True
        if lowered in {"false", "no", "0", "否", "无", "不支持", "未配备"}:
            return False
    if isinstance(value, (int, float)):
        return bool(value)
    return None


def _coerce_number(value: Any) -> float | int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        match = re.search(r"-?\d+(?:\.\d+)?", value)
        if match:
            number = float(match.group(0))
            return int(number) if number.is_integer() else number
    return None


def _coerce_int(value: Any) -> int | None:
    number = _coerce_number(value)
    return int(number) if isinstance(number, (int, float)) else None


def _coerce_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _coerce_str_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _merge_enum(value: Any, allowed: list[str], default: Any) -> Any:
    text = _coerce_str(value)
    if text and text in allowed:
        return text
    return default


def _apply_overrides(target: dict, patch: dict) -> dict:
    """用抽取结果覆盖骨架；只覆盖 patch 显式给出的键，嵌套 dict 递归合并。"""

    for key, value in patch.items():
        if value is None:
            continue
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _apply_overrides(target[key], value)
        elif isinstance(value, list):
            target[key] = value
        else:
            target[key] = value
    return target


def normalise_car(raw: dict, document: SourceDocument) -> dict:
    """把抽取结果规范化到 schema 允许的取值域，非法值降级为 null / 待核实。"""

    # 内部路由字段（__source_id 等）不属于 CarModel，落盘前剔除
    raw = {k: v for k, v in raw.items() if not str(k).startswith("__")}

    skeleton = empty_draft_skeleton()
    _apply_overrides(skeleton, raw)

    skeleton["id"] = normalise_id(_coerce_str(raw.get("id")), document)
    skeleton["brand"] = _coerce_str(raw.get("brand"))
    skeleton["model"] = _coerce_str(raw.get("model")) or document.title[:40] or None
    skeleton["code"] = _coerce_str(raw.get("code"))
    skeleton["imageUrl"] = None  # 本工具不下载图片，一律留空由人工补
    skeleton["energyType"] = _merge_enum(raw.get("energyType"), energy_types(), None)
    skeleton["bodyType"] = _merge_enum(raw.get("bodyType"), body_types(), None)

    # 任何来源草稿一律未核验
    skeleton["dataSourceType"] = _merge_enum(
        raw.get("dataSourceType"),
        ["official-tested", "trim-inferred", "community-untested"],
        "community-untested",
    )
    skeleton["verificationStatus"] = "unverified"
    skeleton["verificationSource"] = "script-sync"
    skeleton["verifiedAt"] = None
    skeleton["syncedAt"] = datetime.now().astimezone().strftime("%Y-%m-%d")

    if not skeleton["dataSourceNote"]:
        skeleton["dataSourceNote"] = f"由 bili_ingest 从《{document.title}》抽取，待人工核验"

    # price
    price_raw = raw.get("price") or {}
    price = {
        "msrpMin": _coerce_number(price_raw.get("msrpMin")),
        "msrpMax": _coerce_number(price_raw.get("msrpMax")),
        "referenceOtdMin": _coerce_number(price_raw.get("referenceOtdMin")),
        "referenceOtdMax": _coerce_number(price_raw.get("referenceOtdMax")),
        "note": _coerce_str(price_raw.get("note")),
    }
    quotes = price_raw.get("quotes")
    if isinstance(quotes, list) and quotes:
        cleaned_quotes = []
        for quote in quotes:
            if not isinstance(quote, dict):
                continue
            cleaned_quotes.append(
                {
                    "date": _coerce_str(quote.get("date")) or "",
                    "source": _coerce_str(quote.get("source")) or "",
                    "priceText": _coerce_str(quote.get("priceText")) or "",
                    "conditions": _coerce_str(quote.get("conditions")) or "",
                }
            )
        if cleaned_quotes:
            price["quotes"] = cleaned_quotes
    skeleton["price"] = price

    allowed_tags = set(safety_tag_ids())
    skeleton["safetyTags"] = [tag for tag in _coerce_str_list(raw.get("safetyTags")) if tag in allowed_tags]
    skeleton["keywords"] = _coerce_str_list(raw.get("keywords"))

    skeleton["crashTests"] = _normalise_crash_tests(raw.get("crashTests"))
    skeleton["hardware"] = _normalise_hardware(raw.get("hardware"))
    skeleton["groupAdvice"] = _normalise_advice(raw.get("groupAdvice"))
    skeleton["referenceLinks"] = _normalise_links(raw.get("referenceLinks"))
    skeleton["evidenceImages"] = []
    skeleton["contributors"] = _normalise_contributors(raw.get("contributors"), document)

    return skeleton


def _normalise_contributors(raw: Any, document: SourceDocument) -> list[dict]:
    """规范化贡献者署名。

    优先级：
    1. 抽取结果显式给出的 contributors（可多人、可按模块细分）
    2. 回退：用来源作者（UP 主）作为唯一贡献者

    署名沿用生产库既有约定：`name` 带 `@` 前缀，`items` 按模块列出。

    关于 `date` 口径（重要）：此处填的是**内容发布日期**，用于草稿阶段溯源。
    生产库中该字段记的是「该群友为本图鉴贡献数据的日期」，即核验日期。
    草稿入库时应改为核验日期（见 `credit_date_mode` / 校对清单提示）。
    """

    records: list[dict] = []

    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = _coerce_str(item.get("name"))
            if not name:
                continue
            if not name.startswith("@"):
                name = f"@{name}"
            items = _coerce_str_list(item.get("items"))
            if not items:
                continue
            record: dict[str, Any] = {"name": name, "items": items}
            date = _coerce_str(item.get("date")) or document.publish_date
            if date:
                record["date"] = date
            records.append(record)

    if records:
        return _tag_credit_dates(records, document)

    # 回退：用 UP 主本人署名
    author = (document.author or "").strip()
    if not author:
        return []

    name = author if author.startswith("@") else f"@{author}"
    label = {
        "article": "原文作者（专栏）· 安全配置解析",
        "video": "原文作者（视频）· 口述安全配置解析",
    }.get(document.source_type, "原文作者 · 原始资料提供")

    record = {"name": name, "items": [label]}
    if document.publish_date:
        record["date"] = document.publish_date
    return _tag_credit_dates([record], document)


#: 贡献者 items 中标识“原文作者”身份的标签，便于前端与人工区分来源
AUTHOR_ROLE_TAGS = {
    "article": "原文作者（专栏）",
    "video": "原文作者（视频）",
}


def _tag_credit_dates(records: list[dict], document: SourceDocument) -> list[dict]:
    """署名日期的统一出口。

    日期口径差异不在 schema 里表达（前端只渲染 `date` 本身），
    而是在 draft 的 `metadata.credit_date_semantics` 与校对清单中显式说明。
    """

    return records


def _normalise_crash_tests(raw_tests: Any) -> list[dict]:
    if not isinstance(raw_tests, list):
        return []

    allowed_agencies = set(agencies())
    allowed_grades = set(grade_values())
    records: list[dict] = []

    for item in raw_tests:
        if not isinstance(item, dict):
            continue
        agency = _merge_enum(item.get("agency"), list(allowed_agencies), None)
        if not agency:
            log.warning("跳过缺少合法 agency 的碰撞记录")
            continue

        record: dict[str, Any] = {
            "agency": agency,
            "testYear": _coerce_int(item.get("testYear")),
            "protocolVersion": _coerce_str(item.get("protocolVersion")),
            "testedTrim": _coerce_str(item.get("testedTrim")),
        }
        for key in ("trimWarning", "domesticDiffNote"):
            value = _coerce_str(item.get(key))
            if value:
                record[key] = value
        report_url = _coerce_str(item.get("reportUrl"))
        if report_url:
            record["reportUrl"] = report_url

        summary = item.get("summary")
        if isinstance(summary, dict):
            cleaned = {
                key: _merge_enum(summary.get(key), list(allowed_grades), "N/A")
                for key in (
                    "crashworthinessAndRepair",
                    "occupantSafety",
                    "pedestrianSafety",
                    "safetyAssist",
                )
            }
            record["summary"] = cleaned

        ncap = item.get("ncapScores")
        if isinstance(ncap, dict):
            stars = _coerce_number(ncap.get("stars"))
            if stars is not None:
                record["ncapScores"] = {
                    "stars": stars,
                    "overallRate": _coerce_number(ncap.get("overallRate")),
                    "occupantRate": _coerce_number(ncap.get("occupantRate")) or 0,
                    "childOccupantRate": _coerce_number(ncap.get("childOccupantRate")),
                    "pedestrianRate": _coerce_number(ncap.get("pedestrianRate")) or 0,
                    "activeSafetyRate": _coerce_number(ncap.get("activeSafetyRate")) or 0,
                }

        iihs = item.get("iihsSummary")
        if isinstance(iihs, dict):
            award = _merge_enum(iihs.get("award"), ["TSP+", "TSP", "None"], "None")
            record["iihsSummary"] = {
                "award": award,
                "smallOverlapFront": _merge_enum(iihs.get("smallOverlapFront"), list(allowed_grades), "N/A"),
                "moderateOverlapFront": _merge_enum(
                    iihs.get("moderateOverlapFront"), list(allowed_grades), "N/A"
                ),
                "sideImpact": _merge_enum(iihs.get("sideImpact"), list(allowed_grades), "N/A"),
                "crashPrevention": _merge_enum(iihs.get("crashPrevention"), list(allowed_grades), "N/A"),
            }
            headlights = _merge_enum(iihs.get("headlights"), list(allowed_grades), None)
            if headlights:
                record["iihsSummary"]["headlights"] = headlights

        details = item.get("details")
        if isinstance(details, dict):
            cleaned_details: dict[str, Any] = {}
            for key in (
                "driverSmallOverlap25",
                "passengerSmallOverlap25",
                "sideImpact",
                "roofStrength",
                "whiplashSeats",
                "aebCarToCar",
                "aebVulnerableRoadUsers",
            ):
                if key in details:
                    cleaned_details[key] = _merge_enum(details.get(key), list(allowed_grades), "N/A")
            notes = _coerce_str(details.get("additionalNotes"))
            if notes:
                cleaned_details["additionalNotes"] = notes
            if cleaned_details:
                record["details"] = cleaned_details

        records.append(record)

    return records


def _normalise_hardware(raw_hw: Any) -> dict:
    skeleton = empty_draft_skeleton()["hardware"]
    if not isinstance(raw_hw, dict):
        return skeleton

    airbags_raw = raw_hw.get("airbags") or {}
    airbags = skeleton["airbags"]
    if isinstance(airbags_raw, dict):
        airbags["baseCount"] = _coerce_int(airbags_raw.get("baseCount"))
        airbags["testedCount"] = _coerce_int(airbags_raw.get("testedCount"))
        for key in ("curtainStandard", "knee", "center", "rearSide"):
            airbags[key] = _coerce_bool(airbags_raw.get(key))
        airbags["note"] = _coerce_str(airbags_raw.get("note"))

    allowed_belt = set(seatbelt_types())
    belts_raw = raw_hw.get("seatbelts") or {}
    for row in ("front", "rear"):
        row_raw = belts_raw.get(row) if isinstance(belts_raw, dict) else None
        row_raw = row_raw if isinstance(row_raw, dict) else {}
        belt_type = _merge_enum(row_raw.get("type"), list(allowed_belt), "待核实")
        dlt = _merge_enum(row_raw.get("dlt"), list(VALID_DLT), "unknown")
        skeleton["seatbelts"][row] = {
            "type": belt_type,
            "dlt": dlt,
            "note": _coerce_str(row_raw.get("note")),
        }

    body_raw = raw_hw.get("bodyStructure") or {}
    if isinstance(body_raw, dict):
        skeleton["bodyStructure"] = {
            "highStrengthSteelRatio": _coerce_number(body_raw.get("highStrengthSteelRatio")),
            "hotFormedSteelRatio": _coerce_number(body_raw.get("hotFormedSteelRatio")),
            "frontBumperMaterial": _coerce_str(body_raw.get("frontBumperMaterial")),
            "rearBumperMaterial": _coerce_str(body_raw.get("rearBumperMaterial")),
        }

    active_raw = raw_hw.get("activeSafety") or {}
    if isinstance(active_raw, dict):
        skeleton["activeSafety"] = {
            "aebStandard": _coerce_bool(active_raw.get("aebStandard")),
            "l2Standard": _coerce_bool(active_raw.get("l2Standard")),
            "blindSpotWarning": _coerce_bool(active_raw.get("blindSpotWarning")),
        }

    battery_raw = raw_hw.get("batterySafety")
    if isinstance(battery_raw, dict) and battery_raw:
        chemistry = _coerce_str(battery_raw.get("chemistry"))
        pack = _coerce_str(battery_raw.get("packProtection"))
        if chemistry or pack:
            skeleton["batterySafety"] = {
                "chemistry": chemistry or "待核实",
                "packProtection": pack or "待核实",
                "cellSupplier": _coerce_str(battery_raw.get("cellSupplier")),
                "note": _coerce_str(battery_raw.get("note")),
            }

    return skeleton


def _normalise_advice(raw_advice: Any) -> dict:
    skeleton = empty_draft_skeleton()["groupAdvice"]
    if not isinstance(raw_advice, dict):
        return skeleton

    skeleton["oneLiner"] = _coerce_str(raw_advice.get("oneLiner"))
    skeleton["consensusLevel"] = _merge_enum(
        raw_advice.get("consensusLevel"), consensus_levels(), "pending-review"
    )
    skeleton["recommendedTrim"] = _coerce_str(raw_advice.get("recommendedTrim"))
    skeleton["highlights"] = _coerce_str_list(raw_advice.get("highlights"))
    skeleton["pitfalls"] = _coerce_str_list(raw_advice.get("pitfalls"))
    return skeleton


def _normalise_links(raw_links: Any) -> list[dict]:
    if not isinstance(raw_links, list):
        return []

    allowed = set(reference_link_types())
    links: list[dict] = []
    for item in raw_links:
        if not isinstance(item, dict):
            continue
        url = _coerce_str(item.get("url"))
        if not url or not url.startswith(("http://", "https://")):
            continue
        # 机构首页链接禁止入库（DEVELOPMENT.md §3.1）
        if url.rstrip("/").count("/") <= 3 and any(
            host in url for host in ("ciasi.org.cn", "cncap.org.cn", "iihs.org", "euroncap.com")
        ):
            log.warning("跳过疑似机构首页链接：%s", url)
            continue
        links.append(
            {
                "label": _coerce_str(item.get("label")) or "参考资料",
                "url": url,
                "type": _merge_enum(item.get("type"), list(allowed), "other"),
            }
        )
    return links


def build_metadata(document: SourceDocument) -> dict:
    """溯源元数据：每条草稿必带，字段名按需求固定。"""

    return {
        "source_type": "bilibili_up",
        "source_url": document.url,
        "publish_date": document.publish_date or None,
        "verified": False,
        "reference_images": list(document.reference_images),
        # 以下为审计辅助信息，非需求必需但便于复核
        "source_platform": "bilibili",
        "source_id": document.source_id,
        "source_media_type": document.source_type,
        "source_title": document.title,
        "source_author": document.author or None,
        "collection_id": document.collection_id,
        "collection_name": document.collection_name,
        "transcript_method": document.transcript_method or None,
        "ingested_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "extractor": None,  # 由调用方填写
        "warnings": list(document.warnings),
        # 署名日期口径说明：草稿阶段只能拿到内容发布日期
        "credit_date_semantics": "publish_date",
        "credit_date_note": (
            "contributors[].date 此处填的是内容发布日期（草稿阶段唯一可得的日期）。"
            "生产库该字段意为「该群友为本图鉴贡献数据的日期」，"
            "入库核验时须改为核验日期。"
        ),
    }


def lint_draft(payload: dict) -> list[str]:
    """结构性自检：返回需要人工关注的提示（不阻断落盘）。"""

    issues: list[str] = []
    car = payload.get("car") or {}

    if not car.get("brand"):
        issues.append("brand 为空：需人工确认品牌")
    if not car.get("model"):
        issues.append("model 为空：需人工确认车型名")
    if not car.get("energyType"):
        issues.append("energyType 为 null：原文未明确动力形式")
    if not car.get("bodyType"):
        issues.append("bodyType 为 null：原文未明确车身形式")

    hardware = car.get("hardware") or {}
    airbags = hardware.get("airbags") or {}
    if not airbags.get("baseCount"):
        issues.append("airbags.baseCount 为 null：原文未给出气囊总数")
    belts = hardware.get("seatbelts") or {}
    for row in ("front", "rear"):
        belt = belts.get(row) or {}
        if belt.get("type") == "待核实":
            issues.append(f"seatbelts.{row}.type 待核实：原文未明确约束类型")

    if not car.get("crashTests"):
        issues.append("crashTests 为空：原文未给出明确机构成绩")

    issues.extend(_lint_inferred_fields(car, hardware))
    return issues


#: 说明文字里出现这些措辞，表示该字段的值是推断/推导而非原文直述
INFERENCE_MARKERS = ("推定", "推算", "推导", "待确认", "需人工确认", "算术推导", "归并")


def _lint_inferred_fields(car: dict, hardware: dict) -> list[str]:
    """把"由枚举归并或算术推导得到、原文未直述"的字段单列出来。

    校对者的首要任务是核对这类字段，而不是通读所有 note。本函数通过扫描
    字段 note 中的推断措辞来定位它们，因此不依赖抽取方的自觉标注。
    """

    hints: list[str] = []

    def scan(label: str, note: object) -> None:
        text = str(note or "")
        markers = [m for m in INFERENCE_MARKERS if m in text]
        if markers:
            hints.append(f"{label} 为推断值（依据：{'/'.join(markers)}），原文未直述，入库前须核对")

    belts = hardware.get("seatbelts") or {}
    for row, label in (("front", "前排"), ("rear", "后排")):
        scan(f"seatbelts.{row}.type（{label}安全带）", (belts.get(row) or {}).get("note"))

    scan("airbags", (hardware.get("airbags") or {}).get("note"))
    scan("bodyStructure", (hardware.get("bodyStructure") or {}).get("note"))
    scan("price", (car.get("price") or {}).get("note"))

    return hints


def write_drafts(
    cars: list[dict],
    document: SourceDocument,
    *,
    extractor: str,
    out_dir: Path | None = None,
) -> list[DraftResult]:
    """把一款或多款车写成草稿文件。"""

    target_dir = out_dir or DRAFTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    results: list[DraftResult] = []
    ids = [normalise_id(_coerce_str(car.get("id")), document) for car in cars]
    conflicts = check_id_conflicts(ids)

    for index, car_raw in enumerate(cars):
        car = normalise_car(car_raw, document)
        metadata = build_metadata(document)
        metadata["extractor"] = extractor

        payload = {
            "draftVersion": "1.0.0",
            "metadata": metadata,
            "car": car,
            "review": {
                "issues": [],
                "sourceTextLength": document.char_count,
                "skippedFields": [],
            },
        }
        payload["review"]["issues"] = lint_draft(payload)

        # 命名规范：<车型名>_<来源ID>.json（同一来源抽出多款车时追加序号防覆盖）
        model_label = safe_filename(
            _coerce_str(car.get("model")) or document.title, fallback="未命名车型"
        )
        filename = f"{model_label}_{document.source_id}.json"
        if len(cars) > 1:
            filename = f"{model_label}_{document.source_id}_{index + 1}.json"

        path = target_dir / filename
        assert_writable(path)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        log.info("草稿已写入：%s", path)

        issue_list = list(payload["review"]["issues"])
        if car.get("id") in conflicts:
            issue_list.append(conflicts[car["id"]])

        results.append(
            DraftResult(path=path, payload=payload, issues=issue_list, conflicts=conflicts)
        )

    return results
