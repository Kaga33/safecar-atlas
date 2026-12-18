# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx",
# ]
# ///

from __future__ import annotations

import argparse
import json
import math
import random
import re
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

# 旧名称与编号只用于检查停售名单，不据此推断归属、动力或新车型 ID。
LEGACY_NAMES: dict[str, tuple[str, str, str]] = {
    "宝骏华境S": ("宝骏", "华境 S", "baojun-huajing-s"),
    "尚界Z7": ("尚界", "Z7", "shangjie-z7"),
    "日产NX8": ("日产", "NX8", "nissan-nx8"),
    "岚图泰山": ("岚图", "泰山", "voyah-taishan"),
    "奇瑞风云T11": ("奇瑞风云", "风云 T11", "chery-fulwin-t11"),
    "昊铂A800": ("昊铂", "A800", "hyptec-a800"),
    "别克至境L7": ("别克", "至境 L7", "buick-zhijing-l7"),
    "红旗HS6": ("红旗", "HS6", "hongqi-hs6"),
    "大众与众08": ("大众", "与众 08", "vw-id-unyx-08"),
    "智己LS9": ("智己", "LS9", "im-ls9"),
    "奥迪A5L": ("奥迪", "A5L", "audi-a5l"),
    "奥迪E5": ("奥迪", "E5", "audi-e5"),
    "银河M9": ("吉利银河", "银河 M9", "geely-galaxy-m9"),
    "阿维塔06": ("阿维塔", "阿维塔 06", "avatr-06"),
    "丰田铂智3X": ("丰田", "铂智 3X", "toyota-bz3x"),
    "比亚迪唐L": ("比亚迪", "唐 L", "byd-tang-l"),
    "奥迪Q6L e-tron": ("奥迪", "Q6L e-tron", "audi-q6l-e-tron"),
    "方程豹豹8": ("方程豹", "豹 8", "fangchengbao-bao-8"),
    "极氪7X": ("极氪", "极氪 7X", "zeekr-7x"),
    "阿维塔07": ("阿维塔", "阿维塔 07", "avatr-07"),
    "小鹏P7+": ("小鹏", "P7+", "xpeng-p7-plus"),
    "大众与众06": ("大众", "与众 06", "vw-id-unyx-06"),
    "宝马X3": ("宝马", "X3", "bmw-x3"),
    "比亚迪海狮07": ("比亚迪", "海狮 07", "byd-sealion-07"),
    "极氪MIX": ("极氪", "极氪 MIX", "zeekr-mix"),
    "享界S9": ("享界", "享界 S9", "stelato-s9"),
    "启源E07": ("长安启源", "启源 E07", "changan-qiyuan-e07"),
    "大众途观L Pro": ("大众", "途观 L Pro", "vw-tiguan-l-pro"),
    "星途星纪元ET": ("星途", "星纪元 ET", "exeed-sterra-et"),
    "奇瑞智界S7": ("智界", "智界 S7", "luxeed-s7"),
    "翼真L380": ("翼真", "L380", "levc-l380"),
    "魏牌高山": ("魏牌", "高山", "wey-gaoshan"),
    "极氪009": ("极氪", "极氪 009", "zeekr-009"),
    "零跑C10": ("零跑", "零跑 C10", "leapmotor-c10"),
    "极狐牌阿尔法T5": ("极狐", "阿尔法 T5", "arcfox-alpha-t5"),
    "星途星纪元ES": ("星途", "星纪元 ES", "exeed-sterra-es"),
    "林肯航海家": ("林肯", "航海家", "lincoln-nautilus"),
    "东风奕派": ("东风奕派", "eπ007", "dongfeng-epi-007"),
    "极越01": ("极越", "极越 01", "jiyue-01"),
    "大通G90": ("大通", "G90", "maxus-g90"),
    "智己LS6": ("智己", "LS6", "im-ls6"),
    "阿维塔11": ("阿维塔", "阿维塔 11", "avatr-11"),
    "启源A07": ("长安启源", "启源 A07", "changan-qiyuan-a07"),
    "飞凡F7": ("飞凡", "F7", "rising-f7"),
    "埃安昊铂GT": ("昊铂", "昊铂 GT", "hyptec-gt"),
    "江淮钇为3": ("江淮", "钇为 3", "jac-yiwei-3"),
    "小鹏G9": ("小鹏", "G9", "xpeng-g9"),
    "吉利银河L7": ("吉利银河", "银河 L7", "geely-galaxy-l7"),
    "长安深蓝S7": ("深蓝", "深蓝 S7", "deepal-s7"),
    "大众ID.6X": ("大众", "ID.6 X", "vw-id-6-x"),
    "精灵#1": ("smart", "smart #1", "smart-hash-1"),
    "智己L7": ("智己", "L7", "im-l7"),
    "岚图梦想家": ("岚图", "梦想家", "voyah-dreamer"),
    "凯迪拉克锐歌": ("凯迪拉克", "IQ 锐歌", "cadillac-lyriq"),
    "极狐牌阿尔法S": ("极狐", "阿尔法 S", "arcfox-alpha-s"),
    "林肯Z": ("林肯", "林肯 Z", "lincoln-z"),
    "福特领睿": ("福特", "领睿", "ford-equator-sport"),
    "开沃创维EV6": ("创维", "创维 EV6", "skyworth-ev6"),
    "红旗H5": ("红旗", "H5", "hongqi-h5"),
    "合创Z03": ("合创", "Z03", "hycan-z03"),
    "蔚来ET7": ("蔚来", "ET7", "nio-et7"),
    "东风风行游艇": ("东风风行", "风行游艇", "forthing-yacht"),
    "大众ID.3": ("大众", "ID.3", "vw-id-3"),
    "丰田威飒": ("丰田", "威飒", "toyota-venza"),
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


def parse_pct(val: Any) -> float:
    raw = clean_text(val).removesuffix("%").strip()
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw) or not 0 <= float(raw) <= 100:
        raise ValueError(f"C-NCAP 得分率无效 {val!r}")
    return float(raw)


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
                if (isinstance(rec.get("evaluationId"), bool) or not re.fullmatch("[A-Za-z0-9]+", eid)
                        or eid in seen_eids):
                    raise ValueError("C-NCAP 记录 ID 缺失、异常或页内/跨页重复")
                seen_eids.add(eid)
                kind = clean_text(rec.get("carKind"))
                if "皮卡" in kind or "货车" in kind:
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
    if (isinstance(cd.get("id"), bool) or str(cd.get("id")) != eid
            or not re.fullmatch("[A-Za-z0-9]+", eid)):
        raise ValueError("C-NCAP 详情 ID 与请求不符")
    year = str(cd.get("testYear"))
    rule = str(cd.get("ruleYear"))
    if (not re.fullmatch("[0-9]{4}", year) or not re.fullmatch("[0-9]{4}", rule)
            or rule != str(fallback["ruleYear"])
            or (fallback.get("listTestYear") not in (None, "") and str(fallback["listTestYear"]) != year)):
        raise ValueError("C-NCAP 详情测评年份、规程缺失或与列表不符")

    raw_level = clean_text(cd.get("level"))
    # The public API also uses decimal strings such as "5.000". Never round a rating.
    match = re.fullmatch(r"([1-6])(?:\.0+)?", raw_level)
    if not match:
        raise ValueError(f"C-NCAP 星级无法识别 {raw_level!r}")
    level = match[1]
    scores = {"stars": LEVEL_TO_STARS[level], "overallRate": parse_pct(cd.get("gradeScoring"))}
    fields = {"乘员保护": "occupantRate", "行人保护": "pedestrianRate",
              "VRU保护": "pedestrianRate", "主动安全": "activeSafetyRate"}
    for item in detail_data.get("targetData") or []:
        name = clean_text(item.get("targetName"))
        field = fields.get(name)
        if not field or field in scores:
            raise ValueError(f"C-NCAP 未知或重复的评分项 {name!r}")
        scores[field] = parse_pct(item.get("gradeScoring"))
    if not set(fields.values()) <= scores.keys():
        raise ValueError("C-NCAP 详情缺少分项得分，不用列表或其他车型补值")

    price = clean_text(cd.get("priceTestcar"))
    if price not in ("", "-", "/") and (not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", price)
                                       or not math.isfinite(float(price))):
        raise ValueError("C-NCAP 送测价格无效")
    trim = clean_text(ci.get("carType"))
    notice = clean_text(ci.get("noticeType"))
    if not (trim or notice):
        raise ValueError("C-NCAP 送测配置及公告型号均缺失")
    tested_trim = f"{notice}（{trim}）" if notice and trim and notice not in trim else trim or notice
    report = {"agency": "C-NCAP", "testYear": int(year), "protocolVersion": f"{rule}版规程",
              "testedTrim": tested_trim, "ncapScores": scores,
              "reportUrl": REPORT_URL_TEMPLATE.format(eid=eid)}
    evidence = {k: ci.get(k) for k in ("brand", "manufacturer", "carName", "carKind", "carType",
                                       "noticeType", "carDisplacement", "fuelKind", "powerType",
                                       "carPara", "safeImage")}
    evidence.update(listCarName=fallback["listCarName"], detailCarName=cd.get("carName"),
                    priceTestcar=cd.get("priceTestcar"), safetyStatus=cd.get("safetyStatus"),
                    level=raw_level, targetNames=[item["targetName"] for item in detail_data["targetData"]])
    return {"report": report, "mappedCarId": EVAL_ID_TO_EXISTING_CAR_ID.get(eid),
            "sourceEvidence": evidence}


def excluded_model(entry, black_ids, black_models):
    evidence = entry["sourceEvidence"]
    if entry["mappedCarId"] in black_ids:
        return True
    for name in ("detailCarName", "carName", "listCarName"):
        raw = clean_text(evidence.get(name))
        if (clean_text(evidence.get("brand")), raw) in black_models:
            return True
        if raw in LEGACY_NAMES:
            brand, model, slug = LEGACY_NAMES[raw]
            if (brand, model) in black_models or f"{slug}-{entry['report']['testYear']}" in black_ids:
                return True
    return False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读核对 C-NCAP 官方成绩，保留原车型与报告供人工审核")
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
    rule_years = args.rules
    original = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    black_ids, black_models, black_eval_ids = load_blacklist()
    observations = []
    failed = 0

    with httpx.Client(headers=BASE_HEADERS, follow_redirects=True) as client:
        print(f"[1/3] 正在请求 C-NCAP 官方列表接口（规程：{rule_years}）...")
        entries, skipped_pickups = fetch_cncap_list(client, rule_years)
        excluded = sum(e["eid"] in black_eval_ids for e in entries)
        entries = [e for e in entries if e["eid"] not in black_eval_ids]
        if not entries:
            raise SystemExit("C-NCAP 筛选后结果为空，未生成候选。")
        if args.limit is not None:
            entries = entries[: args.limit]
        print(f"  共获取有效乘用车记录 {len(entries)} 条，跳过皮卡/货车 {len(skipped_pickups)} 条。")

        print("[2/3] 正在读取送测车详情...")

        for idx, entry in enumerate(entries):
            eid = entry["eid"]
            try:
                resp = request_with_retry(client, "GET", DETAIL_URL_TEMPLATE.format(eid=eid))
                detail_data = response_data(resp)
                parsed = parse_detail_record(eid, detail_data, entry)
                if excluded_model(parsed, black_ids, black_models):
                    excluded += 1
                else:
                    observations.append(parsed)
                    report = parsed["report"]
                    stars = report["ncapScores"]["stars"]
                    label = "5★+" if stars == 5.5 else f"{stars:g}★"
                    print(f"  [{idx + 1}/{len(entries)}] {eid} | {report['testedTrim']} | {label}")
            except Exception as exc:
                failed += 1
                print(f"  [失败] {eid} {entry['listCarName']}: {exc}")

            if idx < len(entries) - 1:
                time.sleep(random.uniform(args.delay_min, args.delay_max))

    if failed or not observations:
        raise SystemExit("C-NCAP 详情缺失或请求失败，未生成候选。")
    print("\n[3/3] 仅核对报告，不推断动力或归并车型。")
    output.finish_reports(original, observations,
                          scope={"agencies": ["C-NCAP"], "rules": rule_years, "limit": args.limit},
                          restricted=set(rule_years) != {"2024", "2021"},
                          skipped=len(skipped_pickups) + excluded)


if __name__ == "__main__":
    main()
