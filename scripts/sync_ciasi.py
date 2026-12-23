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
import hashlib
import json
import math
import random
import re
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag

from candidate_output import Candidates, add_options
from catalog_guard import report_key

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
BLACKLIST_JSON = ROOT / "scripts" / "discontinued_blacklist.json"

DEFAULT_MIN_YEAR = 2021
DEFAULT_MAX_YEAR = 2026
MIN_VALID_YEAR = 2017
MAX_VALID_YEAR = 2100

ALLOWED_OFFICIAL_HOST = "www.ciasi.org.cn"
LIST_API_URL = "https://www.ciasi.org.cn/get_products_list.html"
LIST_REFERER = "https://www.ciasi.org.cn/products/list-492.html"
SHOW_URL_TEMPLATE = "https://www.ciasi.org.cn/products/show-{show_id}.html"

BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

RETRYABLE_STATUS_CODES = {403, 429, 500, 502, 503, 504}
REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}
REAL_GRADES = {"G+", "G", "A", "M", "P"}
EXPLICIT_NA_MARKERS = {"", "-", "--", "—", "/", "N/A", "NA", "不涉及", "无", "不适用"}

ICON_GRADE_MAP = {
    "/assets/img/car/level1/1.png": "G+",
    "/assets/img/car/level1/2.png": "G",
    "/assets/img/car/level1/3.png": "A",
    "/assets/img/car/level1/4.png": "M",
    "/assets/img/car/level1/5.png": "P",
    "/assets/img/car/1.png": "G",
    "/assets/img/car/2.png": "A",
    "/assets/img/car/3.png": "M",
    "/assets/img/car/4.png": "P",
    "/assets/img/car/levelold/G.png": "G",
    "/assets/img/car/levelold/A.png": "A",
    "/assets/img/car/levelold/M.png": "M",
    "/assets/img/car/levelold/P.png": "P",
    "/assets/img/car/G+.png": "G+",
    "/assets/img/car/G.png": "G",
    "/assets/img/car/A.png": "A",
    "/assets/img/car/M.png": "M",
    "/assets/img/car/P.png": "P",
}

SUB_ITEM_MAP = {
    "驾驶员侧正面25%偏置碰撞": "driverSmallOverlap25",
    "乘员侧正面25%偏置碰撞": "passengerSmallOverlap25",
    "侧面碰撞": "sideImpact",
    "车顶强度": "roofStrength",
    "座椅/头枕": "whiplashSeats",
}
COMPARABLE_DETAIL_GRADE_KEYS = tuple(SUB_ITEM_MAP.values())
UNCOMPARABLE_DETAIL_GRADE_KEYS = ("aebCarToCar", "aebVulnerableRoadUsers")

# Category names identify observations only. They are not a physical inventory.
AIRBAG_ITEMS = frozenset({
    "驾驶员正面气囊", "前排乘员正面气囊", "前排侧气囊", "后排侧气囊",
    "前/后排侧气帘", "前排中间气囊", "驾驶席膝部气囊", "副驾驶席膝部气囊",
})

# 历史人工映射仅作为候选审核提示（不可用于删除历史报告、替代身份确认或自动写入正式车型）
EXISTING_CAR_SHOW_IDS: dict[str, list[int]] = {
    "li-auto-l6-2024": [974],
    "xiaomi-su7-2024": [881],
    "aito-m9-2024": [977],
    "vw-passat-2024": [979],
    "zeekr-001-2024": [767],
    "leapmotor-c16-2024": [906],
    "tesla-model-y-2024": [1013, 784],
    "honda-civic-2023": [743],
    "nissan-sylphy-2024": [755],
}

UNKNOWN_BRAND_MARKERS = {"", "-", "--", "未知", "unknown", "n/a", "无", "待核实", "待补充"}
EMPTY_MODEL_MARKERS = {"", "-", "--", "n/a", "无"}

OUT_OF_SCOPE_VEHICLE_MARKERS = (
    "皮卡",
    "货车",
    "卡车",
    "轻卡",
    "微卡",
    "商用车",
    "客车",
    "轻客",
)
SEDAN_LEVEL_MARKERS = (
    "轿车",
    "SEDAN",
    "三厢",
    "两厢",
    "掀背",
    "旅行车",
    "轿跑",
    "微型车",
    "小型车",
    "紧凑型车",
    "中型车",
    "中大型车",
    "大型车",
    "微车",
)

BRAND_ALIAS_MAP: dict[str, str] = {
    "梅赛德斯-奔驰": "奔驰",
    "北京奔驰": "奔驰",
    "东风日产": "日产",
    "上汽飞凡": "飞凡",
    "极石牌": "极石",
    "精灵": "smart",
    "玛斯丹": "福特",
    "长安福特": "福特",
    "合众": "哪吒",
    "一汽大众": "大众",
    "一汽-大众": "大众",
    "上汽大众": "大众",
    "一汽丰田": "丰田",
    "广汽丰田": "丰田",
    "广汽本田": "本田",
    "东风本田": "本田",
    "华晨宝马": "宝马",
    "一汽奥迪": "奥迪",
    "上汽奥迪": "奥迪",
    "上汽通用别克": "别克",
    "上汽通用凯迪拉克": "凯迪拉克",
    "北京现代": "现代",
    "长安马自达": "马自达",
    "广汽传祺": "传祺",
    "上汽大通": "大通",
    "吉利汽车": "吉利",
}

# 特定子品牌/车系纠偏：(raw_brand, raw_model) -> (norm_brand, norm_model)
MODEL_OVERRIDE_MAP: dict[tuple[str, str], tuple[str, str]] = {
    ("赛力斯", "问界M9"): ("问界", "问界 M9"),
    ("赛力斯", "问界M8"): ("问界", "问界 M8"),
    ("赛力斯", "问界M7"): ("问界", "问界 M7"),
    ("奇瑞", "智界R7"): ("智界", "智界 R7"),
    ("华彰", "享界S9T"): ("享界", "享界 S9T"),
    ("长安", "深蓝S09"): ("深蓝", "深蓝 S09"),
    ("埃安", "昊铂HT"): ("昊铂", "昊铂 HT"),
    ("魏牌", "坦克300"): ("坦克", "坦克 300"),
    ("玛斯丹", "Mach-E"): ("福特", "福特电马 Mach-E"),
    ("萤火虫", "firefly萤火虫"): ("萤火虫", "firefly 萤火虫"),
    ("精灵", "smart #3"): ("smart", "smart #3"),
    ("极氪", "极氪001"): ("极氪", "极氪 001"),
    ("零跑", "零跑C11"): ("零跑", "零跑 C11"),
    ("领克", "领克03"): ("领克", "领克 03"),
    ("领克", "领克05"): ("领克", "领克 05"),
    ("领克", "领克09"): ("领克", "领克 09"),
    ("极石牌", "极石01"): ("极石", "极石 01"),
    ("阿维塔", "阿维塔12"): ("阿维塔", "阿维塔 12"),
    ("别克", "别克世纪"): ("别克", "世纪"),
    ("合众", "哪吒S"): ("哪吒", "哪吒 S"),
}

BRAND_SLUG_MAP: dict[str, tuple[str, str]] = {
    "大众": ("vw", "VW"),
    "零跑": ("leapmotor", "LP"),
    "乐道": ("onvo", "ONVO"),
    "理想": ("li-auto", "LI"),
    "长安": ("changan", "CA"),
    "深蓝": ("deepal", "SL"),
    "丰田": ("toyota", "TY"),
    "本田": ("honda", "HD"),
    "腾势": ("denza", "DZ"),
    "奥迪": ("audi", "AD"),
    "奇瑞": ("chery", "CR"),
    "智界": ("luxeed", "LX"),
    "领克": ("lynkco", "LK"),
    "小鹏": ("xpeng", "XP"),
    "蔚来": ("nio", "NIO"),
    "问界": ("aito", "AT"),
    "尚界": ("shangjie", "SJ"),
    "方程豹": ("fangchengbao", "FCB"),
    "奔驰": ("mercedes", "MB"),
    "小米": ("xiaomi", "XM"),
    "特斯拉": ("tesla", "TS"),
    "享界": ("stelato", "ST"),
    "宝马": ("bmw", "BMW"),
    "昊铂": ("hyptec", "HT"),
    "江淮": ("jac", "JAC"),
    "智己": ("im", "IM"),
    "比亚迪": ("byd", "BYD"),
    "大通": ("maxus", "MX"),
    "马自达": ("mazda", "MZ"),
    "日产": ("nissan", "NS"),
    "萤火虫": ("firefly", "FF"),
    "飞凡": ("rising", "FF"),
    "起亚": ("kia", "KIA"),
    "传祺": ("gac", "GAC"),
    "哪吒": ("neta", "NZ"),
    "岚图": ("voyah", "VY"),
    "smart": ("smart", "SM"),
    "别克": ("buick", "BK"),
    "福特": ("ford", "FD"),
    "星途": ("exeed", "EX"),
    "极石": ("rox", "ROX"),
    "阿维塔": ("avatr", "AV"),
    "红旗": ("hongqi", "HQ"),
    "魏牌": ("wey", "WEY"),
    "坦克": ("tank", "TK"),
    "现代": ("hyundai", "HY"),
    "欧拉": ("ora", "ORA"),
    "极氪": ("zeekr", "ZK"),
    "荣威": ("roewe", "RW"),
    "北京": ("baic", "BJ"),
    "讴歌": ("acura", "AC"),
    "雪铁龙": ("citroen", "CT"),
    "哈弗": ("haval", "HV"),
    "启辰": ("venucia", "VN"),
    "天际": ("enovate", "EN"),
}

MODEL_SLUG_MAP: dict[str, str] = {
    "朗逸Pro": "lavida-pro",
    "朗逸新锐": "lavida-xr",
    "探岳L": "tayron-l",
    "迈腾": "magotan",
    "帕萨特Pro": "passat-pro",
    "帕萨特": "passat",
    "凌渡L": "lamando-l",
    "途昂": "teramont",
    "卡罗拉锐放": "corolla-cross",
    "锋兰达": "frontlander",
    "赛那": "sienna",
    "皇冠 陆放": "crown-kluger",
    "凌尚": "levin-gt",
    "凌放": "harrier",
    "威兰达": "wildlander",
    "RAV4荣放": "rav4",
    "皓影": "breeze",
    "雅阁": "accord",
    "型格": "integra",
    "思域": "civic",
    "欧尚Z6": "oshan-z6",
    "星越L": "xingyue-l",
    "遥光": "yaoguang",
    "瑶光": "yaoguang",
    "瑞风RF8": "refine-rf8",
    "嘉悦A5": "jiayue-a5",
    "宋L": "song-l",
    "海豹": "seal",
    "护卫舰07": "frigate-07",
    "汉EV": "han-ev",
    "宋PLUS": "song-plus",
    "大家9": "mifa-9",
    "问界 M9": "m9",
    "问界 M8": "m8",
    "问界 M7": "m7",
    "智界 R7": "r7",
    "享界 S9T": "s9t",
    "深蓝 S09": "s09",
    "昊铂 HT": "ht",
    "钛7": "tai-7",
    "E级": "e-class",
    "C级": "c-class",
    "A级": "a-class",
    "firefly 萤火虫": "firefly",
    "探陆": "pathfinder",
    "逍客": "qashqai",
    "艾睿雅": "ariya",
    "轩逸": "sylphy",
    "奇骏": "x-trail",
    "狮铂拓界": "sportage",
    "沐飒": "mufasa",
    "伊兰特": "elantra",
    "胜达": "santa-fe",
    "追光": "passion",
    "锐界L": "edge-l",
    "蒙迪欧": "mondeo",
    "锐际": "escape",
    "福特电马 Mach-E": "mach-e",
    "蓝山": "lanshan",
    "坦克 300": "tank-300",
    "好猫": "good-cat",
    "影豹": "empow",
    "阿维塔 12": "12",
    "天逸C5 AIRCROSS": "c5-aircross",
    "世纪": "century",
    "君威": "regal",
    "昂科威": "envision",
    "GL8 ES 陆尊": "gl8-es",
    "魔方": "mofang",
    "阿特兹": "atenza",
    "领克 03": "03",
    "领克 05": "05",
    "领克 09": "09",
    "哪吒 S": "s",
    "极石 01": "01",
    "星": "star",
    "smart #3": "hash-3",
}

def load_blacklist() -> tuple[set[str], set[tuple[str, str]], set[int]]:
    if not BLACKLIST_JSON.exists():
        return set(), set(), set()
    raw = json.loads(BLACKLIST_JSON.read_text(encoding="utf-8"))
    ids = set(raw.get("carIds", []))
    models = {(str(p[0]), str(p[1])) for p in raw.get("models", []) if len(p) == 2}
    show_ids = {int(s) for s in raw.get("ciasiShowIds", [])}
    return ids, models, show_ids


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def deterministic_id(prefix: str, payload: Any) -> str:
    digest = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()[:16]
    return f"{prefix}-{digest}"


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _validate_official_origin(url: str) -> str:
    if not isinstance(url, str) or not url or re.search(r"[\x00-\x20\x7f\\]", url):
        raise ValueError(f"C-IASI 官方请求 URL 非法: {url!r}")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() != ALLOWED_OFFICIAL_HOST:
        raise ValueError(f"禁止请求非 C-IASI 官方域名或非 HTTPS 地址: {url!r}")
    return url


def parse_and_validate_ciasi_url(
    raw_url: str | None, *, base_url: str = LIST_REFERER
) -> tuple[int, str]:
    """
    Strictly parse and validate a raw C-IASI report URL (official absolute HTTPS or safe
    official relative path). Rejects external domains, http://, query/fragment, show-0,
    and leading-zero show IDs.
    """
    if not isinstance(raw_url, str) or not raw_url:
        raise ValueError("C-IASI 报告 URL 缺失或为空")
    candidate = raw_url.strip()
    if not candidate or re.search(r"[\x00-\x20\x7f?#\\]", candidate):
        raise ValueError(f"C-IASI 报告 URL 非法: {raw_url!r}")
    if candidate.startswith("//"):
        raise ValueError(f"C-IASI 报告 URL 禁止无协议相对域名: {raw_url!r}")

    split_raw = urlsplit(candidate)
    # urljoin normalizes dot segments. The official resource grammar needs no escapes.
    if "%" in candidate or "//" in split_raw.path or any(part in (".", "..") for part in split_raw.path.split("/")):
        raise ValueError(f"C-IASI 报告链接包含异常编码或路径段: {raw_url!r}")
    if split_raw.scheme:
        if split_raw.scheme.lower() != "https" or split_raw.netloc.lower() != ALLOWED_OFFICIAL_HOST:
            raise ValueError(f"C-IASI 报告链接指向非官方域名或非 HTTPS: {raw_url!r}")
        resolved = candidate
    else:
        if not (candidate.startswith("/products/") or candidate.startswith("show-")):
            raise ValueError(f"C-IASI 报告相对链接路径不受支持: {raw_url!r}")
        resolved = urljoin(base_url, candidate)

    parsed = urlsplit(resolved)
    if (
        parsed.scheme.lower() != "https"
        or parsed.netloc.lower() != ALLOWED_OFFICIAL_HOST
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(f"C-IASI 报告链接校验失败: {raw_url!r}")

    match = re.fullmatch(r"/products/show-([0-9]+)\.html", parsed.path)
    if not match:
        raise ValueError(f"C-IASI 报告链接不符合官方报告路径格式: {raw_url!r}")
    raw_num = match.group(1)
    if raw_num == "0":
        raise ValueError("C-IASI 报告 ID 非正整数: show-0")
    if raw_num.startswith("0"):
        raise ValueError(f"C-IASI 报告 ID 含前导零: show-{raw_num}")
    show_id = int(raw_num)
    if show_id <= 0:
        raise ValueError(f"C-IASI 报告 ID 非法: show-{raw_num}")

    canonical = SHOW_URL_TEMPLATE.format(show_id=show_id)
    key = report_key({"agency": "C-IASI", "reportUrl": canonical})
    if key != f"C-IASI:{show_id}":
        raise ValueError(f"C-IASI 报告身份校验失败: {raw_url!r} -> {key}")
    return show_id, canonical


def _validate_show_id_and_url(show_id: int | None, report_url: str | None) -> str:
    if not isinstance(show_id, int) or isinstance(show_id, bool) or show_id <= 0:
        raise ValueError(f"C-IASI 报告 ID 非法: {show_id!r}")
    if not isinstance(report_url, str) or not report_url.strip():
        raise ValueError(f"C-IASI 报告 URL 缺失，禁止无依据自动补全: show-{show_id}")
    parsed_id, _ = parse_and_validate_ciasi_url(report_url)
    if parsed_id != show_id:
        raise ValueError(f"C-IASI 报告身份与官方 URL 不一致: show_id={show_id}, url={report_url}")
    return f"C-IASI:{show_id}"


def request_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
    max_retries: int = 3,
    expected_show_id: int | None = None,
    max_redirects: int = 3,
) -> httpx.Response:
    """
    Send GET request with official-origin enforcement, bounded validated redirects,
    and exponential backoff retry on transient errors. Never follows redirects to
    unverified external domains or different report IDs.
    """
    current_url = _validate_official_origin(url)
    if expected_show_id is not None:
        parsed_id, _ = parse_and_validate_ciasi_url(current_url)
        if parsed_id != expected_show_id:
            raise ValueError(
                f"C-IASI 请求 URL 与目标报告身份不一致: expected=show-{expected_show_id}, url={current_url}"
            )

    current_params = params
    base_delay = 1.5
    redirects_followed = 0

    while True:
        last_exc: Exception | None = None
        resp: httpx.Response | None = None
        for attempt in range(max_retries + 1):
            try:
                resp = client.get(
                    current_url,
                    params=current_params,
                    headers=headers,
                    timeout=timeout,
                )
                if resp.status_code in RETRYABLE_STATUS_CODES:
                    if attempt < max_retries:
                        wait_s = base_delay * (2**attempt) + random.uniform(0.3, 1.0)
                        print(
                            f"  [重试] HTTP {resp.status_code} ({current_url}), "
                            f"{wait_s:.1f}s 后重试 ({attempt + 1}/{max_retries})"
                        )
                        time.sleep(wait_s)
                        continue
                    resp.raise_for_status()
                break
            except (
                httpx.TimeoutException,
                httpx.NetworkError,
                httpx.RemoteProtocolError,
            ) as exc:
                last_exc = exc
                if attempt < max_retries:
                    wait_s = base_delay * (2**attempt) + random.uniform(0.3, 1.0)
                    print(
                        f"  [重试] {type(exc).__name__} ({current_url}), "
                        f"{wait_s:.1f}s 后重试 ({attempt + 1}/{max_retries})"
                    )
                    time.sleep(wait_s)
                    continue
                raise

        if resp is None:
            assert last_exc is not None
            raise last_exc

        if resp.status_code in REDIRECT_STATUS_CODES:
            location = resp.headers.get("location") if hasattr(resp, "headers") else None
            if not isinstance(location, str) or not location.strip():
                raise ValueError(f"C-IASI HTTP {resp.status_code} 重定向缺少 Location 头")
            if redirects_followed >= max_redirects:
                raise ValueError(f"C-IASI 重定向次数超限 ({max_redirects})")
            if expected_show_id is not None:
                redirected_id, next_url = parse_and_validate_ciasi_url(location, base_url=current_url)
                if redirected_id != expected_show_id:
                    raise ValueError(
                        f"C-IASI 详情页重定向改变了报告身份: expected=show-{expected_show_id}, target=show-{redirected_id}"
                    )
            else:
                path = urlsplit(location).path
                if "%" in path or location.startswith("//") or any(part in (".", "..") for part in path.split("/")):
                    raise ValueError("C-IASI 列表重定向路径异常")
                next_url = _validate_official_origin(urljoin(current_url, location.strip()))
            current_url = next_url
            current_params = None
            redirects_followed += 1
            continue

        # Guard final response URL identity when client returned a real URL.
        resp_url = getattr(resp, "url", None)
        if resp_url is not None:
            resp_url_str = str(resp_url)
            if resp_url_str.startswith(("http://", "https://")):
                _validate_official_origin(resp_url_str)
                if expected_show_id is not None:
                    final_id, _ = parse_and_validate_ciasi_url(resp_url_str)
                    if final_id != expected_show_id:
                        raise ValueError(
                            f"C-IASI 详情页最终响应身份不一致: expected=show-{expected_show_id}, final={resp_url_str}"
                        )
        return resp


def parse_grade_cell_detailed(cell: Tag) -> dict[str, Any]:
    """Keep simultaneous image, alternative text and visible grade observations."""
    images = cell.find_all("img")
    sources = [str(img.get("src") or "").strip() for img in images]
    raw_text = clean_text(cell.get_text(" "))
    labels = [str(img.get("alt") or "").strip() for img in images]
    values = [ICON_GRADE_MAP.get(urlsplit(src).path) for src in sources]
    for label in [raw_text, *labels]:
        if not label:
            continue
        if label.upper() in EXPLICIT_NA_MARKERS:
            values.append("N/A")
        else:
            for word in re.split(r"[\s、,，/]+", label.upper()):
                values.append(word if word in REAL_GRADES else None)
    if not values:
        values.append("N/A")
    grades = sorted({v for v in values if v})
    if len(grades) > 1:
        status = "conflict"
    elif None in values:
        status = "unrecognized"
    else:
        status = "explicit_na" if grades == ["N/A"] else "valid"
    return {
        "grade": grades[0] if status in {"valid", "explicit_na"} else None,
        "grades": grades, "status": status, "rawText": raw_text,
        "rawImgSrc": sources[0] if sources else None, "rawImgSources": sources, "rawAlt": labels,
    }


def classify_vehicle_level(level_text: str) -> tuple[str | None, str, str | None]:
    """
    Classify C-IASI vehicle level without defaulting unknown values to 'sedan'.
    Returns (body_type, status, out_of_scope_reason):
    - ('suv'|'mpv'|'sedan', 'recognized', None)
    - (None, 'out_of_scope', 'out_of_scope_vehicle_type:<marker>')
    - (None, 'unknown', None)
    """
    raw = clean_text(level_text)
    upper = raw.upper()
    for marker in OUT_OF_SCOPE_VEHICLE_MARKERS:
        if marker in upper:
            return None, "out_of_scope", f"out_of_scope_vehicle_type:{marker}"
    if "MPV" in upper:
        return "mpv", "recognized", None
    if "SUV" in upper:
        return "suv", "recognized", None
    for marker in SEDAN_LEVEL_MARKERS:
        if marker in upper:
            return "sedan", "recognized", None
    return None, "unknown", None


_BOILERPLATE_ATTR_RE = re.compile(
    r"(?:^|[\s_-])(?:nav|navbar|footer|foot|sidebar|side-bar|menu|breadcrumb|"
    r"history|related|other-report|dropdown|rule-list|rule-nav|link-list|banner)(?:$|[\s_-])",
    re.IGNORECASE,
)


def _remove_non_report_nodes(container: Tag) -> Tag:
    clone = BeautifulSoup(str(container), "html.parser")
    for tag in clone.find_all(["nav", "footer", "aside", "script", "style", "noscript"]):
        tag.decompose()
    for tag in list(clone.find_all(True)):
        if tag.attrs is None:
            continue
        classes = " ".join(tag.get("class") or [])
        el_id = str(tag.get("id") or "")
        if _BOILERPLATE_ATTR_RE.search(classes) or _BOILERPLATE_ATTR_RE.search(el_id):
            tag.decompose()
    return clone


_HISTORICAL = re.compile(r"上一代|上代|历年|历史|往期|早期|旧版对比|其他车型|相关车型|其他测评|历届|上一款|旧款")
_PROTOCOL = re.compile(r"(?:C-IASI\s*)?(20\d{2})\s*(?:年\s*)?版(?:测评|评价|测试)?规程", re.I)


def extract_protocol_declarations(
    text: str, *, source_region: str = "unspecified"
) -> list[dict[str, Any]]:
    """Only explicit applicability or an unambiguous report/table caption can bind a rule."""
    text = clean_text(text)
    declarations = []
    for clause in re.split(r"[。；;，,\n]+", text):
        clause = clause.strip()
        if not re.search(r"规程|C-IASI\s*\S+版", clause, re.I):
            continue
        historical = bool(_HISTORICAL.search(clause)) and not re.search(r"本次|本报告|当前", clause)
        negative = re.search(r"不|未|否|待发布|拟|下载|切换|一览|参考|或|可能|[?？]", clause)
        matches = list(_PROTOCOL.finditer(clause))
        marked = _PROTOCOL.sub("RULE", clause)
        applies = re.fullmatch(
            r"(?:本报告|本次|该报告|本车)?\s*(?:适用|采用|依据|按照)(?:规程)?\s*[:：]?\s*RULE"
            r"(?:\s*(?:和|及|、|与)\s*RULE)*(?:进行测评|测评)?", marked
        )
        caption = re.fullmatch(r"RULE\s*(?:测评|测试|评价)结果", marked)
        table = source_region == "list_table_title" and re.fullmatch(
            r"(?:RULE\s*20\d{2}年度?(?:测评|测试)?(?:结果)?|20\d{2}年度?(?:测评|测试)?(?:结果)?\s*[（(]RULE[）)])",
            marked,
        )
        # Legacy callers may supply a structured protocolVersion string directly.
        structured = source_region in {"list_table", "detail_report"} and marked == "RULE"
        accepted = not historical and not negative and (applies or caption or table or structured)
        values = [f"{m[1]}版规程" for m in matches] if accepted else [None]
        for version in values:
            declarations.append({
                "text": text, "normalized": version, "sourceRegion": source_region,
                "recognized": version is not None, "historical": historical,
            })
    return declarations


def _coerce_declarations(
    items: list[Any] | None, *, default_region: str
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in items or []:
        if isinstance(item, dict):
            result.append(
                {
                    "text": str(item.get("text") or ""),
                    "normalized": item.get("normalized"),
                    "historical": bool(item.get("historical")),
                    "sourceRegion": str(item.get("sourceRegion") or default_region),
                    "recognized": bool(item.get("recognized", item.get("normalized") is not None)),
                }
            )
        elif isinstance(item, str) and item.strip():
            extracted = extract_protocol_declarations(item, source_region=default_region)
            if extracted:
                result.extend(extracted)
            else:
                result.append(
                    {
                        "text": clean_text(item),
                        "normalized": None,
                        "sourceRegion": default_region,
                        "recognized": False,
                    }
                )
    return result


def resolve_protocol(
    list_protocols: list[Any] | None,
    detail_protocols: list[Any] | None,
) -> dict[str, Any]:
    """Resolve official protocol solely from report-bound explicit declarations."""
    list_decls = _coerce_declarations(list_protocols, default_region="list_table")
    detail_decls = _coerce_declarations(detail_protocols, default_region="detail_report")
    all_decls = list_decls + detail_decls
    # Deduplicate raw declarations deterministically.
    dedup_map: dict[tuple[str, str, str, bool, bool], dict[str, Any]] = {}
    for d in all_decls:
        k = (d["sourceRegion"], d["text"], d["normalized"] or "", d["recognized"], d.get("historical", False))
        dedup_map[k] = d
    raw_decls = [dedup_map[k] for k in sorted(dedup_map)]

    recognized_list = sorted({d["normalized"] for d in list_decls if d["recognized"] and d["normalized"]})
    recognized_detail = sorted({d["normalized"] for d in detail_decls if d["recognized"] and d["normalized"]})
    recognized_all = sorted(set(recognized_list) | set(recognized_detail))
    unrecognized = [d for d in raw_decls if not d["recognized"] and not d.get("historical")]

    if len(recognized_all) > 1:
        return {
            "version": None,
            "status": "conflict",
            "parseStatus": "conflicting_declarations",
            "source": "conflict",
            "rawValues": recognized_all,
            "rawDeclarations": raw_decls,
            "inferredFromYear": False,
        }
    if len(recognized_all) == 1 and unrecognized:
        return {
            "version": None,
            "status": "unknown",
            "parseStatus": "ambiguous_with_unrecognized",
            "source": "ambiguous",
            "rawValues": recognized_all,
            "rawDeclarations": raw_decls,
            "inferredFromYear": False,
        }
    if len(recognized_all) == 1:
        if recognized_list and recognized_detail:
            source = "list_and_detail"
        elif recognized_detail:
            source = "detail_page"
        else:
            source = "list_page"
        return {
            "version": recognized_all[0],
            "status": "official",
            "parseStatus": "recognized",
            "source": source,
            "rawValues": recognized_all,
            "rawDeclarations": raw_decls,
            "inferredFromYear": False,
        }
    if unrecognized:
        return {
            "version": None,
            "status": "unknown",
            "parseStatus": "unrecognized_declaration",
            "source": "unrecognized",
            "rawValues": [],
            "rawDeclarations": raw_decls,
            "inferredFromYear": False,
        }
    return {
        "version": None,
        "status": "unknown",
        "parseStatus": "missing",
        "source": "none",
        "rawValues": [],
        "rawDeclarations": [],
        "inferredFromYear": False,
    }


def is_unknown_brand(raw_brand: str | None) -> bool:
    cleaned = clean_text(raw_brand or "").casefold()
    return cleaned in UNKNOWN_BRAND_MARKERS


def canonical_brand(brand: str) -> str:
    b = clean_text(brand)
    if b in BRAND_ALIAS_MAP:
        return BRAND_ALIAS_MAP[b]
    return b


def strip_model_star_annotation(raw_model: str) -> tuple[str, bool]:
    """Strip C-IASI high-trim footnote '*' markers from model text while recording presence."""
    cleaned = clean_text(raw_model)
    has_star = ("*" in cleaned) or ("＊" in cleaned)
    stripped = clean_text(re.sub(r"[*＊]+", "", cleaned))
    return stripped, has_star


def normalize_brand_and_model(raw_brand: str, raw_model: str) -> tuple[str, str]:
    b = clean_text(raw_brand)
    m, _ = strip_model_star_annotation(raw_model)
    if (b, m) in MODEL_OVERRIDE_MAP:
        return MODEL_OVERRIDE_MAP[(b, m)]
    b = canonical_brand(b)
    if (b, m) in MODEL_OVERRIDE_MAP:
        return MODEL_OVERRIDE_MAP[(b, m)]
    return b, m


def split_model_base_and_suffix(brand: str, model: str) -> tuple[str, str]:
    """Split a model display string into normalized base name and parenthetical suffix."""
    text, _ = strip_model_star_annotation(model)
    suffix_parts: list[str] = []

    def _collect(match: re.Match[str]) -> str:
        inner = clean_text(match.group(1))
        if inner:
            suffix_parts.append(inner)
        return " "

    without_parens = clean_text(re.sub(r"[（(]([^（）()]+)[）)]", _collect, text))
    norm_brand = canonical_brand(brand)
    if norm_brand and without_parens.casefold().startswith(norm_brand.casefold()):
        remainder = clean_text(without_parens[len(norm_brand):])
        if remainder:
            without_parens = remainder
    # Preserve distinguishing symbols like '+', '#', '-', '.'.
    normalized_base = re.sub(r"\s+", "", without_parens).casefold()
    normalized_suffix = clean_text(" / ".join(suffix_parts))
    return normalized_base, normalized_suffix


def build_slug_id_and_code(
    brand: str,
    model: str,
    year: int,
    used_ids: set[str] | None = None,
    *,
    require_mapped_brand: bool = False,
) -> tuple[str | None, str | None]:
    """
    Build deterministic candidate slug & code using SHA-256 fallback (never Python hash()).
    Preserves meaningful configuration markers ('+' -> '-plus', '#' -> '-hash-').
    When require_mapped_brand=True and brand identity is unmapped/unknown, returns (None, None).
    """
    if is_unknown_brand(brand):
        return None, None
    clean_model, _ = strip_model_star_annotation(model)
    if clean_model.casefold() in EMPTY_MODEL_MARKERS:
        return None, None
    if require_mapped_brand and brand not in BRAND_SLUG_MAP:
        return None, None

    brand_slug, brand_code = BRAND_SLUG_MAP.get(brand, ("car", "CAR"))
    if clean_model in MODEL_SLUG_MAP:
        model_slug = MODEL_SLUG_MAP[clean_model]
    else:
        encoded_markers = (
            clean_model.replace("+", "-plus-")
            .replace("#", "-hash-")
            .replace("&", "-and-")
        )
        ascii_part = re.sub(r"[^a-zA-Z0-9]+", "-", encoded_markers).strip("-").lower()
        # If non-ASCII characters remain alongside generic suffixes, include deterministic hash
        # to avoid collapsing distinct Chinese models that share an ASCII token.
        has_non_ascii = any(ord(ch) > 127 for ch in clean_model)
        if ascii_part and not has_non_ascii:
            model_slug = ascii_part
        else:
            digest = hashlib.sha256(f"{brand}|{clean_model}".encode("utf-8")).hexdigest()[:8]
            model_slug = f"{ascii_part}-{digest}" if ascii_part else f"model-{digest}"

    base_id = f"{brand_slug}-{model_slug}-{year}"
    candidate = base_id
    if used_ids is not None:
        suffix = 2
        while candidate in used_ids:
            candidate = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(candidate)

    code_model = re.sub(r"[^A-Za-z0-9]+", "", model_slug).upper()[:8] or "MOD"
    code = f"{brand_code}-{code_model}-{str(year)[-2:]}"
    return candidate, code


# --- P1-05: Strict type-aware business status & truncation validation ---

def _parse_strict_bool_flag(val: Any, field_name: str) -> bool:
    if type(val) is bool:
        return val
    if type(val) is int:
        if val == 1:
            return True
        if val == 0:
            return False
    if type(val) is str:
        low = val.strip().lower()
        if low in ("true", "1", "yes"):
            return True
        if low in ("false", "0", "no"):
            return False
    raise ValueError(f"C-IASI 列表元数据字段类型或取值非法: {field_name}={val!r}")


def _parse_non_negative_int(val: Any, field_name: str) -> int:
    if type(val) is int and val >= 0:
        return val
    raise ValueError(f"C-IASI 列表数量元数据非法: {field_name}={val!r}")


def _parse_positive_int(val: Any, field_name: str) -> int:
    if type(val) is int and val >= 1:
        return val
    raise ValueError(f"C-IASI 列表分页元数据异常: {field_name}={val!r}")


def _validate_container_business_status(container: dict[str, Any]) -> None:
    for key in ("success", "ok"):
        if key in container and container[key] is not None:
            v = container[key]
            if type(v) is bool:
                if v is not True:
                    raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")
            elif type(v) is int:
                if v != 1:
                    raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")
            elif type(v) is str:
                if v.strip().lower() not in ("true", "1", "ok", "success"):
                    raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")
            else:
                raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")

    for key in ("code", "errcode", "errno", "ret"):
        if key in container and container[key] is not None:
            v = container[key]
            if type(v) is int:
                if v not in (0, 200):
                    raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")
            elif type(v) is str:
                if v.strip() not in ("0", "200"):
                    raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")
            else:
                raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")

    if "status" in container and container["status"] is not None:
        v = container["status"]
        if type(v) is bool:
            if v is not True:
                raise ValueError(f"C-IASI 列表业务响应异常: status={v!r}")
        elif type(v) is int:
            if v not in (0, 1, 200):
                raise ValueError(f"C-IASI 列表业务响应异常: status={v!r}")
        elif type(v) is str:
            if v.strip().lower() not in ("0", "1", "200", "ok", "success"):
                raise ValueError(f"C-IASI 列表业务响应异常: status={v!r}")
        else:
            raise ValueError(f"C-IASI 列表业务响应异常: status={v!r}")

    for key in ("error", "err", "errors"):
        if key in container and container[key] is not None:
            v = container[key]
            if type(v) is bool:
                if v is not False:
                    raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")
            elif type(v) is str:
                if v.strip() != "":
                    raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")
            elif type(v) in (list, dict):
                if len(v) != 0:
                    raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")
            else:
                raise ValueError(f"C-IASI 列表业务响应异常: {key}={v!r}")


def _check_business_payload(payload: Any) -> tuple[dict[str, Any], dict[str, int | None]]:
    if not isinstance(payload, dict):
        raise ValueError("C-IASI 列表业务响应异常")
    _validate_container_business_status(payload)
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("views"), str):
        raise ValueError("C-IASI 列表业务响应异常")
    _validate_container_business_status(data)

    # Check ALL truncation, pagination, full-total, and page-count declarations across both layers.
    full_totals: list[tuple[str, int]] = []
    page_counts: list[tuple[str, int]] = []
    declared_page_sizes: list[tuple[str, int]] = []

    for layer_name, container in (("payload", payload), ("data", data)):
        for flag_key in ("hasMore", "truncated", "hasNext", "more"):
            if flag_key in container and container[flag_key] is not None:
                if _parse_strict_bool_flag(container[flag_key], f"{layer_name}.{flag_key}"):
                    raise ValueError(f"C-IASI 列表响应存在截断: {layer_name}.{flag_key}")
        for end_key in ("isEnd", "isComplete", "finished", "complete"):
            if end_key in container and container[end_key] is not None:
                if not _parse_strict_bool_flag(container[end_key], f"{layer_name}.{end_key}"):
                    raise ValueError(f"C-IASI 列表响应存在截断: {layer_name}.{end_key}=False")
        for pages_key in ("pages", "totalPages", "pageCount"):
            if pages_key in container and container[pages_key] is not None:
                pv = _parse_positive_int(container[pages_key], f"{layer_name}.{pages_key}")
                if pv > 1:
                    raise ValueError(f"C-IASI 列表存在多页未拉取完毕: {layer_name}.{pages_key}={pv}")
        for cur_key in ("page", "currentPage", "current"):
            if cur_key in container and container[cur_key] is not None:
                cv = _parse_positive_int(container[cur_key], f"{layer_name}.{cur_key}")
                if cv > 1:
                    raise ValueError(f"C-IASI 列表分页起始页非第1页: {layer_name}.{cur_key}={cv}")
        if "nextPage" in container and container["nextPage"] is not None:
            nv = container["nextPage"]
            if not (
                (type(nv) is bool and nv is False)
                or (type(nv) is int and nv == 0)
                or (type(nv) is str and nv.strip() in ("", "0", "false", "null"))
            ):
                raise ValueError(f"C-IASI 列表存在下一页未拉取: {layer_name}.nextPage={nv!r}")
        for size_key in ("pageSize", "limit", "perPage"):
            if size_key in container and container[size_key] is not None:
                sv = _parse_positive_int(container[size_key], f"{layer_name}.{size_key}")
                declared_page_sizes.append((f"{layer_name}.{size_key}", sv))
        for total_key in ("total", "totalCount", "totalRows", "recordsTotal"):
            if total_key in container and container[total_key] is not None:
                tv = _parse_non_negative_int(container[total_key], f"{layer_name}.{total_key}")
                full_totals.append((f"{layer_name}.{total_key}", tv))
        for count_key in ("count", "returnedCount", "pageRowCount", "size"):
            if count_key in container and container[count_key] is not None:
                rv = _parse_non_negative_int(container[count_key], f"{layer_name}.{count_key}")
                page_counts.append((f"{layer_name}.{count_key}", rv))

    if len({v for _, v in declared_page_sizes}) > 1:
        raise ValueError(f"C-IASI 列表页大小元数据矛盾: {declared_page_sizes}")
    if len({v for _, v in full_totals}) > 1:
        raise ValueError(f"C-IASI 列表总数声明自相矛盾: {full_totals}")
    if len({v for _, v in page_counts}) > 1:
        raise ValueError(f"C-IASI 列表当前数量声明矛盾: {page_counts}")

    full_total = full_totals[0][1] if full_totals else None
    page_count = page_counts[0][1] if page_counts else None
    page_size = declared_page_sizes[0][1] if declared_page_sizes else None

    if full_total is not None and page_count is not None:
        if page_count > full_total:
            raise ValueError(
                f"C-IASI 列表数量元数据矛盾: returned={page_count} > total={full_total}"
            )
        if page_count < full_total:
            raise ValueError(
                f"C-IASI 列表存在截断: 当前返回 {page_count} 条小于声明总数 {full_total} 条"
            )
    if full_total is not None and page_size is not None and full_total > page_size:
        raise ValueError(
            f"C-IASI 列表存在截断: 声明总数 {full_total} 超过单页容量 {page_size}"
        )

    return data, {"full_total": full_total, "page_count": page_count, "page_size": page_size}


# --- P1-02 & P1-06: Row link extraction, header resolution, test year extraction ---

_INERT_HREF_RE = re.compile(r"^(?:#|javascript\s*:\s*(?:void\(0\)|;?))$", re.IGNORECASE)
_CLICK_TARGET = re.compile(
    r"""(?:(?:window\.)?location(?:\.href)?\s*=\s*(['"])([^'"]+)\1"""
    r"""|(?:window\.)?(?:open|location\.(?:assign|replace))\(\s*(['"])([^'"]+)\3\s*\))\s*;?"""
)


def _extract_row_identity_clues(row: Tag) -> tuple[int, str, list[dict[str, str]]]:
    """Accept literal navigation targets only. Never evaluate script expressions."""
    raw_clues: list[dict[str, str]] = []
    resolved_pairs: set[tuple[int, str]] = set()
    for index, node in enumerate([row, *row.find_all(True)]):
        for attr in ("href", "onclick"):
            if not node.has_attr(attr):
                continue
            value = str(node.get(attr) or "").strip()
            if attr == "onclick":
                match = _CLICK_TARGET.fullmatch(value)
                if not match:
                    raise ValueError(f"C-IASI 无法可靠解析行内导航: {value!r}")
                target = match[2] or match[4]
            else:
                if _INERT_HREF_RE.fullmatch(value):
                    continue
                target = value
            sid, canonical = parse_and_validate_ciasi_url(target)
            raw_clues.append({
                "source": f"{node.name}[{index}].{attr}", "rawUrl": target, "resolvedUrl": canonical,
            })
            resolved_pairs.add((sid, canonical))

    if not resolved_pairs:
        raise ValueError("C-IASI 报告 ID 缺失、非法或重复")
    if len(resolved_pairs) > 1:
        raise ValueError(f"C-IASI 同一行存在冲突的报告链接或身份线索: {sorted(resolved_pairs)}")
    show_id, canonical_url = next(iter(resolved_pairs))
    return show_id, canonical_url, raw_clues


def _classify_header_cell(text: str) -> str | None:
    t = clean_text(text)
    if not t:
        return "benign"
    if "品牌" in t:
        return "brand"
    if "型号" in t or "公告" in t:
        return "model_num"
    if "级别" in t or "类别" in t:
        return "level"
    if "车型" in t or "车系" in t or "车辆名称" in t:
        return "model"
    if t == "生产厂家" or "企业" in t or "厂商" in t or "制造商" in t:
        return "manufacturer"
    if "耐撞" in t or "维修" in t:
        return "crashworthinessAndRepair"
    if "乘员" in t:
        return "occupantSafety"
    if "行人" in t:
        return "pedestrianSafety"
    if "辅助" in t:
        return "safetyAssist"
    if "新能源" in t or "专项" in t:
        return "nev"
    if any(k in t for k in ("序号", "详情", "操作", "备注", "说明", "规程", "时间", "年份", "批次")):
        return "benign"
    return None


_REQUIRED_COLUMNS = (
    "brand",
    "model",
    "model_num",
    "level",
    "manufacturer",
    "crashworthinessAndRepair",
    "occupantSafety",
    "pedestrianSafety",
    "safetyAssist",
)


def _resolve_table_columns(tbl: Tag) -> tuple[dict[str, int], int, list[Tag]]:
    """
    Validate table header structure and resolve columns strictly by header names.
    Never skips row 0 unconditionally and never falls back to unverified fixed indices.
    """
    rows = tbl.select("tr")
    if not rows:
        raise ValueError("C-IASI 列表表格结构异常")

    header_rows: list[Tag] = []
    data_start = 0
    for idx, tr in enumerate(rows):
        ths = tr.find_all("th", recursive=False)
        tds = tr.find_all("td", recursive=False)
        if ths and not tds:
            header_rows.append(tr)
            data_start = idx + 1
        else:
            break

    if not header_rows:
        raise ValueError("C-IASI 列表表格缺少表头，无法确认列结构")

    # Use the bottom-most header row as leaf column headers.
    leaf_ths = header_rows[-1].find_all("th", recursive=False)
    for th in leaf_ths:
        colspan = th.get("colspan")
        if colspan is not None and str(colspan).strip() not in ("", "1"):
            raise ValueError("C-IASI 列表表头包含不受支持的合并列结构")

    col_map: dict[str, int] = {}
    for col_idx, th in enumerate(leaf_ths):
        role = _classify_header_cell(th.get_text())
        if role is None:
            raise ValueError(f"C-IASI 列表表头存在无法识别的列: {clean_text(th.get_text())!r}")
        if role == "benign":
            continue
        if role in col_map:
            raise ValueError(f"C-IASI 列表表头存在重复列角色: {role}")
        col_map[role] = col_idx

    missing_cols = [c for c in _REQUIRED_COLUMNS if c not in col_map]
    if missing_cols:
        raise ValueError(f"C-IASI 列表表头缺少必需列: {missing_cols}")

    data_rows = rows[data_start:]
    for tr in data_rows:
        if tr.find_all("th", recursive=False):
            raise ValueError("C-IASI 列表表体中出现异常表头行")

    return col_map, len(leaf_ths), data_rows


def _extract_table_test_year(tit_text: str) -> tuple[int, list[dict[str, Any]]]:
    """
    Separate test year from protocol year and model year in table title.
    Never fabricates a test year when only a protocol year or model year is present.
    """
    protocol_decls = extract_protocol_declarations(tit_text, source_region="list_table_title")
    residual = re.sub(r"(?:C-IASI\s*)?20\d{2}\s*(?:年\s*)?版(?:测评|评价|测试)?(?:规程)?",
                      " ", tit_text, flags=re.IGNORECASE)
    residual = clean_text(re.sub(r"20\d{2}\s*(?:年\s*)?款", " ", residual))

    years: set[int] = set()
    for m in re.finditer(r"(?<!\d)(\d{4})\s*年(?:度)?", residual):
        years.add(int(m.group(1)))
    if not years:
        standalone = re.fullmatch(r"(\d{4})", residual)
        if standalone:
            years.add(int(standalone.group(1)))

    if not years:
        if protocol_decls:
            raise ValueError("C-IASI 无法识别列表年份: 标题仅含规程年份，缺少测试年份")
        raise ValueError("C-IASI 无法识别列表年份")
    if len(years) > 1:
        raise ValueError(f"C-IASI 无法识别列表年份: 标题包含多个冲突测试年份 {sorted(years)}")
    year = next(iter(years))
    if year < MIN_VALID_YEAR or year > MAX_VALID_YEAR:
        raise ValueError(f"C-IASI 列表年份超出合理范围: {year}")
    return year, protocol_decls


def parse_list_entries(
    client: httpx.Client,
    min_year: int,
    max_year: int,
    *,
    observations: dict[int, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch C-IASI full results table (rule_id=0) and extract rows in [min_year, max_year]."""
    resp = request_with_retry(
        client,
        LIST_API_URL,
        params={"year_id": "0", "rule_id": "0", "brand_id": "0"},
        headers={"X-Requested-With": "XMLHttpRequest", "Referer": LIST_REFERER},
    )
    if resp.status_code != 200:
        raise ValueError(f"C-IASI HTTP {resp.status_code}")
    try:
        payload = resp.json()
    except Exception as exc:
        raise ValueError(f"C-IASI 列表业务响应异常: 非合法 JSON ({exc})") from exc

    data, count_meta = _check_business_payload(payload)
    views_html = data["views"]
    if not views_html.strip():
        raise ValueError("C-IASI 列表为空")
    soup = BeautifulSoup(views_html, "html.parser")

    entries: list[dict[str, Any]] = []
    skipped_out_of_scope: list[dict[str, Any]] = []
    observed_by_show_id: dict[int, dict[str, Any]] = {}

    tits = soup.select(".tableTit")
    tables = soup.select("table")
    if not tits or len(tits) != len(tables):
        raise ValueError("C-IASI 年份标题与结果表不匹配")

    seen_show_ids: set[int] = set()
    total_data_rows = 0

    for tit, tbl in zip(tits, tables):
        tit_text = clean_text(tit.get_text())
        year, tit_protocol_decls = _extract_table_test_year(tit_text)
        col_map, header_col_count, data_rows = _resolve_table_columns(tbl)
        in_range = min_year <= year <= max_year

        for tr in data_rows:
            total_data_rows += 1
            tds = tr.find_all("td", recursive=False)
            if len(tds) < len(_REQUIRED_COLUMNS) + 1:
                raise ValueError("C-IASI 列表列数不足")
            if len(tds) != header_col_count:
                raise ValueError(
                    f"C-IASI 列表数据列数与表头不匹配: expected={header_col_count}, actual={len(tds)}"
                )

            show_id, report_url, raw_clues = _extract_row_identity_clues(tr)
            if show_id in seen_show_ids:
                raise ValueError("C-IASI 报告 ID 缺失、非法或重复")
            seen_show_ids.add(show_id)

            raw_brand = clean_text(tds[col_map["brand"]].get_text())
            raw_model = clean_text(tds[col_map["model"]].get_text())
            stripped_model, model_has_star = strip_model_star_annotation(raw_model)
            model_num = clean_text(tds[col_map["model_num"]].get_text())
            level = clean_text(tds[col_map["level"]].get_text())
            manufacturer = clean_text(tds[col_map["manufacturer"]].get_text())

            if not in_range:
                observed_by_show_id[show_id] = {
                    "showId": show_id,
                    "year": year,
                    "level": level,
                    "rawBrand": raw_brand,
                    "rawModel": raw_model,
                    "reportUrl": report_url,
                    "status": "outside_requested_year_range",
                }
                continue

            if stripped_model.casefold() in EMPTY_MODEL_MARKERS:
                raise ValueError(f"C-IASI 列表缺少车型名称 (show-{show_id})")

            body_type, body_type_status, out_of_scope_reason = classify_vehicle_level(level)
            if body_type_status == "out_of_scope":
                skipped_out_of_scope.append(
                    {
                        "show_id": show_id,
                        "year": year,
                        "brand": raw_brand,
                        "model": raw_model,
                        "level": level,
                        "reason": out_of_scope_reason,
                    }
                )
                observed_by_show_id[show_id] = {
                    "showId": show_id,
                    "year": year,
                    "level": level,
                    "rawBrand": raw_brand,
                    "rawModel": raw_model,
                    "reportUrl": report_url,
                    "status": "filtered_out_of_scope_vehicle_type",
                    "filterReason": out_of_scope_reason,
                }
                continue

            summary: dict[str, str] = {}
            raw_summary_cells: dict[str, dict[str, Any]] = {}
            for grade_key in (
                "crashworthinessAndRepair",
                "occupantSafety",
                "pedestrianSafety",
                "safetyAssist",
            ):
                parsed_cell = parse_grade_cell_detailed(tds[col_map[grade_key]])
                raw_summary_cells[grade_key] = parsed_cell
                if parsed_cell["status"] == "unrecognized":
                    raise ValueError(
                        f"C-IASI 列表存在无法识别的评级: show-{show_id} {grade_key}={parsed_cell!r}"
                    )
                if parsed_cell["status"] != "conflict":
                    summary[grade_key] = parsed_cell["grade"]

            if not any(g in REAL_GRADES for g in summary.values()):
                raise ValueError("C-IASI 列表无有效评级")

            nev_grade: str | None = None
            if "nev" in col_map:
                nev_parsed = parse_grade_cell_detailed(tds[col_map["nev"]])
                raw_summary_cells["nev"] = nev_parsed
                if nev_parsed["status"] == "valid":
                    nev_grade = str(nev_parsed["grade"])

            row_text = tr.get_text(" ")
            has_high_trim_star = model_has_star or ("*" in row_text) or ("＊" in row_text)
            row_protocol_decls = extract_protocol_declarations(row_text, source_region="list_table_row")
            combined_list_decls = tit_protocol_decls + row_protocol_decls

            observed_by_show_id[show_id] = {
                "showId": show_id,
                "year": year,
                "level": level,
                "rawBrand": raw_brand,
                "rawModel": raw_model,
                "reportUrl": report_url,
                "status": "returned_in_range",
            }

            entries.append(
                {
                    "show_id": show_id,
                    "year": year,
                    "list_protocols": combined_list_decls,
                    "raw_brand": raw_brand,
                    "raw_model": raw_model,
                    "model_num": model_num,
                    "level": level,
                    "body_type": body_type,
                    "body_type_status": body_type_status,
                    "manufacturer": manufacturer,
                    "summary": summary,
                    "raw_summary_cells": raw_summary_cells,
                    "nev_grade": nev_grade,
                    "has_high_trim_star": has_high_trim_star,
                    "report_url": report_url,
                    "raw_report_url": raw_clues[0]["rawUrl"],
                    "identity_clues": raw_clues,
                }
            )

    full_total = count_meta["full_total"]
    page_count = count_meta["page_count"]
    page_size = count_meta["page_size"]
    if full_total is not None and total_data_rows != full_total:
        raise ValueError(
            f"C-IASI 列表条目总数与声明不符: 声明 {full_total} 条，实际 {total_data_rows} 条"
        )
    if page_count is not None and total_data_rows != page_count:
        raise ValueError(
            f"C-IASI 列表实际条目数与当前数量声明不符: 声明 {page_count} 条，实际 {total_data_rows} 条"
        )
    if page_size is not None and total_data_rows > page_size:
        raise ValueError(
            f"C-IASI 列表实际条目数超过声明单页容量: pageSize={page_size}, actual={total_data_rows}"
        )

    # Publish only a fully validated response, retaining the legacy two-value API.
    if observations is not None:
        observations.clear()
        observations.update(observed_by_show_id)
    return entries, skipped_out_of_scope


def parse_config_status(img_src: str) -> str:
    if "icon-greendi" in img_src:
        return "standard"
    if "icon-yellowqu" in img_src:
        return "optional"
    if "icon-radca" in img_src:
        return "none"
    return "unknown"


def _extract_scoped_detail_containers(soup: BeautifulSoup) -> tuple[list[tuple[str, Tag]], bool]:
    """Keep nodes in the same cleaned document so overlapping scopes share table identity."""
    containers: list[tuple[str, Tag]] = []
    selectors = (
        ("detail_twoList", ".twoList"),
        ("detail_twoList_right", ".twoList_right"),
        ("detail_pur_left", ".pur_left_con"),
        ("detail_pur_right", ".pur_right_con"),
        ("detail_pa_tab_box", ".pa_tab_box"),
        ("detail_car_top", ".carTopRTxt p"),
        ("detail_report_body", ".report_body"),
        ("detail_report_meta", ".report_header, .report_meta, .car_title, .car_info, .detail_title, .detail_header"),
        ("detail_heading", "h1"),
    )
    has_structure = bool(
        soup.select(".twoList .boxTwo")
        or soup.select(".twoList_right .boxfirstR")
        or soup.select(".pur_left_con")
        or soup.select(".pur_right_con table")
        or soup.select(".pa_tab_box")
        or soup.select(".boxsecondR .threeListItem table")
    )
    for region_name, selector in selectors:
        for node in soup.select(selector):
            containers.append((region_name, node))
    return containers, has_structure


def _validate_percentage(raw_num: str, label: str, anomalies: list[dict[str, Any]]) -> str | None:
    try:
        val = float(raw_num)
    except ValueError:
        anomalies.append({"field": label, "raw": raw_num, "reason": "unparseable_percentage"})
        return None
    if not math.isfinite(val) or val < 0.0 or val > 100.0:
        anomalies.append({"field": label, "raw": f"{raw_num}%", "reason": "percentage_out_of_range"})
        return None
    return f"{raw_num}%"


def _validate_fraction_score(
    raw_got: str, raw_full: str, label: str, anomalies: list[dict[str, Any]]
) -> str | None:
    try:
        got = float(raw_got)
        full = float(raw_full)
    except ValueError:
        anomalies.append({"field": label, "raw": f"{raw_got}/{raw_full}", "reason": "unparseable_score"})
        return None
    if not (math.isfinite(got) and math.isfinite(full)) or full <= 0.0 or got < 0.0 or got > full:
        anomalies.append({"field": label, "raw": f"{raw_got}/{raw_full}", "reason": "score_out_of_range"})
        return None
    return f"{raw_got}/{raw_full}分"


def _text_blocks(node: Tag, *, skip_tables: set[int] | None = None) -> list[str]:
    """Group inline fragments within, never across, structural report blocks."""
    blocks: dict[int, list[str]] = {}
    for text in node.find_all(string=True):
        if not text.strip() or type(text) is not NavigableString:
            continue
        if skip_tables and id(text.find_parent("table")) in skip_tables:
            continue
        parent = text.find_parent(["p", "div", "tr", "li", "h1", "h2", "h3", "section"])
        blocks.setdefault(id(parent), []).append(str(text))
    return [clean_text(" ".join(parts)) for parts in blocks.values()]


_SCORE_LABELS = {"辅助安全": "assistRate", "行人保护": "pedRate", "AEBC2C": "c2cScore", "AEBVRU": "vruScore"}
_SCORE_LABEL = re.compile(r"辅助安全|行人保护|AEB\s*(?:C2C|VRU)", re.I)


_ASSIST_PROJECTS = {
    "车对车自动紧急制动系统": r"AEBC2C[,，]满分(?:22|44)分",
    "车道辅助系统": r"LSS[,，]满分14分",
    "整车前照灯": r"(?:HEADLAMP[,，])?满分22分",
}
_AEB_PROJECTS = {
    "c2cScore": re.compile(r"车对车自动紧急制动系统[（(]AEBC2C[,，]满分(22|44)分[）)]"),
    "vruScore": re.compile(r"行人与骑行者自动紧急制动系统[（(]AEBVRU[,，]满分(56)分[）)]"),
}
_TABLE_NUMBER = r"[0-9]{1,3}(?:\.[0-9]{1,6})?"


def _has_assist_projects(projects: list[tuple[str, str]]) -> bool:
    for name, description in _ASSIST_PROJECTS.items():
        labels = [label for label, _ in projects if name in label]
        if len(labels) != 1 or not re.fullmatch(rf"{name}(?:[（(]{description}[）)])?", labels[0]):
            return False
    return True


def _assist_result(rows: list[list[str]]) -> tuple[str, str] | None:
    """Validate a single result and keep the original spelling, including trailing zeros."""
    totals = [row for row in rows if any("总得分" in cell for cell in row)]
    rates = [row for row in rows if any("得分率" in cell for cell in row)]
    if (len(totals) != 1 or len(totals[0]) != 2 or len(rates) != 1 or len(rates[0]) != 2
            or rates[0][0] != "得分率"):
        return None
    maximum = re.fullmatch(r"总得分\s*[（(]\s*满分\s*(83|114)\s*分\s*[）)]", totals[0][0])
    points = totals[0][1]
    rate = re.fullmatch(rf"({_TABLE_NUMBER})\s*%", rates[0][1])
    if not maximum or not re.fullmatch(_TABLE_NUMBER, points) or not rate:
        return None
    # #906 shows 89.5% for 74.36/83, #784 pads 87.3% to 87.30%.
    # Reject discrepancies of >= 0.1 percentage point; never recompute a missing rate.
    full, percent = Decimal(maximum[1]), Decimal(rate[1])
    if (Decimal(points) > full or percent > 100
            or abs(Decimal(points) * 100 - full * percent) >= full * Decimal("0.1")):
        return None
    return maximum[1], rate[1] + "%"


def _collect_assist_tables(
    soup: BeautifulSoup, values: dict[str, set[str]], anomalies: list[dict], observations: list[dict],
) -> set[int]:
    """Read explicit results from one project table, never from adjacent tabs or flat page text."""
    handled = set()
    for table in soup.select(".boxsecondR .threeListItem table, .pa_tab_box table"):
        raw = clean_text(table.get_text(" "))
        if not any(project in raw for project in _ASSIST_PROJECTS):
            continue
        handled.add(id(table))
        panel = table.find_parent(class_=["pa_tab_box", "threeListItem"])
        region = "detail_pa_tab_box" if "pa_tab_box" in panel["class"] else "detail_threeListItem"
        observations.append({"field": "assistRate", "raw": raw, "region": region})
        # A heading or explanatory paragraph can qualify the whole table as historical.
        context = clean_text(panel.get_text(" "))
        if _HISTORICAL.search(context) or re.search(r"对比|参考|示例|未公布|待定", context):
            anomalies.append({"field": "assistRate", "raw": context, "reason": "unattributed_score"})
            continue
        rows = []
        for tr in table.find_all("tr"):
            cells = tr.find_all(["td", "th"], recursive=False)
            rows.append([clean_text(cell.get_text(" ")) for cell in cells])
        projects = [(re.sub(r"\s+", "", row[-2]), row[-1]) for row in rows if len(row) >= 2]
        result = _assist_result(rows)
        if (table.find("table") or table.find_parent("table")
                or re.search(r"低速主动安全|头型试验|行人保护|新能源汽车专项", raw)
                or not _has_assist_projects(projects)
                or raw.count("%") != 1 or result is None):
            anomalies.append({"field": "assistRate", "raw": raw, "reason": "ambiguous_assist_table"})
            continue
        maximum, rate = result
        values.setdefault("assistRate", set()).add(rate)
        expected = {"c2cScore": "44"} if maximum == "83" else {"c2cScore": "22", "vruScore": "56"}
        for field, pattern in _AEB_PROJECTS.items():
            for label, points in projects:
                project = pattern.fullmatch(label)
                if not project:
                    continue
                observations.append({"field": field, "raw": f"{label} {points}", "region": region})
                if project[1] != expected.get(field) or not re.fullmatch(_TABLE_NUMBER, points):
                    anomalies.append({"field": field, "raw": label + " " + points, "reason": "ambiguous_fraction"})
                    continue
                score = _validate_fraction_score(points, project[1], field, anomalies)
                if score:
                    values.setdefault(field, set()).add(score)
    if len(handled) > 1:
        for field in sorted({"assistRate", "c2cScore", "vruScore"} & values.keys()):
            anomalies.append({"field": field, "raw": len(handled), "reason": "multiple_assist_tables"})
    return handled


def _collect_scores(soup: BeautifulSoup, containers: list[tuple[str, Tag]]) -> tuple[dict, list, list]:
    observations = []
    anomalies = []
    values: dict[str, set[str]] = {}
    handled = _collect_assist_tables(soup, values, anomalies, observations)
    # Equal prose values may use a different number of decimal places.
    table_spelling = {key: next(iter(seen)) for key, seen in values.items() if len(seen) == 1}
    for region, node in containers:
        if region not in {"detail_twoList_right", "detail_pur_right", "detail_pa_tab_box", "detail_report_body"}:
            continue
        for block in _text_blocks(node, skip_tables=handled):
            for sentence in re.split(r"[。；;]", block):
                matches = list(_SCORE_LABEL.finditer(sentence))
                if not matches and re.search(r"得分率|(?<![\d.])-?\d+(?:\.\d+)?\s*%(?!\s*偏置)", sentence):
                    observations.append({"field": None, "raw": block, "region": region})
                    anomalies.append({"field": None, "raw": sentence, "reason": "unattributed_score"})
                for i, match in enumerate(matches):
                    end = matches[i + 1].start() if i + 1 < len(matches) else len(sentence)
                    fragment = sentence[match.end():end].strip(" ，,：:")
                    field = _SCORE_LABELS[match[0].replace(" ", "").upper()]
                    if field.endswith("Rate") and "得分率" not in fragment and "%" not in fragment:
                        continue
                    observations.append({"field": field, "raw": block, "region": region})
                    if _HISTORICAL.search(sentence) or re.search(r"对比|参考|示例", sentence) or re.search(r"未公布|待定|无数据", fragment):
                        anomalies.append({"field": field, "raw": sentence, "reason": "unattributed_score"})
                        continue
                    if field.endswith("Rate"):
                        tokens = re.findall(r"(-?\d+(?:\.\d+)?)\s*%", fragment)
                        if not re.fullmatch(r"得分率\s*[:：]?\s*-?\d+(?:\.\d+)?\s*%", fragment):
                            anomalies.append({"field": field, "raw": fragment, "reason": "ambiguous_percentage"})
                        candidates = [_validate_percentage(token, field, anomalies) for token in tokens]
                    else:
                        score = re.fullmatch(r"满分\s*(\d+(?:\.\d+)?)\s*分\s*(-?\d+(?:\.\d+)?)\s*分?", fragment)
                        if not score:
                            anomalies.append({"field": field, "raw": fragment, "reason": "ambiguous_fraction"})
                            continue
                        candidates = [_validate_fraction_score(score[2], score[1], field, anomalies)]
                    values.setdefault(field, set()).update(x for x in candidates if x is not None)
    result = {}
    for field, scores in values.items():
        if len({_score_value(value) for value in scores}) > 1:
            anomalies.append({"field": field, "raw": sorted(scores), "reason": "conflicting_scores"})
        elif scores and not any(a["field"] == field for a in anomalies):
            result[field] = table_spelling.get(field, min(scores))
    return result, anomalies, observations


def parse_detail_page(html_text: str) -> dict[str, Any]:
    if not isinstance(html_text, str) or not html_text.strip():
        raise ValueError("C-IASI 详情无有效评级或缺失必要结构")

    cleaned_soup = _remove_non_report_nodes(BeautifulSoup(html_text, "html.parser"))
    scoped_containers, has_known_structure = _extract_scoped_detail_containers(cleaned_soup)
    if not has_known_structure:
        raise ValueError("C-IASI 详情无有效评级或缺失必要结构")

    # Clean document copy for report-bound parsing (never scanning <nav>/<footer>/<aside>).
    is_new = bool(cleaned_soup.select(".twoList .boxTwo"))
    has_new_ratings = bool(cleaned_soup.select(".twoList_right .boxfirstR"))

    # 1. 新车指导价（仅作送测车型原始记录，限定在非导航主体区域）
    report_body_text = " ".join(clean_text(node.get_text(" ")) for _, node in scoped_containers)
    msrp_m = re.search(r"新车指导价为\s*([0-9]+(?:\.[0-9]+)?)\s*万元", report_body_text)
    if not msrp_m:
        msrp_m = re.search(
            r"新车指导价为\s*([0-9]+(?:\.[0-9]+)?)\s*万元",
            clean_text(cleaned_soup.get_text(" ")),
        )
    tested_msrp = float(msrp_m.group(1)) if msrp_m else None

    # Retain repeated observations before forming a conservative per-label view.
    def add_trim(name: str, rows: list[tuple[Tag | None, list[Tag]]]) -> None:
        observations = []
        states: dict[str, set[str]] = {}
        for label, icons in rows:
            if label is None:
                continue
            key = clean_text(label.get_text(" "))
            for icon in icons or [None]:
                src = str(icon.get("src") or "") if icon else ""
                status = parse_config_status(src)
                observations.append({
                    "label": key, "status": status, "rawImgSrc": src,
                    "rawText": clean_text(label.parent.get_text(" ")) if label.parent else key,
                })
                states.setdefault(key, set()).add(status)
        if name or observations:
            trims.append({
                "name": name, "configObservations": observations,
                "config": {k: next(iter(v)) if len(v) == 1 else "unknown" for k, v in states.items()},
                "configConflicts": {k: sorted(v) for k, v in states.items() if len(v - {"unknown"}) > 1},
            })

    # 2. 各送测配置表（仅记录送测版本观察到的配置，不推断全系标配）
    trims: list[dict[str, Any]] = []
    if is_new:
        for box in cleaned_soup.select(".twoList .boxTwo"):
            th = box.select_one("th")
            trim_name = clean_text(th.get_text()) if th else ""
            add_trim(trim_name, [(tr.select_one("span") or tr.select_one("td"), tr.select("img"))
                                 for tr in box.select("tr") if tr.select_one("td")])
    else:
        for box in cleaned_soup.select(".pur_left_con"):
            items = box.select(".pur_le_item")
            if not items:
                continue
            first_p = items[0].select_one("p")
            trim_name = clean_text(first_p.get_text()) if first_p else ""
            add_trim(trim_name, [(item.select_one(".pur_l_txt p"), item.select(".pur_l_rig img"))
                                 for item in items[1:]])

    # 3. 细分项目评级（保留全部原始观测，记录同细项冲突与未识别评级）
    sub_observations: dict[str, list[dict[str, Any]]] = {}

    def _record_sub_cell(item_name: str, res_cell: Tag, region: str) -> None:
        if item_name not in SUB_ITEM_MAP:
            return
        key = SUB_ITEM_MAP[item_name]
        parsed = parse_grade_cell_detailed(res_cell)
        parsed["region"] = region
        sub_observations.setdefault(key, []).append(parsed)

    for selector, region in ((".twoList_right .boxfirstR tr", "boxfirstR"), (".pur_right_con table tr", "pur_right_con")):
        for tr in cleaned_soup.select(selector):
            cells = tr.find_all(["th", "td"], recursive=False)
            if len(cells) >= 2:
                _record_sub_cell(clean_text(cells[-2].get_text()), cells[-1], region)
    for box in cleaned_soup.select(".pa_tab_box"):
        if "乘员侧正面25%偏置碰撞" in box.get_text():
            values = box.select("td[rowspan]")
            for value in values:
                _record_sub_cell("乘员侧正面25%偏置碰撞", value, "pa_tab_box")
                if len(values) > 1:
                    # Multiple spans may belong to other projects. Keep them raw, without assignment.
                    ambiguous = sub_observations["passengerSmallOverlap25"][-1]
                    ambiguous.update(status="unrecognized", grade=None, unassignedGrades=ambiguous["grades"], grades=[])

    sub_ratings: dict[str, str] = {}
    sub_rating_conflicts: dict[str, list[str]] = {}
    unrecognized_ratings: list[dict[str, Any]] = []

    for key in sorted(sub_observations):
        obs_list = sub_observations[key]
        valid_grades = sorted({grade for o in obs_list for grade in o["grades"]})
        for o in obs_list:
            if o["status"] == "unrecognized":
                unrecognized_ratings.append(
                    {
                        "field": key,
                        "rawText": o["rawText"],
                        "rawImgSrc": o["rawImgSrc"],
                        "region": o["region"],
                    }
                )
        if len(valid_grades) > 1:
            sub_rating_conflicts[key] = valid_grades
        elif len(valid_grades) == 1 and valid_grades[0] in REAL_GRADES:
            sub_ratings[key] = valid_grades[0]

    # 4. AEB C2C / AEB VRU 与得分率摘录（仅在报告正文容器内抽取并校验数值范围）
    scores, score_anomalies, score_observations = _collect_scores(cleaned_soup, scoped_containers)
    c2c_score = scores.get("c2cScore")
    vru_score = scores.get("vruScore")
    assist_rate = scores.get("assistRate")
    ped_rate = scores.get("pedRate")

    if not sub_ratings and not sub_rating_conflicts and not scores:
        raise ValueError("C-IASI 详情无有效评级或缺失必要结构")

    # 5. 仅在明确绑定当前报告的正文/标题容器内抽取规程声明（排除导航、页脚、历史规程列表）
    detail_protocol_decls: list[dict[str, Any]] = []
    for region_name, node in scoped_containers:
        for block in _text_blocks(node):
            detail_protocol_decls.extend(extract_protocol_declarations(block, source_region=region_name))

    return {
        "is_new_template": is_new or has_new_ratings,
        "tested_msrp": tested_msrp,
        "trims": trims,
        "sub_ratings": sub_ratings,
        "sub_rating_conflicts": sub_rating_conflicts,
        "unrecognized_ratings": unrecognized_ratings,
        "raw_sub_observations": {k: sub_observations[k] for k in sorted(sub_observations)},
        "score_anomalies": score_anomalies,
        "raw_score_observations": score_observations,
        "protocol_mentions": detail_protocol_decls,
        "protocol_version": resolve_protocol([], detail_protocol_decls)["version"],
        "c2c_score": c2c_score,
        "vru_score": vru_score,
        "assist_rate": assist_rate,
        "ped_rate": ped_rate,
    }


def extract_tested_trim_observations(
    trims: list[dict[str, Any]], has_high_trim_star: bool
) -> dict[str, Any]:
    """Configuration rows provide neither physical counts nor lower bounds."""
    observed_trims: list[dict[str, Any]] = []
    for trim in trims:
        cfg: dict[str, str] = trim.get("config") or {}
        standard_items: list[str] = []
        absent_items: list[str] = []
        optional_items: list[str] = []
        unknown_or_missing_items: list[str] = []

        for label in sorted(AIRBAG_ITEMS):
            st = cfg.get(label)
            if st == "standard":
                standard_items.append(label)
            elif st == "none":
                absent_items.append(label)
            elif st == "optional":
                optional_items.append(label)
            else:
                unknown_or_missing_items.append(label)

        observed_trims.append(
            {
                "name": str(trim.get("name") or ""),
                "airbagCountStatus": "unknown",
                "observedTestedAirbagCount": None,
                "confirmedPresentAirbagLowerBound": None,
                "configObservations": trim.get("configObservations", []),
                "configConflicts": trim.get("configConflicts", {}),
                "confirmedStandardAirbagItems": standard_items,
                "confirmedAbsentAirbagItems": absent_items,
                "optionalAirbagItems": optional_items,
                "unknownOrMissingAirbagItems": unknown_or_missing_items,
                "config": {k: cfg[k] for k in sorted(cfg)},
            }
        )

    lineup_standard = {
        "airbagBaseCount": "unknown",
        "curtainStandard": "unknown",
        "aebStandard": "unknown",
        "l2Standard": "unknown",
        "kneeAirbag": "unknown",
        "centerAirbag": "unknown",
        "rearSideAirbag": "unknown",
    }

    if not trims:
        note = "中保研详情页未解析出送测配置表；送测配置与全系标配状态均为未知，禁止推断为 0 或 False。"
    else:
        star_text = "，且官方标注高配选测（*）" if has_high_trim_star else ""
        note = (
            f"仅反映中保研 {len(trims)} 个送测版本配置表观测结果{star_text}，"
            "不代表全系最低配或全系标配；配置项目不能证明实际气囊数量或下限，需人工核对官方配置表。"
        )

    return {
        "scope": "tested_trim_only",
        "representsLineupStandard": False,
        "hasHighTrimStar": bool(has_high_trim_star),
        "testedTrimCount": len(trims),
        "airbagCountStatus": "unknown",
        "observedTestedAirbagCountMin": None,
        "observedTestedAirbagCountMax": None,
        "confirmedPresentAirbagLowerBoundMin": None,
        "confirmedPresentAirbagLowerBoundMax": None,
        "trims": observed_trims,
        "lineupStandard": lineup_standard,
        "note": note,
    }


def build_existing_ciasi_index(
    catalog: dict[str, Any],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]]]:
    """
    Build trusted C-IASI report identity index from official catalog using catalog_guard.report_key.
    Fail-closed on duplicate car IDs, unparseable URLs, show-0, leading-zero IDs, or normalized
    duplicate report identities within the same car. Preserves legitimate shared reports.
    """
    cars = catalog.get("cars")
    if not isinstance(cars, list):
        raise ValueError("目录结构异常: cars 必须为数组")

    cars_by_id: dict[str, dict[str, Any]] = {}
    ciasi_index: dict[str, list[dict[str, Any]]] = {}

    for car in cars:
        cid = car.get("id")
        if not isinstance(cid, str) or not cid.strip() or cid in cars_by_id:
            raise ValueError(f"已有目录存在非法或重复车型 ID: {cid!r}")
        cars_by_id[cid] = car

        seen_car_show_ids: set[int] = set()
        for idx, test in enumerate(car.get("crashTests", [])):
            if test.get("agency") != "C-IASI":
                continue
            key = report_key(test)
            if ":url:" in key or key.endswith(":missing-url"):
                message = f"已有目录存在无法解析的 C-IASI 报告身份: car={cid}, key={key}"
                # The collector can explain malformed numeric IDs, but its
                # relative URLs are never accepted as catalog identities.
                try:
                    parse_and_validate_ciasi_url(test.get("reportUrl"))
                except ValueError as exc:
                    raise ValueError(f"{message} ({exc})") from exc
                raise ValueError(message)

            raw_id_token = key.split(":", 1)[1]
            if not re.fullmatch(r"[0-9]+", raw_id_token):
                raise ValueError(f"已有目录存在非法 C-IASI 报告 ID: car={cid}, key={key}")
            if raw_id_token == "0" or int(raw_id_token) <= 0:
                raise ValueError(f"已有目录存在非正整数 C-IASI 报告 ID: car={cid}, key={key}")
            if raw_id_token.startswith("0"):
                raise ValueError(f"已有目录存在前导零歧义 C-IASI 报告 ID: car={cid}, key={key}")

            show_id = int(raw_id_token)
            canonical_key = f"C-IASI:{show_id}"
            if show_id in seen_car_show_ids:
                raise ValueError(f"已有目录同一车型存在重复 C-IASI 报告身份: car={cid}, key={canonical_key}")
            seen_car_show_ids.add(show_id)

            ciasi_index.setdefault(canonical_key, []).append(
                {
                    "carId": cid,
                    "brand": car.get("brand", ""),
                    "model": car.get("model", ""),
                    "verificationStatus": car.get("verificationStatus", "unverified"),
                    "testIndex": idx,
                    "showId": show_id,
                    "reportKey": canonical_key,
                    "test": test,
                }
            )

    for key in ciasi_index:
        ciasi_index[key].sort(key=lambda item: item["carId"])

    return ciasi_index, cars_by_id


def _build_fetched_record(entry: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any]:
    show_id = entry["show_id"]
    report_url = entry.get("report_url")
    key = _validate_show_id_and_url(show_id, report_url)
    _, canonical_url = parse_and_validate_ciasi_url(report_url)

    raw_brand = clean_text(str(entry.get("raw_brand") or ""))
    raw_model = clean_text(str(entry.get("raw_model") or ""))
    stripped_model, model_has_star = strip_model_star_annotation(raw_model)
    if stripped_model.casefold() in EMPTY_MODEL_MARKERS:
        raise ValueError(f"C-IASI 列表缺少车型名称 (show-{show_id})")

    brand_unknown = is_unknown_brand(raw_brand)
    if brand_unknown:
        norm_brand, norm_model = "", stripped_model
    else:
        norm_brand, norm_model = normalize_brand_and_model(raw_brand, raw_model)

    list_protocols = list(entry.get("list_protocols") or [])
    if not list_protocols and entry.get("protocol"):
        list_protocols = [str(entry["protocol"])]
    detail_protocols = list(detail.get("protocol_mentions") or [])
    if not detail_protocols and detail.get("protocol_version"):
        detail_protocols = [str(detail["protocol_version"])]

    protocol = resolve_protocol(list_protocols, detail_protocols)
    trims = list(detail.get("trims") or [])
    has_star = bool(entry.get("has_high_trim_star", False)) or model_has_star
    tested_trim_safety = extract_tested_trim_observations(trims, has_star)

    summary = dict(entry.get("summary") or {})
    sub_ratings = dict(detail.get("sub_ratings") or {})
    sub_rating_conflicts = dict(detail.get("sub_rating_conflicts") or {})
    unrecognized_ratings = list(detail.get("unrecognized_ratings") or [])
    score_anomalies = list(detail.get("score_anomalies") or [])

    body_type = entry.get("body_type")
    body_type_status = entry.get("body_type_status") or ("recognized" if body_type else "unknown")

    unknown_fields = [
        "hardware.airbags.baseCount",
        "hardware.airbags.curtainStandard",
        "hardware.activeSafety.aebStandard",
        "hardware.activeSafety.l2Standard",
        "hardware.seatbelts",
        "hardware.bodyStructure",
        "price.fullRange",
    ]
    if brand_unknown:
        unknown_fields.insert(0, "brand")
    if body_type is None:
        unknown_fields.append("bodyType")
    if protocol["status"] != "official":
        unknown_fields.append("protocolVersion")
    if detail.get("tested_msrp") is None:
        unknown_fields.append("testedMsrp")
    if not trims:
        unknown_fields.append("testedTrims")
    unknown_fields.append("testedTrimAirbagCount")

    model_num = clean_text(str(entry.get("model_num") or ""))
    trim_names = [t.get("name", "") for t in trims]
    detail_codes = _trim_codes(trim_names)
    identity_conflicts = []
    if (_MODEL_NUMBER.fullmatch(model_num)
            and detail_codes and len(detail_codes) == len(trim_names) and model_num.upper() not in detail_codes):
        identity_conflicts.append("list_detail_model_num_conflict")

    return {
        "reportKey": key,
        "showId": show_id,
        "reportUrl": canonical_url,
        "rawReportUrl": entry.get("raw_report_url") or report_url,
        "identityClues": list(entry.get("identity_clues") or []),
        "testYear": int(entry["year"]),
        "rawBrand": raw_brand,
        "rawModel": raw_model,
        "brandStatus": "unknown" if brand_unknown else "known",
        "normalizedBrand": norm_brand if not brand_unknown else None,
        "normalizedModel": norm_model,
        "manufacturer": clean_text(str(entry.get("manufacturer") or "")),
        "modelNum": model_num,
        "detailModelNums": detail_codes,
        "identityConflicts": identity_conflicts,
        "level": clean_text(str(entry.get("level") or "")),
        "bodyType": body_type,
        "bodyTypeStatus": body_type_status,
        "hasHighTrimStar": has_star,
        "summary": summary,
        "nevGrade": entry.get("nev_grade"),
        "subRatings": {k: sub_ratings[k] for k in sorted(sub_ratings)},
        "subRatingConflicts": {k: sub_rating_conflicts[k] for k in sorted(sub_rating_conflicts)},
        "unrecognizedRatings": unrecognized_ratings,
        "scoreAnomalies": score_anomalies,
        "rawSummaryCells": entry.get("raw_summary_cells", {}),
        "rawSubObservations": detail.get("raw_sub_observations", {}),
        "rawScoreObservations": detail.get("raw_score_observations", []),
        "scores": {
            "c2cScore": detail.get("c2c_score"),
            "vruScore": detail.get("vru_score"),
            "assistRate": detail.get("assist_rate"),
            "pedRate": detail.get("ped_rate"),
        },
        "testedMsrp": detail.get("tested_msrp"),
        "testedTrims": trim_names,
        "protocol": protocol,
        "testedTrimSafety": tested_trim_safety,
        "unknownFields": unknown_fields,
    }


_MODEL_NUMBER = re.compile(r"[A-Z][A-Z0-9-]*\d[A-Z0-9-]*", re.I)


def _trim_codes(names: list[str]) -> list[str]:
    codes = []
    for name in names:
        code = re.split(r"[（(]", name, maxsplit=1)[0].strip()
        if _MODEL_NUMBER.fullmatch(code):
            codes.append(code.upper())
    return codes


_NOTE_FIELDS = {
    "AEB车对车": ("c2cScore", r"\d+(?:\.\d+)?/\d+(?:\.\d+)?分"),
    "AEB行人/骑行者": ("vruScore", r"\d+(?:\.\d+)?/\d+(?:\.\d+)?分"),
    "辅助安全得分率": ("assistRate", r"\d+(?:\.\d+)?%"),
    "行人保护得分率": ("pedRate", r"\d+(?:\.\d+)?%"),
    "新能源汽车专项评级": ("nevGrade", r"G\+?|A|M|P"),
}


def _note_scores(notes: str) -> tuple[dict[str, str], bool]:
    """Accept only whole, labelled observations. Preserve other prose for review."""
    scores = {}
    uncertain = False
    for part in re.split(r"[,，。；;]", notes.removeprefix("官方实测细项：")):
        part = part.strip()
        if not part:
            continue
        for label, (field, pattern) in _NOTE_FIELDS.items():
            match = re.fullmatch(re.escape(label) + r"\s*[:：]?\s*(" + pattern + ")", part)
            if match:
                if field in scores and scores[field] != match[1]:
                    uncertain = True
                else:
                    scores[field] = match[1]
                break
        else:
            uncertain = True
    return scores, uncertain


def _score_value(value: str) -> tuple[Decimal, ...] | str:
    if re.fullmatch(r"\d+(?:\.\d+)?(?:%|/\d+(?:\.\d+)?分)", value):
        return tuple(Decimal(n) for n in re.findall(r"\d+(?:\.\d+)?", value))
    return value


def _normalize_trim_text(text: str) -> str:
    s = clean_text(text).replace("（", "(").replace("）", ")")
    return s.casefold()


def _compare_existing_owner(
    owner: dict[str, Any],
    fetched: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str], list[str], list[str]]:
    """
    Bidirectionally compare an existing catalog C-IASI report with a fetched report.
    Returns (diffs, conflict_reasons, unconfirmed_fields, unconfirmed_reasons).
    Never silently marks a report as matchedUnchanged when key evidence is missing or uncomparable.
    """
    existing = owner["test"]
    diffs: list[dict[str, Any]] = []
    conflict_reasons: list[str] = []
    unconfirmed_fields: list[str] = []
    unconfirmed_reasons: list[str] = []

    def add_conflict(field: str, before: Any, after: Any, reason: str) -> None:
        diffs.append({"field": field, "existing": before, "fetched": after})
        if reason not in conflict_reasons:
            conflict_reasons.append(reason)

    def add_unconfirmed(field: str, reason: str) -> None:
        if field not in unconfirmed_fields:
            unconfirmed_fields.append(field)
        if reason not in unconfirmed_reasons:
            unconfirmed_reasons.append(reason)

    # 1. Report URL & test year
    if existing.get("reportUrl") != fetched["reportUrl"]:
        add_conflict("reportUrl", existing.get("reportUrl"), fetched["reportUrl"], "report_url_mismatch")

    if existing.get("testYear") != fetched["testYear"]:
        add_conflict("testYear", existing.get("testYear"), fetched["testYear"], "test_year_changed")

    # 2. Bidirectional summary check (all 4 required C-IASI grades)
    existing_summary = existing.get("summary") or {}
    fetched_summary = fetched.get("summary") or {}
    for grade_key in ("crashworthinessAndRepair", "occupantSafety", "pedestrianSafety", "safetyAssist"):
        if fetched["rawSummaryCells"].get(grade_key, {}).get("status") == "conflict":
            continue
        if grade_key not in fetched_summary or fetched_summary.get(grade_key) is None:
            add_unconfirmed(f"summary.{grade_key}", "summary_grade_missing_upstream")
        elif existing_summary.get(grade_key) != fetched_summary.get(grade_key):
            add_conflict(
                f"summary.{grade_key}",
                existing_summary.get(grade_key),
                fetched_summary.get(grade_key),
                "summary_grade_changed",
            )

    for key, cell in fetched["rawSummaryCells"].items():
        if cell["status"] == "conflict":
            add_conflict(f"summary.{key}", existing_summary.get(key), cell["grades"], "summary_rating_conflict")
        elif cell["status"] == "unrecognized":
            add_unconfirmed(f"summary.{key}", "summary_rating_unrecognized")

    # 3. Bidirectional structured detail check + detail conflicts/anomalies
    existing_details = existing.get("details") or {}
    fetched_sub = fetched.get("subRatings") or {}
    fetched_sub_conflicts = fetched.get("subRatingConflicts") or {}

    for sub_key, conflict_vals in sorted(fetched_sub_conflicts.items()):
        add_conflict(
            f"details.{sub_key}",
            existing_details.get(sub_key),
            conflict_vals,
            "detail_sub_rating_conflict",
        )

    for sub_key in COMPARABLE_DETAIL_GRADE_KEYS:
        if sub_key in fetched_sub_conflicts:
            continue
        in_existing = sub_key in existing_details and existing_details.get(sub_key) is not None
        in_fetched = sub_key in fetched_sub and fetched_sub.get(sub_key) is not None
        if in_existing and in_fetched:
            if existing_details[sub_key] != fetched_sub[sub_key]:
                add_conflict(
                    f"details.{sub_key}",
                    existing_details[sub_key],
                    fetched_sub[sub_key],
                    "detail_grade_changed",
                )
        elif in_fetched and not in_existing:
            add_conflict(
                f"details.{sub_key}",
                None,
                fetched_sub[sub_key],
                "detail_grade_added_upstream",
            )
        elif in_existing and not in_fetched:
            add_unconfirmed(f"details.{sub_key}", "existing_detail_grade_missing_upstream")

    # Uncomparable structured letter-grade fields in existing details (not mapped by detail parser)
    for uncomp_key in UNCOMPARABLE_DETAIL_GRADE_KEYS:
        if uncomp_key in existing_details and existing_details.get(uncomp_key) is not None:
            add_unconfirmed(f"details.{uncomp_key}", "uncomparable_existing_detail_field")

    if fetched.get("unrecognizedRatings"):
        add_unconfirmed("details.unrecognizedRatings", "detail_unrecognized_rating_evidence")
    if fetched.get("scoreAnomalies"):
        add_unconfirmed("details.scoreAnomalies", "detail_score_anomaly")

    scores, uncertain = _note_scores(existing_details.get("additionalNotes") or "")
    if uncertain:
        add_unconfirmed("details.additionalNotes", "uncomparable_note_evidence")
    for field, before in scores.items():
        value = fetched["nevGrade"] if field == "nevGrade" else fetched["scores"].get(field)
        if value is None:
            add_unconfirmed(f"scores.{field}", "note_score_missing")
        elif _score_value(before) != _score_value(value):
            add_conflict(f"scores.{field}", before, value, "note_score_changed")
    for field, value in {**fetched["scores"], "nevGrade": fetched["nevGrade"]}.items():
        if value is not None and field not in scores:
            add_unconfirmed(f"scores.{field}", "score_missing_from_existing_notes")
    for anomaly in fetched["scoreAnomalies"]:
        if anomaly.get("reason") == "conflicting_scores":
            field = anomaly["field"]
            add_conflict(f"scores.{field}", scores.get(field), anomaly["raw"], "score_observations_conflict")
    for trim in fetched["testedTrimSafety"]["trims"]:
        if trim["configConflicts"]:
            add_conflict("testedTrim.config", None, trim["configConflicts"], "tested_config_conflict")

    # 4. Protocol check
    proto = fetched["protocol"]
    if proto["status"] == "conflict":
        add_conflict(
            "protocolVersion",
            existing.get("protocolVersion"),
            proto["rawValues"],
            "protocol_conflict",
        )
    elif proto["status"] == "official":
        if existing.get("protocolVersion") != proto["version"]:
            add_conflict(
                "protocolVersion",
                existing.get("protocolVersion"),
                proto["version"],
                "protocol_changed",
            )
    else:
        add_unconfirmed("protocolVersion", f"protocol_{proto['parseStatus']}")

    # 5. Brand & Model identity verification
    if fetched["brandStatus"] == "unknown":
        add_unconfirmed("car.brand", "unknown_brand_cannot_confirm_owner")
    else:
        owner_brand = canonical_brand(owner["brand"])
        if owner_brand and owner_brand != fetched["normalizedBrand"]:
            add_conflict(
                "car.brand",
                owner["brand"],
                fetched["normalizedBrand"],
                "brand_mismatch_with_existing_owner",
            )
        else:
            owner_base, owner_suffix = split_model_base_and_suffix(owner["brand"], owner["model"])
            fetched_base, fetched_suffix = split_model_base_and_suffix(
                fetched["normalizedBrand"] or "", fetched["normalizedModel"]
            )
            if owner_base and fetched_base and owner_base != fetched_base:
                add_conflict(
                    "car.model",
                    owner["model"],
                    fetched["normalizedModel"],
                    "model_mismatch_with_existing_owner",
                )
            elif not owner_base or not fetched_base:
                add_unconfirmed("car.model", "model_identity_missing")
            elif owner_suffix.casefold() != fetched_suffix.casefold():
                add_unconfirmed("car.model", "model_suffix_unconfirmed")

    # List model number and full detail descriptions are independent evidence.
    existing_trim = clean_text(str(existing.get("testedTrim") or ""))
    parts = [p.strip() for p in existing_trim.split("/") if p.strip()]
    existing_codes = _trim_codes(parts)
    number = fetched["modelNum"].upper()
    if not _MODEL_NUMBER.fullmatch(number) or not existing_codes:
        add_unconfirmed("modelNum", "model_num_unconfirmed")
    elif number not in existing_codes:
        add_conflict("modelNum", existing_codes, number, "model_num_mismatch_with_existing_trim")
    for reason in fetched["identityConflicts"]:
        add_conflict("detailModelNums", number, fetched["detailModelNums"], reason)

    trims = fetched["testedTrims"]
    expected = [_normalize_trim_text(p) for p in parts]
    actual = [_normalize_trim_text(p) for p in trims]
    if existing_codes and set(fetched["detailModelNums"]) - set(existing_codes):
        add_conflict("detailModelNums", existing_codes, fetched["detailModelNums"], "detail_model_num_changed")
    if not trims:
        reason = "tested_trim_detail_missing_only_model_num_matched" if number in existing_codes else "tested_trim_evidence_missing"
        add_unconfirmed("testedTrim", reason)
    elif not parts or any(not t or re.fullmatch(r"20\d{2}年?款?", t) for t in actual):
        add_unconfirmed("testedTrim", "tested_trim_incomplete")
    elif sorted(actual) != sorted(expected):
        # A partial version can only justify review. It can never confirm an identity.
        if any(not any(t in e or e in t for e in expected) for t in actual):
            add_conflict("testedTrim", existing_trim, " / ".join(trims), "tested_trim_changed")
        else:
            add_unconfirmed("testedTrim", "tested_trim_incomplete")

    return diffs, conflict_reasons, unconfirmed_fields, unconfirmed_reasons


def _discover_candidate_cars(
    fetched: dict[str, Any],
    cars_by_id: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Discover candidate existing cars for an unindexed C-IASI report.
    - Never matches solely by model name across brands or with unknown brand.
    - Legacy fixed mappings (EXISTING_CAR_SHOW_IDS) are ONLY advisory hints; if brand or model
      conflicts with the hinted car, record an explicit legacy_hint_conflict instead of treating
      it as a clean car match.
    Returns (candidate_matches, legacy_hint_conflicts, cross_brand_same_model, name_only_hints).
    """
    show_id = fetched["showId"]
    brand_unknown = fetched["brandStatus"] == "unknown"
    norm_brand = fetched["normalizedBrand"] or ""
    norm_model = fetched["normalizedModel"]
    fetched_base, fetched_suffix = split_model_base_and_suffix(norm_brand, norm_model)

    legacy_hint_car_ids = {
        cid for cid, sids in EXISTING_CAR_SHOW_IDS.items() if show_id in sids and cid in cars_by_id
    }

    candidate_matches: list[dict[str, Any]] = []
    legacy_hint_conflicts: list[dict[str, Any]] = []
    cross_brand_same_model: list[dict[str, Any]] = []
    name_only_hints: list[dict[str, Any]] = []

    for cid in sorted(cars_by_id):
        car = cars_by_id[cid]
        car_brand = canonical_brand(car.get("brand", ""))
        car_model = str(car.get("model") or "")
        car_base, car_suffix = split_model_base_and_suffix(car_brand, car_model)
        base_equal = bool(fetched_base) and fetched_base == car_base

        if brand_unknown:
            if cid in legacy_hint_car_ids:
                legacy_hint_conflicts.append(
                    {
                        "carId": cid,
                        "brand": car.get("brand", ""),
                        "model": car_model,
                        "conflictReasons": ["legacy_hint_brand_unknown"]
                        + ([] if base_equal else ["legacy_hint_model_mismatch"]),
                    }
                )
            if base_equal:
                name_only_hints.append(
                    {
                        "carId": cid,
                        "brand": car.get("brand", ""),
                        "model": car_model,
                        "verificationStatus": car.get("verificationStatus", "unverified"),
                        "brandMatched": False,
                        "note": "仅车型基础名称相近但上游品牌未知，禁止据此归并。",
                    }
                )
            continue

        same_brand = bool(norm_brand) and car_brand == norm_brand
        match_reasons: list[str] = []

        if cid in legacy_hint_car_ids:
            hint_mismatch: list[str] = []
            if not same_brand:
                hint_mismatch.append("legacy_hint_brand_mismatch")
            if not base_equal:
                hint_mismatch.append("legacy_hint_model_mismatch")
            if hint_mismatch:
                legacy_hint_conflicts.append(
                    {
                        "carId": cid,
                        "brand": car.get("brand", ""),
                        "model": car_model,
                        "conflictReasons": hint_mismatch,
                    }
                )
            else:
                match_reasons.append("legacy_show_id_hint")

        if same_brand and base_equal:
            if clean_text(car_model).casefold() == clean_text(norm_model).casefold():
                match_reasons.append("same_brand_exact_model")
            else:
                match_reasons.append("same_brand_normalized_base_model")
            if car_suffix != fetched_suffix:
                match_reasons.append("suffix_or_generation_differs")

        if match_reasons:
            candidate_matches.append(
                {
                    "carId": cid,
                    "brand": car.get("brand", ""),
                    "model": car_model,
                    "verificationStatus": car.get("verificationStatus", "unverified"),
                    "matchReasons": match_reasons,
                    "existingSuffix": car_suffix or None,
                    "fetchedSuffix": fetched_suffix or None,
                }
            )
        elif base_equal and not same_brand:
            cross_brand_same_model.append(
                {
                    "carId": cid,
                    "brand": car.get("brand", ""),
                    "model": car_model,
                    "reason": "same_model_name_different_brand",
                }
            )

    return candidate_matches, legacy_hint_conflicts, cross_brand_same_model, name_only_hints


def reconcile_ciasi_sync(
    original: dict[str, Any],
    fetched_items: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    min_year: int,
    max_year: int,
    limit: int | None,
    black_ids: set[str],
    black_models: set[tuple[str, str]],
    black_show_ids: set[int],
    list_show_ids_before_limit: set[int] | None = None,
    pre_blacklisted_entries: list[dict[str, Any]] | None = None,
    skipped_pickups: list[dict[str, Any]] | None = None,
    observed_upstream_by_show_id: dict[int, dict[str, Any]] | None = None,
    upstream_completeness: str = "unverifiable",
) -> dict[str, Any]:
    """
    Reconcile fetched C-IASI reports against the official catalog in a strictly read-only,
    deterministic, non-destructive way.
    """
    proposed = copy.deepcopy(original)
    ciasi_index, cars_by_id = build_existing_ciasi_index(original)

    sorted_fetched = sorted(fetched_items, key=lambda pair: int(pair[0]["show_id"]))
    seen_fetched_ids: set[int] = set()
    for entry, _ in sorted_fetched:
        sid = int(entry["show_id"])
        if sid in seen_fetched_ids:
            raise ValueError(f"C-IASI 报告 ID 重复: show-{sid}")
        seen_fetched_ids.add(sid)

    matched_unchanged: list[dict[str, Any]] = []
    matched_unconfirmed: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    pending_review: list[dict[str, Any]] = []
    skipped_blacklisted: list[dict[str, Any]] = []
    new_car_groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

    observed_map: dict[int, dict[str, Any]] = dict(observed_upstream_by_show_id or {})
    for sp in skipped_pickups or []:
        sid = int(sp["show_id"])
        observed_map.setdefault(
            sid,
            {
                "showId": sid,
                "year": int(sp["year"]),
                "level": sp.get("level", ""),
                "rawBrand": sp.get("brand", ""),
                "rawModel": sp.get("model", ""),
                "status": "filtered_out_of_scope_vehicle_type",
                "filterReason": sp.get("reason") or "out_of_scope_vehicle_type",
            },
        )

    for entry in sorted(pre_blacklisted_entries or [], key=lambda e: int(e["show_id"])):
        sid = int(entry["show_id"])
        rkey = f"C-IASI:{sid}"
        owners = [o["carId"] for o in ciasi_index.get(rkey, [])]
        observed_map[sid] = {
            "showId": sid,
            "year": int(entry["year"]),
            "rawBrand": entry.get("raw_brand", ""),
            "rawModel": entry.get("raw_model", ""),
            "status": "filtered_blacklisted_show_id",
        }
        skipped_blacklisted.append(
            {
                "reportKey": rkey,
                "showId": sid,
                "testYear": int(entry["year"]),
                "rawBrand": entry.get("raw_brand", ""),
                "rawModel": entry.get("raw_model", ""),
                "reportUrl": entry.get("report_url") or SHOW_URL_TEMPLATE.format(show_id=sid),
                "reason": "blacklisted_show_id",
                "existingOwnerCarIds": owners,
                "preservedInProposedCatalog": bool(owners),
            }
        )

    matched_report_keys: set[str] = set()

    for entry, detail in sorted_fetched:
        fetched = _build_fetched_record(entry, detail)
        rkey = fetched["reportKey"]
        sid = fetched["showId"]

        # Case 1: Report identity already exists in official catalog.
        if rkey in ciasi_index:
            matched_report_keys.add(rkey)
            owners = ciasi_index[rkey]
            shared_owner_ids = [o["carId"] for o in owners]
            is_shared = len(shared_owner_ids) > 1

            for owner in owners:
                diffs, conflict_reasons, unconfirmed_fields, unconfirmed_reasons = (
                    _compare_existing_owner(owner, fetched)
                )
                if diffs or conflict_reasons:
                    conflict_id = deterministic_id(
                        "ciasi-conflict",
                        {"reportKey": rkey, "carId": owner["carId"], "reasons": conflict_reasons},
                    )
                    conflicts.append(
                        {
                            "conflictId": conflict_id,
                            "reportKey": rkey,
                            "showId": sid,
                            "carId": owner["carId"],
                            "carBrand": owner["brand"],
                            "carModel": owner["model"],
                            "carVerificationStatus": owner["verificationStatus"],
                            "sharedReport": is_shared,
                            "sharedOwnerCarIds": shared_owner_ids,
                            "conflictReasons": conflict_reasons,
                            "unconfirmedFields": unconfirmed_fields,
                            "unconfirmedReasons": unconfirmed_reasons,
                            "diffs": diffs,
                            "existingReport": copy.deepcopy(owner["test"]),
                            "fetched": fetched,
                            "action": "preserved_existing_manual_review_required",
                        }
                    )
                elif unconfirmed_fields or unconfirmed_reasons:
                    unconf_id = deterministic_id(
                        "ciasi-unconfirmed",
                        {"reportKey": rkey, "carId": owner["carId"], "reasons": unconfirmed_reasons},
                    )
                    unconf_record = {
                        "unconfirmedId": unconf_id,
                        "reportKey": rkey,
                        "showId": sid,
                        "carId": owner["carId"],
                        "carBrand": owner["brand"],
                        "carModel": owner["model"],
                        "carVerificationStatus": owner["verificationStatus"],
                        "sharedReport": is_shared,
                        "sharedOwnerCarIds": shared_owner_ids,
                        "protocolStatus": fetched["protocol"]["status"],
                        "unconfirmedFields": unconfirmed_fields,
                        "unconfirmedReasons": unconfirmed_reasons,
                        "existingReport": copy.deepcopy(owner["test"]),
                        "fetched": fetched,
                        "action": "preserved_existing_insufficient_evidence_review_required",
                    }
                    matched_unconfirmed.append(unconf_record)
                    pending_review.append(
                        {
                            "reviewId": deterministic_id(
                                "ciasi-review",
                                {"reportKey": rkey, "kind": "existing_report_unconfirmed", "carId": owner["carId"]},
                            ),
                            "kind": "existing_report_unconfirmed",
                            "unconfirmedId": unconf_id,
                            "reportKey": rkey,
                            "showId": sid,
                            "carId": owner["carId"],
                            "reviewReasons": ["existing_report_insufficient_evidence", *unconfirmed_reasons],
                            "unconfirmedFields": unconfirmed_fields,
                            "candidateMatches": [],
                            "crossBrandSameModelWarnings": [],
                            "unknownFields": fetched["unknownFields"],
                            "fetched": fetched,
                            "action": "preserved_existing_manual_review_required",
                        }
                    )
                else:
                    matched_unchanged.append(
                        {
                            "reportKey": rkey,
                            "showId": sid,
                            "carId": owner["carId"],
                            "carVerificationStatus": owner["verificationStatus"],
                            "sharedReport": is_shared,
                            "sharedOwnerCarIds": shared_owner_ids,
                            "protocolStatus": fetched["protocol"]["status"],
                            "judgmentReasons": [
                                "summary_grades_matched",
                                "structured_detail_grades_matched",
                                "official_protocol_matched",
                                "owner_brand_model_and_trim_confirmed",
                            ],
                            "fetched": fetched,
                        }
                    )
            continue

        # Case 2: Unindexed report — check model blacklist (with star annotation already stripped).
        if (
            fetched["brandStatus"] == "known"
            and (fetched["normalizedBrand"], fetched["normalizedModel"]) in black_models
        ):
            skipped_blacklisted.append(
                {
                    "reportKey": rkey,
                    "showId": sid,
                    "testYear": fetched["testYear"],
                    "rawBrand": fetched["rawBrand"],
                    "rawModel": fetched["rawModel"],
                    "normalizedBrand": fetched["normalizedBrand"],
                    "normalizedModel": fetched["normalizedModel"],
                    "reportUrl": fetched["reportUrl"],
                    "reason": "blacklisted_model",
                    "existingOwnerCarIds": [],
                    "preservedInProposedCatalog": False,
                }
            )
            continue

        candidate_matches, legacy_hint_conflicts, cross_brand, name_only_hints = (
            _discover_candidate_cars(fetched, cars_by_id)
        )

        extra_reasons = list(fetched["identityConflicts"])
        if any(cell["status"] == "conflict" for cell in fetched["rawSummaryCells"].values()):
            extra_reasons.append("summary_rating_conflict")
        if any(t["configConflicts"] for t in fetched["testedTrimSafety"]["trims"]):
            extra_reasons.append("tested_config_conflict")
        if fetched["protocol"]["status"] == "unknown":
            extra_reasons.append(f"protocol_{fetched['protocol']['parseStatus']}")
        elif fetched["protocol"]["status"] == "conflict":
            extra_reasons.append("protocol_conflict")
        if fetched["bodyType"] is None:
            extra_reasons.append("body_type_unknown")
        if fetched.get("subRatingConflicts"):
            extra_reasons.append("detail_sub_rating_conflict")
        if fetched.get("unrecognizedRatings"):
            extra_reasons.append("detail_unrecognized_rating_evidence")
        if fetched.get("scoreAnomalies"):
            extra_reasons.append("detail_score_anomaly")
            if any(a.get("reason") == "conflicting_scores" for a in fetched["scoreAnomalies"]):
                extra_reasons.append("score_observations_conflict")

        if fetched["identityConflicts"]:
            pending_review.append({
                "reviewId": deterministic_id("ciasi-review", {"reportKey": rkey, "kind": "identity_conflict"}),
                "kind": "identity_conflict", "reportKey": rkey, "showId": sid, "suggestedId": None,
                "reviewReasons": [*extra_reasons, "cannot_confirm_car_assignment"],
                "candidateMatches": candidate_matches, "legacyHintConflicts": legacy_hint_conflicts,
                "nameOnlyHints": name_only_hints, "crossBrandSameModelWarnings": cross_brand,
                "unknownFields": fetched["unknownFields"], "fetched": fetched,
                "action": "manual_review_required_not_applied",
            })
            continue

        # Subcase 2a: Unknown brand -> cannot confirm car identity (no suggestedId generated).
        if fetched["brandStatus"] == "unknown":
            review_reasons = ["unknown_brand", "identity_unconfirmed", *extra_reasons]
            if legacy_hint_conflicts:
                review_reasons.append("legacy_hint_conflict")
            review_id = deterministic_id("ciasi-review", {"reportKey": rkey, "kind": "unconfirmed_identity"})
            pending_review.append(
                {
                    "reviewId": review_id,
                    "kind": "unconfirmed_identity",
                    "reportKey": rkey,
                    "showId": sid,
                    "suggestedId": None,
                    "reviewReasons": review_reasons,
                    "candidateMatches": [],
                    "legacyHintConflicts": legacy_hint_conflicts,
                    "nameOnlyHints": name_only_hints,
                    "crossBrandSameModelWarnings": [],
                    "unknownFields": fetched["unknownFields"],
                    "fetched": fetched,
                    "action": "manual_review_required_not_applied",
                }
            )
            continue

        # Subcase 2a-bis: Legacy fixed mapping conflicts with brand/model identity!
        if legacy_hint_conflicts and not candidate_matches:
            review_reasons = ["legacy_hint_conflict", "cannot_confirm_car_assignment", *extra_reasons]
            review_id = deterministic_id(
                "ciasi-review", {"reportKey": rkey, "kind": "legacy_hint_conflict"}
            )
            pending_review.append(
                {
                    "reviewId": review_id,
                    "kind": "legacy_hint_conflict",
                    "reportKey": rkey,
                    "showId": sid,
                    "suggestedId": None,
                    "reviewReasons": review_reasons,
                    "candidateMatches": [],
                    "legacyHintConflicts": legacy_hint_conflicts,
                    "crossBrandSameModelWarnings": cross_brand,
                    "unknownFields": fetched["unknownFields"],
                    "fetched": fetched,
                    "action": "manual_review_required_not_applied",
                }
            )
            continue

        # Subcase 2b: Matches 1 existing car -> still ONLY goes to audit.pendingReview!
        if len(candidate_matches) == 1:
            match = candidate_matches[0]
            review_reasons = ["new_report_for_existing_car"]
            if "suffix_or_generation_differs" in match["matchReasons"]:
                review_reasons.append("suffix_or_generation_check_required")
            if legacy_hint_conflicts:
                review_reasons.append("legacy_hint_conflict")
            if match["verificationStatus"] == "community-verified":
                review_reasons.append("target_car_is_verified")
            review_reasons.extend(extra_reasons)

            review_id = deterministic_id(
                "ciasi-review",
                {"reportKey": rkey, "kind": "new_report_for_existing_car", "carId": match["carId"]},
            )
            pending_review.append(
                {
                    "reviewId": review_id,
                    "kind": "new_report_for_existing_car",
                    "reportKey": rkey,
                    "showId": sid,
                    "reviewReasons": review_reasons,
                    "candidateMatches": candidate_matches,
                    "legacyHintConflicts": legacy_hint_conflicts,
                    "crossBrandSameModelWarnings": cross_brand,
                    "unknownFields": fetched["unknownFields"],
                    "fetched": fetched,
                    "action": "manual_review_required_not_applied",
                }
            )
            continue

        # Subcase 2c: Multiple candidate cars -> ambiguous match.
        if len(candidate_matches) > 1:
            review_reasons = ["multiple_candidate_cars", "cannot_confirm_car_assignment", *extra_reasons]
            if legacy_hint_conflicts:
                review_reasons.append("legacy_hint_conflict")
            review_id = deterministic_id("ciasi-review", {"reportKey": rkey, "kind": "ambiguous_car_match"})
            pending_review.append(
                {
                    "reviewId": review_id,
                    "kind": "ambiguous_car_match",
                    "reportKey": rkey,
                    "showId": sid,
                    "suggestedId": None,
                    "reviewReasons": review_reasons,
                    "candidateMatches": candidate_matches,
                    "legacyHintConflicts": legacy_hint_conflicts,
                    "crossBrandSameModelWarnings": cross_brand,
                    "unknownFields": fetched["unknownFields"],
                    "fetched": fetched,
                    "action": "manual_review_required_not_applied",
                }
            )
            continue

        # Subcase 2d: Brand-new car candidate (check raw base slug against black_ids first).
        base_slug_check, _ = build_slug_id_and_code(
            fetched["normalizedBrand"], fetched["normalizedModel"], fetched["testYear"]
        )
        if base_slug_check and base_slug_check in black_ids:
            skipped_blacklisted.append(
                {
                    "reportKey": rkey,
                    "showId": sid,
                    "testYear": fetched["testYear"],
                    "rawBrand": fetched["rawBrand"],
                    "rawModel": fetched["rawModel"],
                    "normalizedBrand": fetched["normalizedBrand"],
                    "normalizedModel": fetched["normalizedModel"],
                    "reportUrl": fetched["reportUrl"],
                    "reason": "blacklisted_car_id",
                    "existingOwnerCarIds": [],
                    "preservedInProposedCatalog": False,
                }
            )
            continue

        group_key = (
            fetched["normalizedBrand"],
            fetched["normalizedModel"],
            str(fetched["bodyType"] or "unknown"),
        )
        new_car_groups.setdefault(group_key, []).append(
            {"fetched": fetched, "crossBrand": cross_brand, "extraReasons": extra_reasons}
        )

    # Build deterministic independent new-car candidate review records (checking used_ids collisions!).
    used_public_and_candidate_ids: set[str] = set(cars_by_id.keys())
    new_car_candidates: list[dict[str, Any]] = []
    for group_key in sorted(new_car_groups):
        norm_brand, norm_model, body_type = group_key
        items = sorted(
            new_car_groups[group_key],
            key=lambda x: (-x["fetched"]["testYear"], x["fetched"]["showId"]),
        )
        latest = items[0]["fetched"]
        suggested_slug, suggested_code = build_slug_id_and_code(
            norm_brand,
            norm_model,
            latest["testYear"],
            used_public_and_candidate_ids,
            require_mapped_brand=True,
        )
        suggested_id_status = (
            "generated_non_colliding"
            if suggested_slug is not None
            else "brand_slug_unmapped_manual_required"
        )
        candidate_id = deterministic_id(
            "ciasi-new-car",
            {
                "brand": norm_brand,
                "model": norm_model,
                "bodyType": body_type,
                "reportKeys": sorted(x["fetched"]["reportKey"] for x in items),
            },
        )
        all_cross_brand: dict[str, dict[str, Any]] = {}
        group_reasons = ["new_car_requires_manual_creation"]
        if suggested_slug is None:
            group_reasons.append("brand_slug_unmapped_manual_id_required")
        for item in items:
            for cb in item["crossBrand"]:
                all_cross_brand[cb["carId"]] = cb
            for r in item["extraReasons"]:
                if r not in group_reasons:
                    group_reasons.append(r)

        new_car_record = {
            "candidateId": candidate_id,
            "reviewRequired": True,
            "notAddedToProposedCatalog": True,
            "suggestedId": suggested_slug,
            "suggestedCode": suggested_code,
            "suggestedIdStatus": suggested_id_status,
            "normalizedBrand": norm_brand,
            "normalizedModel": norm_model,
            "bodyType": body_type if body_type != "unknown" else None,
            "bodyTypeStatus": "recognized" if body_type != "unknown" else "unknown",
            "rawBrands": sorted({x["fetched"]["rawBrand"] for x in items}),
            "rawModels": sorted({x["fetched"]["rawModel"] for x in items}),
            "manufacturers": sorted({x["fetched"]["manufacturer"] for x in items if x["fetched"]["manufacturer"]}),
            "reportKeys": [x["fetched"]["reportKey"] for x in items],
            "reports": [x["fetched"] for x in items],
            "testedTrimSafety": latest["testedTrimSafety"],
            "unknownFields": sorted({f for x in items for f in x["fetched"]["unknownFields"]}),
            "reviewReasons": group_reasons,
            "crossBrandSameModelWarnings": [all_cross_brand[k] for k in sorted(all_cross_brand)],
        }
        new_car_candidates.append(new_car_record)

        for item in items:
            f = item["fetched"]
            review_id = deterministic_id(
                "ciasi-review",
                {"reportKey": f["reportKey"], "kind": "new_car_candidate", "candidateId": candidate_id},
            )
            pending_review.append(
                {
                    "reviewId": review_id,
                    "kind": "new_car_candidate",
                    "candidateId": candidate_id,
                    "reportKey": f["reportKey"],
                    "showId": f["showId"],
                    "reviewReasons": ["new_car_requires_manual_creation", *item["extraReasons"]],
                    "candidateMatches": [],
                    "crossBrandSameModelWarnings": item["crossBrand"],
                    "unknownFields": f["unknownFields"],
                    "fetched": f,
                    "action": "manual_review_required_not_applied",
                }
            )

    # Case 3: Existing C-IASI reports absent from fetched set — preserved in full with exact reason.
    unfetched_in_range: list[dict[str, Any]] = []
    absent_out_of_range: list[dict[str, Any]] = []
    list_before_limit = list_show_ids_before_limit or set()

    for rkey in sorted(ciasi_index):
        if rkey in matched_report_keys:
            continue
        for owner in ciasi_index[rkey]:
            test_year = int(owner["test"]["testYear"])
            sid = owner["showId"]
            observed = observed_map.get(sid)
            record: dict[str, Any] = {
                "reportKey": rkey,
                "showId": sid,
                "carId": owner["carId"],
                "carVerificationStatus": owner["verificationStatus"],
                "testYear": test_year,
                "requestedYearRange": [min_year, max_year],
                "preservedInProposedCatalog": True,
                "observedInUpstream": observed is not None,
            }
            if observed is not None:
                record["observedUpstreamStatus"] = observed.get("status")
                if "year" in observed:
                    record["observedUpstreamYear"] = observed["year"]
                if observed.get("filterReason"):
                    record["filterReason"] = observed["filterReason"]
                if observed.get("level"):
                    record["observedUpstreamLevel"] = observed["level"]

            if test_year < min_year or test_year > max_year:
                if observed is not None and observed.get("status") == "filtered_out_of_scope_vehicle_type":
                    record["reason"] = "filtered_out_of_scope_vehicle_type"
                else:
                    record["reason"] = "outside_requested_year_range"
                absent_out_of_range.append(record)
            else:
                if observed is not None and (
                    sid in black_show_ids or observed.get("status") == "filtered_blacklisted_show_id"
                ):
                    record["reason"] = "blacklisted_show_id_not_fetched"
                elif observed is not None and observed.get("status") == "filtered_out_of_scope_vehicle_type":
                    record["reason"] = "filtered_out_of_scope_vehicle_type"
                elif observed is not None and observed.get("status") == "outside_requested_year_range":
                    record["reason"] = "upstream_year_changed_out_of_range"
                elif limit is not None and sid in list_before_limit:
                    record["observedInUpstream"] = True
                    record["reason"] = "excluded_by_limit"
                elif observed is not None:
                    record["reason"] = "returned_detail_not_fetched"
                else:
                    record["reason"] = "not_returned_by_upstream"
                unfetched_in_range.append(record)

    # Sort all audit lists deterministically.
    matched_unchanged.sort(key=lambda x: (x["showId"], x["carId"]))
    matched_unconfirmed.sort(key=lambda x: (x["showId"], x["carId"], x["unconfirmedId"]))
    conflicts.sort(key=lambda x: (x["showId"], x["carId"], x["conflictId"]))
    pending_review.sort(key=lambda x: (x["showId"], x["kind"], x["reviewId"]))
    new_car_candidates.sort(key=lambda x: (x["normalizedBrand"], x["normalizedModel"], x["candidateId"]))
    unfetched_in_range.sort(key=lambda x: (x["showId"], x["carId"]))
    absent_out_of_range.sort(key=lambda x: (x["showId"], x["carId"]))
    skipped_blacklisted.sort(key=lambda x: (x["showId"], x["reason"]))

    # P2-05: Distinguish expanded vs narrowed year range & separate the 4 completeness concepts.
    is_default_years = [min_year, max_year] == [DEFAULT_MIN_YEAR, DEFAULT_MAX_YEAR]
    covers_default_years = min_year <= DEFAULT_MIN_YEAR and max_year >= DEFAULT_MAX_YEAR
    narrowed_year_range = not covers_default_years
    if is_default_years:
        year_range_relation = "default"
    elif covers_default_years:
        year_range_relation = "expanded"
    else:
        year_range_relation = "narrowed"

    incomplete_reasons: list[str] = []
    if limit is not None:
        incomplete_reasons.append("limit_applied")
    if narrowed_year_range:
        incomplete_reasons.append("narrowed_year_range")
    if any(r["reason"] == "not_returned_by_upstream" for r in unfetched_in_range):
        incomplete_reasons.append("existing_in_range_reports_absent_from_upstream")
    if any(r["reason"] == "excluded_by_limit" for r in unfetched_in_range):
        incomplete_reasons.append("existing_reports_excluded_by_limit")
    if any(r["reason"] == "upstream_year_changed_out_of_range" for r in unfetched_in_range):
        incomplete_reasons.append("existing_reports_upstream_year_changed")
    if any(r["reason"] == "blacklisted_show_id_not_fetched" for r in unfetched_in_range):
        incomplete_reasons.append("existing_reports_filtered_by_blacklist")
    if any(r["reason"] == "returned_detail_not_fetched" for r in unfetched_in_range):
        incomplete_reasons.append("existing_reports_detail_not_fetched")
    if any(r["reason"] == "filtered_out_of_scope_vehicle_type" for r in unfetched_in_range):
        incomplete_reasons.append("existing_reports_filtered_by_vehicle_type")
    if absent_out_of_range:
        incomplete_reasons.append("existing_reports_outside_year_range")
    if upstream_completeness != "verified":
        incomplete_reasons.append("upstream_completeness_unverifiable")

    if limit is not None or narrowed_year_range or unfetched_in_range:
        collection_status = "partial"
    else:
        collection_status = upstream_completeness

    existing_ciasi_total = sum(len(owners) for owners in ciasi_index.values())
    completeness = {
        "requestedScope": {
            "agencies": ["C-IASI"],
            "yearRange": [min_year, max_year],
            "defaultYearRange": [DEFAULT_MIN_YEAR, DEFAULT_MAX_YEAR],
            "isDefaultYearRange": is_default_years,
            "yearRangeRelation": year_range_relation,
            "limit": limit,
            "limitSelectionOrder": "testYear_desc_showId_asc" if limit is not None else None,
        },
        "collectionCompleteness": collection_status,
        "upstreamCompletenessProof": upstream_completeness,
        "existingAssignmentPreservation": {
            "existingCiasiAssignments": existing_ciasi_total,
            "preserved": existing_ciasi_total,
            "missing": 0,
            "allPreserved": True,
        },
        "manualReviewStatus": "pending",
    }

    # Existing assignment counts and upstream row counts have different denominators.
    absent = [r for r in unfetched_in_range if r["reason"] == "not_returned_by_upstream"]
    excluded = [r for r in unfetched_in_range if r["reason"] == "excluded_by_limit"]
    filtered = [r for _, r in sorted(observed_map.items()) if r["status"] == "filtered_out_of_scope_vehicle_type"]
    audit = {
        "pendingReview": pending_review,
        "conflicts": conflicts,
        "matchedUnchanged": matched_unchanged,
        "matchedUnconfirmed": matched_unconfirmed,
        "unfetchedInRange": unfetched_in_range,
        "absentFromUpstreamInRange": absent,
        "excludedByLimit": excluded,
        "filteredVehicleTypes": filtered,
        "absentOutOfRange": absent_out_of_range,
        "newCarCandidates": new_car_candidates,
        "skippedBlacklisted": skipped_blacklisted,
    }

    extra_counts = {
        "existingCiasiAssignments": existing_ciasi_total,
        **{key: len(rows) for key, rows in audit.items()},
        "skippedPickups": sum("皮卡" in r.get("level", "") for r in filtered),
    }

    return {
        "proposedCatalog": proposed,
        "audit": audit,
        "incompleteReasons": incomplete_reasons,
        "completeness": completeness,
        "extraCounts": extra_counts,
        "restrictedScope": narrowed_year_range,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="采集 C-IASI 中保研官方碰撞结果并输出人工审核候选")
    parser.add_argument(
        "--min-year",
        type=int,
        default=DEFAULT_MIN_YEAR,
        help=f"最早收录测评年份（默认 {DEFAULT_MIN_YEAR}）",
    )
    parser.add_argument(
        "--max-year",
        type=int,
        default=DEFAULT_MAX_YEAR,
        help=f"最新收录测评年份（默认 {DEFAULT_MAX_YEAR}）",
    )
    parser.add_argument("--delay-min", type=float, default=0.4, help="详情页请求最小间隔（秒）")
    parser.add_argument("--delay-max", type=float, default=0.9, help="详情页请求最大间隔（秒）")
    add_options(parser)
    args = parser.parse_args()
    if args.min_year < MIN_VALID_YEAR or args.max_year > MAX_VALID_YEAR:
        parser.error(f"年份范围必须在 {MIN_VALID_YEAR}–{MAX_VALID_YEAR} 之间")
    if args.min_year > args.max_year:
        parser.error("最早年份不能晚于最新年份")
    if not (math.isfinite(args.delay_min) and math.isfinite(args.delay_max)):
        parser.error("延时参数必须为有限数字")
    if args.delay_min < 0 or args.delay_max < 0:
        parser.error("延时参数不能为负数")
    if args.delay_min > args.delay_max:
        parser.error("最小延时不能大于最大延时")
    return args


def main() -> None:
    args = parse_args()
    output = Candidates(args.candidate_dir)
    if not CARS_JSON.exists():
        print(f"找不到 {CARS_JSON}")
        sys.exit(1)

    original = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    # Validate existing catalog report identity index fail-closed BEFORE any network request.
    build_existing_ciasi_index(original)
    black_ids, black_models, black_show_ids = load_blacklist()

    # Disable automatic redirects so every redirect hop is explicitly origin- and ID-validated.
    with httpx.Client(headers=BASE_HEADERS, follow_redirects=False) as client:
        print(f"[1/4] 正在请求 C-IASI 官方列表接口（{args.min_year}–{args.max_year}）...")
        observed_upstream: dict[int, dict[str, Any]] = {}
        entries, skipped_out_of_scope = parse_list_entries(
            client, args.min_year, args.max_year, observations=observed_upstream
        )
        pre_blacklisted = [e for e in entries if e["show_id"] in black_show_ids]
        entries = [e for e in entries if e["show_id"] not in black_show_ids]
        if not entries:
            raise SystemExit("C-IASI 筛选后结果为空，未生成候选。")

        # P2-06: Sort canonically BEFORE applying --limit so limit selection is order-invariant.
        entries = sorted(entries, key=lambda e: (-int(e["year"]), int(e["show_id"])))
        list_show_ids_before_limit = {int(e["show_id"]) for e in entries}
        if args.limit is not None:
            entries = entries[: args.limit]
        print(
            f"  共获取有效乘用车记录 {len(entries)} 条，"
            f"过滤范围外车型（皮卡/货车等）{len(skipped_out_of_scope)} 条。"
        )

        print("[2/4] 正在抓取各车型详情页（含防风控延时）...")
        fetched_items: list[tuple[dict[str, Any], dict[str, Any]]] = []
        failed_shows: list[tuple[int, str]] = []

        for idx, entry in enumerate(entries):
            sid = int(entry["show_id"])
            report_url = entry.get("report_url")
            try:
                _validate_show_id_and_url(sid, report_url)
                resp = request_with_retry(client, str(report_url), expected_show_id=sid)
                if resp.status_code != 200:
                    raise ValueError(f"HTTP {resp.status_code}")
                detail = parse_detail_page(resp.text)
                fetched_items.append((entry, detail))
                trim_cnt = len(detail.get("trims") or [])
                print(
                    f"  [{idx + 1}/{len(entries)}] show-{sid} {entry['year']} "
                    f"{entry.get('raw_brand', '')} {entry.get('raw_model', '')} "
                    f"| trims={trim_cnt} | msrp={detail.get('tested_msrp')}"
                )
            except Exception as exc:
                failed_shows.append((sid, str(exc)))
                print(
                    f"  [失败] show-{sid} {entry.get('raw_brand', '')} "
                    f"{entry.get('raw_model', '')}: {exc}"
                )

            if idx < len(entries) - 1:
                time.sleep(random.uniform(args.delay_min, args.delay_max))

    if failed_shows or not fetched_items:
        raise SystemExit(
            f"中保研详情缺失或请求失败（失败 {len(failed_shows)} 条，成功 {len(fetched_items)} 条），未生成候选。"
        )

    print("\n[3/4] 正在按可信报告身份执行只读核对与人工审核分类（不修改已有车型）...")
    upstream_completeness = "unverifiable"
    reconciled = reconcile_ciasi_sync(
        original,
        fetched_items,
        min_year=args.min_year,
        max_year=args.max_year,
        limit=args.limit,
        black_ids=black_ids,
        black_models=black_models,
        black_show_ids=black_show_ids,
        list_show_ids_before_limit=list_show_ids_before_limit,
        pre_blacklisted_entries=pre_blacklisted,
        skipped_pickups=skipped_out_of_scope,
        observed_upstream_by_show_id=observed_upstream,
        upstream_completeness=upstream_completeness,
    )

    counts = reconciled["extraCounts"]
    print("\n[4/4] 同步审核汇总报告：")
    print(
        f"  - 官网抓取乘用车记录：{len(fetched_items)} 条"
        f"（失败 {len(failed_shows)} 条，过滤范围外车型 {counts['filteredVehicleTypes']} 条，"
        f"黑名单跳过 {counts['skippedBlacklisted']} 条）"
    )
    print(f"  - 已有报告完全保留：{counts['existingCiasiAssignments']} 条（proposedCatalog 既有车型零改动）")
    print(f"  - 已有报告已确认一致：{counts['matchedUnchanged']} 条")
    print(f"  - 已有报告证据不足待审（audit.matchedUnconfirmed）：{counts['matchedUnconfirmed']} 条")
    print(f"  - 已有报告内容/身份冲突（audit.conflicts）：{counts['conflicts']} 条")
    print(f"  - 待审队列总计（audit.pendingReview）：{counts['pendingReview']} 条")
    print(f"  - 全新车型候选（audit.newCarCandidates）：{counts['newCarCandidates']} 台")
    print(
        f"  - 本次未抓取的已有报告：范围内未抓 {counts['unfetchedInRange']} 条，"
        f"其中未返回 {counts['absentFromUpstreamInRange']} 条、主动排除 {counts['excludedByLimit']} 条，"
        f"范围外历史 {counts['absentOutOfRange']} 条（均已保留）"
    )

    years = [args.min_year, args.max_year]
    output.finish(
        reconciled["proposedCatalog"],
        original,
        scope={
            "agencies": ["C-IASI"],
            "yearRange": years,
            "defaultYearRange": [DEFAULT_MIN_YEAR, DEFAULT_MAX_YEAR],
            "limit": args.limit,
            "limitSelectionOrder": "testYear_desc_showId_asc" if args.limit is not None else None,
        },
        successes={"C-IASI": len(fetched_items)},
        failed=len(failed_shows),
        restricted=reconciled["restrictedScope"],
        skipped=counts["filteredVehicleTypes"] + counts["skippedBlacklisted"],
        incomplete_reasons=reconciled["incompleteReasons"],
        extra_counts=counts,
        extra_fields={
            "completeness": reconciled["completeness"],
            "audit": reconciled["audit"],
        },
    )


if __name__ == "__main__":
    main()
