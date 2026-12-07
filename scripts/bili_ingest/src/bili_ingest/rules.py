"""确定性规则抽取器（零依赖、零 API key 通道）。

只在原文出现明确表述时才填值；匹配不到就是 null。
这个通道的定位是"可重复、可审计的保守基线"，不是替代人工/模型判断。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from .extract import SourceDocument
from .schema import empty_draft_skeleton, existing_car_ids, safety_tag_ids, seatbelt_types

log = logging.getLogger(__name__)

# ---------- 数值/事实匹配模式 ----------

AIRBAG_TOTAL_RE = re.compile(r"(\d{1,2})\s*(?:个|只)?\s*气囊|气囊\s*(?:数量|总数|为|是)?\s*(\d{1,2})\s*个")
CURTAIN_RE = re.compile(r"(?:侧气帘|气帘)[^。；\n]{0,24}?(全系标配|标配|全系|均有|都有)")
CURTAIN_ABSENT_RE = re.compile(r"(?:无|没有|取消|减配)[^。；\n]{0,8}(?:侧气帘|气帘)")
CENTER_AIRBAG_RE = re.compile(r"(?:中央气囊|中央侧气囊|中置气囊|中央远端气囊|远端气囊|前排中央气囊)")
REAR_SIDE_AIRBAG_RE = re.compile(r"(?:后排侧气囊|后排气囊)")
KNEE_AIRBAG_RE = re.compile(r"(?:膝部气囊|膝部安全气囊)")

SEATBELT_PRETENSION_RE = re.compile(
    r"(预紧|预警|预收紧)[^。；\n]{0,12}?(?:安全带|限力)|(?:安全带)[^。；\n]{0,12}?(预紧|预警|预收紧)"
)
SEATBELT_MOTOR_RE = re.compile(r"(电机[式]?[^。；\n]{0,10}(?:预紧|预警)|(?:预紧|预警)[^。；\n]{0,10}电机)")
SEATBELT_LIMIT_RE = re.compile(r"限力")
SEATBELT_DLT_RE = re.compile(r"(DLT|动态锁舌)")
REAR_SEATBELT_RE = re.compile(r"(后排|二排|第[二三]排)[^。；\n]{0,24}?(?:安全带|预紧)")

HIGH_STRENGTH_RE = re.compile(r"高强(?:度)?钢(?:铝)?[^。；\n%]{0,12}?(\d{1,3}(?:\.\d)?)\s*%")
HOT_FORMED_RE = re.compile(r"(?:热成型钢|热冲压钢|热成型高强度钢)[^。；\n%]{0,12}?(\d{1,3}(?:\.\d)?)\s*%")
BUMPER_RE = re.compile(r"(?:前|后)?防撞梁[^。；\n]{0,20}?(铝合金|钢制|冲压|双腔|一体|热成型|塑料)?")

AEB_RE = re.compile(r"(AEB|自动紧急制动|自动刹车)")
AEB_STANDARD_RE = re.compile(r"(?:全系标配|标配|全系)[^。；\n]{0,10}(?:AEB|自动紧急制动)")
L2_RE = re.compile(r"(L2|L2\+|辅助驾驶|智驾)")

BATTERY_LFP_RE = re.compile(r"磷酸铁锂|刀片电池|LFP")
BATTERY_NCM_RE = re.compile(r"三元锂|NCM|NCA")

CRASH_AGENCY_RE = re.compile(r"(C-IASI|中保研|CIASI|C-NCAP|中汽研|中汽中心|Euro-?NCAP|E-?NCAP|IIHS)")
GRADE_TOKEN_RE = re.compile(r"\b(G\+{1,2}|G|A|M|P)\b|全G\+?|优秀\+?|良好")

PRICE_RE = re.compile(r"(\d{2,3}(?:\.\d+)?)\s*万")
EV_KEYS = ("纯电", "电动车", "新能源", "电池", "充电", "续航", "电机", "PHEV", "DM-i", "增程")
HYBRID_KEYS = ("混动", "插混", "插电", "HEV", "PHEV", "DM-i", "增程")

BODY_SUV_KEYS = ("SUV", "suv", "越野")
BODY_MPV_KEYS = ("MPV", "mpv", "商务车")


@dataclass
class Finding:
    """一条抽取到的原文事实，用于回填与溯源。"""

    field: str
    value: object
    evidence: str


def _first_int(*groups: str | None) -> int | None:
    for value in groups:
        if value:
            try:
                return int(value)
            except ValueError:
                continue
    return None


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？；\n])", text)
    return [p.strip() for p in parts if p.strip()]


def _find_sentence(text: str, pattern: re.Pattern[str]) -> str | None:
    for sentence in _sentences(text):
        if pattern.search(sentence):
            return sentence
    return None


def guess_energy(text: str) -> str | None:
    if any(key in text for key in EV_KEYS):
        if any(key in text for key in HYBRID_KEYS):
            return "hybrid"
        return "ev"
    if any(key in text for key in HYBRID_KEYS):
        return "hybrid"
    if any(key in text for key in ("燃油", "汽油", "发动机")):
        return "ice"
    return None


def guess_body(text: str) -> str | None:
    if any(key in text for key in BODY_MPV_KEYS):
        return "mpv"
    if any(key in text for key in BODY_SUV_KEYS) or "六座" in text or "七座" in text:
        return "suv"
    if "轿车" in text or "三厢" in text:
        return "sedan"
    return None


def extract_seatbelt(text: str, row: str) -> dict:
    """按前排/后排抽取安全带规格。"""

    scope = "front" if row == "front" else "rear"
    if scope == "rear":
        evidence = _find_sentence(text, REAR_SEATBELT_RE)
        scoped = evidence or ""
    else:
        evidence = _find_sentence(text, SEATBELT_PRETENSION_RE)
        scoped = evidence or text

    allowed = seatbelt_types()
    note_bits: list[str] = []
    result = {"type": "待核实", "dlt": "unknown", "note": None}

    if scope == "rear" and not evidence:
        result["note"] = "原文未单独说明后排安全带规格"
        return result

    has_pretension = bool(SEATBELT_PRETENSION_RE.search(scoped))
    has_limit = bool(SEATBELT_LIMIT_RE.search(scoped))
    has_motor = bool(SEATBELT_MOTOR_RE.search(scoped))

    if has_motor and has_limit:
        candidate = "电机预紧限力"
    elif has_pretension and has_limit:
        candidate = "火药预紧限力"
    elif has_pretension:
        # 只说"预紧/预警"没说限力：不硬套枚举，留待核实
        candidate = "待核实"
        note_bits.append("原文仅提及预紧/预警，未明确限力类型")
    elif has_limit:
        candidate = "仅限力式"
    else:
        candidate = "待核实"

    if candidate in allowed:
        result["type"] = candidate

    if SEATBELT_DLT_RE.search(text):
        result["dlt"] = "yes"

    if evidence:
        note_bits.append(f"原文：{evidence}")

    result["note"] = "；".join(note_bits) if note_bits else None
    return result


def extract_airbags(text: str) -> dict:
    spec = empty_draft_skeleton()["hardware"]["airbags"]
    spec["note"] = None

    match = AIRBAG_TOTAL_RE.search(text)
    count = _first_int(match.group(1) if match else None, match.group(2) if match else None)
    if count:
        spec["baseCount"] = count
        spec["testedCount"] = count

    if CURTAIN_RE.search(text) and not CURTAIN_ABSENT_RE.search(text):
        spec["curtainStandard"] = True
    elif CURTAIN_ABSENT_RE.search(text):
        spec["curtainStandard"] = False

    if CENTER_AIRBAG_RE.search(text):
        spec["center"] = True
    if REAR_SIDE_AIRBAG_RE.search(text):
        spec["rearSide"] = True
    if KNEE_AIRBAG_RE.search(text):
        spec["knee"] = True

    notes = []
    if count:
        sentence = _find_sentence(text, AIRBAG_TOTAL_RE)
        if sentence:
            notes.append(f"原文：{sentence}")
    if spec["center"] or spec["rearSide"]:
        extras = []
        if spec["rearSide"]:
            extras.append("后排侧气囊")
        if spec["center"]:
            extras.append("中央气囊")
        notes.append("原文额外提到 " + "、".join(extras))
    spec["note"] = "；".join(notes) if notes else None
    return spec


def extract_body_structure(text: str) -> dict:
    spec = empty_draft_skeleton()["hardware"]["bodyStructure"]

    hs = HIGH_STRENGTH_RE.search(text)
    if hs:
        try:
            spec["highStrengthSteelRatio"] = float(hs.group(1))
        except ValueError:
            pass

    hf = HOT_FORMED_RE.search(text)
    if hf:
        try:
            spec["hotFormedSteelRatio"] = float(hf.group(1))
        except ValueError:
            pass

    bumper_sentence = _find_sentence(text, BUMPER_RE)
    if bumper_sentence:
        spec["frontBumperMaterial"] = bumper_sentence

    return spec


def extract_active_safety(text: str) -> dict:
    spec = empty_draft_skeleton()["hardware"]["activeSafety"]
    if AEB_STANDARD_RE.search(text):
        spec["aebStandard"] = True
    elif AEB_RE.search(text):
        # 提到 AEB 但没说是否标配，保守留 null
        spec["aebStandard"] = None
    if re.search(r"(?:全系标配|标配)[^。；\n]{0,10}(?:L2|辅助驾驶)", text):
        spec["l2Standard"] = True
    return spec


def extract_battery(text: str) -> dict | None:
    if BATTERY_LFP_RE.search(text):
        chemistry = "磷酸铁锂（LFP）"
    elif BATTERY_NCM_RE.search(text):
        chemistry = "三元锂"
    else:
        return None

    sentence = _find_sentence(text, re.compile(r"(电池|电芯|刀片)[^。；\n]{0,30}"))
    return {
        "chemistry": chemistry,
        "packProtection": (sentence or "原文未说明电池包防护结构").strip(),
        "cellSupplier": None,
        "note": None,
    }


def extract_price(text: str) -> dict:
    price = empty_draft_skeleton()["price"]
    hits = PRICE_RE.findall(text)
    values: list[float] = []
    for hit in hits:
        try:
            value = float(hit)
        except ValueError:
            continue
        if 5 <= value <= 200 and value not in values:
            values.append(value)

    if values:
        price["msrpMin"] = min(values)
        price["msrpMax"] = max(values)
        price["note"] = "规则抽取自正文价格表述，需人工核对指导价口径"

    return price


def extract_crash_tests(text: str) -> list[dict]:
    """只有原文明确"机构 + 成绩"时才产出记录。"""

    records: list[dict] = []
    for sentence in _sentences(text):
        agency_match = CRASH_AGENCY_RE.search(sentence)
        if not agency_match:
            continue
        grade_match = GRADE_TOKEN_RE.search(sentence)
        if not grade_match:
            continue

        raw_agency = agency_match.group(1).replace("-", "").upper()
        if "CIASI" in raw_agency or "中保研" in sentence:
            agency = "C-IASI"
        elif "CNCAP" in raw_agency or "中汽研" in sentence or "中汽中心" in sentence:
            agency = "C-NCAP"
        elif "IIHS" in raw_agency:
            agency = "IIHS"
        else:
            agency = "Euro-NCAP"

        record = {
            "agency": agency,
            "testYear": None,
            "protocolVersion": None,
            "testedTrim": None,
            "details": {"additionalNotes": f"原文表述：{sentence}"},
        }
        records.append(record)

    # 同一机构只保留第一条，避免逐句堆叠噪声
    deduped: list[dict] = []
    seen: set[str] = set()
    for record in records:
        if record["agency"] in seen:
            continue
        seen.add(record["agency"])
        deduped.append(record)
    return deduped


def extract_model_name(title: str) -> str | None:
    """从标题里解析车型名，保持保守：解析不出就返回 None。"""

    cleaned = re.sub(r"[（(][^）)]*[）)]", " ", title)
    cleaned = re.sub(r"(综合评价|安全性解析|五分钟|解析|详解|测评|测试|视频|专栏|对比)", " ", cleaned)
    tokens = re.findall(r"[A-Za-z]+[\s-]?[A-Za-z0-9]*|\d+[A-Za-z]*|[\u4e00-\u9fa5]{2,6}", cleaned)
    tokens = [t.strip() for t in tokens if t.strip()]
    if not tokens:
        return None
    return tokens[0][:24]


def build_rule_cars(doc: SourceDocument) -> list[dict]:
    """对一篇文档跑规则抽取，产出一款车的草稿骨架。"""

    text = doc.text or ""
    if not text.strip():
        return []

    model_guess = extract_model_name(doc.title) or doc.title[:20]
    skeleton = empty_draft_skeleton()

    skeleton["brand"] = None
    skeleton["model"] = model_guess
    skeleton["code"] = None
    skeleton["energyType"] = guess_energy(text)
    skeleton["bodyType"] = guess_body(text)
    skeleton["price"] = extract_price(text)
    skeleton["crashTests"] = extract_crash_tests(text)
    skeleton["hardware"]["airbags"] = extract_airbags(text)
    skeleton["hardware"]["seatbelts"] = {
        "front": extract_seatbelt(text, "front"),
        "rear": extract_seatbelt(text, "rear"),
    }
    skeleton["hardware"]["bodyStructure"] = extract_body_structure(text)
    skeleton["hardware"]["activeSafety"] = extract_active_safety(text)
    skeleton["hardware"]["batterySafety"] = extract_battery(text)

    tags: list[str] = []
    if skeleton["hardware"]["airbags"].get("curtainStandard"):
        tags.append("standard-curtain-airbag")
    if skeleton["hardware"]["airbags"].get("center"):
        tags.append("standard-center-airbag")
    rear_belt = skeleton["hardware"]["seatbelts"]["rear"].get("type", "")
    if "预紧" in str(rear_belt):
        tags.append("rear-pretensioner")
    if skeleton["hardware"]["activeSafety"].get("aebStandard"):
        tags.append("standard-aeb")
    allowed_tags = set(safety_tag_ids())
    skeleton["safetyTags"] = [t for t in tags if t in allowed_tags]

    skeleton["keywords"] = [k for k in {model_guess, doc.author} if k]

    highlights: list[str] = []
    if skeleton["hardware"]["airbags"].get("baseCount"):
        highlights.append(f"原文提到 {skeleton['hardware']['airbags']['baseCount']} 气囊")
    if skeleton["hardware"]["seatbelts"]["front"]["type"] != "待核实":
        highlights.append(f"前排安全带：{skeleton['hardware']['seatbelts']['front']['type']}")

    skeleton["groupAdvice"] = {
        "oneLiner": None,
        "consensusLevel": "pending-review",
        "recommendedTrim": None,
        "highlights": highlights,
        "pitfalls": [],
    }

    skeleton["dataSourceNote"] = f"规则抽取自 B 站内容《{doc.title}》，未经人工核验"
    return [skeleton]


def normalise_id(raw_id: str | None, doc: SourceDocument) -> str:
    """草稿 id：优先用抽取结果，否则回退到来源兜底串。"""

    if raw_id:
        candidate = re.sub(r"[^a-z0-9-]+", "-", str(raw_id).lower()).strip("-")
        if candidate:
            return candidate

    base = f"draft-{doc.source_type}-{doc.source_id}".lower()
    return re.sub(r"[^a-z0-9-]+", "-", base).strip("-")


def check_id_conflicts(ids: list[str]) -> dict[str, str]:
    """与生产库既有 id 比对，返回冲突提示（只读比对）。"""

    existing = existing_car_ids()
    return {cid: "与 src/data/cars.json 现有 id 重复，审核入库前必须改名" for cid in ids if cid in existing}


__all__ = [
    "build_rule_cars",
    "check_id_conflicts",
    "normalise_id",
]
