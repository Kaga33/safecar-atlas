# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx",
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

import httpx

from candidate_output import Candidates, add_options

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
BLACKLIST_JSON = ROOT / "scripts" / "discontinued_blacklist.json"


def load_blacklist() -> tuple[set[str], set[tuple[str, str]], set[str]]:
    if not BLACKLIST_JSON.exists():
        return set(), set(), set()
    raw = json.loads(BLACKLIST_JSON.read_text(encoding="utf-8"))
    ids = set(raw.get("carIds", []))
    models = {(str(p[0]), str(p[1])) for p in raw.get("models", []) if len(p) == 2}
    eval_ids = set(raw.get("cncapEvalIds", []))
    return ids, models, eval_ids

API_BASE = "https://www.c-ncap.org.cn/car-server"
SEARCH_URL = f"{API_BASE}/home/crash/search"
DETAIL_URL_TEMPLATE = f"{API_BASE}/car/evaluateCarData/getById/{{eid}}/cn"
REPORT_URL_TEMPLATE = "https://www.c-ncap.org.cn/evaluation/{eid}"

BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://www.c-ncap.org.cn/cncap",
    "Origin": "https://www.c-ncap.org.cn",
}

RETRYABLE_STATUS_CODES = {403, 429, 500, 502, 503, 504}
AGENCY_PRIORITY = {"C-IASI": 1, "C-NCAP": 2, "IIHS": 3, "Euro-NCAP": 4}

LEVEL_TO_STARS: dict[str, float] = {
    "6": 5.5,
    "5": 5.0,
    "4": 4.0,
    "3": 3.0,
    "2": 2.0,
    "1": 1.0,
}

# 已有车型的官方 C-NCAP evaluationId 显式映射（包含命名差异与别名车）
EVAL_ID_TO_EXISTING_CAR_ID: dict[str, str] = {
    "2127583428906844162": "leapmotor-d19-2026",
    "8b4ed82ccbbbdd27a57b70d73fef6b73": "xiaomi-yu7-2025",
    "638e3f9f6ababeed8afcc51217dd0c22": "li-auto-i6-2025",
    "8795ca2fcbefe8facddb468bfca8ddb6": "aito-m7-2022",
    "d1eb736a0a70b881bfadbe3253d89f93": "shangjie-h5-2025",
    "95010bf1979729fcc9fade015dfc9f1f": "toyota-bz5-2025",
    "e9ac934be397fcc8d7cafeb6f281e9c5": "onvo-l90-2026",
    "cac0ccbc2dcdb16bbaf301eda215f9d7": "firefly-firefly-2024",
    "d792edc47f5ec0a0f510336bfd5b8ad1": "mazda-ez-6-2024",
    "dd1ed8cc231d34f7265e089fd4d5aceb": "xiaomi-su7-2024",
    "04717c8fd3761a7dbdca86d1d98cd4cd": "vw-magotan-2024",
    "a82bcb33efea85dced960eabd5dea3ec": "onvo-l60-2024",
    "809e56babe9edfc126ad0a6ad2f87bef": "li-auto-l6-2024",
    "f5c3d0c569a3ff5ab10a741b4794e8bb": "toyota-camry-2024",
    "fccc676bb2b5fcfd0f3ecbd118fe0fc6": "xpeng-x9-2024",
    "e26111b637da2a17fd343e737ccf45f5": "rox-01-2023",
    "5efb3cfc4f85a2b09b4b38b587ffc5c9": "buick-century-2022",
    "400ae7737cad92a394632d7b5df9d2b4": "bmw-i5-2024",
    "b66f0bf49adeac01d678b7be15bd9ff2": "hyundai-mufasa-2023",
    "652a85aa2c9d95639b17258ca814bbac": "nissan-ariya-2023",
    "5e9e31bfea1b8af7ac266fa7b1dbb7ba": "baic-mofang-2022",
    "ac06e22d2fafbcfdbde29f3dfe58aede": "honda-cr-v-2023",
    "e70ba5aa5f2dae8facf2d8bfde52980a": "li-auto-l9-2026",
    "3b6114cf59888485cffcc9ca6715e380": "roewe-rx5-2022",
    "a4d7cff55fd7ed97796ba4e911507666": "byd-seal-2023",
    "90070f226f4ad67760090e34e6baecdc": "changan-uni-v-2022",
    "4c65a14db7cba02db7719bcff9ad251d": "geely-xingyue-l-2024",
    # 别名车匹配
    "d220c8a768d1fced3d5b6ed50f583aac": "aito-m9-2024",
    "a4738b32611c2f4ddf665c9832e0f240": "aito-m8-2025",
    "1440a0e2b57be507157efac9b6498f9e": "nissan-x-trail-2021",
    "083d349cd5bc3a7ca7cbef6a9bf3a138": "honda-inspire-2023",
}

# 禁止自动名称模糊归并（避免一汽奥迪A5L与上汽奥迪A5L Sportback、P7+与P7、享界S9与S9T、ID.6X与ID.6 CROZZ混并）
DO_NOT_AUTO_MERGE_EVAL_IDS: set[str] = {
    "9fe7595c07eeb03f8b2b53ee409efae2",  # 一汽奥迪 A5L
    "6389acb8cdb4caeec7d4a5fd0ec15984",  # 小鹏 P7+
    "eb58726ab78dcf5aac9aa162f9c4cabe",  # 享界 S9
    "3e83bead3fb59e8679aabbc4fa8a1db8",  # 上汽大众 ID.6X
}

# 规范化映射：carName -> (brand, model, slug, code_prefix, silhouette_opt)
NEW_CAR_META: dict[str, tuple[str, str, str, str, str | None]] = {
    "宝骏华境S": ("宝骏", "华境 S", "baojun-huajing-s", "BJ", None),
    "尚界Z7": ("尚界", "Z7", "shangjie-z7", "SJ", None),
    "日产NX8": ("日产", "NX8", "nissan-nx8", "NS", None),
    "岚图泰山": ("岚图", "泰山", "voyah-taishan", "VY", None),
    "奇瑞风云T11": ("奇瑞风云", "风云 T11", "chery-fulwin-t11", "FY", None),
    "昊铂A800": ("昊铂", "A800", "hyptec-a800", "HT", None),
    "别克至境L7": ("别克", "至境 L7", "buick-zhijing-l7", "BK", None),
    "红旗HS6": ("红旗", "HS6", "hongqi-hs6", "HQ", None),
    "大众与众08": ("大众", "与众 08", "vw-id-unyx-08", "VW", None),
    "智己LS9": ("智己", "LS9", "im-ls9", "IM", None),
    "奥迪A5L": ("奥迪", "A5L", "audi-a5l", "AD", None),
    "奥迪E5": ("奥迪", "E5", "audi-e5", "AD", None),
    "银河M9": ("吉利银河", "银河 M9", "geely-galaxy-m9", "GL", None),
    "阿维塔06": ("阿维塔", "阿维塔 06", "avatr-06", "AV", None),
    "丰田铂智3X": ("丰田", "铂智 3X", "toyota-bz3x", "TY", None),
    "比亚迪唐L": ("比亚迪", "唐 L", "byd-tang-l", "BYD", None),
    "奥迪Q6L e-tron": ("奥迪", "Q6L e-tron", "audi-q6l-e-tron", "AD", None),
    "方程豹豹8": ("方程豹", "豹 8", "fangchengbao-bao-8", "FCB", None),
    "极氪7X": ("极氪", "极氪 7X", "zeekr-7x", "ZK", None),
    "阿维塔07": ("阿维塔", "阿维塔 07", "avatr-07", "AV", None),
    "小鹏P7+": ("小鹏", "P7+", "xpeng-p7-plus", "XP", "fastback"),
    "大众与众06": ("大众", "与众 06", "vw-id-unyx-06", "VW", None),
    "宝马X3": ("宝马", "X3", "bmw-x3", "BMW", None),
    "比亚迪海狮07": ("比亚迪", "海狮 07", "byd-sealion-07", "BYD", None),
    "极氪MIX": ("极氪", "极氪 MIX", "zeekr-mix", "ZK", None),
    "享界S9": ("享界", "享界 S9", "stelato-s9", "ST", None),
    "启源E07": ("长安启源", "启源 E07", "changan-qiyuan-e07", "QY", None),
    "大众途观L Pro": ("大众", "途观 L Pro", "vw-tiguan-l-pro", "VW", None),
    "星途星纪元ET": ("星途", "星纪元 ET", "exeed-sterra-et", "EX", None),
    "奇瑞智界S7": ("智界", "智界 S7", "luxeed-s7", "LX", "fastback"),
    "翼真L380": ("翼真", "L380", "levc-l380", "YZ", None),
    "魏牌高山": ("魏牌", "高山", "wey-gaoshan", "WEY", None),
    "极氪009": ("极氪", "极氪 009", "zeekr-009", "ZK", None),
    "零跑C10": ("零跑", "零跑 C10", "leapmotor-c10", "LP", None),
    "极狐牌阿尔法T5": ("极狐", "阿尔法 T5", "arcfox-alpha-t5", "AF", None),
    "星途星纪元ES": ("星途", "星纪元 ES", "exeed-sterra-es", "EX", "fastback"),
    "林肯航海家": ("林肯", "航海家", "lincoln-nautilus", "LK", None),
    "东风奕派": ("东风奕派", "eπ007", "dongfeng-epi-007", "EPI", "fastback"),
    "极越01": ("极越", "极越 01", "jiyue-01", "JY", None),
    "大通G90": ("大通", "G90", "maxus-g90", "MX", None),
    "智己LS6": ("智己", "LS6", "im-ls6", "IM", None),
    "阿维塔11": ("阿维塔", "阿维塔 11", "avatr-11", "AV", None),
    "启源A07": ("长安启源", "启源 A07", "changan-qiyuan-a07", "QY", "fastback"),
    "飞凡F7": ("飞凡", "F7", "rising-f7", "FF", "fastback"),
    "埃安昊铂GT": ("昊铂", "昊铂 GT", "hyptec-gt", "HT", "fastback"),
    "江淮钇为3": ("江淮", "钇为 3", "jac-yiwei-3", "JAC", "hatchback"),
    "小鹏G9": ("小鹏", "G9", "xpeng-g9", "XP", None),
    "吉利银河L7": ("吉利银河", "银河 L7", "geely-galaxy-l7", "GL", None),
    "长安深蓝S7": ("深蓝", "深蓝 S7", "deepal-s7", "SL", None),
    "大众ID.6X": ("大众", "ID.6 X", "vw-id-6-x", "VW", None),
    "精灵#1": ("smart", "smart #1", "smart-hash-1", "SM", None),
    "智己L7": ("智己", "L7", "im-l7", "IM", None),
    "岚图梦想家": ("岚图", "梦想家", "voyah-dreamer", "VY", None),
    "凯迪拉克锐歌": ("凯迪拉克", "IQ 锐歌", "cadillac-lyriq", "CD", None),
    "极狐牌阿尔法S": ("极狐", "阿尔法 S", "arcfox-alpha-s", "AF", "fastback"),
    "林肯Z": ("林肯", "林肯 Z", "lincoln-z", "LK", None),
    "福特领睿": ("福特", "领睿", "ford-equator-sport", "FD", None),
    "开沃创维EV6": ("创维", "创维 EV6", "skyworth-ev6", "SW", None),
    "红旗H5": ("红旗", "H5", "hongqi-h5", "HQ", None),
    "合创Z03": ("合创", "Z03", "hycan-z03", "HC", None),
    "蔚来ET7": ("蔚来", "ET7", "nio-et7", "NIO", None),
    "东风风行游艇": ("东风风行", "风行游艇", "forthing-yacht", "FX", None),
    "大众ID.3": ("大众", "ID.3", "vw-id-3", "VW", "hatchback"),
    "丰田威飒": ("丰田", "威飒", "toyota-venza", "TY", None),
}


def request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    json_body: dict[str, Any] | None = None,
    timeout: float = 20.0,
    max_retries: int = 3,
) -> httpx.Response:
    """Send HTTP request with exponential backoff retry on transient errors."""
    base_delay = 1.2
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            resp = client.request(method, url, json=json_body, timeout=timeout)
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


def parse_pct(val: Any) -> float | None:
    if val is None:
        return None
    s = clean_text(val).replace("%", "")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def infer_body_type(car_kind: str) -> str | None:
    k = clean_text(car_kind).upper()
    if "皮卡" in k or "货车" in k:
        return None
    if "MPV" in k:
        return "mpv"
    if "SUV" in k:
        return "suv"
    return "sedan"


def infer_energy_type(car_info: dict[str, Any], brand: str, model: str) -> str:
    notice = clean_text(car_info.get("noticeType")).upper()
    power = clean_text(car_info.get("powerType"))
    trim = clean_text(car_info.get("carType"))
    fuel_kind = clean_text(car_info.get("fuelKind"))
    combined = f"{notice} {power} {trim} {brand} {model}".upper()

    if any(
        k in combined
        for k in (
            "PHEV",
            "SHEV",
            "REEV",
            "HEV",
            "DM-I",
            "DM-P",
            "混动",
            "插混",
            "增程",
            "双擎",
            "智能电混",
            "超级混动",
        )
    ):
        return "hybrid"
    if (
        fuel_kind == "2"
        or "纯电动" in power
        or "纯电" in trim
        or "BEV" in notice
        or "E-TRON" in combined
        or any(
            k in combined
            for k in (
                "ID.3",
                "ID.6",
                "与众",
                "小米SU7",
                "小米YU7",
                "Z7",
                "E5",
                "极氪",
                "智界",
                "享界S9",
                "ET7",
                "海狮07",
                "铂智3X",
                "昊铂GT",
                "钇为3",
                "G9",
                "飞凡F7",
                "SMART #1",
                "锐歌",
                "创维EV6",
                "合创Z03",
                "翼真L380",
            )
        )
    ):
        return "ev"
    return "ice"


def response_data(resp):
    if resp.status_code != 200:
        raise ValueError(f"C-NCAP HTTP {resp.status_code}")
    payload = resp.json()
    if (not isinstance(payload, dict) or not isinstance(payload.get("data"), dict)
            or payload.get("success", True) is not True or payload.get("error")
            or ("code" in payload and str(payload["code"]) not in {"0", "200", "0000", "000000"})):
        raise ValueError("C-NCAP 业务响应异常或缺少 data")
    return payload["data"]


def page_number(value):
    if not re.fullmatch("[0-9]+", str(value)):
        raise ValueError("C-NCAP 分页信息缺失或无效")
    return int(value)


def fetch_cncap_list(client: httpx.Client, rule_years: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    entries: list[dict[str, Any]] = []
    skipped_pickups: list[dict[str, Any]] = []
    seen_eids: set[str] = set()

    for ry in rule_years:
        page_no = 1
        received = 0
        ids = set()
        while True:
            resp = request_with_retry(
                client,
                "POST",
                SEARCH_URL,
                json_body={
                    "local": "cn",
                    "type": "1",
                    "ruleYear": ry,
                    "pageNo": page_no,
                    "pageSize": 200,
                },
            )
            data = response_data(resp)
            records = data.get("records")
            pages = page_number(data.get("pages"))
            total = page_number(data["total"]) if "total" in data else None
            if page_no == 1:
                expected_pages, expected_total = pages, total
            if (not isinstance(records, list) or (pages, total) != (expected_pages, expected_total)
                    or any(page_number(data[k]) != page_no for k in ("current", "pageNo") if k in data)
                    or (not records and (pages > 1 or total not in (None, 0)))
                    or (records and not pages)):
                raise ValueError(f"C-NCAP {ry} 第 {page_no} 页缺失或分页不一致")
            received += len(records)
            for rec in records:
                if not isinstance(rec, dict):
                    raise ValueError("C-NCAP 列表记录结构异常")
                eid = str(rec.get("evaluationId") or "").strip()
                if not re.fullmatch("[A-Za-z0-9]+", eid) or eid in ids:
                    raise ValueError("C-NCAP 记录 ID 缺失、异常或页内/跨页重复")
                ids.add(eid)
                if eid in seen_eids:
                    continue
                seen_eids.add(eid)
                kind = clean_text(rec.get("carKind"))
                if infer_body_type(kind) is None:
                    skipped_pickups.append(
                        {
                            "eid": eid,
                            "ruleYear": ry,
                            "testYear": rec.get("testYear"),
                            "carName": clean_text(rec.get("carName")),
                            "carKind": kind,
                        }
                    )
                    continue
                entries.append(
                    {
                        "eid": eid,
                        "ruleYear": int(ry),
                        "listTestYear": rec.get("testYear"),
                        "listCarName": clean_text(rec.get("carName")),
                        "listTargets": rec.get("targetList") or [],
                    }
                )
            if page_no == max(1, expected_pages):
                break
            page_no += 1
        if expected_total is not None and received != expected_total:
            raise ValueError(f"C-NCAP {ry} 记录数与声明总数不符")
        if not received and len(rule_years) > 1:
            raise SystemExit(f"C-NCAP {ry} 返回空列表，无法确认全部规程完整，未生成候选。")

    return entries, skipped_pickups


def parse_detail_record(eid: str, detail_data: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    cd = detail_data.get("carData") or {}
    ci = detail_data.get("carInfo") or {}
    td = detail_data.get("targetData") or []

    level_str = clean_text(cd.get("level"))
    stars = LEVEL_TO_STARS.get(level_str)
    if stars is None:
        raise ValueError(f"Unknown C-NCAP level={level_str!r} for evaluationId={eid}")

    rule_year = int(cd.get("ruleYear") or fallback["ruleYear"])
    test_year = int(cd.get("testYear") or fallback["listTestYear"] or rule_year)
    overall_rate = parse_pct(cd.get("gradeScoring"))

    occupant_rate: float | None = None
    pedestrian_rate: float | None = None
    active_safety_rate: float | None = None

    # Prefer targetData level-1 nodes, fallback to list targetList
    for item in td:
        name = clean_text(item.get("targetName"))
        score = parse_pct(item.get("gradeScoring"))
        if score is None:
            continue
        if "乘员" in name and occupant_rate is None:
            occupant_rate = score
        elif ("行人" in name or "VRU" in name.upper()) and pedestrian_rate is None:
            pedestrian_rate = score
        elif "主动安全" in name and active_safety_rate is None:
            active_safety_rate = score

    for item in fallback.get("listTargets") or []:
        name = clean_text(item.get("targetName"))
        score = parse_pct(item.get("score"))
        if score is None:
            continue
        if "乘员" in name and occupant_rate is None:
            occupant_rate = score
        elif ("行人" in name or "VRU" in name.upper()) and pedestrian_rate is None:
            pedestrian_rate = score
        elif "主动安全" in name and active_safety_rate is None:
            active_safety_rate = score

    if occupant_rate is None or pedestrian_rate is None or active_safety_rate is None:
        raise ValueError(
            f"Missing target rates for {eid}: occ={occupant_rate}, ped={pedestrian_rate}, act={active_safety_rate}"
        )

    price_str = clean_text(cd.get("priceTestcar"))
    tested_msrp: float | None = None
    if price_str:
        try:
            val = float(price_str)
            if val > 0:
                tested_msrp = val
        except ValueError:
            pass

    car_name = clean_text(cd.get("carName") or ci.get("carName") or fallback["listCarName"])
    car_type = clean_text(ci.get("carType"))
    notice_type = clean_text(ci.get("noticeType"))
    brand_raw = clean_text(ci.get("brand"))
    manufacturer = clean_text(ci.get("manufacturer"))
    car_kind = clean_text(ci.get("carKind"))
    safety_status = clean_text(cd.get("safetyStatus"))

    tested_trim = car_type or notice_type or car_name
    if notice_type and car_type and notice_type not in car_type:
        tested_trim = f"{notice_type}（{car_type}）"

    star_text = "五星+" if stars > 5 else f"{int(stars)}星"
    note_parts = [
        f"C-NCAP {rule_year} 版规程获 {star_text}评价",
        f"综合得分率 {overall_rate}%" if overall_rate is not None else "",
        f"乘员保护 {occupant_rate}%、行人/VRU 保护 {pedestrian_rate}%、主动安全 {active_safety_rate}%",
        f"电安全状态：{safety_status}" if safety_status else "",
    ]
    additional_notes = "，".join(p for p in note_parts if p) + "。"

    ncap_scores: dict[str, Any] = {
        "stars": stars,
        "occupantRate": occupant_rate,
        "pedestrianRate": pedestrian_rate,
        "activeSafetyRate": active_safety_rate,
    }
    if overall_rate is not None:
        ncap_scores["overallRate"] = overall_rate

    crash_record: dict[str, Any] = {
        "agency": "C-NCAP",
        "testYear": test_year,
        "protocolVersion": f"{rule_year}版规程",
        "testedTrim": tested_trim,
        "ncapScores": ncap_scores,
        "details": {"additionalNotes": additional_notes},
        "reportUrl": REPORT_URL_TEMPLATE.format(eid=eid),
    }

    return {
        "eid": eid,
        "rule_year": rule_year,
        "test_year": test_year,
        "car_name": car_name,
        "list_car_name": fallback["listCarName"],
        "brand_raw": brand_raw,
        "manufacturer": manufacturer,
        "notice_type": notice_type,
        "car_kind": car_kind,
        "body_type": infer_body_type(car_kind) or "sedan",
        "car_info": ci,
        "tested_msrp": tested_msrp,
        "stars": stars,
        "overall_rate": overall_rate or 0.0,
        "crash_record": crash_record,
        "report_url": REPORT_URL_TEMPLATE.format(eid=eid),
    }


def norm_key(text: str) -> str:
    s = re.sub(r"[（(].*?[）)]", "", text)
    return re.sub(r"[\s\-_·]+", "", s).lower()


def sort_crash_tests(tests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        tests,
        key=lambda t: (AGENCY_PRIORITY.get(t.get("agency", ""), 99), -int(t.get("testYear") or 0)),
    )


def build_new_car(parsed: dict[str, Any], used_ids: set[str], today_iso: str) -> dict[str, Any]:
    car_name = parsed["car_name"]
    list_car_name = parsed.get("list_car_name", "")
    meta_key = (
        car_name
        if car_name in NEW_CAR_META
        else (list_car_name if list_car_name in NEW_CAR_META else None)
    )
    if meta_key:
        brand, model, base_slug, code_prefix, silhouette = NEW_CAR_META[meta_key]
    else:
        brand = parsed["brand_raw"] or "未知"
        model = car_name
        ascii_slug = re.sub(r"[^a-zA-Z0-9]+", "-", model).strip("-").lower() or f"model-{abs(hash(model)) % 10000}"
        base_slug = f"cncap-{ascii_slug}"
        code_prefix = "CN"
        silhouette = None

    year = parsed["test_year"]
    candidate = f"{base_slug}-{year}"
    suffix = 2
    while candidate in used_ids:
        candidate = f"{base_slug}-{year}-{suffix}"
        suffix += 1
    used_ids.add(candidate)

    tail = re.sub(r"[^A-Za-z0-9]+", "", base_slug.split("-", 1)[-1]).upper()[:8] or "MOD"
    code = f"{code_prefix}-{tail}-{str(year)[-2:]}"

    energy_type = infer_energy_type(parsed["car_info"], brand, model)
    tested_msrp = parsed["tested_msrp"]
    if tested_msrp is not None:
        price_obj: dict[str, Any] = {
            "msrpMin": tested_msrp,
            "msrpMax": tested_msrp,
            "note": "C-NCAP 送测车型官方指导价（全系区间及终端行情待群友补充）",
        }
    else:
        price_obj = {"msrpMin": 0, "msrpMax": 0, "note": "待群友补充"}

    stars = parsed["stars"]
    if stars >= 5.5:
        consensus = "benchmark"
        star_label = "5★+"
    elif stars >= 5.0:
        consensus = "reliable"
        star_label = "5★"
    elif stars >= 4.0:
        consensus = "caution-low-trim"
        star_label = f"{int(stars)}★"
    else:
        consensus = "warning"
        star_label = f"{int(stars)}★"

    ns = parsed["crash_record"]["ncapScores"]
    overall_str = f"{ns['overallRate']}%" if "overallRate" in ns else "未公布"
    one_liner = (
        f"C-NCAP {year} 测（{parsed['rule_year']}版规程）获 {star_label}（综合 {overall_str}，"
        f"乘员 {ns['occupantRate']}% / 主动安全 {ns['activeSafetyRate']}%）；气囊、安全带与钢材参数待群友补充。"
    )

    pitfalls = [
        "气囊数量与分布、前后排安全带预紧/DLT、白车身钢材占比、防撞梁材质及终端行情价暂为「未知 / 待群友补充」",
    ]
    if stars <= 4.0:
        pitfalls.insert(0, f"C-NCAP 综合评定仅获 {star_label}（{overall_str}），乘员/行人/主动安全分项存在明显短板，务必仔细核对报告明细")
    else:
        pitfalls.insert(0, f"C-NCAP 送测版本为「{parsed['crash_record']['testedTrim']}」，购买中低配前请核对主动安全与气囊是否同源")

    battery_safety: dict[str, Any] | None = None
    if energy_type in ("ev", "hybrid"):
        ss = clean_text((parsed["car_info"] or {}).get("safetyStatus"))
        battery_safety = {
            "chemistry": "未知",
            "packProtection": "待群友补充",
            "cellSupplier": "待群友补充",
            "note": "电芯体系与底盘护板细节待群友补充",
        }

    keywords: list[str] = []
    for kw in (
        brand,
        model,
        f"{brand}{model}",
        car_name,
        parsed["brand_raw"],
        parsed["notice_type"],
        parsed["manufacturer"],
        "C-NCAP",
    ):
        k = clean_text(kw)
        if k and k not in keywords:
            keywords.append(k)

    car_obj: dict[str, Any] = {
        "id": candidate,
        "brand": brand,
        "model": model,
        "code": code,
        "imageUrl": None,
        "energyType": energy_type,
        "bodyType": parsed["body_type"],
        "dataSourceType": "official-tested",
        "verificationStatus": "unverified",
        "verificationSource": "script-sync",
        "syncedAt": today_iso,
        "price": price_obj,
        "safetyTags": [],
        "keywords": keywords,
        "crashTests": [parsed["crash_record"]],
        "hardware": {
            "airbags": {
                "baseCount": 0,
                "testedCount": 0,
                "curtainStandard": False,
                "knee": False,
                "center": False,
                "rearSide": False,
                "note": "未知（C-NCAP 公开接口未提供气囊明细，待群友补充）",
            },
            "seatbelts": {
                "front": {"type": "待核实", "dlt": "unknown", "note": "待群友补充"},
                "rear": {"type": "待核实", "dlt": "unknown", "note": "待群友补充"},
            },
            "bodyStructure": {
                "highStrengthSteelRatio": None,
                "hotFormedSteelRatio": None,
                "frontBumperMaterial": "未知（待群友补充）",
                "rearBumperMaterial": "未知（待群友补充）",
            },
            "activeSafety": {"aebStandard": False, "l2Standard": False},
            "batterySafety": battery_safety,
        },
        "groupAdvice": {
            "oneLiner": one_liner,
            "consensusLevel": "pending-review",
            "recommendedTrim": f"参考 C-NCAP 送测版本：{parsed['crash_record']['testedTrim']}（全系低配差异待群友补充）",
            "highlights": [
                f"C-NCAP {year} 实测（{parsed['rule_year']}版规程）：{star_label}，综合 {overall_str}（乘员 {ns['occupantRate']}% / 行人 {ns['pedestrianRate']}% / 主动安全 {ns['activeSafetyRate']}%）",
                "官方测评详情可通过下方直达溯源链接查看各工况得分拆解",
            ],
            "pitfalls": pitfalls,
        },
        "referenceLinks": [
            {
                "label": f"C-NCAP {year} 官方测评详情（{parsed['rule_year']}版）",
                "url": parsed["report_url"],
                "type": "cncap",
            }
        ],
    }
    if silhouette:
        car_obj["silhouette"] = silhouette
    return car_obj


def validate_catalog(cars: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()
    for c in cars:
        cid = c.get("id", "<missing>")
        if cid in seen_ids:
            errors.append(f"Duplicate id: {cid}")
        seen_ids.add(cid)
        for t in c.get("crashTests", []):
            rurl = str(t.get("reportUrl") or "")
            if t.get("agency") == "C-NCAP":
                if not re.match(r"^https://www\.c-ncap\.org\.cn/evaluation/[A-Za-z0-9]+$", rurl):
                    errors.append(f"{cid}: non-exact C-NCAP reportUrl {rurl}")
            if t.get("agency") == "C-IASI":
                if not re.match(r"^https://www\.ciasi\.org\.cn/products/show-\d+\.html$", rurl):
                    errors.append(f"{cid}: non-exact C-IASI reportUrl {rurl}")
        for lk in c.get("referenceLinks", []):
            lurl = str(lk.get("url") or "")
            if lk.get("type") == "cncap":
                if not re.match(r"^https://www\.c-ncap\.org\.cn/evaluation/[A-Za-z0-9]+$", lurl):
                    errors.append(f"{cid}: non-exact C-NCAP referenceLink {lurl}")
            if lk.get("type") == "ciasi":
                if not re.match(r"^https://www\.ciasi\.org\.cn/products/show-\d+\.html$", lurl):
                    errors.append(f"{cid}: non-exact C-IASI referenceLink {lurl}")
    return errors


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="采集 C-NCAP 官方 2024/2021 规程碰撞成绩并安全合并入库")
    parser.add_argument("--rules", default="2024,2021", help="要抓取的规程年份列表，逗号分隔（默认 2024,2021）")
    parser.add_argument("--delay-min", type=float, default=0.2, help="详情页请求最小间隔（秒）")
    parser.add_argument("--delay-max", type=float, default=0.5, help="详情页请求最大间隔（秒）")
    add_options(parser)
    args = parser.parse_args()
    args.rules = [r.strip() for r in args.rules.split(",")]
    if not all(re.fullmatch("[0-9]{4}", r) for r in args.rules) or len(set(args.rules)) != len(args.rules):
        parser.error("规程年份必须为不重复的四位数字")
    return args


def main() -> None:
    args = parse_args()
    output = Candidates(args.candidate_dir)
    if not CARS_JSON.exists():
        print(f"找不到 {CARS_JSON}")
        sys.exit(1)

    rule_years = args.rules
    catalog = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    original = copy.deepcopy(catalog)
    existing_cars: list[dict[str, Any]] = catalog["cars"]
    black_ids, black_models, black_eval_ids = load_blacklist()
    today_iso = datetime.date.today().isoformat()

    with httpx.Client(headers=BASE_HEADERS, follow_redirects=True) as client:
        print(f"[1/4] 正在请求 C-NCAP 官方列表接口（规程：{rule_years}）...")
        entries, skipped_pickups = fetch_cncap_list(client, rule_years)
        excluded = sum(e["eid"] in black_eval_ids for e in entries)
        entries = [e for e in entries if e["eid"] not in black_eval_ids]
        if not entries:
            raise SystemExit("C-NCAP 筛选后结果为空，未生成候选。")
        if args.limit is not None:
            entries = entries[: args.limit]
        print(f"  共获取有效乘用车记录 {len(entries)} 条，跳过皮卡/货车 {len(skipped_pickups)} 条。")

        print("[2/4] 正在抓取各车型详情接口（含防风控延时）...")
        parsed_records: list[dict[str, Any]] = []
        failed_eids: list[tuple[str, str]] = []

        for idx, entry in enumerate(entries):
            eid = entry["eid"]
            try:
                resp = request_with_retry(client, "GET", DETAIL_URL_TEMPLATE.format(eid=eid))
                detail_data = response_data(resp)
                parsed = parse_detail_record(eid, detail_data, entry)
                parsed_records.append(parsed)
                ns = parsed["crash_record"]["ncapScores"]
                print(
                    f"  [{idx + 1}/{len(entries)}] {eid[:12]} | {parsed['test_year']} ({parsed['rule_year']}版) "
                    f"{parsed['car_name']} | {ns['stars']}★ | 综合={ns.get('overallRate')}% | msrp={parsed['tested_msrp']}"
                )
            except Exception as exc:
                failed_eids.append((eid, str(exc)))
                print(f"  [失败] {eid} {entry['listCarName']}: {exc}")

            if idx < len(entries) - 1:
                time.sleep(random.uniform(args.delay_min, args.delay_max))

    if failed_eids or not parsed_records:
        raise SystemExit("C-NCAP 详情缺失或请求失败，未生成候选。")

    print("\n[3/4] 正在执行已有车型匹配合并与新车型入库...")
    by_id = {c["id"]: c for c in existing_cars}
    used_ids = set(by_id.keys())

    # 构造名称模糊查表（仅作未显式映射时的补充）
    name_to_existing_id: dict[str, str] = {}
    for c in existing_cars:
        name_to_existing_id.setdefault(norm_key(c["model"]), c["id"])
        name_to_existing_id.setdefault(norm_key(c["brand"] + c["model"]), c["id"])

    merged_by_car_id: dict[str, list[dict[str, Any]]] = {}
    unmatched_records: list[dict[str, Any]] = []

    for rec in parsed_records:
        eid = rec["eid"]
        target_cid = EVAL_ID_TO_EXISTING_CAR_ID.get(eid)
        if not target_cid and eid not in DO_NOT_AUTO_MERGE_EVAL_IDS:
            nk = norm_key(rec["car_name"])
            target_cid = name_to_existing_id.get(nk)
        if target_cid and target_cid in by_id:
            merged_by_car_id.setdefault(target_cid, []).append(rec)
        else:
            unmatched_records.append(rec)

    updated_existing_logs: list[str] = []
    for cid, recs in merged_by_car_id.items():
        car = by_id[cid]
        recs_sorted = sorted(recs, key=lambda r: (r["test_year"], r["rule_year"]), reverse=True)
        old_cncap = [t for t in car.get("crashTests", []) if t.get("agency") == "C-NCAP"]
        non_cncap_tests = [t for t in car.get("crashTests", []) if t.get("agency") != "C-NCAP"]

        new_cncap_tests = [r["crash_record"] for r in recs_sorted]
        car["crashTests"] = sort_crash_tests(non_cncap_tests + new_cncap_tests)

        new_cncap_links = [
            {
                "label": f"C-NCAP {r['test_year']} 官方测评详情（{r['rule_year']}版）",
                "url": r["report_url"],
                "type": "cncap",
            }
            for r in recs_sorted
        ]
        other_links = [lk for lk in car.get("referenceLinks", []) if lk.get("type") != "cncap"]
        # 把新 C-NCAP 链接插入到官方资料前（或紧随 C-IASI 之后）
        ciasi_links = [lk for lk in other_links if lk.get("type") == "ciasi"]
        rest_links = [lk for lk in other_links if lk.get("type") != "ciasi"]
        car["referenceLinks"] = ciasi_links + new_cncap_links + rest_links

        was_untested = car.get("dataSourceType") == "community-untested"
        if car.get("verificationStatus") != "community-verified":
            car["dataSourceType"] = "official-tested"
            if was_untested:
                car.pop("dataSourceNote", None)
        car["syncedAt"] = today_iso

        latest_ns = recs_sorted[0]["crash_record"]["ncapScores"]
        old_desc = (
            f"{old_cncap[0].get('protocolVersion')} {old_cncap[0].get('ncapScores', {}).get('stars')}★ "
            f"{old_cncap[0].get('ncapScores', {}).get('overallRate')}%"
            if old_cncap
            else "无"
        )
        new_desc = f"{recs_sorted[0]['rule_year']}版 {latest_ns['stars']}★ {latest_ns.get('overallRate')}%"
        updated_existing_logs.append(f"{cid} ({car['model']}): [{old_desc}] -> [{new_desc}]")

    # 新车型排序：规程年份降序 -> 测评年份降序 -> 综合得分率降序
    unmatched_sorted = sorted(
        unmatched_records,
        key=lambda r: (r["rule_year"], r["test_year"], r["overall_rate"]),
        reverse=True,
    )
    new_cars = []
    for r in unmatched_sorted:
        car_obj = build_new_car(r, used_ids, today_iso)
        if car_obj["id"] in black_ids or (car_obj["brand"], car_obj["model"]) in black_models:
            continue
        new_cars.append(car_obj)
    merged_cars = existing_cars + new_cars

    val_errors = validate_catalog(merged_cars) if not args.limit else []

    print("\n[4/4] C-NCAP 同步汇总报告：")
    print(f"  - 官网抓取乘用车记录：{len(parsed_records)} 条（失败 {len(failed_eids)} 条，跳过皮卡/货车 {len(skipped_pickups)} 条）")
    if skipped_pickups:
        print(f"    跳过皮卡/货车：{[(p['testYear'], p['carName'], p['carKind']) for p in skipped_pickups]}")
    print(f"  - 合并更新已有车型：{len(updated_existing_logs)} 台")
    for line in updated_existing_logs:
        print(f"    * {line}")
    print(f"  - 新增入库车型：{len(new_cars)} 台（全库总车型数：{len(merged_cars)} 台）")
    missing_msrp = sum(1 for c in new_cars if c["price"]["msrpMin"] <= 0)
    print(f"  - 新增车型待补充统计：气囊/安全带/钢材/防撞梁待群友补充 {len(new_cars)} 台，缺失送测指导价 {missing_msrp} 台")

    if val_errors:
        print("\n[校验失败] 发现数据结构错误：")
        for err in val_errors[:20]:
            print("  !", err)
        sys.exit(1)

    catalog["updatedAt"] = today_iso
    catalog["cars"] = merged_cars
    output.finish(catalog, original, scope={"agencies": ["C-NCAP"], "rules": rule_years,
                  "limit": args.limit}, successes={"C-NCAP": len(parsed_records)},
                  failed=len(failed_eids), restricted=set(rule_years) != {"2024", "2021"},
                  skipped=len(skipped_pickups) + excluded)


if __name__ == "__main__":
    main()
