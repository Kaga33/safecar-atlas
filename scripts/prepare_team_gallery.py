"""Turn a reviewed team gallery download into an offline, non-publishing checklist."""

import argparse
import base64
import io
import json
from pathlib import Path
import re
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog_guard import CATALOG, digest, loads_strict
from external_paths import external_path
from team_catalog import review_catalog

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {"airbag", "seatbelt", "body-structure", "spec-sheet", "other"}
MAX_FILE = 368640
MAX_PACKAGE = 6_000_000
CONTROL = re.compile(r"[\x00-\x1f\x7f\u2028-\u202e\u2066-\u2069]")
UNSAFE = re.compile(r"[@＠]|(?:\d[ -]*){11}|https?:|www\.|[a-z]:[\\/]|[\\/]{2}", re.I)


def require(ok, message="资料图复核包格式不正确"):
    if not ok:
        raise ValueError(message)


def parse(content):
    require(0 < len(content) <= MAX_PACKAGE)
    try:
        return loads_strict(content)
    except ValueError:
        raise ValueError("无法解析复核包，请核对格式、重复字段和数值") from None


def safe_text(v, limit, *, caption=False):
    label = "图注" if caption else "来源说明"
    require(isinstance(v, str) and v and v == v.strip() and len(v.encode("utf-16-le")) <= limit * 2,
            f"请核对{label}，最多 {limit} 字，首尾不留空白")
    # Match teamGallery.ts. Join lines only for the privacy check, never for output.
    lines = re.split(r"\r?\n|[\u2028\u2029]", v) if caption else [v]
    require(not any(CONTROL.search(line) for line in lines), f"{label}含有不支持的控制字符")
    scan = "".join(line.strip() for line in lines)
    require(not UNSAFE.search(scan), f"请核对{label}，勿包含个人信息、网址、路径或控制字符")


def display_source(source):
    # V1 also carries historical free-text credits. Keep those available for
    # manual review, but never accept an explicitly restricted attachment.
    safe_text(source, 90)
    require(not re.search(r"仅供(?:内部)?核对|授权情况不确定", source), "核对图不能用于公开展示")
    label, _, detail = source.partition(" · ")
    if label in {"已获得权利人授权", "来自允许转载的公开资料"}:
        require(any(c.isalnum() for c in detail), "第三方资料图缺少公开出处")


def encoded_photo(row):
    value = row["jpeg"]
    require(isinstance(value, str) and 0 < len(value) <= 4 * MAX_FILE // 3)
    data = base64.b64decode(value, validate=True)
    require(base64.b64encode(data).decode("ascii") == value and digest(data) == row["sha256"],
            "图片摘要不一致")
    # A canvas export has a single baseline frame and no metadata, thumbnail or trailer.
    require(data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"))
    pos = 2
    frame = False
    while pos + 4 < len(data):
        marker = data[pos + 1]
        size = int.from_bytes(data[pos + 2:pos + 4], "big")
        require(data[pos] == 255 and marker in (192, 196, 218, 219, 221)
                and 2 <= size < len(data) - pos - 2, "图片带有额外数据或格式不符")
        if marker == 192:
            require(not frame and size == 17 and data[pos + 4] == 8 and data[pos + 9] == 3)
            frame = True
        pos += size + 2
        if marker == 218:
            require(frame and size == 12 and pos < len(data) - 2 and
                    not re.search(rb"\xff(?![\x00\xd0-\xd7])", data[pos:-2]))
            return data
    raise ValueError("图片不完整")


def webp(data):
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError("处理新图需要本机 Pillow 环境") from exc
    with Image.open(io.BytesIO(data), formats=("JPEG",)) as im:
        require(im.mode == "RGB" and all(16 <= n <= 2048 for n in im.size))
        im.load()
        target = io.BytesIO()
        # Preserve the decoded submitted pixels. Do not carry over any image metadata.
        clean = Image.frombytes("RGB", im.size, im.tobytes())
        clean.save(target, "WEBP", lossless=True, method=4)
        with Image.open(io.BytesIO(target.getvalue()), formats=("WEBP",)) as check:
            require(check.size == clean.size and check.convert("RGB").tobytes() == clean.tobytes())
        return target.getvalue()


def checklist(doc, catalog_bytes, public_id=None):
    require(type(doc) is dict and set(doc) == {"schema", "catalogSha256", "kind", "target", "proposals"}
            and doc["schema"] == "SafeCarGalleryReviewV1")
    require(doc["catalogSha256"] == digest(catalog_bytes), "目录版本已变化，请回到原申请重新核对")
    rows, target = doc["proposals"], doc["target"]
    require(type(rows) is list and 1 <= len(rows) <= 12 and isinstance(target, str))
    cars = {c["id"]: c for c in loads_strict(catalog_bytes)["cars"]}
    if doc["kind"] == "new_car":
        require(re.fullmatch(r"car-[0-9a-f]{32}", target) and public_id and public_id not in cars
                and not re.fullmatch(r"car-[0-9a-f]{32}", public_id), "新车请先核对独立公开编号，再用 --public-id 指定")
        target = public_id
        previous = []
    else:
        require(doc["kind"] == "edit_car" and public_id is None and target in cars, "请核对原车编号")
        previous = cars[target].get("evidenceImages", [])
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,89}", target) and
            not re.fullmatch(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])", target))
    prefix = "/images/evidence/" + target + "/"
    images = [dict(i) for i in previous]
    assets, changes = {}, []
    for row in rows:
        require(type(row) is dict and isinstance(row.get("category"), str) and row["category"] in CATEGORIES)
        fields = {"category", "caption", "source"}
        require(set(row) in (fields | {"original"}, fields | {"jpeg", "sha256"}))
        safe_text(row["caption"], 180, caption=True)
        if "original" in row:
            url = row["original"]
            require(isinstance(url, str) and re.fullmatch(re.escape(prefix) + r"[a-z0-9_-]+\.webp", url))
            same = [img for img in previous if img["url"] == url]
            require(len(same) == 1 and same[0].get("source", "") == row["source"],
                    "已有图须保留原车、地址、来源和署名")
            i = previous.index(same[0])
            images[i].update(category=row["category"], caption=row["caption"])
            require(images[i] != same[0], "原图无修改")
        else:
            display_source(row["source"])
            data = webp(encoded_photo(row))
            path = "review-" + digest(data)[:24] + ".webp"
            url = prefix + path
            require(all(img["url"] != url for img in images), "请勿重复添加图片")
            assets[path] = data
            images.append({"url": url, **{key: row[key] for key in sorted(fields)}})
        require(url not in changes, "同一图片出现多次")
        changes.append(url)
    return {"status": "仅供人工逐项复核，未发布", "catalogSha256": doc["catalogSha256"], "target": target,
            "changed": changes, "evidenceImages": images,
            "assets": {k: digest(v) for k, v in assets.items()}}, assets


def prepare(source, output, public_id=None, root=ROOT, source_ref=None):
    root = root.resolve()
    source = external_path(source, root, allow_parent_steps=True)
    output = external_path(output, root, allow_parent_steps=True)
    require(source.is_file() and source.stat().st_size <= MAX_PACKAGE and output.parent.is_dir()
            and not output.exists(), "请指定本机复核包和一个尚不存在的仓外目录")
    catalog = subprocess.check_output(["git", "--no-replace-objects", "show", "HEAD:" + CATALOG],
                                      cwd=root, stderr=subprocess.DEVNULL).replace(b"\r\n", b"\n")
    require((root / CATALOG).read_bytes().replace(b"\r\n", b"\n") == catalog, "本地目录与提交不一致")
    doc = parse(source.read_bytes())
    require(type(doc) is dict and {"catalogSha256", "kind", "target"} <= doc.keys())
    original = review_catalog(doc, catalog, root, source_ref)
    review, assets = checklist(doc, original, public_id)
    if original != catalog:
        review["currentCatalogSha256"] = digest(catalog)
    require(all(not (root / "public/images/evidence" / review["target"] / k).exists() for k in assets),
            "已有同名文件，请核对")
    output.mkdir(mode=0o700)
    if assets:
        (output / "assets").mkdir(mode=0o700)
    for name, content in assets.items():
        with (output / "assets" / name).open("xb") as f:
            f.write(content)
    with (output / "REVIEW.json").open("x", encoding="utf-8", newline="\n") as f:
        json.dump(review, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return len(review["changed"]), len(assets)


def main():
    parser = argparse.ArgumentParser(description="仅生成仓外车型资料图复核单，不写入官网目录")
    parser.add_argument("package", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--public-id")
    parser.add_argument("--source-ref", help="核对协作目录原提交，仅允许沿用未变车型的资料图")
    args = parser.parse_args()
    try:
        count, files = prepare(args.package, args.output, args.public_id, source_ref=args.source_ref)
    except (UnicodeError, json.JSONDecodeError):
        print("无法解析复核包，请重新下载", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"未生成复核单。{exc}", file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError, RecursionError, SyntaxError):
        print("请核对本机文件、图片格式和 Git 状态。缺少 REVIEW.json 的文件夹不可使用。", file=sys.stderr)
        return 1
    print(f"已生成 {count} 项复核建议和 {files} 张新图。请逐项核对公开授权、隐私、版本与署名，尚未发布。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
