"""从 `src/types/car.ts` 读取领域枚举，生成受约束的草稿骨架。

不解析 TypeScript 语法树，只抽取本项目实际用到的字符串字面量联合类型，
避免 type 文件演进时手抄枚举产生漂移。
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path

from .config import CAR_TYPES_TS, CARS_JSON

log = logging.getLogger(__name__)

#: 每个 type 名 -> 该 type 在 car.ts 中的联合取值
_TYPE_BLOCK_RE = re.compile(
    r"export\s+type\s+(?P<name>\w+)\s*=\s*(?P<body>.*?);",
    re.DOTALL,
)
_STRING_LITERAL_RE = re.compile(r"'([^']*)'")

#: 未出现在 type 别名里、需要单独提供的枚举（来自接口常量）
FALLBACK_ENUMS: dict[str, list[str]] = {
    "DataSourceType": ["official-tested", "trim-inferred", "community-untested"],
    "VerificationStatus": ["community-verified", "unverified"],
    "VerificationSource": ["community-submission", "maintainer-verified", "script-sync"],
}


@lru_cache(maxsize=1)
def load_enums() -> dict[str, list[str]]:
    """读取 car.ts，返回 {type 名: [取值...]}。"""

    enums: dict[str, list[str]] = dict(FALLBACK_ENUMS)
    path = Path(CAR_TYPES_TS)

    if not path.exists():
        log.warning("未找到 %s，使用内置枚举兜底", path)
        return enums

    source = path.read_text(encoding="utf-8")
    for match in _TYPE_BLOCK_RE.finditer(source):
        name = match.group("name")
        body = match.group("body")
        values = _STRING_LITERAL_RE.findall(body)
        if values:
            enums[name] = values

    return enums


def enum(name: str) -> list[str]:
    """取某个枚举的合法取值列表。"""

    values = load_enums().get(name)
    if not values:
        raise KeyError(f"car.ts 中不存在枚举 {name}")
    return values


def enum_or_default(name: str, default: list[str]) -> list[str]:
    return load_enums().get(name) or default


def grade_values() -> list[str]:
    return enum_or_default("SafetyGrade", ["G+", "G", "A", "M", "P", "N/A"])


def seatbelt_types() -> list[str]:
    return enum_or_default(
        "SeatbeltRestraintType",
        ["火药双预紧限力", "电机预紧限力", "火药预紧限力", "仅限力式", "普通锁止式", "待核实"],
    )


def agencies() -> list[str]:
    return enum_or_default("TestAgency", ["C-IASI", "C-NCAP", "IIHS", "Euro-NCAP"])


def energy_types() -> list[str]:
    return enum_or_default("EnergyType", ["ice", "hybrid", "ev"])


def body_types() -> list[str]:
    return enum_or_default("BodyType", ["sedan", "suv", "mpv"])


def consensus_levels() -> list[str]:
    return enum_or_default(
        "ConsensusLevel",
        ["benchmark", "reliable", "caution-low-trim", "warning", "pending-review"],
    )


def safety_tag_ids() -> list[str]:
    return enum_or_default(
        "SafetyTagId",
        [
            "ciasi-core-all-g",
            "ciasi-all-g-plus",
            "safety-parity",
            "rear-pretensioner",
            "high-strength-steel-80",
            "standard-curtain-airbag",
            "standard-center-airbag",
            "standard-aeb",
        ],
    )


def reference_link_types() -> list[str]:
    return enum_or_default(
        "ReferenceLinkType",
        ["ciasi", "cncap", "iihs", "euroncap", "teardown", "official-spec", "other"],
    )


@lru_cache(maxsize=1)
def existing_car_ids() -> frozenset[str]:
    """读取生产库现有车型 id，用于提示 ID 冲突（只读，绝不改动）。"""

    import json

    try:
        payload = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()

    cars = payload.get("cars")
    if not isinstance(cars, list):
        return frozenset()
    return frozenset(str(car.get("id")) for car in cars if isinstance(car, dict) and car.get("id"))


def empty_draft_skeleton() -> dict:
    """生成"全空"草稿骨架。

    缺失即 null 是本工具的核心约束：模型只能填空原文提到的内容，
    任何字段没有被原文明确支持，就必须保持 null / [] / 待核实。
    """

    return {
        "id": None,
        "brand": None,
        "model": None,
        "code": None,
        "imageUrl": None,
        "energyType": None,
        "bodyType": None,
        "silhouette": None,
        "dataSourceType": "community-untested",
        "dataSourceNote": None,
        "verificationStatus": "unverified",
        "verificationSource": "script-sync",
        "syncedAt": None,
        "verifiedAt": None,
        "price": {
            "msrpMin": None,
            "msrpMax": None,
            "referenceOtdMin": None,
            "referenceOtdMax": None,
            "note": None,
        },
        "safetyTags": [],
        "keywords": [],
        "crashTests": [],
        "hardware": {
            "airbags": {
                "baseCount": None,
                "testedCount": None,
                "curtainStandard": None,
                "knee": None,
                "center": None,
                "rearSide": None,
                "note": None,
            },
            "seatbelts": {
                "front": {"type": "待核实", "dlt": "unknown", "note": None},
                "rear": {"type": "待核实", "dlt": "unknown", "note": None},
            },
            "bodyStructure": {
                "highStrengthSteelRatio": None,
                "hotFormedSteelRatio": None,
                "frontBumperMaterial": None,
                "rearBumperMaterial": None,
            },
            "activeSafety": {
                "aebStandard": None,
                "l2Standard": None,
                "blindSpotWarning": None,
            },
            "batterySafety": None,
        },
        "groupAdvice": {
            "oneLiner": None,
            "consensusLevel": "pending-review",
            "recommendedTrim": None,
            "highlights": [],
            "pitfalls": [],
        },
        "referenceLinks": [],
        "evidenceImages": [],
        "contributors": [],
    }


def schema_reference() -> dict:
    """输出给清洗阶段的 schema 说明（枚举 + 骨架 + 约束）。"""

    return {
        "skeleton": empty_draft_skeleton(),
        "enums": {
            "energyType": energy_types(),
            "bodyType": body_types(),
            "SafetyGrade": grade_values(),
            "seatbeltRestraintType": seatbelt_types(),
            "dlt": ["yes", "no", "unknown"],
            "testAgency": agencies(),
            "consensusLevel": consensus_levels(),
            "safetyTags": safety_tag_ids(),
            "referenceLinkType": reference_link_types(),
            "dataSourceType": enum_or_default(
                "DataSourceType", ["official-tested", "trim-inferred", "community-untested"]
            ),
            "verificationStatus": enum_or_default(
                "VerificationStatus", ["community-verified", "unverified"]
            ),
        },
        "rules": [
            "原文未提到的字段一律 null / [] / 待核实，严禁推测补全。",
            "crashTests 只在原文明确给出机构+成绩时填写，否则保持 []。",
            "credits/price 等无法从正文确认的字段保持 null。",
        ],
    }
