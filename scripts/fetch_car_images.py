# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "httpx",
#     "pillow",
# ]
# ///

import html
import io
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
OUT_DIR = ROOT / "public" / "images" / "cars"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}


def search_bing_images(client: httpx.Client, keyword: str) -> list[str]:
    """通过 Bing CN 图片搜索获取候选官图链接"""
    url = "https://cn.bing.com/images/async"
    params = {
        "q": f"{keyword} 汽车 官图 白底",
        "first": 0,
        "count": 8,
        "qft": "+filterui:imagesize-medium",
    }
    resp = client.get(url, params=params, timeout=15)
    resp.raise_for_status()
    raw_urls = re.findall(r'murl&quot;:&quot;(https?://[^&]+?)&quot;', resp.text)
    return [html.unescape(u) for u in raw_urls]


def download_and_convert(client: httpx.Client, urls: list[str], save_path: Path) -> bool:
    """依次尝试候选链接，成功下载一张并转为 800px 宽白底 WebP"""
    for img_url in urls:
        try:
            resp = client.get(img_url, timeout=12)
            if resp.status_code != 200 or len(resp.content) < 5000:
                continue

            img = Image.open(io.BytesIO(resp.content)).convert("RGBA")
            # 过滤掉竖图或比例异常的图
            if img.width < 300 or img.height > img.width:
                continue

            bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
            bg.paste(img, mask=img.split()[3])
            rgb_img = bg.convert("RGB")

            max_width = 800
            if rgb_img.width > max_width:
                ratio = max_width / rgb_img.width
                new_size = (max_width, int(rgb_img.height * ratio))
                rgb_img = rgb_img.resize(new_size, Image.Resampling.LANCZOS)

            rgb_img.save(save_path, format="WEBP", quality=85, method=6)
            return True
        except Exception:
            continue
    return False


def clean_keyword(name: str) -> str:
    return re.sub(r"[（(].*?[）)]", "", name).strip()


def extract_cars_list(raw_data: Any) -> list[dict[str, Any]]:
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


def main() -> None:
    force = "--force" in sys.argv
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    if not CARS_JSON.exists():
        print(f"找不到数据文件: {CARS_JSON}")
        sys.exit(1)

    raw_data = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    cars = extract_cars_list(raw_data)
    updated = 0

    with httpx.Client(headers=HEADERS, follow_redirects=True) as client:
        for car in cars:
            if not isinstance(car, dict):
                continue

            car_id = str(car.get("id", "")).lower().replace(" ", "-")
            name = car.get("name") or car.get("model") or ""
            img_key = next(
                (k for k in ("imageUrl", "image", "coverUrl") if k in car),
                "imageUrl",
            )
            current_img = car.get(img_key, "")

            if not car_id or not name:
                continue

            save_path = OUT_DIR / f"{car_id}.webp"
            if current_img and save_path.exists() and not force:
                print(f"[跳过] {name} 已有图片")
                continue

            keyword = clean_keyword(name)
            print(f"[搜索] {name} (关键词: {keyword}) ...")
            try:
                urls = search_bing_images(client, keyword)
                if not urls:
                    print("  -> 未搜到候选图片")
                    continue

                if download_and_convert(client, urls, save_path):
                    car[img_key] = f"/images/cars/{car_id}.webp"
                    updated += 1
                    print(f"  -> 已保存: {car[img_key]}")
                else:
                    print("  -> 候选图片均下载失败，保持蓝图占位")
                time.sleep(0.8)
            except Exception as e:
                print(f"  -> 抓取失败: {e}")

    if updated > 0:
        CARS_JSON.write_text(
            json.dumps(raw_data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\n完成！共更新 {updated} 台车的图片并回写 cars.json。")
    else:
        print("\n没有需要更新的车型图片。")


if __name__ == "__main__":
    main()