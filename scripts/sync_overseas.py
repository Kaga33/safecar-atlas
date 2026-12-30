# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx",
#     "beautifulsoup4",
# ]
# ///

from __future__ import annotations

import argparse
import json
import random
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from candidate_output import Candidates, add_options
from catalog_guard import report_key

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
# Only the observation window changes at a year boundary. Protocols require
# independent confirmation of their exact fields before we can read scores.
OBSERVATION_YEARS = (2023, 2027)
EURO_TRADITIONAL = {"adultOccupant": "Adult Occupant", "childOccupant": "Child Occupant",
                    "vulnerableRoadUsers": "Vulnerable Road Users", "safetyAssist": "Safety Assist"}
EURO_FOUR_PILLARS = {"crashProtection": "Crash Protection", "postCrashSafety": "Post Crash Safety",
                     "crashAvoidance": "Crash Avoidance", "safeDriving": "Safe Driving"}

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


# 仅作报告检索线索，不能证明国内在售、同配置或同一车型。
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

# IIHS 映射只限定检索范围，保留历史关联。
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


def build_euroncap_url(item: dict[str, Any]) -> str:
    mk = quote_plus((item.get("make") or {}).get("name", "").lower())
    md = quote_plus((item.get("model") or {}).get("name", "").lower())
    return f"https://www.euroncap.com/assessments/{mk}/{md}/{item['id']}/"


def in_observation_window(year: Any) -> bool:
    return (bool(re.fullmatch("[0-9]{4}", str(year)))
            and OBSERVATION_YEARS[0] <= int(year) <= OBSERVATION_YEARS[1])


def euro_rating_year(item):
    # The page labels the rating. Some older index entries only list publication.
    year = item.get("ratingYear")
    return item.get("publicationYear") if year in (None, "") else year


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
            # Archive/optional pack rows such as 1050sp are distinct index entries.
            # Only explicit numeric mappings can be used as public report keys.
            if not re.fullmatch("[0-9][0-9a-z]*", str(it.get("id"))) or str(it["id"]) in seen:
                raise ValueError("Euro-NCAP 报告 ID 缺失或重复")
            seen.add(str(it["id"]))
            year = euro_rating_year(it)
            if year not in (None, "") and not re.fullmatch("[0-9]+", str(year)):
                raise ValueError(f"Euro-NCAP 报告 {it['id']} 年份格式异常，请人工核对")
            if in_observation_window(year):
                by_id[str(it["id"])] = it
        offset += len(items)
        if offset == expected:
            break
    return by_id


def check_page(soup, agency, expected_url, final_url):
    key = report_key({"agency": agency, "reportUrl": expected_url})
    if ":url:" in key or key.endswith(":missing-url") or final_url.rstrip("/") != expected_url.rstrip("/"):
        raise ValueError(f"{agency} 最终地址与报告不符")
    canonical = soup.find_all("link", rel="canonical")
    # For smart #3 the published canonical spells the literal '#', the request must escape it.
    if len(canonical) != 1 or canonical[0].get("href", "").replace("#", "%23").rstrip("/") != expected_url.rstrip("/"):
        raise ValueError(f"{agency} 正文报告地址缺失或不符")


def parse_euroncap_record(item, final_url, html_text):
    yr = euro_rating_year(item)
    published = item.get("publicationYear")
    if not in_observation_window(yr) or (published not in (None, "") and not in_observation_window(published)):
        raise ValueError("Euro-NCAP 测评年或发布年缺失、超出核对范围，请人工核对")
    definition = item.get("protocol")
    protocol = str(definition.get("protocolYear")) if isinstance(definition, dict) else ""
    if protocol in ("2023", "2024", "2025"):
        labels = EURO_TRADITIONAL
    elif protocol == "2026":
        labels = EURO_FOUR_PILLARS
    else:
        raise ValueError(f"Euro-NCAP 规程缺失或未确认（{protocol}），请人工核对规程和分项")
    if not isinstance(item.get("pillars"), dict) or item["pillars"].keys() != labels.keys():
        raise ValueError(f"Euro-NCAP 分项与 {protocol} 版规程不符，请人工核对")
    make = clean_text(item["make"]["name"])
    model = clean_text(item["model"]["name"])
    variant = clean_text(
        ((item.get("testedVariant") or {}).get("genericVariantData") or {}).get("variantName")
    )
    soup = BeautifulSoup(html_text, "html.parser")
    check_page(soup, "Euro-NCAP", build_euroncap_url(item), final_url)
    year_box = soup.select_one('[data-component="vehicle-year-stars"][data-rating-type="safety"]')
    if not year_box or re.findall(r"(?<!\d)[0-9]{4}(?!\d)", year_box.get_text(" ", strip=True)) != [str(yr)]:
        raise ValueError("Euro-NCAP 页面年份与列表不符")
    stars = str((item.get("carSafety") or {}).get("safetyRatingStars"))
    page_stars = re.search(r'safetyRatingStars[\\"]+:(\d+)', html_text)
    if not re.fullmatch("[0-5]", stars) or not page_stars or page_stars[1] != stars:
        raise ValueError("Euro-NCAP 星级缺失或与列表不符")

    values = {}
    parts = list(soup.stripped_strings)
    for field, label in labels.items():
        value = item["pillars"][field]["normalisedScore"]
        displayed = next((text for previous, text in zip(parts, parts[1:])
                          if previous == label and re.fullmatch("[0-9]{1,3}%", text)), None)
        if (type(value) not in (int, float) or not 0 <= value <= 100
                or not displayed or int(displayed[:-1]) != value):
            raise ValueError(f"Euro-NCAP {field} 得分无效或与网页不符")
        values[field] = value

    # The old catalog holds only three 2026 numbers. Keep all four under their actual names.
    if labels is EURO_FOUR_PILLARS:
        fields = {"stars": int(stars), **values}
    else:
        fields = {"stars": int(stars), "occupantRate": values["adultOccupant"],
                  "childOccupantRate": values["childOccupant"],
                  "pedestrianRate": values["vulnerableRoadUsers"], "activeSafetyRate": values["safetyAssist"]}
    report = {"agency": "Euro-NCAP", "protocolVersion": f"{protocol}版欧规五星规程",
              "testedTrim": f"欧规 {make} {model}" + (f"（{variant}）" if variant else ""),
              "ncapScores": fields, "reportUrl": final_url}
    # A rating year alone does not establish the publication year.
    if published not in (None, ""):
        report["testYear"] = int(published)
    return report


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
IIHS_AWARD_ICON = re.compile(r"tsp(Plus)?20[0-9]{2}\.svg")
CSS_IMAGE_URL = re.compile(r"""\burl\(\s*(["']?)([^"'\s()]+)\1\s*\)""", re.I)


def _outside_iihs_report(node, report_url):
    if (node.name in ("aside", "nav", "footer", "template", "dialog")
            or {"sidebar", "footer", "related", "related-vehicles"}.intersection(node.get("class", []))
            or node.get("role") in ("complementary", "navigation", "contentinfo", "banner")
            or node.has_attr("hidden") or node.get("aria-hidden") == "true"
            or re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)\b", node.get("style", ""), re.I)):
        return True
    if node.name == "a" and node.get("href"):
        target = urljoin(report_url, node["href"]).partition("#")[0]
        return target.rstrip("/") != report_url.rstrip("/")
    return False


def _iihs_vehicle_heading(heading, title):
    label = clean_text(heading.get_text(" "))
    vehicle = clean_text(re.sub(r"Top Safety Pick\s*\+?", "", label, flags=re.I)).casefold()
    # Preserve model variants. A heading may omit the leading year or the
    # report's body style, but a shorter model name is not interchangeable.
    full = clean_text(title).casefold()
    model = re.sub(r"^20[0-9]{2} ", "", full)
    return bool(re.search("[a-z]", vehicle)) and any(
        vehicle == name or vehicle == re.sub(r" [24]-door (?:sedan|suv|hatchback|wagon|coupe)$", "", name)
        for name in (full, model)
    )


def iihs_award(soup, report_url, title):
    # A dedicated main report badge or a badge paired with the vehicle heading.
    # Without a main landmark, never treat a site-wide badge as a vehicle award.
    main = soup.select_one("main, [role=main]")
    report_heading = (main or soup).find("h1")
    awards = set()
    for badge in (main or soup).select(".tsp-award, h1 .tsp, h1 span[style*='tsp'], h1 img[src*='tsp']"):
        if any(_outside_iihs_report(node, report_url) for node in (badge, *badge.parents, *badge.find_all(True))):
            continue
        heading = badge.find_parent("h1")
        if heading is None:
            block = badge.parent if badge.parent.name == "a" else badge
            container = block.parent
            # A later section (e.g. related models) ends the vehicle heading's scope.
            previous = block.find_previous_sibling(["h1", "h2", "h3", "h4", "h5", "h6"])
            if previous is not None and previous.name != "h1":
                continue
            headings = container.find_all("h1", recursive=False)
            if len(headings) > 1 or (not headings and container is not main):
                continue
            heading = headings[0] if headings else None
        if heading is not report_heading or (heading is not None and not _iihs_vehicle_heading(heading, title)):
            continue
        icons = [badge, *badge.select("img, [style]")]
        for label in [badge.get_text(" "), *(icon.get("alt") for icon in icons)]:
            if match := re.fullmatch(r"Top Safety Pick\s*(\+)?", clean_text(label), re.I):
                awards.add("TSP+" if match[1] else "TSP")
        for icon in icons:
            urls = [m[2] for m in CSS_IMAGE_URL.finditer(icon.get("style", ""))]
            if icon.name == "img":
                urls.append(icon.get("src", ""))
            for url in urls:
                try:
                    filename = urlsplit(url).path.rsplit("/", 1)[-1]
                except ValueError:
                    continue
                if match := IIHS_AWARD_ICON.fullmatch(filename):
                    awards.add("TSP+" if match[1] else "TSP")
    if len(awards) > 1:
        raise ValueError("IIHS 奖项标识冲突，请人工核对")
    return next(iter(awards), None)


def parse_iihs_page(expected_url, url, html_text):
    soup = BeautifulSoup(html_text, "html.parser")
    check_page(soup, "IIHS", expected_url, url)
    title = clean_text(soup.title.get_text()) if soup.title else ""
    year = url.rstrip("/").split("/")[-1]
    if not in_observation_window(year) or not re.search(rf"\b{year}\b", title):
        raise ValueError("IIHS 年款与报告地址不符或超出范围")
    award = iihs_award(soup, url, title)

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
    source_rows = []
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
            if len(cells) == 2 and map_iihs_grade(val) != "N/A":
                source_rows.append([current_section, label, val])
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

    iihs_summary: dict[str, Any] = {
        "smallOverlapFront": small_overlap,
        "moderateOverlapFront": moderate_overlap,
        "sideImpact": side_impact,
        "crashPrevention": crash_prev,
    }
    if award:
        iihs_summary["award"] = award
    if headlights != "N/A":
        iihs_summary["headlights"] = headlights

    # The URL documents a model year, not the publication year (testYear).
    return ({"agency": "IIHS", "testedTrim": f"美规 {title}",
             "iihsSummary": iihs_summary, "reportUrl": url},
            {"modelYear": int(year), "ratingRows": source_rows})


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(
        f"只读核对 Euro-NCAP / IIHS {OBSERVATION_YEARS[0]}–{OBSERVATION_YEARS[1]} 官方成绩和既有报告"))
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
    original = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    available = {car["id"] for car in original["cars"]} - load_blacklist_ids()
    agencies = []
    observations = []
    failed = 0
    with httpx.Client(headers=BASE_HEADERS, follow_redirects=True) as client:
        for name, agency, mapping in (("euroncap", "Euro-NCAP", EURONCAP_CAR_MAP),
                                      ("iihs", "IIHS", IIHS_CAR_MAP)):
            if name not in args.agencies:
                continue
            agencies.append(agency)
            index = fetch_euroncap_index(client) if agency == "Euro-NCAP" else None
            selected = [(cid, ref) for cid, ref in mapping.items() if cid in available][:args.limit]
            for idx, (cid, ref) in enumerate(selected):
                try:
                    if agency == "Euro-NCAP":
                        if ref not in index:
                            raise ValueError(f"Euro-NCAP 报告 {ref} 缺失或年份超出核对范围，请人工核对")
                        item = index[ref]
                        if not re.fullmatch("[0-9]+", ref) or str(item["id"]) != ref:
                            raise ValueError("Euro-NCAP 映射与列表 ID 不符")
                        url = build_euroncap_url(item)
                    else:
                        url = IIHS_BASE + ref
                    response = request_with_retry(client, url)
                    if response.status_code != 200:
                        raise ValueError(f"HTTP {response.status_code}")
                    if agency == "Euro-NCAP":
                        report = parse_euroncap_record(item, str(response.url), response.text)
                        evidence = {"assessmentId": ref, "ratingYear": item.get("ratingYear"),
                                    "publicationYear": item.get("publicationYear"),
                                    "protocolYear": item["protocol"]["protocolYear"], "pillars": {
                            key: p["normalisedScore"] for key, p in item["pillars"].items()}}
                    else:
                        report, evidence = parse_iihs_page(url, str(response.url), response.text)
                    observations.append({"report": report, "mappedCarId": cid, "sourceEvidence": evidence})
                    print(f"[{agency} {idx + 1}/{len(selected)}] {cid} | {report['testedTrim']}")
                except Exception as exc:
                    failed += 1
                    print(f"[失败] {agency} {cid}: {exc}")
                if idx + 1 < len(selected):
                    time.sleep(random.uniform(args.delay_min, args.delay_max))
    if failed or not all(any(o["report"]["agency"] == a for o in observations) for a in agencies):
        raise SystemExit("海外机构无有效结果或请求不完整，未生成候选。")
    output.finish_reports(original, observations, scope={"agencies": agencies, "yearRange": list(OBSERVATION_YEARS),
                          "limit": args.limit, "mappedCarsOnly": True}, restricted=len(agencies) != 2)


if __name__ == "__main__":
    main()
