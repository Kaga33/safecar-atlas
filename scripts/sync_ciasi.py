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

import httpx
from bs4 import BeautifulSoup, Tag

from candidate_output import Candidates, add_options

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
BLACKLIST_JSON = ROOT / "scripts" / "discontinued_blacklist.json"


def load_blacklist() -> tuple[set[str], set[tuple[str, str]], set[int]]:
    if not BLACKLIST_JSON.exists():
        return set(), set(), set()
    raw = json.loads(BLACKLIST_JSON.read_text(encoding="utf-8"))
    ids = set(raw.get("carIds", []))
    models = {(str(p[0]), str(p[1])) for p in raw.get("models", []) if len(p) == 2}
    show_ids = {int(s) for s in raw.get("ciasiShowIds", [])}
    return ids, models, show_ids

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
VALID_GRADES = {"G+", "G", "A", "M", "P", "N/A"}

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

AIRBAG_WEIGHTS = {
    "驾驶员正面气囊": 1,
    "前排乘员正面气囊": 1,
    "前排侧气囊": 2,
    "后排侧气囊": 2,
    "前/后排侧气帘": 2,
    "前排中间气囊": 1,
    "驾驶席膝部气囊": 1,
    "副驾驶席膝部气囊": 1,
}

# 已有精修车型对应的官方 C-IASI show_id 映射（按实测年份与车型严格核对）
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

BRAND_ALIAS_MAP: dict[str, str] = {
    "梅赛德斯-奔驰": "奔驰",
    "东风日产": "日产",
    "上汽飞凡": "飞凡",
    "极石牌": "极石",
    "精灵": "smart",
    "玛斯丹": "福特",
    "合众": "哪吒",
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


def request_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
    max_retries: int = 3,
) -> httpx.Response:
    """Send GET request with exponential backoff retry on transient errors."""
    base_delay = 1.5
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            resp = client.get(url, params=params, headers=headers, timeout=timeout)
            if resp.status_code in RETRYABLE_STATUS_CODES:
                if attempt < max_retries:
                    wait_s = base_delay * (2**attempt) + random.uniform(0.3, 1.0)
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
                wait_s = base_delay * (2**attempt) + random.uniform(0.3, 1.0)
                print(
                    f"  [重试] {type(exc).__name__} ({url}), {wait_s:.1f}s 后重试 ({attempt + 1}/{max_retries})"
                )
                time.sleep(wait_s)
                continue
            raise
    assert last_exc is not None
    raise last_exc


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_grade(raw: str | None) -> str:
    if not raw:
        return "N/A"
    s = raw.strip()
    if s in ICON_GRADE_MAP:
        return ICON_GRADE_MAP[s]
    for path_key, grade in ICON_GRADE_MAP.items():
        if path_key in s:
            return grade
    upper = s.upper()
    if upper in ("G+", "G", "A", "M", "P"):
        return upper
    return "N/A"


def parse_grade_from_cell(cell: Tag) -> str:
    img = cell.find("img")
    if img and img.get("src"):
        g = normalize_grade(str(img.get("src")))
        if g != "N/A":
            return g
    txt = clean_text(cell.get_text())
    return normalize_grade(txt)


def infer_body_type(level_text: str) -> str | None:
    lvl = clean_text(level_text).upper()
    if "皮卡" in lvl:
        return None
    if "MPV" in lvl:
        return "mpv"
    if "SUV" in lvl:
        return "suv"
    return "sedan"


def infer_energy_type(model_num: str, brand: str, model: str) -> str:
    text = f"{model_num} {brand} {model}".upper()
    if any(k in text for k in ("PHEV", "SHEV", "REEV", "HEV", "DM-I", "混动", "增程")):
        return "hybrid"
    ev_tokens = (
        "BEV",
        "E-TRON",
        "ID.",
        "MACH-E",
        "MODEL 3",
        "MODEL Y",
        "MEGA",
        "SU7",
        "YU7",
        "ES8",
        "ET5",
        "EC6",
        "L60",
        "L90",
        "I5",
        "I6",
        "I8",
        "BZ5",
        "P7",
        "P5",
        "X9",
        "N7",
        "007",
        "001",
        "R7",
        "LS7",
        "E5",
        "海豹",
        "好猫",
        "宋L",
        "萤火虫",
        "大家9",
        "阿维塔",
        "智界",
        "享界",
        "昊铂",
        "艾睿雅",
        "SMART #3",
        "ME7",
        "G3",
        "追光",
    )
    if any(k in text for k in ev_tokens):
        return "ev"
    if re.search(r"\bEV\b", text):
        return "ev"
    return "ice"


def normalize_brand_and_model(raw_brand: str, raw_model: str) -> tuple[str, str]:
    b = clean_text(raw_brand)
    m = clean_text(raw_model)
    if (b, m) in MODEL_OVERRIDE_MAP:
        return MODEL_OVERRIDE_MAP[(b, m)]
    b = BRAND_ALIAS_MAP.get(b, b)
    # Remove redundant brand prefix in model if any, or format nicely
    return b, m


def build_slug_id_and_code(brand: str, model: str, year: int, used_ids: set[str]) -> tuple[str, str]:
    brand_slug, brand_code = BRAND_SLUG_MAP.get(brand, ("car", "CAR"))
    if model in MODEL_SLUG_MAP:
        model_slug = MODEL_SLUG_MAP[model]
    else:
        ascii_part = re.sub(r"[^a-zA-Z0-9]+", "-", model).strip("-").lower()
        model_slug = ascii_part or f"model-{abs(hash(model)) % 10000}"

    base_id = f"{brand_slug}-{model_slug}-{year}"
    candidate = base_id
    suffix = 2
    while candidate in used_ids:
        candidate = f"{base_id}-{suffix}"
        suffix += 1
    used_ids.add(candidate)

    code_model = re.sub(r"[^A-Za-z0-9]+", "", model_slug).upper()[:8] or "MOD"
    code = f"{brand_code}-{code_model}-{str(year)[-2:]}"
    return candidate, code


def parse_list_entries(
    client: httpx.Client,
    min_year: int,
    max_year: int,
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
    payload = resp.json()
    if (not isinstance(payload, dict) or not isinstance(payload.get("data"), dict)
            or not isinstance(payload["data"].get("views"), str) or payload.get("success") is False):
        raise ValueError("C-IASI 列表业务响应异常")
    views_html = payload["data"]["views"]
    soup = BeautifulSoup(views_html, "html.parser")

    entries: list[dict[str, Any]] = []
    skipped_pickups: list[dict[str, Any]] = []

    tits = soup.select(".tableTit")
    tables = soup.select("table")
    if not tits or len(tits) != len(tables):
        raise ValueError("C-IASI 年份标题与结果表不匹配")
    seen = set()
    for tit, tbl in zip(tits, tables):
        year_m = re.search(r"(\d{4})", tit.get_text())
        if not year_m:
            raise ValueError("C-IASI 无法识别列表年份")
        year = int(year_m.group(1))
        if year < min_year or year > max_year:
            continue

        for tr in tbl.select("tr")[1:]:
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 10:
                raise ValueError("C-IASI 列表列数不足")

            show_id: int | None = None
            for td in tds[:4]:
                onclick = str(td.get("onclick") or "")
                m = re.search(r"/products/show-(\d+)\.html", onclick)
                if m:
                    show_id = int(m.group(1))
                    break
                a = td.find("a", href=True)
                if a:
                    m2 = re.search(r"/products/show-(\d+)\.html", str(a["href"]))
                    if m2:
                        show_id = int(m2.group(1))
                        break
            if show_id is None or show_id in seen:
                raise ValueError("C-IASI 报告 ID 缺失或重复")
            seen.add(show_id)

            raw_brand = clean_text(tds[1].get_text())
            raw_model = clean_text(tds[2].get_text())
            model_num = clean_text(tds[3].get_text())
            level = clean_text(tds[4].get_text())
            manufacturer = clean_text(tds[5].get_text())

            body_type = infer_body_type(level)
            if body_type is None:
                skipped_pickups.append(
                    {"show_id": show_id, "year": year, "brand": raw_brand, "model": raw_model}
                )
                continue

            summary = {
                "crashworthinessAndRepair": parse_grade_from_cell(tds[6]),
                "occupantSafety": parse_grade_from_cell(tds[7]),
                "pedestrianSafety": parse_grade_from_cell(tds[8]),
                "safetyAssist": parse_grade_from_cell(tds[9]),
            }
            if not any(g in {"G+", "G", "A", "M", "P"} for g in summary.values()):
                raise ValueError("C-IASI 列表无有效评级")
            nev_grade = parse_grade_from_cell(tds[10]) if len(tds) > 10 else "N/A"
            has_high_trim_star = "*" in tr.get_text()

            entries.append(
                {
                    "show_id": show_id,
                    "year": year,
                    "protocol": "2023版规程" if year >= 2024 else "2020版规程",
                    "raw_brand": raw_brand,
                    "raw_model": raw_model,
                    "model_num": model_num,
                    "level": level,
                    "body_type": body_type,
                    "manufacturer": manufacturer,
                    "summary": summary,
                    "nev_grade": nev_grade if nev_grade != "N/A" else None,
                    "has_high_trim_star": has_high_trim_star,
                    "report_url": SHOW_URL_TEMPLATE.format(show_id=show_id),
                }
            )

    return entries, skipped_pickups


def parse_config_status(img_src: str) -> str:
    if "icon-greendi" in img_src:
        return "standard"
    if "icon-yellowqu" in img_src:
        return "optional"
    if "icon-radca" in img_src:
        return "none"
    return "unknown"


def parse_detail_page(html_text: str) -> dict[str, Any]:
    soup = BeautifulSoup(html_text, "html.parser")
    is_new = bool(soup.select(".twoList .boxTwo"))

    # 1. 新车指导价
    msrp_m = re.search(r"新车指导价为\s*([0-9]+(?:\.[0-9]+)?)\s*万元", html_text)
    tested_msrp = float(msrp_m.group(1)) if msrp_m else None

    # 2. 各送测配置表（气囊、AEB、LSS）
    trims: list[dict[str, Any]] = []
    if is_new:
        for box in soup.select(".twoList .boxTwo"):
            th = box.select_one("th")
            trim_name = clean_text(th.get_text()) if th else ""
            cfg: dict[str, str] = {}
            for tr in box.select("tr")[1:]:
                sp = tr.select_one("span")
                im = tr.select_one("img")
                if sp and im and im.get("src"):
                    cfg[clean_text(sp.get_text())] = parse_config_status(str(im["src"]))
            if trim_name:
                trims.append({"name": trim_name, "config": cfg})
    else:
        for box in soup.select(".pur_left_con"):
            items = box.select(".pur_le_item")
            if not items:
                continue
            first_p = items[0].select_one("p")
            trim_name = clean_text(first_p.get_text()) if first_p else ""
            cfg = {}
            for item in items[1:]:
                txt_el = item.select_one(".pur_l_txt p")
                img_el = item.select_one(".pur_l_rig img")
                if txt_el and img_el and img_el.get("src"):
                    cfg[clean_text(txt_el.get_text())] = parse_config_status(str(img_el["src"]))
            if trim_name:
                trims.append({"name": trim_name, "config": cfg})

    # 3. 细分项目评级
    sub_ratings: dict[str, str] = {}
    if is_new:
        rb = soup.select_one(".twoList_right .boxfirstR")
        if rb:
            for tr in rb.select("tr"):
                cells = tr.find_all(["th", "td"], recursive=False)
                if len(cells) < 2:
                    continue
                # Rows with 2 cells have (item_name, result_cell); rows with 3 cells have (trim, item_name, result_cell)
                item_cell = cells[-2]
                res_cell = cells[-1]
                item_name = clean_text(item_cell.get_text())
                if item_name in SUB_ITEM_MAP:
                    key = SUB_ITEM_MAP[item_name]
                    grade = parse_grade_from_cell(res_cell)
                    if grade in ("G+", "G", "A", "M", "P") and key not in sub_ratings:
                        sub_ratings[key] = grade
    else:
        # Old template: .pur_right_con table + fallback to .pa_tab_box tables
        pur_table = soup.select_one(".pur_right_con table")
        if pur_table:
            for tr in pur_table.select("tr"):
                cells = tr.find_all(["th", "td"], recursive=False)
                if len(cells) < 2:
                    continue
                item_name = clean_text(cells[-2].get_text())
                if item_name in SUB_ITEM_MAP:
                    key = SUB_ITEM_MAP[item_name]
                    grade = parse_grade_from_cell(cells[-1])
                    if grade in ("G+", "G", "A", "M", "P") and key not in sub_ratings:
                        sub_ratings[key] = grade
        # Check detailed passenger small overlap in .pa_tab_box in case omitted from summary table
        if "passengerSmallOverlap25" not in sub_ratings:
            for h_el in soup.find_all(string=re.compile(r"乘员侧正面25%偏置碰撞")):
                parent_box = h_el.find_parent("div", class_="pa_tab_box")
                if parent_box:
                    first_grade_td = parent_box.select_one("td[rowspan]")
                    if first_grade_td:
                        g = parse_grade_from_cell(first_grade_td)
                        if g in ("G+", "G", "A", "M", "P"):
                            sub_ratings["passengerSmallOverlap25"] = g
                    break

    # 4. AEB C2C / AEB VRU 实测得分摘录（用于 additionalNotes，绝不编造字母等级）
    c2c_m = re.search(
        r"AEB\s*C2C[,，]?\s*满分\s*(\d+)\s*分.*?(?:<td[^>]*>\s*(?:<div[^>]*>)?\s*([0-9]+(?:\.[0-9]+)?|--))",
        html_text,
        re.S,
    )
    vru_m = re.search(
        r"AEB\s*VRU[,，]?\s*满分\s*(\d+)\s*分.*?(?:<td[^>]*>\s*(?:<div[^>]*>)?\s*([0-9]+(?:\.[0-9]+)?|--))",
        html_text,
        re.S,
    )
    assist_rate_m = re.search(
        r"辅助安全.*?得分率.*?([0-9]+(?:\.[0-9]+)?%)",
        html_text,
        re.S,
    )
    ped_rate_m = re.search(
        r"行人保护.*?得分率.*?([0-9]+(?:\.[0-9]+)?%)",
        html_text,
        re.S,
    )

    if not sub_ratings and not (assist_rate_m or ped_rate_m):
        raise ValueError("C-IASI 详情无有效评级或得分率")
    return {
        "is_new_template": is_new,
        "tested_msrp": tested_msrp,
        "trims": trims,
        "sub_ratings": sub_ratings,
        "c2c_score": f"{c2c_m.group(2)}/{c2c_m.group(1)}分" if c2c_m and c2c_m.group(2) != "--" else None,
        "vru_score": f"{vru_m.group(2)}/{vru_m.group(1)}分" if vru_m and vru_m.group(2) != "--" else None,
        "assist_rate": assist_rate_m.group(1) if assist_rate_m else None,
        "ped_rate": ped_rate_m.group(1) if ped_rate_m else None,
    }


def compute_airbags_and_active(trims: list[dict[str, Any]], has_high_trim_star: bool) -> dict[str, Any]:
    if not trims:
        return {
            "airbags": {
                "baseCount": 0,
                "testedCount": 0,
                "curtainStandard": False,
                "knee": False,
                "center": False,
                "rearSide": False,
                "note": "未知（中保研详情页未解析出气囊配置表，待群友补充）",
            },
            "aebStandard": False,
        }

    counts: list[int] = []
    curtain_all = True
    knee_any = False
    center_any = False
    rear_side_any = False
    aeb_all = True

    for t in trims:
        cfg: dict[str, str] = t["config"]
        cnt = 0
        for label, w in AIRBAG_WEIGHTS.items():
            if cfg.get(label) == "standard":
                cnt += w
        counts.append(cnt)
        if cfg.get("前/后排侧气帘") != "standard":
            curtain_all = False
        if cfg.get("驾驶席膝部气囊") == "standard" or cfg.get("副驾驶席膝部气囊") == "standard":
            knee_any = True
        if cfg.get("前排中间气囊") == "standard":
            center_any = True
        if cfg.get("后排侧气囊") == "standard":
            rear_side_any = True
        if cfg.get("AEB") != "standard":
            aeb_all = False

    base_cnt = min(counts)
    tested_cnt = max(counts)
    # 若仅高配选测(*)或不同配置AEB不同，保守置 False
    aeb_standard = aeb_all and not has_high_trim_star
    curtain_standard = curtain_all and not has_high_trim_star

    return {
        "airbags": {
            "baseCount": base_cnt,
            "testedCount": tested_cnt,
            "curtainStandard": curtain_standard,
            "knee": knee_any,
            "center": center_any,
            "rearSide": rear_side_any,
            "note": (
                f"据中保研送测版本配置表统计（{len(trims)} 个送测配置"
                f"{'，含高配选测 * 标记' if has_high_trim_star else ''}；全系最低配差异待群友核实）"
            ),
        },
        "aebStandard": aeb_standard,
    }


def build_crash_test_record(entry: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any]:
    trims = detail["trims"]
    if trims:
        tested_trim = " / ".join(t["name"] for t in trims)
    else:
        tested_trim = entry["model_num"]

    trim_warning: str | None = None
    if entry["has_high_trim_star"]:
        trim_warning = "中保研官方标注「* 表示高配车型测评结果」，购买中低配前请核对气囊与 AEB 主动安全配置是否一致。"
    elif len(trims) > 1:
        trim_warning = f"中保研本次共抽检/送测 {len(trims)} 个配置版本，购车前请核对意向年款与送测版本的安全配置差异。"

    notes_parts: list[str] = []
    if detail["c2c_score"]:
        notes_parts.append(f"AEB车对车 {detail['c2c_score']}")
    if detail["vru_score"]:
        notes_parts.append(f"AEB行人/骑行者 {detail['vru_score']}")
    if detail["assist_rate"]:
        notes_parts.append(f"辅助安全得分率 {detail['assist_rate']}")
    if entry["nev_grade"]:
        notes_parts.append(f"新能源汽车专项评级 {entry['nev_grade']}")

    details_obj: dict[str, Any] = dict(detail["sub_ratings"])
    if notes_parts:
        details_obj["additionalNotes"] = "官方实测细项：" + "，".join(notes_parts) + "。"

    record: dict[str, Any] = {
        "agency": "C-IASI",
        "testYear": entry["year"],
        "protocolVersion": entry["protocol"],
        "testedTrim": tested_trim,
        "summary": entry["summary"],
        "reportUrl": entry["report_url"],
    }
    if trim_warning:
        record["trimWarning"] = trim_warning
    if details_obj:
        record["details"] = details_obj
    return record


def derive_group_advice(
    brand: str,
    model: str,
    latest_entry: dict[str, Any],
    latest_detail: dict[str, Any],
) -> dict[str, Any]:
    s = latest_entry["summary"]
    core = [s["occupantSafety"], s["pedestrianSafety"], s["safetyAssist"]]
    cw = s["crashworthinessAndRepair"]
    all_core_g_plus = all(g == "G+" for g in core)
    all_core_g_or_above = all(g in ("G+", "G") for g in core)
    has_mp_core = any(g in ("M", "P") for g in core)

    if has_mp_core:
        consensus = "warning"
    elif latest_entry["has_high_trim_star"] or cw == "P":
        consensus = "caution-low-trim"
    elif all_core_g_plus and cw in ("G+", "G", "A"):
        consensus = "benchmark"
    elif all_core_g_or_above:
        consensus = "reliable"
    else:
        consensus = "caution-low-trim"

    grade_desc = (
        f"耐撞维修 {cw}、乘员 {s['occupantSafety']}、"
        f"行人 {s['pedestrianSafety']}、辅助 {s['safetyAssist']}"
    )
    if all_core_g_plus:
        core_tag = "核心三项全 G+"
    elif all_core_g_or_above:
        core_tag = "核心三项全 G 及以上"
    else:
        core_tag = "核心分项存在非 G 评级"

    star_tip = "（标注*为高配车型结果，注意核对低配差异）" if latest_entry["has_high_trim_star"] else ""
    one_liner = (
        f"中保研 {latest_entry['year']} 测（{latest_entry['protocol']}）取得{core_tag}（{grade_desc}）"
        f"{star_tip}；其余安全带与车身钢材参数待群友补充。"
    )

    trims = latest_detail["trims"]
    rec_trim = (
        f"参考中保研送测版本：{trims[0]['name']}（全系低配差异及推荐配置待群友补充）"
        if trims
        else "待群友补充"
    )

    highlights = [
        f"中保研 {latest_entry['year']} 实测：{grade_desc}",
    ]
    if latest_entry["nev_grade"]:
        highlights.append(f"通过中保研新能源汽车专项评价（{latest_entry['nev_grade']}）")
    else:
        highlights.append("核心成绩来源于 C-IASI 官方公示报告（可点击下方溯源链接核验）")

    pitfalls = [
        "前后排安全带预紧/DLT、白车身钢材占比、防撞梁材质及终端行情价暂为「未知 / 待群友补充」",
    ]
    if latest_entry["has_high_trim_star"]:
        pitfalls.insert(0, "中保研官方标注高配选测（*），购买中低配务必核对主动安全与气囊是否同源")
    elif cw in ("M", "P"):
        pitfalls.insert(0, f"耐撞性与维修经济性获 {cw}，低速碰撞维修成本相对偏高，建议足额投保车损险")

    return {
        "oneLiner": one_liner,
        "consensusLevel": "pending-review",
        "recommendedTrim": rec_trim,
        "highlights": highlights,
        "pitfalls": pitfalls,
    }


def build_new_car(
    car_id: str,
    code: str,
    brand: str,
    model: str,
    group_items: list[tuple[dict[str, Any], dict[str, Any]]],
    today_iso: str,
) -> dict[str, Any]:
    # group_items sorted by year desc
    latest_entry, latest_detail = group_items[0]
    energy_type = infer_energy_type(latest_entry["model_num"], brand, model)
    body_type = latest_entry["body_type"]

    crash_tests = [build_crash_test_record(e, d) for e, d in group_items]
    ref_links = [
        {
            "label": f"C-IASI {e['year']} 测评官方报告（{e['model_num'].split('（')[0].strip()}）",
            "url": e["report_url"],
            "type": "ciasi",
        }
        for e, _ in group_items
    ]

    hw_calc = compute_airbags_and_active(latest_detail["trims"], latest_entry["has_high_trim_star"])
    s = latest_entry["summary"]
    core = [s["occupantSafety"], s["pedestrianSafety"], s["safetyAssist"]]
    safety_tags: list[str] = []
    if all(g in ("G+", "G") for g in core):
        safety_tags.append("ciasi-core-all-g")
    if all(g == "G+" for g in core):
        safety_tags.append("ciasi-all-g-plus")

    msrps = [d["tested_msrp"] for _, d in group_items if d["tested_msrp"] is not None]
    if msrps:
        price_obj: dict[str, Any] = {
            "msrpMin": min(msrps),
            "msrpMax": max(msrps),
            "note": "中保研送测车型官方新车指导价（全系指导价区间及终端行情待群友补充）",
        }
    else:
        price_obj = {
            "msrpMin": 0,
            "msrpMax": 0,
            "note": "待群友补充",
        }

    battery_safety: dict[str, Any] | None = None
    if energy_type in ("ev", "hybrid"):
        battery_safety = {
            "chemistry": "未知",
            "packProtection": "待群友补充",
            "cellSupplier": "待群友补充",
            "note": (
                f"中保研新能源汽车专项评级：{latest_entry['nev_grade']}（电芯体系与底盘护板细节待群友补充）"
                if latest_entry["nev_grade"]
                else "待群友补充"
            ),
        }

    keywords_set: list[str] = []
    for kw in [
        brand,
        model,
        f"{brand}{model}",
        latest_entry["raw_brand"],
        latest_entry["raw_model"],
        latest_entry["model_num"].split("（")[0].strip(),
        latest_entry["manufacturer"],
        "C-IASI",
        "中保研",
    ]:
        k = clean_text(kw)
        if k and k not in keywords_set:
            keywords_set.append(k)

    return {
        "id": car_id,
        "brand": brand,
        "model": model,
        "code": code,
        "imageUrl": None,
        "energyType": energy_type,
        "bodyType": body_type,
        "dataSourceType": "official-tested",
        "verificationStatus": "unverified",
        "verificationSource": "script-sync",
        "syncedAt": today_iso,
        "price": price_obj,
        "safetyTags": safety_tags,
        "keywords": keywords_set,
        "crashTests": crash_tests,
        "hardware": {
            "airbags": hw_calc["airbags"],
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
            "activeSafety": {
                "aebStandard": hw_calc["aebStandard"],
                "l2Standard": False,
            },
            "batterySafety": battery_safety,
        },
        "groupAdvice": derive_group_advice(brand, model, latest_entry, latest_detail),
        "referenceLinks": ref_links,
    }


def sync_ciasi_tags(existing_tags: list[str], latest_summary: dict[str, str] | None) -> list[str]:
    kept = [t for t in existing_tags if t not in ("ciasi-core-all-g", "ciasi-all-g-plus")]
    if latest_summary:
        core = [
            latest_summary["occupantSafety"],
            latest_summary["pedestrianSafety"],
            latest_summary["safetyAssist"],
        ]
        if all(g in ("G+", "G") for g in core):
            kept.insert(0, "ciasi-core-all-g")
        if all(g == "G+" for g in core):
            insert_pos = 1 if "ciasi-core-all-g" in kept else 0
            kept.insert(insert_pos, "ciasi-all-g-plus")
    return kept


def validate_catalog(cars: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()
    valid_energy = {"ice", "hybrid", "ev"}
    valid_body = {"sedan", "suv", "mpv"}
    valid_source = {"official-tested", "trim-inferred", "community-untested"}
    valid_consensus = {"benchmark", "reliable", "caution-low-trim", "warning", "pending-review"}
    valid_tags = {
        "ciasi-core-all-g",
        "ciasi-all-g-plus",
        "safety-parity",
        "rear-pretensioner",
        "high-strength-steel-80",
        "standard-curtain-airbag",
        "standard-center-airbag",
        "standard-aeb",
    }
    valid_seatbelt = {"火药双预紧限力", "电机预紧限力", "火药预紧限力", "仅限力式", "普通锁止式", "待核实"}
    valid_dlt = {"yes", "no", "unknown"}

    for c in cars:
        cid = c.get("id", "<missing>")
        if cid in seen_ids:
            errors.append(f"Duplicate id: {cid}")
        seen_ids.add(cid)
        if c.get("energyType") not in valid_energy:
            errors.append(f"{cid}: invalid energyType {c.get('energyType')}")
        if c.get("bodyType") not in valid_body:
            errors.append(f"{cid}: invalid bodyType {c.get('bodyType')}")
        if c.get("dataSourceType") not in valid_source:
            errors.append(f"{cid}: invalid dataSourceType {c.get('dataSourceType')}")
        if c.get("groupAdvice", {}).get("consensusLevel") not in valid_consensus:
            errors.append(f"{cid}: invalid consensusLevel")
        for tag in c.get("safetyTags", []):
            if tag not in valid_tags:
                errors.append(f"{cid}: invalid safetyTag {tag}")
        sb = c.get("hardware", {}).get("seatbelts", {})
        for row_name in ("front", "rear"):
            row = sb.get(row_name, {})
            if row.get("type") not in valid_seatbelt:
                errors.append(f"{cid}: invalid {row_name} seatbelt type {row.get('type')}")
            if row.get("dlt") not in valid_dlt:
                errors.append(f"{cid}: invalid {row_name} seatbelt dlt {row.get('dlt')}")
        for t in c.get("crashTests", []):
            if t.get("agency") == "C-IASI":
                s = t.get("summary") or {}
                for k in ("crashworthinessAndRepair", "occupantSafety", "pedestrianSafety", "safetyAssist"):
                    if s.get(k) not in VALID_GRADES:
                        errors.append(f"{cid}: invalid C-IASI grade {k}={s.get(k)}")
                rurl = str(t.get("reportUrl") or "")
                if not re.match(r"^https://www\.ciasi\.org\.cn/products/show-\d+\.html$", rurl):
                    errors.append(f"{cid}: non-exact C-IASI reportUrl {rurl}")
        for link in c.get("referenceLinks", []):
            if link.get("type") == "ciasi":
                lurl = str(link.get("url") or "")
                if not re.match(r"^https://www\.ciasi\.org\.cn/products/show-\d+\.html$", lurl):
                    errors.append(f"{cid}: non-exact C-IASI referenceLink {lurl}")
    return errors


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="采集 C-IASI 中保研官方碰撞结果并安全合并入库")
    parser.add_argument("--min-year", type=int, default=2021, help="最早收录测评年份（默认 2021，含2020/2023规程）")
    parser.add_argument("--max-year", type=int, default=2026, help="最新收录测评年份（默认 2026）")
    parser.add_argument("--delay-min", type=float, default=0.4, help="详情页请求最小间隔（秒）")
    parser.add_argument("--delay-max", type=float, default=0.9, help="详情页请求最大间隔（秒）")
    add_options(parser)
    args = parser.parse_args()
    if args.min_year > args.max_year:
        parser.error("最早年份不能晚于最新年份")
    return args


def main() -> None:
    args = parse_args()
    output = Candidates(args.candidate_dir)
    if not CARS_JSON.exists():
        print(f"找不到 {CARS_JSON}")
        sys.exit(1)

    catalog = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    original = copy.deepcopy(catalog)
    existing_cars: list[dict[str, Any]] = catalog["cars"]
    black_ids, black_models, black_show_ids = load_blacklist()
    today_iso = datetime.date.today().isoformat()

    with httpx.Client(headers=BASE_HEADERS, follow_redirects=True) as client:
        print(f"[1/4] 正在请求 C-IASI 官方列表接口（{args.min_year}–{args.max_year}）...")
        entries, skipped_pickups = parse_list_entries(client, args.min_year, args.max_year)
        excluded = sum(e["show_id"] in black_show_ids for e in entries)
        entries = [e for e in entries if e["show_id"] not in black_show_ids]
        if not entries:
            raise SystemExit("C-IASI 筛选后结果为空，未生成候选。")
        if args.limit is not None:
            entries = entries[: args.limit]
        print(f"  共获取有效乘用车记录 {len(entries)} 条，跳过皮卡 {len(skipped_pickups)} 条。")

        print("[2/4] 正在抓取各车型详情页（含防风控延时）...")
        detail_by_show_id: dict[int, dict[str, Any]] = {}
        entry_by_show_id: dict[int, dict[str, Any]] = {}
        failed_shows: list[tuple[int, str]] = []

        for idx, entry in enumerate(entries):
            sid = entry["show_id"]
            entry_by_show_id[sid] = entry
            try:
                resp = request_with_retry(client, entry["report_url"])
                if resp.status_code != 200:
                    raise ValueError(f"HTTP {resp.status_code}")
                detail = parse_detail_page(resp.text)
                detail_by_show_id[sid] = detail
                trim_cnt = len(detail["trims"])
                print(
                    f"  [{idx + 1}/{len(entries)}] show-{sid} {entry['year']} "
                    f"{entry['raw_brand']} {entry['raw_model']} | trims={trim_cnt} | msrp={detail['tested_msrp']}"
                )
            except Exception as exc:
                failed_shows.append((sid, str(exc)))
                print(f"  [失败] show-{sid} {entry['raw_brand']} {entry['raw_model']}: {exc}")

            if idx < len(entries) - 1:
                time.sleep(random.uniform(args.delay_min, args.delay_max))

    if failed_shows or not detail_by_show_id:
        raise SystemExit("中保研详情缺失或请求失败，未生成候选。")

    print("\n[3/4] 正在执行去重分组、已有车型核对合并与无依据记录清理...")
    matched_show_ids: set[int] = set()
    updated_existing: list[str] = []
    cleaned_existing: list[str] = []

    used_ids: set[str] = {c["id"] for c in existing_cars}

    for car in existing_cars:
        cid = car["id"]
        if cid in EXISTING_CAR_SHOW_IDS:
            sids = [sid for sid in EXISTING_CAR_SHOW_IDS[cid] if sid in detail_by_show_id]
            if not sids:
                continue
            matched_show_ids.update(sids)
            old_ciasi = [t for t in car.get("crashTests", []) if t.get("agency") == "C-IASI"]
            non_ciasi_tests = [t for t in car.get("crashTests", []) if t.get("agency") != "C-IASI"]

            new_ciasi_tests = []
            new_ciasi_links = []
            sorted_sids = sorted(sids, key=lambda s: entry_by_show_id[s]["year"], reverse=True)
            for sid in sorted_sids:
                e = entry_by_show_id[sid]
                d = detail_by_show_id[sid]
                new_ciasi_tests.append(build_crash_test_record(e, d))
                new_ciasi_links.append(
                    {
                        "label": f"C-IASI {e['year']} 官方测评报告",
                        "url": e["report_url"],
                        "type": "ciasi",
                    }
                )

            car["crashTests"] = new_ciasi_tests + non_ciasi_tests
            non_ciasi_links = [
                lk for lk in car.get("referenceLinks", []) if lk.get("type") != "ciasi"
            ]
            car["referenceLinks"] = new_ciasi_links + non_ciasi_links
            car["dataSourceType"] = "official-tested"
            car["syncedAt"] = today_iso
            if car.get("verificationStatus") != "community-verified":
                car["safetyTags"] = sync_ciasi_tags(
                    car.get("safetyTags", []), new_ciasi_tests[0].get("summary")
                )
            old_sum = old_ciasi[0].get("summary") if old_ciasi else None
            new_sum = new_ciasi_tests[0].get("summary")
            updated_existing.append(f"{cid} ({car['model']}): {old_sum} -> {new_sum}")
        else:
            # 核查是否含有未经官方核验的 C-IASI 幻觉/占位记录
            has_unverified_ciasi = any(
                t.get("agency") == "C-IASI" for t in car.get("crashTests", [])
            )
            if has_unverified_ciasi and not args.limit:
                old_sum = next(
                    (t.get("summary") for t in car["crashTests"] if t.get("agency") == "C-IASI"),
                    None,
                )
                car["crashTests"] = [
                    t for t in car["crashTests"] if t.get("agency") != "C-IASI"
                ]
                car["referenceLinks"] = [
                    lk for lk in car.get("referenceLinks", []) if lk.get("type") != "ciasi"
                ]
                car["safetyTags"] = sync_ciasi_tags(car.get("safetyTags", []), None)
                if not car["crashTests"]:
                    car["dataSourceType"] = "community-untested"
                    car["dataSourceNote"] = (
                        "C-IASI 2020/2023版规程暂无该车系实测记录（已清理早期未核验占位数据），"
                        "当前参数基于公开白车身与在售配置表整理。"
                    )
                car["syncedAt"] = today_iso
                cleaned_existing.append(f"{cid} ({car['model']}): 清理未核验 C-IASI {old_sum}")

    # 分组剩余未匹配的新车型（按规范化后的 (brand, model) 合并跨年重复）
    grouped_new: dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for entry in entries:
        sid = entry["show_id"]
        if sid in matched_show_ids or sid not in detail_by_show_id:
            continue
        brand, model = normalize_brand_and_model(entry["raw_brand"], entry["raw_model"])
        if (brand, model) in black_models:
            continue
        grouped_new.setdefault((brand, model), []).append((entry, detail_by_show_id[sid]))

    new_cars: list[dict[str, Any]] = []
    # 按最新测评年份降序、G+ 数量降序、show_id 降序排序新车型
    def group_sort_key(item: tuple[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]]) -> tuple[int, int, int]:
        items_sorted = sorted(item[1], key=lambda x: (x[0]["year"], x[0]["show_id"]), reverse=True)
        latest_e = items_sorted[0][0]
        g_plus_cnt = sum(1 for v in latest_e["summary"].values() if v == "G+")
        return (latest_e["year"], g_plus_cnt, latest_e["show_id"])

    for (brand, model), items in sorted(grouped_new.items(), key=group_sort_key, reverse=True):
        items_sorted = sorted(items, key=lambda x: (x[0]["year"], x[0]["show_id"]), reverse=True)
        latest_year = items_sorted[0][0]["year"]
        car_id, code = build_slug_id_and_code(brand, model, latest_year, used_ids)
        if car_id in black_ids:
            continue
        new_cars.append(build_new_car(car_id, code, brand, model, items_sorted, today_iso))

    merged_cars = existing_cars + new_cars
    if not args.limit:
        val_errors = validate_catalog(merged_cars)
    else:
        val_errors = []

    print("\n[4/4] 同步汇总报告：")
    print(f"  - 官网抓取乘用车记录：{len(entries)} 条（失败 {len(failed_shows)} 条，跳过皮卡 {len(skipped_pickups)} 条）")
    if skipped_pickups:
        print(f"    跳过皮卡：{[(p['year'], p['brand'], p['model']) for p in skipped_pickups]}")
    print(f"  - 合并更新已有车型：{len(updated_existing)} 台")
    for line in updated_existing:
        print(f"    * {line}")
    print(f"  - 清理无官网依据 C-IASI 的已有车型：{len(cleaned_existing)} 台")
    for line in cleaned_existing:
        print(f"    * {line}")
    print(f"  - 新增入库车型：{len(new_cars)} 台（总车型数：{len(merged_cars)} 台）")

    missing_msrp = sum(1 for c in new_cars if c["price"]["msrpMin"] <= 0)
    missing_airbags = sum(1 for c in new_cars if c["hardware"]["airbags"]["testedCount"] <= 0)
    print(
        f"  - 新增车型待补充字段统计：待核实安全带/防撞梁/钢材占比 {len(new_cars)} 台，"
        f"缺失送测指导价 {missing_msrp} 台，缺失气囊配置表 {missing_airbags} 台"
    )

    if val_errors:
        print("\n[校验失败] 发现数据结构错误：")
        for err in val_errors[:20]:
            print("  !", err)
        sys.exit(1)

    catalog["updatedAt"] = today_iso
    catalog["cars"] = merged_cars
    years = [args.min_year, args.max_year]
    output.finish(catalog, original, scope={"agencies": ["C-IASI"], "yearRange": years,
                  "limit": args.limit}, successes={"C-IASI": len(detail_by_show_id)},
                  failed=len(failed_shows), restricted=years != [2021, 2026], skipped=len(skipped_pickups) + excluded)


if __name__ == "__main__":
    main()
