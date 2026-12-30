# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx",
#     "pillow",
# ]
# ///

import argparse
import copy
import html
import io
import json
import random
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from PIL import Image

from candidate_output import Candidates, add_options
from shared_rules import SHARED_RULES

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
OUT_DIR = ROOT / "public" / "images" / "cars"

BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://www.yoojia.com/",
    "Upgrade-Insecure-Requests": "1",
}

RETRYABLE_STATUS_CODES = {403, 429, 500, 502, 503, 504}
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
MAX_REDIRECTS = 3
SEARCH_HOSTS = {"www.yoojia.com", "www.autohome.com.cn", "cn.bing.com", "www.bing.com"}
BING_IMAGE_HOSTS = frozenset(SHARED_RULES["officialEvidenceHosts"] + SHARED_RULES["mediaSourceHosts"])
BING_JUNK_SUBSTRINGS = (
    "hanyu",
    "font.",
    "dict.",
    "avatar",
    "icon",
    "logo",
    "emoji",
    "watermark",
    "vogue.",
    "dfic.",
    "699pic",
    "ntimg",
    "vjshi",
    "daimg",
    "boardmix",
    "hudunsoft",
    "huke88",
)
BRAND_SEARCH_ALIASES: dict[str, list[str]] = {
    "昊铂": ["广汽昊铂"],
    "大通": ["上汽大通MAXUS", "上汽大通"],
    "埃安": ["广汽埃安"],
    "传祺": ["广汽传祺"],
    "极狐": ["极狐汽车"],
    "启源": ["长安启源"],
}
SERIES_IMG_RE = re.compile(
    r"https?://youjia-image\.cdn\.bcebos\.com/seriesImage/[^\s\"'<>\\]+"
)
MODEL_IMG_RE = re.compile(
    r"https?://youjia-image\.cdn\.bcebos\.com/modelImage/[^\s\"'<>\\]+"
)
INITIAL_STATE_MARKER_RE = re.compile(r"window\.__INITIAL_STATE__\s*=\s*\{")


class FetchLimit(ValueError):
    """A fixed, non-sensitive reason for refusing a URL or response."""


def _allowed_url(url: str, image_source: str | None) -> bool:
    if not isinstance(url, str) or len(url) > 4096 or re.search(r"[\s\\#\x00-\x1f\x7f]", url):
        return False
    match = re.fullmatch(r"https://([a-z0-9.-]+)(?:/.*)?", url)
    if not match:
        return False
    host = match[1]
    if image_source is None:
        return host in SEARCH_HOSTS
    if image_source in {"yoojia", "bing"} and host == "youjia-image.cdn.bcebos.com":
        return True
    if image_source in {"autohome", "bing"} and re.fullmatch(r"car[0-9]+\.autoimg\.cn", host):
        return True
    return image_source == "bing" and host in BING_IMAGE_HOSTS


def _bounded_get(client, url, params, headers, timeout, image_source):
    request_headers = {**(headers or {}), "Accept-Encoding": "identity"}
    for hop in range(MAX_REDIRECTS + 1):
        if not _allowed_url(url, image_source):
            raise FetchLimit("来源地址未通过核对")
        with client.stream("GET", url, params=params if not hop else None, headers=request_headers,
                           timeout=timeout, follow_redirects=False) as response:
            if response.is_redirect:
                location = response.headers.get("location", "")
                if not location or re.search(r"[\s\\#\x00-\x1f\x7f]", location):
                    raise FetchLimit("重定向地址无效")
                url = urljoin(str(response.url), location)
                continue
            if response.status_code != 200:
                return httpx.Response(response.status_code, request=response.request)
            length = response.headers.get("content-length")
            if length is not None and (not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > MAX_RESPONSE_BYTES):
                raise FetchLimit("响应长度异常或超限")
            # Bound bytes before any content decompression or pixel conversion.
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise FetchLimit("不支持的响应压缩方式")
            data = bytearray()
            for chunk in response.iter_bytes(chunk_size=64 * 1024):
                if len(data) + len(chunk) > MAX_RESPONSE_BYTES:
                    raise FetchLimit("响应内容超限")
                data.extend(chunk)
            if length is not None and len(data) != int(length):
                raise FetchLimit("响应长度不符")
            return httpx.Response(200, content=bytes(data), request=response.request,
                                  headers={"Content-Type": response.headers.get("content-type", "")})
    raise FetchLimit("重定向次数超限")


def request_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    max_retries: int = 2,
    image_source: str | None = None,
) -> httpx.Response:
    """Send a GET request with exponential backoff retry on rate limits, 403, 5xx, or timeouts."""
    base_delay = 2.0
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            resp = _bounded_get(client, url, params, headers, timeout, image_source)
            if resp.status_code in RETRYABLE_STATUS_CODES:
                if attempt < max_retries:
                    wait_sec = base_delay * (2**attempt) + random.uniform(0.5, 1.5)
                    print(
                        f"  [重试] HTTP {resp.status_code}，"
                        f"{wait_sec:.1f}s 后重试 ({attempt + 1}/{max_retries})"
                    )
                    time.sleep(wait_sec)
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
                wait_sec = base_delay * (2**attempt) + random.uniform(0.5, 1.5)
                print(
                    f"  [重试] {type(exc).__name__}，"
                    f"{wait_sec:.1f}s 后重试 ({attempt + 1}/{max_retries})"
                )
                time.sleep(wait_sec)
                continue
            raise

    assert last_exc is not None
    raise last_exc


def warmup_yoojia_session(client: httpx.Client) -> None:
    """Visit Yoojia homepage once to acquire initial session cookies."""
    try:
        resp = request_with_retry(client, "https://www.yoojia.com/", timeout=15.0)
        print(
            f"[初始化] 访问有驾首页 HTTP {resp.status_code}，"
            f"获取 Cookie {len(client.cookies)} 个"
        )
    except Exception as exc:
        print(f"[警告] 访问有驾首页失败（将继续尝试抓取）: {exc}")


def clean_keyword(name: str) -> str:
    """Remove parenthetical generation/edition remarks and normalize whitespace."""
    cleaned = re.sub(r"[（(].*?[）)]", "", name)
    return re.sub(r"\s+", " ", cleaned).strip()


def compact_cjk_spaces(text: str) -> str:
    """Strip spaces adjacent to CJK characters while keeping spaces between ASCII words."""
    return re.sub(
        r"(?<=[\u4e00-\u9fff])\s+|\s+(?=[\u4e00-\u9fff])",
        "",
        text,
    ).strip()


def build_search_queries(car: dict[str, Any]) -> list[str]:
    """Build ordered, deduplicated search query variants (max 5) for a car."""
    raw_name = str(car.get("name") or car.get("model") or "").strip()
    clean_model = clean_keyword(raw_name)
    brand = str(car.get("brand") or "").strip()

    candidates: list[str] = []

    if brand and brand.lower() not in clean_model.lower():
        candidates.append(compact_cjk_spaces(f"{brand}{clean_model}"))
    else:
        candidates.append(compact_cjk_spaces(clean_model))

    for alias in BRAND_SEARCH_ALIASES.get(brand, []):
        model_no_brand = _strip_brand_prefix(clean_model, brand)
        candidates.append(compact_cjk_spaces(f"{alias}{model_no_brand}"))

    candidates.append(clean_model)

    core_model = re.sub(
        r"\b(?:Pro|Max|Ultra|DM-i|PHEV|EV)\b|陆尊|荣耀版",
        "",
        clean_model,
        flags=re.IGNORECASE,
    )
    core_model = re.sub(r"\s+", " ", core_model).strip()
    if core_model:
        if brand and brand.lower() not in core_model.lower():
            candidates.append(compact_cjk_spaces(f"{brand}{core_model}"))
        else:
            candidates.append(compact_cjk_spaces(core_model))

    queries: list[str] = []
    seen: set[str] = set()
    for q in candidates:
        if q and q not in seen:
            seen.add(q)
            queries.append(q)
        if len(queries) >= 5:
            break
    return queries


def _strip_brand_prefix(model_name: str, brand: str) -> str:
    """Strip leading brand name (and spaces) from a cleaned model name."""
    cleaned = clean_keyword(model_name)
    if brand:
        for b in [brand, *BRAND_SEARCH_ALIASES.get(brand, [])]:
            if b and cleaned.lower().startswith(b.lower()):
                cleaned = cleaned[len(b) :].strip()
                break
    return cleaned


def _normalize_match_text(text: str) -> str:
    """Normalize text for series/sub-model comparison."""
    return re.sub(r"[\s\-_.·]+", "", text or "").lower()


def _extract_submodel_tokens(model_name: str, brand: str, parent_title: str = "") -> list[str]:
    """Extract distinguishing sub-model tokens missing from a parent series title."""
    model_no_brand = _strip_brand_prefix(model_name, brand)
    norm_parent = _normalize_match_text(parent_title)
    tokens = re.findall(r"[\u4e00-\u9fff]+|[a-zA-Z0-9]+", model_no_brand)

    missing: list[str] = []
    for tok in tokens:
        t_low = tok.lower()
        if t_low in norm_parent:
            continue
        # If a CJK chunk like "朗逸新锐" contains a prefix already in parent ("朗逸"), extract suffix ("新锐")
        if re.match(r"^[\u4e00-\u9fff]+$", tok) and norm_parent:
            for split_idx in range(len(tok) - 1, 0, -1):
                prefix = tok[:split_idx].lower()
                suffix = tok[split_idx:].lower()
                if prefix in norm_parent and suffix and suffix not in norm_parent:
                    missing.append(suffix)
                    break
            else:
                missing.append(t_low)
        else:
            missing.append(t_low)

    if not missing and model_no_brand:
        missing = [t.lower() for t in tokens if t]
    return list(dict.fromkeys(missing))


def _aladdin_title_matches(title: str, model_name: str, brand: str) -> bool:
    """Verify Yoojia aladdin card title actually covers the target model/sub-model."""
    model_no_brand = _strip_brand_prefix(model_name, brand)
    norm_model = _normalize_match_text(model_no_brand)
    norm_title = _normalize_match_text(title)
    if not norm_model or not norm_title:
        return True
    if norm_model in norm_title:
        return True
    # Allow matching if all alphanumeric/CJK tokens of model_no_brand appear in title
    tokens = [t.lower() for t in re.findall(r"[\u4e00-\u9fff]+|[a-zA-Z0-9]+", model_no_brand) if t]
    return bool(tokens) and all(tok in norm_title for tok in tokens)


def extract_initial_state(html_text: str) -> dict[str, Any] | None:
    """Extract window.__INITIAL_STATE__ JSON object using raw_decode."""
    match = INITIAL_STATE_MARKER_RE.search(html_text)
    if not match:
        return None
    start_idx = match.end() - 1
    try:
        state, _ = json.JSONDecoder().raw_decode(html_text, start_idx)
    except json.JSONDecodeError:
        return None
    return state if isinstance(state, dict) else None


def _expand_yoojia_image_urls(urls: list[str]) -> list[str]:
    """Expand seriesImage CDN URLs to try un-downscaled raw PNG first, then original."""
    expanded: list[str] = []
    seen: set[str] = set()
    for raw_url in urls:
        u = re.sub(r"^http://", "https://", raw_url.strip())
        if not _allowed_url(u, "yoojia"):
            continue
        variants = [u.split("@!", 1)[0], u] if "@!" in u else [u]
        for variant in variants:
            if variant not in seen:
                seen.add(variant)
                expanded.append(variant)
    return expanded


def _extract_urls_from_aladdin(
    aladdin: dict[str, Any],
    query: str,
    *,
    model_name: str = "",
    brand: str = "",
) -> tuple[list[str], bool]:
    """Extract official series card image URLs from Yoojia's aladdin SSR block.

    Returns (urls, matched_target). If aladdin returned a parent series card that
    omits the target sub-model (e.g. '大众朗逸' for '朗逸新锐'), matched_target=False.
    """
    urls: list[str] = []
    template = aladdin.get("template")
    target_ref = model_name or query

    if template == "img_1_series_card":
        title = str(aladdin.get("title") or aladdin.get("series_name") or "")
        if model_name and not _aladdin_title_matches(title, model_name, brand):
            return [], False
        img = aladdin.get("image")
        if isinstance(img, str) and img:
            urls.append(img)
        return urls, bool(urls)

    if isinstance(aladdin.get("list"), list) and aladdin["list"]:
        tokens = [t.lower() for t in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+", target_ref) if t]
        scored: list[tuple[int, bool, str]] = []
        for item in aladdin["list"]:
            if not isinstance(item, dict):
                continue
            img = item.get("image") or item.get("img") or item.get("pic")
            if not isinstance(img, str) or not img:
                continue
            title = str(item.get("title") or item.get("series_name") or "")
            exact_ok = (not model_name) or _aladdin_title_matches(title, model_name, brand)
            score = sum(1 for tok in tokens if tok in title.lower())
            scored.append((score, exact_ok, img))
        exact_only = [pair for pair in scored if pair[1]]
        chosen = exact_only if exact_only else scored
        chosen.sort(key=lambda pair: pair[0], reverse=True)
        urls.extend(img for _, _, img in chosen)
        return urls, bool(exact_only)

    if isinstance(aladdin.get("image"), str) and aladdin["image"]:
        title = str(aladdin.get("title") or aladdin.get("series_name") or "")
        if model_name and title and not _aladdin_title_matches(title, model_name, brand):
            return [], False
        urls.append(aladdin["image"])
        return urls, True

    return [], False


def search_yoojia_trim_images(
    client: httpx.Client,
    series_id: str,
    model_name: str,
    brand: str,
    parent_title: str = "",
) -> list[str]:
    """Drill down into Yoojia /pic/s-<series_id> & /m-<mid> for sub-model trims (e.g. 朗逸新锐)."""
    if not series_id:
        return []
    sub_tokens = _extract_submodel_tokens(model_name, brand, parent_title)
    if not sub_tokens:
        return []

    pic_resp = request_with_retry(
        client,
        f"https://www.yoojia.com/pic/s-{series_id}",
        timeout=15.0,
    )
    if pic_resp.status_code != 200:
        return []

    pic_state = extract_initial_state(pic_resp.text)
    if not pic_state:
        return []

    options = pic_state.get("imageList", {}).get("options")
    if not isinstance(options, list):
        return []

    matched_trims: list[tuple[int, int, str]] = []
    for opt in options:
        if not isinstance(opt, dict):
            continue
        for trim in opt.get("ModelArray") or []:
            if not isinstance(trim, dict):
                continue
            mname = str(trim.get("ModelName") or "").lower()
            mid = str(trim.get("mid") or "").strip()
            if not mid or not mname:
                continue
            if all(tok in mname for tok in sub_tokens):
                sell_stat = 1 if str(trim.get("SellStat")) == "1" else 0
                try:
                    year_val = int(str(trim.get("ModelYear") or "0"))
                except ValueError:
                    year_val = 0
                matched_trims.append((sell_stat, year_val, mid))

    matched_trims.sort(key=lambda item: (item[0], item[1]), reverse=True)
    candidate_urls: list[str] = []
    seen_mids: set[str] = set()
    for _, _, mid in matched_trims:
        if mid in seen_mids:
            continue
        seen_mids.add(mid)
        m_resp = request_with_retry(
            client,
            f"https://www.yoojia.com/m-{mid}",
            timeout=15.0,
        )
        if m_resp.status_code != 200:
            continue
        m_state = extract_initial_state(m_resp.text)
        if m_state:
            modal_txt = json.dumps(m_state.get("modalInfo") or {}, ensure_ascii=False)
            candidate_urls.extend(MODEL_IMG_RE.findall(modal_txt))
        if not candidate_urls:
            candidate_urls.extend(MODEL_IMG_RE.findall(m_resp.text))
        if candidate_urls or len(seen_mids) >= 2:
            break

    return _expand_yoojia_image_urls(candidate_urls)


def search_yoojia_images(
    client: httpx.Client,
    queries: list[str],
    *,
    model_name: str = "",
    brand: str = "",
) -> tuple[list[str], str]:
    """Search Yoojia SSR search page and extract official cutout or trim-level URLs."""
    for idx, query in enumerate(queries):
        if idx > 0:
            time.sleep(random.uniform(0.6, 1.2))

        resp = request_with_retry(
            client,
            "https://www.yoojia.com/search",
            params={"query": query},
            timeout=15.0,
        )
        if resp.status_code != 200:
            continue

        candidates: list[str] = []
        parent_mismatch = False
        state = extract_initial_state(resp.text)
        if state:
            aladdin = state.get("search", {}).get("aladdin")
            if isinstance(aladdin, dict) and aladdin:
                candidates, matched_target = _extract_urls_from_aladdin(
                    aladdin, query, model_name=model_name, brand=brand
                )
                if not matched_target and aladdin.get("series_id"):
                    parent_mismatch = True
                    parent_title = str(aladdin.get("title") or aladdin.get("series_name") or "")
                    sid = str(aladdin.get("series_id") or "")
                    print(
                        f"  [有驾] 命中父车系「{parent_title}」但缺少子车系词，"
                        f"下钻车款图库 s-{sid}..."
                    )
                    trim_urls = search_yoojia_trim_images(
                        client, sid, model_name or query, brand, parent_title
                    )
                    if trim_urls:
                        return trim_urls, "有驾车款实拍"

        if not candidates and not parent_mismatch:
            # Fallback to official seriesImage URLs embedded in the SSR HTML only.
            candidates.extend(SERIES_IMG_RE.findall(resp.text))

        expanded = _expand_yoojia_image_urls(candidates)
        if expanded:
            return expanded, "有驾"

    return [], "有驾"


_AUTOHOME_BRAND_CACHE: list[dict[str, Any]] | None = None


def _get_autohome_brands(client: httpx.Client) -> list[dict[str, Any]]:
    global _AUTOHOME_BRAND_CACHE
    if _AUTOHOME_BRAND_CACHE is not None:
        return _AUTOHOME_BRAND_CACHE
    resp = request_with_retry(
        client,
        "https://www.autohome.com.cn/ashx/AjaxIndexCarFind.ashx",
        params={"type": 1},
        headers={"Referer": "https://www.autohome.com.cn/"},
        timeout=15.0,
    )
    if resp.status_code != 200:
        _AUTOHOME_BRAND_CACHE = []
        return _AUTOHOME_BRAND_CACHE
    data = resp.json()
    _AUTOHOME_BRAND_CACHE = data.get("result", {}).get("branditems", []) or []
    return _AUTOHOME_BRAND_CACHE


def search_autohome_images(
    client: httpx.Client,
    brand: str,
    model_name: str,
) -> list[str]:
    """Search Autohome series catalog for transparent PNG cutouts."""
    clean_model = clean_keyword(model_name)
    model_no_brand = _strip_brand_prefix(clean_model, brand)
    norm_target = _normalize_match_text(model_no_brand or clean_model)
    if not norm_target:
        return []

    brand_names = [brand, *BRAND_SEARCH_ALIASES.get(brand, [])]
    norm_brands = [_normalize_match_text(b) for b in brand_names if b]
    brands = _get_autohome_brands(client)

    matched_brand_ids: list[int] = []
    for b in brands:
        bname_norm = _normalize_match_text(str(b.get("name") or ""))
        if any(nb in bname_norm or bname_norm in nb for nb in norm_brands):
            bid = b.get("id")
            if isinstance(bid, int):
                matched_brand_ids.append(bid)

    series_candidates: list[tuple[int, int]] = []
    for bid in matched_brand_ids[:3]:
        resp = request_with_retry(
            client,
            "https://www.autohome.com.cn/ashx/AjaxIndexCarFind.ashx",
            params={"type": 3, "value": bid},
            headers={"Referer": "https://www.autohome.com.cn/"},
            timeout=15.0,
        )
        if resp.status_code != 200:
            continue
        for factory in resp.json().get("result", {}).get("factoryitems", []) or []:
            for s in factory.get("seriesitems", []) or []:
                sname_raw = str(s.get("name") or "")
                sname_norm = _normalize_match_text(_strip_brand_prefix(sname_raw, brand))
                sid = s.get("id")
                if not isinstance(sid, int) or not sname_norm:
                    continue
                if sname_norm == norm_target:
                    series_candidates.append((3, sid))
                elif norm_target in sname_norm:
                    series_candidates.append((1, sid))

    series_candidates.sort(key=lambda pair: pair[0], reverse=True)
    png_urls: list[str] = []
    seen_urls: set[str] = set()
    for _, sid in series_candidates[:2]:
        rp = request_with_retry(
            client,
            f"https://www.autohome.com.cn/{sid}/",
            headers={"Referer": "https://www.autohome.com.cn/"},
            timeout=15.0,
        )
        if rp.status_code != 200:
            continue
        raw_hits = re.findall(
            r"(?:https?:)?//car\d+\.autoimg\.cn/cardfs/series/[^\s\"'<>\\]+?/\d+x\d+_autohomecar__[^\s\"'<>\\]+?\.png",
            rp.text,
        )
        for hit in raw_hits:
            if "96x96_" in hit:
                continue
            full = re.sub(r"^(?:https?:)?//", "https://", hit)
            raw_hi = re.sub(r"/\d+x\d+_autohomecar__", "/autohomecar__", full)
            for variant in (raw_hi, full):
                if variant not in seen_urls:
                    seen_urls.add(variant)
                    png_urls.append(variant)
        if png_urls:
            break
    return png_urls


def search_bing_images(
    client: httpx.Client,
    keyword: str,
    *,
    model_name: str = "",
    brand: str = "",
) -> list[str]:
    """Fallback: search Bing CN images for official 45-degree white-background car photos."""
    url = "https://cn.bing.com/images/async"
    params = {
        "q": f"{keyword} 汽车 45度 白底 官图",
        "first": 0,
        "count": 10,
        "qft": "+filterui:imagesize-medium",
    }
    headers = {
        "Referer": "https://cn.bing.com/",
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
    }
    resp = request_with_retry(
        client, url, params=params, headers=headers, timeout=15.0
    )
    resp.raise_for_status()

    tokens = [
        t.lower()
        for t in re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9]{2,}", model_name or keyword)
    ]
    if brand and len(brand) >= 2:
        tokens.append(brand.lower())

    m_blocks = re.findall(r'\bm="([^"]+)"', resp.text)
    filtered: list[str] = []
    seen: set[str] = set()

    if m_blocks:
        for block in m_blocks:
            try:
                meta = json.loads(html.unescape(block))
            except Exception:
                continue
            if not isinstance(meta, dict):
                continue
            murl = str(meta.get("murl") or "").strip()
            title = str(meta.get("t") or "").lower()
            if not _allowed_url(murl, "bing") or murl in seen:
                continue
            if tokens and title and not any(tok in title for tok in tokens):
                continue
            path_lower = urlparse(murl).path.lower()
            if path_lower.endswith((".gif", ".svg")):
                continue
            lower_full = murl.lower()
            if any(bad in lower_full for bad in BING_JUNK_SUBSTRINGS):
                continue
            seen.add(murl)
            filtered.append(murl)
        # Do not reintroduce a rejected result through the titleless fallback.
        return filtered

    raw_urls = re.findall(r'murl&quot;:&quot;(https?://[^&]+?)&quot;', resp.text)
    for raw in raw_urls:
        unescaped = html.unescape(raw).strip()
        if not _allowed_url(unescaped, "bing") or unescaped in seen:
            continue
        path_lower = urlparse(unescaped).path.lower()
        if path_lower.endswith((".gif", ".svg")):
            continue
        lower_full = unescaped.lower()
        if any(bad in lower_full for bad in BING_JUNK_SUBSTRINGS):
            continue
        seen.add(unescaped)
        filtered.append(unescaped)
    return filtered


def download_and_convert(
    client: httpx.Client,
    urls: list[str],
    buffer: io.BytesIO,
    *,
    source: str,
) -> tuple[bool, str]:
    """Download first valid image candidate, composite onto white, resize <=800px, save WebP."""
    if source == "yoojia":
        dl_headers = {
            "Referer": "https://www.yoojia.com/",
            "Accept": "image/avif,image/webp,image/png,image/*,*/*;q=0.8",
        }
    elif source == "autohome":
        dl_headers = {
            "Referer": "https://www.autohome.com.cn/",
            "Accept": "image/avif,image/webp,image/png,image/*,*/*;q=0.8",
        }
    else:
        dl_headers = {
            "Referer": "",
            "Accept": "image/avif,image/webp,image/jpeg,image/png,image/*,*/*;q=0.8",
        }

    last_reason = "无可用候选链接"
    for img_url in urls:
        try:
            resp = request_with_retry(
                client, img_url, headers=dl_headers, timeout=12.0, max_retries=2, image_source=source
            )
            if resp.status_code != 200:
                last_reason = f"HTTP {resp.status_code}"
                continue
            if len(resp.content) < 5000:
                last_reason = f"文件过小 ({len(resp.content)}B)"
                continue

            available = Image.registered_extensions().values()
            formats = [fmt for fmt in ("JPEG", "PNG", "WEBP", "AVIF") if fmt in available]
            with Image.open(io.BytesIO(resp.content), formats=formats) as img:
                if img.format not in formats:
                    last_reason = "图片格式不支持"
                    continue
                if img.width * img.height > MAX_IMAGE_PIXELS:
                    last_reason = "图片像素超限"
                    continue
                if getattr(img, "is_animated", False):
                    last_reason = "跳过动图"
                    continue
                if img.width < 400 or img.height < 220 or img.width < img.height:
                    last_reason = f"尺寸或方向不符 ({img.width}x{img.height})"
                    continue
                ratio = img.width / img.height
                if not (1.1 <= ratio <= 2.6):
                    last_reason = f"宽高比异常 ({ratio:.2f})"
                    continue
                rgba = img.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            rgb_img = Image.alpha_composite(bg, rgba).convert("RGB")

            if source == "autohome" and abs((rgb_img.width / rgb_img.height) - (4 / 3)) < 0.05:
                from PIL import ImageChops

                white_bg = Image.new("RGB", rgb_img.size, (255, 255, 255))
                diff = ImageChops.difference(rgb_img, white_bg).convert("L")
                bb = diff.point(lambda x: 255 if x > 10 else 0).getbbox()
                target_h = round(rgb_img.width * 2 / 3)
                top = (rgb_img.height - target_h) // 2
                bottom = top + target_h
                if bb and bb[1] >= top and bb[3] <= bottom:
                    rgb_img = rgb_img.crop((0, top, rgb_img.width, bottom))
                    rgb_img = rgb_img.resize((600, 400), Image.Resampling.LANCZOS)

            max_width = 800
            if rgb_img.width > max_width:
                new_height = round(rgb_img.height * (max_width / rgb_img.width))
                rgb_img = rgb_img.resize(
                    (max_width, new_height), Image.Resampling.LANCZOS
                )

            buffer.seek(0)
            buffer.truncate()
            rgb_img.save(buffer, format="WEBP", quality=85, method=6)
            size_bytes = buffer.tell()
            w_out, h_out = rgb_img.size
            corners = [
                rgb_img.getpixel((2, 2)),
                rgb_img.getpixel((w_out - 3, 2)),
                rgb_img.getpixel((2, h_out - 3)),
                rgb_img.getpixel((w_out - 3, h_out - 3)),
            ]
            non_white_warn = ""
            if any(min(px) < 245 for px in corners):
                non_white_warn = "（注意：四角非纯白，建议抠图铺纯白底 #FFFFFF 后再提交）"
            return True, f"{rgb_img.width}x{rgb_img.height}, {size_bytes}B{non_white_warn}"
        except Exception as exc:
            last_reason = str(exc) if isinstance(exc, FetchLimit) else f"读取或解码失败 ({type(exc).__name__})"
            continue

    return False, last_reason


def extract_cars_list(raw_data: Any) -> list[dict[str, Any]]:
    """Locate the cars list inside cars.json while keeping outer dict reference intact."""
    if isinstance(raw_data, list):
        return raw_data
    if isinstance(raw_data, dict):
        for key in ("cars", "models", "items", "data", "list"):
            val = raw_data.get(key)
            if isinstance(val, list) and (not val or isinstance(val[0], dict)):
                return val
        for val in raw_data.values():
            if isinstance(val, list) and val and isinstance(val[0], dict):
                return val
    raise ValueError("无法在 cars.json 中找到车型数组，请检查文件结构。")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="从有驾（备用汽车之家 / Bing）抓取车系官图并转为白底 WebP"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="强制重抓所有车型图片，忽略本地已存在的文件",
    )
    parser.add_argument(
        "--id",
        action="append",
        dest="ids",
        default=[],
        help="仅抓取指定 car.id（可重复传入多个），只生成候选",
    )
    parser.add_argument(
        "--source",
        choices=["auto", "yoojia", "autohome", "bing"],
        default="auto",
        help="指定图片来源顺序（默认 auto: 有驾 → 汽车之家 → Bing）",
    )
    parser.add_argument(
        "--delay-min",
        type=float,
        default=2.0,
        help="单台车型之间最小随机延时（秒，默认 2.0）",
    )
    parser.add_argument(
        "--delay-max",
        type=float,
        default=4.5,
        help="单台车型之间最大随机延时（秒，默认 4.5）",
    )
    add_options(parser)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output = Candidates(args.candidate_dir)

    if not CARS_JSON.exists():
        print(f"找不到数据文件: {CARS_JSON}")
        sys.exit(1)

    raw_data = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    original = copy.deepcopy(raw_data)
    cars = extract_cars_list(raw_data)
    target_ids = {i.strip().lower() for i in args.ids if i.strip()}

    pending: list[tuple[dict[str, Any], str, str, str]] = []
    skipped = 0

    for car in cars:
        if not isinstance(car, dict):
            continue

        car_id = str(car.get("id", "")).lower().replace(" ", "-")
        name = str(car.get("name") or car.get("model") or "").strip()
        img_key = next(
            (k for k in ("imageUrl", "image", "coverUrl") if k in car),
            "imageUrl",
        )
        current_img = str(car.get(img_key) or "").strip()

        if not car_id or not name:
            continue

        if target_ids and car_id not in target_ids:
            continue

        if not re.fullmatch(r"[a-z0-9_-]+", car_id):
            raise ValueError("invalid image id")
        save_path = OUT_DIR / f"{car_id}.webp"
        if current_img and save_path.exists() and not args.force and not target_ids:
            print(f"[跳过] {name} 已有图片 ({save_path.name})")
            skipped += 1
            continue

        pending.append((car, car_id, name, img_key))

    missing_ids = target_ids - {item[1] for item in pending}
    if missing_ids:
        raise SystemExit(f"未找到指定车型 {sorted(missing_ids)}，未生成候选。")
    if args.limit is not None:
        pending = pending[: args.limit]

    if not pending:
        print(f"\n没有需要更新的车型图片（已跳过 {skipped} 台）。")
        return

    updated = 0
    yoojia_hits = 0
    autohome_hits = 0
    bing_hits = 0
    failed = 0

    source_order = (
        ["yoojia", "autohome", "bing"]
        if args.source == "auto"
        else [args.source]
    )

    with httpx.Client(headers=BASE_HEADERS, follow_redirects=False) as client:
        if "yoojia" in source_order:
            warmup_yoojia_session(client)

        total = len(pending)
        for idx, (car, car_id, name, img_key) in enumerate(pending):
            buffer = io.BytesIO()
            brand = str(car.get("brand") or "").strip()
            queries = build_search_queries(car)
            print(f"\n[{idx + 1}/{total}] 抓取 {name} (查询词: {queries})")

            saved = False
            source_label = ""
            detail = ""

            if not saved and "yoojia" in source_order:
                try:
                    yoojia_urls, y_label = search_yoojia_images(
                        client, queries, model_name=name, brand=brand
                    )
                    if yoojia_urls:
                        ok, info = download_and_convert(
                            client, yoojia_urls, buffer, source="yoojia"
                        )
                        if ok:
                            saved = True
                            source_label = y_label
                            detail = info
                            yoojia_hits += 1
                        else:
                            print(f"  [有驾] 候选图下载/校验失败 ({info})，尝试备用源...")
                    else:
                        print("  [有驾] 未匹配到车系官图，尝试备用源...")
                except Exception as exc:
                    print(f"  [有驾] 请求异常 ({exc})，尝试备用源...")

            if not saved and "autohome" in source_order:
                try:
                    ah_urls = search_autohome_images(client, brand, name)
                    if ah_urls:
                        ok, info = download_and_convert(
                            client, ah_urls, buffer, source="autohome"
                        )
                        if ok:
                            saved = True
                            source_label = "汽车之家"
                            detail = info
                            autohome_hits += 1
                        else:
                            print(f"  [汽车之家] 候选图不可用 ({info})，尝试 Bing 备用源...")
                    else:
                        print("  [汽车之家] 未匹配到透明底官图，尝试 Bing 备用源...")
                except Exception as exc:
                    print(f"  [汽车之家] 请求异常 ({exc})，尝试 Bing 备用源...")

            if not saved and "bing" in source_order:
                bing_keyword = queries[0] if queries else clean_keyword(name)
                try:
                    bing_urls = search_bing_images(
                        client, bing_keyword, model_name=name, brand=brand
                    )
                    if bing_urls:
                        ok, info = download_and_convert(
                            client, bing_urls, buffer, source="bing"
                        )
                        if ok:
                            saved = True
                            source_label = "Bing"
                            detail = info
                            bing_hits += 1
                        else:
                            detail = f"Bing 候选图均不可用 ({info})"
                    else:
                        detail = "Bing 未搜到候选图片"
                except Exception as exc:
                    detail = f"Bing 请求失败 ({exc})"

            if saved:
                output.write(f"{car_id}.webp", buffer.getvalue())
                car[img_key] = f"/images/cars/{car_id}.webp"
                updated += 1
                print(f"  -> [{source_label}] 已转换候选: {car[img_key]} ({detail})")
            else:
                failed += 1
                print(f"  -> [失败] 跳过 {name}: {detail}")

            if idx < total - 1:
                delay_min = max(0.0, args.delay_min)
                delay_max = max(delay_min, args.delay_max)
                delay = random.uniform(delay_min, delay_max)
                print(f"  [延时] 等待 {delay:.2f}s 后继续...")
                time.sleep(delay)

    if failed or not updated:
        raise SystemExit("图片结果不完整，未生成候选清单。已输出的独立图片仅供检查。")
    output.finish(raw_data, original, scope={"source": args.source, "ids": sorted(target_ids),
                  "force": args.force, "limit": args.limit}, successes={"images": updated},
                  failed=failed, restricted=bool(target_ids) or args.source != "auto", skipped=skipped)

    print(
        f"\n完成！有驾成功 {yoojia_hits} 台，汽车之家成功 {autohome_hits} 台，Bing 备用成功 {bing_hits} 台，"
        f"跳过 {skipped} 台，失败 {failed} 台，转换候选 {updated} 台，未改动正式数据。"
    )


if __name__ == "__main__":
    main()
