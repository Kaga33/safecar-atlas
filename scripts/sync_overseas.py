# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx",
#     "beautifulsoup4",
# ]
# ///

from __future__ import annotations

import argparse
import copy
import datetime
import json
import random
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from candidate_output import Candidates, add_options

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
BLACKLIST_JSON = ROOT / "scripts" / "discontinued_blacklist.json"


def load_blacklist_ids() -> set[str]:
    if not BLACKLIST_JSON.exists():
        return set()
    raw = json.loads(BLACKLIST_JSON.read_text(encoding="utf-8"))
    return set(raw.get("carIds", []))

EN_LIST_API = "https://www.euroncap.com/api/CarListRoute"
IIHS_BASE = "https://www.iihs.org"

BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

RETRYABLE_STATUS_CODES = {403, 429, 500, 502, 503, 504}
AGENCY_PRIORITY = {"C-IASI": 1, "C-NCAP": 2, "IIHS": 3, "Euro-NCAP": 4}

# 已有国内在售车型 <-> Euro-NCAP (2023-2026) 官方 ID 映射
EURONCAP_CAR_MAP: dict[str, str] = {
    "geely-galaxy-e5-2024": "1136",
    "byd-song-plus-dmi-2024": "1046",
    "byd-seagull-2024": "1209",
    "tesla-model-y-2024": "1181",
    "xpeng-x9-2024": "1231",
    "bmw-x5-2022": "1268",
    "nissan-qashqai-2023": "1212",
    "toyota-ch-r-2021": "1206",
    "citroen-c5-aircross-2021": "1195",
    "exeed-sterra-et-2024": "1194",
    "exeed-sterra-es-2024": "1193",
    "audi-q4-e-tron-2023": "1182",
    "im-ls6-2024": "1154",
    "im-l6-2024": "1153",
    "firefly-firefly-2024": "1151",
    "mazda-ez-6-2024": "1137",
    "bmw-x3-2025": "1126",
    "zeekr-7x-2025": "1123",
    "byd-sealion-07-2024": "1117",
    "vw-id-4-x-2021": "1116",
    "vw-tayron-l-2025": "1113",
    "tesla-model-3-2024": "1110",
    "vw-id-3-2022": "1101",
    "deepal-s7-2023": "1079",
    "leapmotor-c10-2024": "1070",
    "mercedes-e-class-2025": "1064",
    "audi-q6l-e-tron-2025": "1056",
    "honda-cr-v-2023": "1050",
    "zeekr-001-2024": "1037",
    "vw-tiguan-l-pro-2024": "1033",
    "vw-passat-2024": "1021",
    "vw-magotan-2024": "1021",
    "xpeng-g9-2023": "1048",
    "byd-seal-2023": "1044",
    "bmw-i5-2024": "1032",
    "smart-hash-3-2023": "1029",
    "vw-id-7-vizzion-2023": "1025",
    "nio-et5-2022": "1024",
}

# 已有国内在售车型 <-> IIHS (2023-2026) 官方详情路径映射
IIHS_CAR_MAP: dict[str, str] = {
    "toyota-camry-2024": "/ratings/vehicle/toyota/camry-4-door-sedan/2026",
    "tesla-model-y-2024": "/ratings/vehicle/tesla/model-y-4-door-suv/2025",
    "volvo-xc60-2024": "/ratings/vehicle/volvo/xc60-4-door-suv/2024",
    "bmw-3-series-2024": "/ratings/vehicle/bmw/3-series-4-door-sedan/2025",
    "honda-civic-2023": "/ratings/vehicle/honda/civic-4-door-sedan/2025",
    "honda-accord-2023": "/ratings/vehicle/honda/accord-4-door-sedan/2026",
    "honda-cr-v-2023": "/ratings/vehicle/honda/cr-v-4-door-suv/2025",
    "hyundai-elantra-2022": "/ratings/vehicle/hyundai/elantra-4-door-sedan/2026",
    "nissan-sylphy-2024": "/ratings/vehicle/nissan/sentra-4-door-sedan/2026",
    "audi-a5l-2026": "/ratings/vehicle/audi/a5-4-door-sedan/2026",
    "mercedes-c-class-2023": "/ratings/vehicle/mercedes-benz/c-class-4-door-sedan/2026",
    "mercedes-e-class-2025": "/ratings/vehicle/mercedes-benz/e-class-4-door-sedan/2025",
    "bmw-x1-2023": "/ratings/vehicle/bmw/x1-4-door-suv/2026",
    "kia-sportage-2023": "/ratings/vehicle/kia/sportage-4-door-suv/2026",
    "mazda-cx-30-2021": "/ratings/vehicle/mazda/cx-30-4-door-suv/2026",
    "mazda-cx-50-2023": "/ratings/vehicle/mazda/cx-50-4-door-suv/2026",
    "ford-mach-e-2022": "/ratings/vehicle/ford/mustang-mach-e-4-door-suv/2026",
    "tesla-model-3-2024": "/ratings/vehicle/tesla/model-3-4-door-sedan/2025",
    "nissan-x-trail-2021": "/ratings/vehicle/nissan/rogue-4-door-suv/2026",
    "toyota-corolla-cross-2024": "/ratings/vehicle/toyota/corolla-cross-4-door-suv/2025",
    "nissan-pathfinder-2024": "/ratings/vehicle/nissan/pathfinder-4-door-suv/2025",
    "audi-q6l-e-tron-2025": "/ratings/vehicle/audi/q6-e-tron-4-door-suv/2025",
    "bmw-x3-2025": "/ratings/vehicle/bmw/x3-4-door-suv/2025",
    "bmw-x5-2022": "/ratings/vehicle/bmw/x5-4-door-suv/2025",
    "lincoln-nautilus-2024": "/ratings/vehicle/lincoln/nautilus-4-door-suv/2025",
    "bmw-i5-2024": "/ratings/vehicle/bmw/5-series-4-door-sedan/2025",
    "nissan-ariya-2023": "/ratings/vehicle/nissan/ariya-4-door-suv/2023",
    "vw-id-4-x-2021": "/ratings/vehicle/volkswagen/id.4-4-door-suv/2023",
    "acura-rdx-2021": "/ratings/vehicle/acura/rdx-4-door-suv/2023",
    "audi-q4-e-tron-2023": "/ratings/vehicle/audi/q4-e-tron-4-door-suv/2023",
    "toyota-sienna-2023": "/ratings/vehicle/toyota/sienna-minivan/2023",
    "toyota-venza-2022": "/ratings/vehicle/toyota/venza-4-door-suv/2023",
}

SPECIAL_DOMESTIC_DIFF_NOTES: dict[str, str] = {
    "byd-seagull-2024": (
        "欧规 BYD DOLPHIN SURF（对应国内海鸥）标配 6 气囊（含前排座椅侧气囊）及全套 ADAS 主动安全；"
        "国内海鸥荣耀版仅配 4 气囊（缺前排胸腹侧气囊）且中低配无 AEB，严禁将欧规五星成绩直接套用于国内低配版。"
    ),
    "bmw-3-series-2024": (
        "美规为标准轴距（G20），国产主力为长轴距（G28，轴距加长 110mm）且车身结构与后排配置有所差异，"
        "购车前请留意国产版安全配置表（全系 6 气囊，部分 ADAS 需选装）。"
    ),
    "volvo-xc60-2024": (
        "国产大庆版与美规维持 2865mm 同源标准轴距（未加长），34% 热成型硼钢骨架、7 气囊（含膝部）及前铝后铝防撞梁用料同源；"
        "差异仅在国产取消部分海外选装后排集成儿童增高垫。"
    ),
    "audi-a5l-2026": (
        "美规为标准轴距全新 A5（Sedan），国产一汽奥迪 A5L 进行了轴距与后排车身加长，"
        "选购时请核对国产版气囊数量、后排预紧安全带及 ADAS 标配范围差异。"
    ),
    "audi-q6l-e-tron-2025": (
        "美规/欧规为标准轴距 Q6 e-tron，国产奥迪 Q6L e-tron 轴距加长并更换部分本土智驾与三电配置，"
        "选购前请核对国产版白车身与气囊差异。"
    ),
    "bmw-x5-2022": (
        "欧规/美规为标准轴距 X5，国产华晨宝马 X5（G18）轴距加长 130mm，车身结构与后排侧碰条件存在差异，请以国产配置表为准。"
    ),
    "mercedes-e-class-2025": (
        "欧规/美规为标准轴距 E-Class（W214），国产北京奔驰 E 级为长轴距版（V214，加长 133mm），"
        "且海外标配与国产低配在气囊及主动安全选装包上可能存在差异。"
    ),
    "mercedes-c-class-2023": (
        "美规为标准轴距 C-Class（W206），国产北京奔驰 C 级为长轴距版（V206），"
        "且国产与海外版在主动安全标配项及气囊配置上存在差异。"
    ),
    "vw-tiguan-l-pro-2024": (
        "欧规为新一代 Tiguan（标准轴距），国产大众途观 L Pro 为加长轴距版本，"
        "请核对国产版中低配气囊数（如膝部/中置气囊）与 ADAS 标配差异。"
    ),
    "vw-magotan-2024": (
        "欧规 Passat B9 仅提供旅行版（Variant），国产一汽-大众迈腾（B9）为三厢加长版，"
        "请留意车身形态、轴距与气囊配置差异。"
    ),
    "vw-passat-2024": (
        "欧规 Passat B9 为旅行版（Variant），国产上汽大众帕萨特 Pro 为三厢加长版，"
        "请对照国内实测与配置表核对安全细节。"
    ),
    "nissan-sylphy-2024": (
        "美规 Sentra 与国内 14 代轩逸同平台，但美规全系标配更完整的安全气囊与 AEB 主动刹车，"
        "国内轩逸经典款与 14 代低配存在明显气囊及主动安全减配，不可直接照搬美规成绩。"
    ),
}


def request_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: float = 20.0,
    max_retries: int = 3,
) -> httpx.Response:
    base_delay = 1.2
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            resp = client.get(url, params=params, timeout=timeout)
            if resp.status_code in RETRYABLE_STATUS_CODES:
                if attempt < max_retries:
                    wait_s = base_delay * (2**attempt) + random.uniform(0.2, 0.8)
                    print(
                        f"  [重试] HTTP {resp.status_code} ({url}), {wait_s:.1f}s 后重试 ({attempt + 1}/{max_retries})"
                    )
                    time.sleep(wait_s)
                    continue
                resp.raise_for_status()
            return resp
        except (
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.RemoteProtocolError,
        ) as exc:
            last_exc = exc
            if attempt < max_retries:
                wait_s = base_delay * (2**attempt) + random.uniform(0.2, 0.8)
                print(
                    f"  [重试] {type(exc).__name__} ({url}), {wait_s:.1f}s 后重试 ({attempt + 1}/{max_retries})"
                )
                time.sleep(wait_s)
                continue
            raise
    assert last_exc is not None
    raise last_exc


def clean_text(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val).replace("\xa0", " ")).strip()


def sort_crash_tests(tests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        tests,
        key=lambda t: (AGENCY_PRIORITY.get(t.get("agency", ""), 99), -int(t.get("testYear") or 0)),
    )


def build_euroncap_url(item: dict[str, Any]) -> str:
    mk = quote_plus((item.get("make") or {}).get("name", "").lower())
    md = quote_plus((item.get("model") or {}).get("name", "").lower())
    return f"https://www.euroncap.com/assessments/{mk}/{md}/{item['id']}/"


def fetch_euroncap_index(client: httpx.Client) -> dict[str, dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    offset = 0
    seen = set()
    while True:
        resp = request_with_retry(
            client,
            EN_LIST_API,
            params={
                "path": "/assessments",
                "assessmentType.code": "CAR_SAFETY",
                "limit": 100,
                "offset": offset,
            },
        )
        if resp.status_code != 200:
            raise ValueError(f"Euro-NCAP HTTP {resp.status_code}")
        data = resp.json()
        if (not isinstance(data, dict) or not isinstance(data.get("items"), list)
                or not isinstance(data.get("meta"), dict)
                or not re.fullmatch("[0-9]+", str(data["meta"].get("totalCount")))):
            raise ValueError("Euro-NCAP 业务响应或分页信息异常")
        items = data["items"]
        total = int(data["meta"]["totalCount"])
        if offset == 0:
            expected = total
        if total != expected or offset + len(items) > total or (not items and offset < total):
            raise ValueError("Euro-NCAP 分页不完整")
        for it in items:
            if not it.get("id") or str(it["id"]) in seen:
                raise ValueError("Euro-NCAP 报告 ID 缺失或重复")
            seen.add(str(it["id"]))
            yr = int(it.get("ratingYear") or it.get("publicationYear") or 0)
            if 2023 <= yr <= 2026:
                by_id[str(it["id"])] = it
        offset += len(items)
        if offset == expected:
            break
    return by_id


def parse_euroncap_record(
    car_id: str,
    item: dict[str, Any],
    verified_url: str,
    existing_diff_note: str | None,
) -> dict[str, Any]:
    yr = int(item.get("ratingYear") or item.get("publicationYear"))
    proto_yr = int((item.get("protocol") or {}).get("protocolYear") or yr)
    make_name = clean_text((item.get("make") or {}).get("name"))
    model_name = clean_text((item.get("model") or {}).get("name"))
    variant = clean_text(
        ((item.get("testedVariant") or {}).get("genericVariantData") or {}).get("variantName")
    )
    tested_trim = f"欧规 {make_name} {model_name}" + (f"（{variant}）" if variant else "")

    raw_stars = (item.get("carSafety") or {}).get("safetyRatingStars")
    if not re.fullmatch("[0-5]", str(raw_stars)):
        raise ValueError("Euro-NCAP 缺少有效星级")
    stars = int(raw_stars)
    pillars = item.get("pillars") or {}

    if "adultOccupant" in pillars:
        occ = round(float(pillars["adultOccupant"]["normalisedScore"]), 1)
        child = round(float(pillars["childOccupant"]["normalisedScore"]), 1)
        vru = round(float(pillars["vulnerableRoadUsers"]["normalisedScore"]), 1)
        sa = round(float(pillars["safetyAssist"]["normalisedScore"]), 1)
        ncap_scores: dict[str, Any] = {
            "stars": stars,
            "occupantRate": occ,
            "childOccupantRate": child,
            "pedestrianRate": vru,
            "activeSafetyRate": sa,
        }
        notes = (
            f"Euro-NCAP {yr} 测（{proto_yr} 规程）获 {stars}★："
            f"成人乘员 {occ}%、儿童乘员 {child}%、行人/VRU {vru}%、安全辅助 {sa}%。"
        )
    else:
        # 2026 四大新维度：crashProtection / postCrashSafety / crashAvoidance / safeDriving
        cp = round(float(pillars["crashProtection"]["normalisedScore"]), 1)
        pcs = round(float(pillars["postCrashSafety"]["normalisedScore"]), 1)
        ca = round(float(pillars["crashAvoidance"]["normalisedScore"]), 1)
        sd = round(float(pillars["safeDriving"]["normalisedScore"]), 1)
        ncap_scores = {
            "stars": stars,
            "occupantRate": cp,
            "pedestrianRate": ca,
            "activeSafetyRate": sd,
        }
        notes = (
            f"Euro-NCAP {yr} 测（2026 新四维规程）获 {stars}★："
            f"碰撞防护 {cp}%、撞后救援 {pcs}%、碰撞预防 {ca}%、安全驾驶 {sd}%。"
        )

    diff_note = (
        existing_diff_note
        or SPECIAL_DOMESTIC_DIFF_NOTES.get(car_id)
        or f"该成绩来自 Euro-NCAP 欧规实测（{make_name} {model_name}），购车前请务必核对国产版在轴距、气囊数量、防撞梁材质与 ADAS 标配范围上的差异。"
    )

    return {
        "agency": "Euro-NCAP",
        "testYear": yr,
        "protocolVersion": f"{proto_yr}版欧规五星规程",
        "testedTrim": tested_trim,
        "domesticDiffNote": diff_note,
        "ncapScores": ncap_scores,
        "details": {"additionalNotes": notes},
        "reportUrl": verified_url,
    }


def map_iihs_grade(raw: str) -> str:
    s = clean_text(raw).upper()
    if s in ("G", "A", "M", "P"):
        return s
    # Handle "G +" (LATCH) or "A M" (headlights varies by trim/option)
    if s == "G +":
        return "G+"
    tokens = s.split()
    if tokens and tokens[0] in ("G", "A", "M", "P"):
        return tokens[0]
    if "SUPERIOR" in s:
        return "G"
    if "ADVANCED" in s:
        return "A"
    if "BASIC" in s:
        return "M"
    return "N/A"


IIHS_GRADE_ORDER = {"G+": 5, "G": 4, "A": 3, "M": 2, "P": 1, "N/A": 0}


def parse_iihs_page(
    car_id: str,
    url: str,
    html_text: str,
    existing_diff_note: str | None,
) -> dict[str, Any]:
    soup = BeautifulSoup(html_text, "html.parser")
    title = clean_text(soup.title.get_text()) if soup.title else ""
    year_m = re.search(r"/(\d{4})$", url) or re.search(r"\b(202\d)\b", title)
    test_year = int(year_m.group(1)) if year_m else 2025
    # IIHS 2027 款车型年份于 2026 发布
    display_year = min(2026, test_year)

    award = "None"
    badge = soup.select_one(".tsp-award, [class*='tsp'], span[style*='tsp']")
    badge_txt = clean_text(badge.get_text()) if badge else ""
    if "Top Safety Pick +" in badge_txt or "Top Safety Pick+" in badge_txt or re.search(r"tspPlus202\d\.svg", html_text):
        award = "TSP+"
    elif "Top Safety Pick" in badge_txt or re.search(r"tsp202\d\.svg", html_text):
        award = "TSP"

    small_overlap = "N/A"
    small_overlap_driver = "N/A"
    small_overlap_pass = "N/A"
    moderate_updated = "N/A"
    moderate_orig = "N/A"
    side_updated = "N/A"
    side_orig = "N/A"
    headlights = "N/A"
    fcp_v2v = "N/A"
    fcp_ped = "N/A"
    latch = "N/A"

    current_section = ""
    for tbl in soup.select("table")[:4]:
        for tr in tbl.select("tr"):
            cells = [clean_text(td.get_text()) for td in tr.find_all(["th", "td"])]
            if not cells:
                continue
            if len(cells) == 1 or (len(cells) >= 2 and not cells[1]):
                current_section = cells[0]
                continue
            label, val = cells[0], cells[1]
            if label == "Evaluation criteria":
                current_section = ""
                continue

            low = label.lower()
            if low == "small overlap front":
                small_overlap = map_iihs_grade(val)
            elif "small overlap front: driver" in low:
                small_overlap_driver = map_iihs_grade(val)
            elif "small overlap front: passenger" in low:
                small_overlap_pass = map_iihs_grade(val)
            elif "moderate overlap front: updated" in low:
                moderate_updated = map_iihs_grade(val)
            elif "moderate overlap front: original" in low:
                moderate_orig = map_iihs_grade(val)
            elif "side: updated" in low:
                side_updated = map_iihs_grade(val)
            elif "side: original" in low:
                side_orig = map_iihs_grade(val)
            elif low.startswith("headlights"):
                headlights = map_iihs_grade(val)
            elif low == "latch ease of use":
                latch = map_iihs_grade(val)
            elif "front crash prevention: vehicle-to-vehicle" in current_section.lower():
                if fcp_v2v == "N/A" or "standard" in low:
                    g = map_iihs_grade(val)
                    if g != "N/A":
                        fcp_v2v = g
            elif "front crash prevention: pedestrian" in current_section.lower():
                if fcp_ped == "N/A" or "standard" in low:
                    g = map_iihs_grade(val)
                    if g != "N/A":
                        fcp_ped = g

    if small_overlap == "N/A":
        candidates = [g for g in (small_overlap_driver, small_overlap_pass) if g != "N/A"]
        if candidates:
            small_overlap = min(candidates, key=lambda g: IIHS_GRADE_ORDER[g])
    moderate_overlap = moderate_updated if moderate_updated != "N/A" else moderate_orig
    side_impact = side_updated if side_updated != "N/A" else side_orig
    crash_prev = fcp_v2v if fcp_v2v != "N/A" else fcp_ped
    if all(g == "N/A" for g in (small_overlap, moderate_overlap, side_impact, crash_prev)):
        raise ValueError("IIHS 详情没有有效核心评级")

    note_parts = [f"IIHS {test_year} 款美规实测（{award}）"]
    if small_overlap != "N/A":
        note_parts.append(f"小偏置 {small_overlap}")
    if moderate_overlap != "N/A":
        note_parts.append(f"中度偏置 {moderate_overlap}")
    if side_impact != "N/A":
        note_parts.append(f"侧碰 {side_impact}")
    if fcp_v2v != "N/A":
        note_parts.append(f"车对车防撞 {fcp_v2v}")
    if fcp_ped != "N/A":
        note_parts.append(f"行人防撞 {fcp_ped}")
    if headlights != "N/A":
        note_parts.append(f"前照灯 {headlights}")
    if latch != "N/A":
        note_parts.append(f"儿童座椅接口 {latch}")

    iihs_summary: dict[str, Any] = {
        "award": award,
        "smallOverlapFront": small_overlap,
        "moderateOverlapFront": moderate_overlap,
        "sideImpact": side_impact,
        "crashPrevention": crash_prev,
    }
    if headlights != "N/A":
        iihs_summary["headlights"] = headlights

    diff_note = (
        existing_diff_note
        or SPECIAL_DOMESTIC_DIFF_NOTES.get(car_id)
        or f"该成绩来自 IIHS 美规实测（{title}），购车前请务必核对国产版在轴距、气囊数量、防撞梁材质及主动安全标配上的差异。"
    )

    return {
        "agency": "IIHS",
        "testYear": display_year,
        "protocolVersion": f"{award} · 更新侧碰与防撞标准" if award != "None" else "IIHS 新版测试规程",
        "testedTrim": f"美规 {title}" if title else "美规在售版本",
        "domesticDiffNote": diff_note,
        "iihsSummary": iihs_summary,
        "details": {"additionalNotes": "；".join(note_parts) + "。"},
        "reportUrl": url,
    }


def validate_catalog(cars: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()
    for c in cars:
        cid = c.get("id", "<missing>")
        if cid in seen_ids:
            errors.append(f"Duplicate id: {cid}")
        seen_ids.add(cid)
        for t in c.get("crashTests", []):
            ag = t.get("agency")
            rurl = str(t.get("reportUrl") or "")
            if ag in ("IIHS", "Euro-NCAP"):
                yr = int(t.get("testYear") or 0)
                if not (2023 <= yr <= 2026):
                    errors.append(f"{cid}: overseas {ag} year out of 2023-2026: {yr}")
                if not t.get("domesticDiffNote"):
                    errors.append(f"{cid}: missing domesticDiffNote on {ag}")
                if ag == "IIHS" and not re.match(r"^https://www\.iihs\.org/ratings/vehicle/", rurl):
                    errors.append(f"{cid}: non-exact IIHS reportUrl {rurl}")
                if ag == "Euro-NCAP" and not re.match(r"^https://www\.euroncap\.com/assessments/", rurl):
                    errors.append(f"{cid}: non-exact Euro-NCAP reportUrl {rurl}")
        for lk in c.get("referenceLinks", []):
            if lk.get("type") == "iihs" and not re.match(r"^https://www\.iihs\.org/ratings/vehicle/", lk.get("url", "")):
                errors.append(f"{cid}: non-exact IIHS ref {lk.get('url')}")
            if lk.get("type") == "euroncap" and not re.match(r"^https://www\.euroncap\.com/assessments/", lk.get("url", "")):
                errors.append(f"{cid}: non-exact Euro-NCAP ref {lk.get('url')}")
    return errors


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="采集 Euro-NCAP / IIHS 2023–2026 官方成绩并合并至国内在售车型")
    parser.add_argument("--agencies", default="euroncap,iihs", help="要采集的机构列表（默认 euroncap,iihs）")
    parser.add_argument("--delay-min", type=float, default=0.3, help="请求最小间隔（秒）")
    parser.add_argument("--delay-max", type=float, default=0.7, help="请求最大间隔（秒）")
    add_options(parser)
    args = parser.parse_args()
    args.agencies = {a.strip().lower() for a in args.agencies.split(",")}
    if not args.agencies <= {"euroncap", "iihs"}:
        parser.error("仅支持 euroncap 和 iihs")
    return args


def main() -> None:
    args = parse_args()
    output = Candidates(args.candidate_dir)
    if not CARS_JSON.exists():
        print(f"找不到 {CARS_JSON}")
        sys.exit(1)

    agencies = args.agencies
    catalog = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    original = copy.deepcopy(catalog)
    cars: list[dict[str, Any]] = catalog["cars"]
    black_ids = load_blacklist_ids()
    by_id = {c["id"]: c for c in cars if c["id"] not in black_ids}
    today_iso = datetime.date.today().isoformat()

    en_updated: list[str] = []
    iihs_updated: list[str] = []
    en_cleaned: list[str] = []
    failed: list[str] = []

    with httpx.Client(headers=BASE_HEADERS, follow_redirects=True) as client:
        if "euroncap" in agencies:
            print("[1/3] 正在拉取 Euro-NCAP 2023–2026 全量官方列表...")
            en_index = fetch_euroncap_index(client)
            if not en_index:
                raise SystemExit("Euro-NCAP 指定年份内结果为空，未生成候选。")
            print(f"  已索引 {len(en_index)} 条 2023–2026 Euro-NCAP 实测记录。")

            # 清理不在 2023-2026 映射内的过期/404 Euro-NCAP 占位记录（如 Volvo XC60 2017 版）
            if not args.limit:
                for cid, car in by_id.items():
                    if cid not in EURONCAP_CAR_MAP and any(
                        t.get("agency") == "Euro-NCAP" for t in car.get("crashTests", [])
                    ):
                        car["crashTests"] = [
                            t for t in car["crashTests"] if t.get("agency") != "Euro-NCAP"
                        ]
                        car["referenceLinks"] = [
                            lk for lk in car.get("referenceLinks", []) if lk.get("type") != "euroncap"
                        ]
                        en_cleaned.append(f"{cid} ({car['model']})")

            items_to_sync = [
                (cid, en_id) for cid, en_id in EURONCAP_CAR_MAP.items() if cid in by_id
            ]
            if args.limit is not None:
                items_to_sync = items_to_sync[: args.limit]

            for idx, (cid, en_id) in enumerate(items_to_sync):
                car = by_id[cid]
                item = en_index.get(en_id)
                if not item:
                    failed.append(f"Euro-NCAP {cid}: id={en_id} not found in 2023-2026 index")
                    continue

                raw_url = build_euroncap_url(item)
                try:
                    resp = request_with_retry(client, raw_url)
                    if resp.status_code != 200:
                        failed.append(f"Euro-NCAP {cid}: HTTP {resp.status_code} at {raw_url}")
                        continue
                    final_url = str(resp.url)
                except Exception as exc:
                    failed.append(f"Euro-NCAP {cid}: {exc}")
                    continue

                existing_diff = next(
                    (
                        t.get("domesticDiffNote")
                        for t in car.get("crashTests", [])
                        if t.get("agency") == "Euro-NCAP" and t.get("domesticDiffNote")
                    ),
                    None,
                )
                # 对已知勘误/重设车系使用最新 SPECIAL_DOMESTIC_DIFF_NOTES
                if cid in SPECIAL_DOMESTIC_DIFF_NOTES:
                    existing_diff = SPECIAL_DOMESTIC_DIFF_NOTES[cid]

                try:
                    rec = parse_euroncap_record(cid, item, final_url, existing_diff)
                except (ValueError, TypeError, KeyError) as exc:
                    failed.append(f"Euro-NCAP {cid}: 解析失败 {exc}")
                    continue
                car["crashTests"] = sort_crash_tests(
                    [t for t in car.get("crashTests", []) if t.get("agency") != "Euro-NCAP"] + [rec]
                )
                other_links = [lk for lk in car.get("referenceLinks", []) if lk.get("type") != "euroncap"]
                new_link = {
                    "label": f"Euro-NCAP {rec['testYear']} 官方测评报告",
                    "url": final_url,
                    "type": "euroncap",
                }
                # 插入在 official-spec / other 之前
                spec_idx = next(
                    (i for i, lk in enumerate(other_links) if lk.get("type") in ("official-spec", "teardown", "other")),
                    len(other_links),
                )
                other_links.insert(spec_idx, new_link)
                car["referenceLinks"] = other_links

                if car.get("verificationStatus") != "community-verified":
                    if car.get("dataSourceType") == "community-untested":
                        car["dataSourceType"] = "trim-inferred"
                        car["dataSourceNote"] = (
                            "国内暂缺最新官方碰撞实测，当前引入同系欧规 Euro-NCAP 报告作参考；购车前请务必核对国内高低配安全配置差异。"
                        )
                car["syncedAt"] = today_iso
                ns = rec["ncapScores"]
                en_updated.append(
                    f"{cid} ({car['model']}): {rec['testYear']} {ns['stars']}★ ({ns['occupantRate']}%/{ns['pedestrianRate']}%/{ns['activeSafetyRate']}%)"
                )
                print(f"  [EN {idx + 1}/{len(items_to_sync)}] {en_updated[-1]}")
                if idx < len(items_to_sync) - 1:
                    time.sleep(random.uniform(args.delay_min, args.delay_max))

        if "iihs" in agencies:
            print("\n[2/3] 正在抓取 IIHS 2023–2026 国内在售车型详情页...")
            iihs_items = [
                (cid, path) for cid, path in IIHS_CAR_MAP.items() if cid in by_id
            ]
            if args.limit is not None:
                iihs_items = iihs_items[: args.limit]

            for idx, (cid, path) in enumerate(iihs_items):
                car = by_id[cid]
                full_url = IIHS_BASE + path
                try:
                    resp = request_with_retry(client, full_url)
                    if resp.status_code != 200:
                        failed.append(f"IIHS {cid}: HTTP {resp.status_code} at {full_url}")
                        continue
                    final_url = str(resp.url)
                except Exception as exc:
                    failed.append(f"IIHS {cid}: {exc}")
                    continue

                existing_diff = next(
                    (
                        t.get("domesticDiffNote")
                        for t in car.get("crashTests", [])
                        if t.get("agency") == "IIHS" and t.get("domesticDiffNote")
                    ),
                    None,
                )
                if cid in SPECIAL_DOMESTIC_DIFF_NOTES:
                    existing_diff = SPECIAL_DOMESTIC_DIFF_NOTES[cid]

                try:
                    rec = parse_iihs_page(cid, final_url, resp.text, existing_diff)
                except (ValueError, TypeError, KeyError) as exc:
                    failed.append(f"IIHS {cid}: 解析失败 {exc}")
                    continue
                car["crashTests"] = sort_crash_tests(
                    [t for t in car.get("crashTests", []) if t.get("agency") != "IIHS"] + [rec]
                )
                other_links = [lk for lk in car.get("referenceLinks", []) if lk.get("type") != "iihs"]
                new_link = {
                    "label": f"IIHS {rec['testYear']} 官方测评详情（{rec['iihsSummary']['award']}）",
                    "url": final_url,
                    "type": "iihs",
                }
                spec_idx = next(
                    (i for i, lk in enumerate(other_links) if lk.get("type") in ("euroncap", "official-spec", "teardown", "other")),
                    len(other_links),
                )
                other_links.insert(spec_idx, new_link)
                car["referenceLinks"] = other_links

                if car.get("verificationStatus") != "community-verified":
                    if car.get("dataSourceType") == "community-untested":
                        car["dataSourceType"] = "official-tested"
                        car.pop("dataSourceNote", None)
                car["syncedAt"] = today_iso
                sm = rec["iihsSummary"]
                iihs_updated.append(
                    f"{cid} ({car['model']}): {rec['testYear']} {sm['award']} ({sm['smallOverlapFront']}/{sm['moderateOverlapFront']}/{sm['sideImpact']}/{sm['crashPrevention']})"
                )
                print(f"  [IIHS {idx + 1}/{len(iihs_items)}] {iihs_updated[-1]}")
                if idx < len(iihs_items) - 1:
                    time.sleep(random.uniform(args.delay_min, args.delay_max))

    print("\n[3/3] 海外机构（Euro-NCAP / IIHS）同步汇总报告：")
    print(f"  - Euro-NCAP 2023–2026 合并更新：{len(en_updated)} 台")
    if en_cleaned:
        print(f"  - 清理过期/404 Euro-NCAP 占位记录：{en_cleaned}")
    print(f"  - IIHS 2023–2026 合并更新：{len(iihs_updated)} 台")
    if failed:
        print(f"  - 抓取失败：{len(failed)} 条")
        for f in failed:
            print("    !", f)

    if (failed or not agencies or not agencies <= {"euroncap", "iihs"}
            or ("euroncap" in agencies and not en_updated)
            or ("iihs" in agencies and not iihs_updated)):
        raise SystemExit("海外机构无有效结果或请求不完整，未生成候选。")
    val_errors = validate_catalog(cars) if not args.limit else []
    if val_errors:
        print("\n[校验失败] 发现数据结构错误：")
        for err in val_errors[:20]:
            print("  !", err)
        sys.exit(1)

    catalog["updatedAt"] = today_iso
    catalog["cars"] = cars
    successes = {}
    if "euroncap" in agencies:
        successes["Euro-NCAP"] = len(en_updated)
    if "iihs" in agencies:
        successes["IIHS"] = len(iihs_updated)
    output.finish(catalog, original, scope={"agencies": list(successes), "yearRange": [2023, 2026],
                  "limit": args.limit, "mappedCarsOnly": True}, successes=successes,
                  failed=len(failed), restricted=agencies != {"euroncap", "iihs"})


if __name__ == "__main__":
    main()
