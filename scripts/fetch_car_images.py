# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx",
#     "pillow",
# ]
# ///

import argparse
import html
import io
import json
import random
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image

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
BING_JUNK_SUBSTRINGS = (
    "hanyu",
    "font.",
    "dict.",
    "avatar",
    "icon",
    "logo",
    "emoji",
    "watermark",
)
SERIES_IMG_RE = re.compile(
    r"https?://youjia-image\.cdn\.bcebos\.com/seriesImage/[^\s\"'<>\\]+"
)
INITIAL_STATE_MARKER_RE = re.compile(r"window\.__INITIAL_STATE__\s*=\s*\{")


def request_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    max_retries: int = 2,
) -> httpx.Response:
    """Send a GET request with exponential backoff retry on rate limits, 403, 5xx, or timeouts."""
    base_delay = 2.0
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            resp = client.get(url, params=params, headers=headers, timeout=timeout)
            if resp.status_code in RETRYABLE_STATUS_CODES:
                if attempt < max_retries:
                    wait_sec = base_delay * (2**attempt) + random.uniform(0.5, 1.5)
                    print(
                        f"  [重试] HTTP {resp.status_code} ({url})，"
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
                    f"  [重试] {type(exc).__name__} ({url})，"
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
    """Build ordered, deduplicated search query variants (max 3) for a car."""
    raw_name = str(car.get("name") or car.get("model") or "").strip()
    clean_model = clean_keyword(raw_name)
    brand = str(car.get("brand") or "").strip()

    candidates: list[str] = []

    if brand and brand.lower() not in clean_model.lower():
        candidates.append(compact_cjk_spaces(f"{brand}{clean_model}"))
    else:
        candidates.append(compact_cjk_spaces(clean_model))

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
        if len(queries) >= 3:
            break
    return queries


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
        u = raw_url.strip()
        if not u.startswith("http"):
            continue
        variants = [u.split("@!", 1)[0], u] if "@!" in u else [u]
        for variant in variants:
            if variant not in seen:
                seen.add(variant)
                expanded.append(variant)
    return expanded


def _extract_urls_from_aladdin(aladdin: dict[str, Any], query: str) -> list[str]:
    """Extract official series card image URLs from Yoojia's aladdin SSR block."""
    urls: list[str] = []
    template = aladdin.get("template")

    if template == "img_1_series_card":
        img = aladdin.get("image")
        if isinstance(img, str) and img:
            urls.append(img)
    elif isinstance(aladdin.get("list"), list) and aladdin["list"]:
        tokens = [t.lower() for t in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+", query) if t]
        scored: list[tuple[int, str]] = []
        for item in aladdin["list"]:
            if not isinstance(item, dict):
                continue
            img = item.get("image") or item.get("img") or item.get("pic")
            if not isinstance(img, str) or not img:
                continue
            title = str(item.get("title") or item.get("series_name") or "").lower()
            score = sum(1 for tok in tokens if tok in title)
            scored.append((score, img))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        urls.extend(img for _, img in scored)
    elif isinstance(aladdin.get("image"), str) and aladdin["image"]:
        urls.append(aladdin["image"])

    return urls


def search_yoojia_images(client: httpx.Client, queries: list[str]) -> list[str]:
    """Search Yoojia SSR search page and extract official series cutout PNG URLs."""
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
        state = extract_initial_state(resp.text)
        if state:
            aladdin = state.get("search", {}).get("aladdin")
            if isinstance(aladdin, dict) and aladdin:
                candidates.extend(_extract_urls_from_aladdin(aladdin, query))

        if not candidates:
            # Fallback to official seriesImage URLs embedded in the SSR HTML only.
            candidates.extend(SERIES_IMG_RE.findall(resp.text))

        expanded = _expand_yoojia_image_urls(candidates)
        if expanded:
            return expanded

    return []


def search_bing_images(client: httpx.Client, keyword: str) -> list[str]:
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

    raw_urls = re.findall(r'murl&quot;:&quot;(https?://[^&]+?)&quot;', resp.text)
    filtered: list[str] = []
    seen: set[str] = set()
    for raw in raw_urls:
        unescaped = html.unescape(raw).strip()
        if not unescaped or unescaped in seen:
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
    save_path: Path,
    *,
    source: str,
) -> tuple[bool, str]:
    """Download first valid image candidate, composite onto white, resize <=800px, save WebP."""
    if source == "yoojia":
        dl_headers = {
            "Referer": "https://www.yoojia.com/",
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
                client, img_url, headers=dl_headers, timeout=12.0, max_retries=2
            )
            if resp.status_code != 200:
                last_reason = f"HTTP {resp.status_code}"
                continue
            if len(resp.content) < 5000:
                last_reason = f"文件过小 ({len(resp.content)}B)"
                continue

            img = Image.open(io.BytesIO(resp.content))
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

            max_width = 800
            if rgb_img.width > max_width:
                new_height = round(rgb_img.height * (max_width / rgb_img.width))
                rgb_img = rgb_img.resize(
                    (max_width, new_height), Image.Resampling.LANCZOS
                )

            rgb_img.save(save_path, format="WEBP", quality=85, method=6)
            size_bytes = save_path.stat().st_size
            return True, f"{rgb_img.width}x{rgb_img.height}, {size_bytes}B"
        except Exception as exc:
            last_reason = f"{type(exc).__name__}: {exc}"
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
        description="从有驾（备用 Bing）抓取车系官图并转为白底 WebP"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="强制重抓所有车型图片，忽略本地已存在的文件",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="最多处理 N 台需要抓取的车型（用于小批量测试）",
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
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    if not CARS_JSON.exists():
        print(f"找不到数据文件: {CARS_JSON}")
        sys.exit(1)

    raw_data = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    cars = extract_cars_list(raw_data)

    pending: list[tuple[dict[str, Any], str, str, str, Path]] = []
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

        save_path = OUT_DIR / f"{car_id}.webp"
        if current_img and save_path.exists() and not args.force:
            print(f"[跳过] {name} 已有图片 ({save_path.name})")
            skipped += 1
            continue

        pending.append((car, car_id, name, img_key, save_path))

    if args.limit is not None and args.limit >= 0:
        pending = pending[: args.limit]

    if not pending:
        print(f"\n没有需要更新的车型图片（已跳过 {skipped} 台）。")
        return

    updated = 0
    yoojia_hits = 0
    bing_hits = 0
    failed = 0

    with httpx.Client(headers=BASE_HEADERS, follow_redirects=True) as client:
        warmup_yoojia_session(client)

        total = len(pending)
        for idx, (car, car_id, name, img_key, save_path) in enumerate(pending):
            queries = build_search_queries(car)
            print(f"\n[{idx + 1}/{total}] 抓取 {name} (查询词: {queries})")

            saved = False
            source_label = ""
            detail = ""

            try:
                yoojia_urls = search_yoojia_images(client, queries)
                if yoojia_urls:
                    ok, info = download_and_convert(
                        client, yoojia_urls, save_path, source="yoojia"
                    )
                    if ok:
                        saved = True
                        source_label = "有驾"
                        detail = info
                        yoojia_hits += 1
                    else:
                        print(f"  [有驾] 候选图下载/校验失败 ({info})，尝试 Bing 备用源...")
                else:
                    print("  [有驾] 未匹配到车系官图，尝试 Bing 备用源...")
            except Exception as exc:
                print(f"  [有驾] 请求异常 ({exc})，尝试 Bing 备用源...")

            if not saved:
                bing_keyword = queries[0] if queries else clean_keyword(name)
                try:
                    bing_urls = search_bing_images(client, bing_keyword)
                    if bing_urls:
                        ok, info = download_and_convert(
                            client, bing_urls, save_path, source="bing"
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
                car[img_key] = f"/images/cars/{car_id}.webp"
                updated += 1
                print(f"  -> [{source_label}] 已保存: {car[img_key]} ({detail})")
                if updated % 15 == 0:
                    CARS_JSON.write_text(
                        json.dumps(raw_data, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    print(f"  [检查点] 已累计保存 {updated} 台并阶段性回写 cars.json")
            else:
                failed += 1
                print(f"  -> [失败] 跳过 {name}: {detail}")

            if idx < total - 1:
                delay_min = max(0.0, args.delay_min)
                delay_max = max(delay_min, args.delay_max)
                delay = random.uniform(delay_min, delay_max)
                print(f"  [延时] 等待 {delay:.2f}s 后继续...")
                time.sleep(delay)

    if updated > 0:
        CARS_JSON.write_text(
            json.dumps(raw_data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print(
        f"\n完成！有驾成功 {yoojia_hits} 台，Bing 备用成功 {bing_hits} 台，"
        f"跳过 {skipped} 台，失败 {failed} 台，共更新 {updated} 台并"
        f"{'已回写 cars.json' if updated > 0 else '未改动 cars.json'}。"
    )


if __name__ == "__main__":
    main()
