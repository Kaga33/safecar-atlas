"""把 data/drafts 下的草稿合入 src/data/cars.json。

规则（依据 DEVELOPMENT.md）：
- 新车型：追加到数组末尾
- 已有车型（如 toyota-bz3x-2025）：只补全空缺字段，保留原有精修数据与碰撞成绩
- 一键 dry-run 预览，确认后才写入
"""

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
DRAFTS = ROOT / "data" / "drafts"


def load_drafts() -> list[dict]:
    drafts = []
    for p in sorted(DRAFTS.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        car = data.get("car")
        if car:
            drafts.append(car)
    return drafts


#: 这些字段属于生产库精修内容，合并时绝不覆盖
PROTECTED_FIELDS = {"crashTests", "referenceLinks", "evidenceImages", "contributors"}


def is_empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def is_placeholder(value) -> bool:
    """视为「尚未填写」的占位值，可被草稿覆盖。

    注意 0 也算占位：生产库用 baseCount=0 / testedCount=0 表示「未统计」，
    与原文真实的「0 个气囊」语义不同，故允许补全。
    """

    if is_empty(value):
        return True
    if isinstance(value, bool):
        return False
    if value == 0 or value == 0.0:
        return True
    if isinstance(value, str):
        return value in {"待核实", "未知（待群友补充）", "待补充", "未知"}
    return False


#: 说明文字含这些词，表示该块整体仍是「未知/待补充」状态，
#: 此时块内的 false / 0 只是占位，不是事实结论，允许被草稿覆盖。
UNKNOWN_BLOCK_MARKERS = ("未知", "待群友补充", "待补充", "未提供", "未公开")


def block_is_unknown(block: dict) -> bool:
    """判断某个 hardware 子块是否整体处于未填写状态。"""

    note = str(block.get("note") or "")
    return any(marker in note for marker in UNKNOWN_BLOCK_MARKERS)


def merge_into_existing(target: dict, draft: dict) -> list[str]:
    """把草稿的非空字段补进既有车型，返回变更说明。只补空缺，不覆盖已有值。"""

    changes: list[str] = []

    # 顶层简单字段
    for key, value in draft.items():
        if key in PROTECTED_FIELDS or key in {"id", "brand", "model"}:
            continue
        if key == "hardware":
            continue
        if is_placeholder(target.get(key)) and not is_empty(value):
            target[key] = value
            changes.append(f"{key}: (空) -> {str(value)[:50]}")

    # hardware 逐层合并
    thw = target.setdefault("hardware", {})
    dhw = draft.get("hardware") or {}
    for block, dval in dhw.items():
        if not isinstance(dval, dict):
            continue
        tblock = thw.setdefault(block, {})
        if not isinstance(tblock, dict):
            continue

        # 整个子块处于「未知」状态时，其 false/0 是占位而非结论，允许整体被草稿覆盖
        unknown_block = block_is_unknown(tblock)

        for k2, v2 in dval.items():
            if isinstance(v2, dict) and isinstance(tblock.get(k2), dict):
                # 嵌套子块（如 seatbelts.front）各自判断
                sub_unknown = block_is_unknown(tblock[k2])
                for k3, v3 in v2.items():
                    cur = tblock[k2].get(k3)
                    if cur == v3:
                        continue
                    if is_placeholder(cur) or (sub_unknown and not is_empty(v3)):
                        if not is_empty(v3):
                            tblock[k2][k3] = v3
                            changes.append(f"hardware.{block}.{k2}.{k3}: {cur} -> {v3}")
            else:
                cur = tblock.get(k2)
                if cur == v2:
                    continue
                if is_placeholder(cur) or (unknown_block and not is_empty(v2)):
                    if not is_empty(v2):
                        tblock[k2] = v2
                        changes.append(f"hardware.{block}.{k2}: {cur} -> {v2}")

        # 草稿带来的 note 若更具体，覆盖占位 note（放在最后，避免影响上面的判断）
        dnote = dval.get("note")
        if dnote and block_is_unknown(tblock):
            tblock["note"] = dnote
            changes.append(f"hardware.{block}.note: 已更新为具体来源")

    # groupAdvice：只补空缺，保留已验证车型的既有结论
    ta = target.setdefault("groupAdvice", {})
    da = draft.get("groupAdvice") or {}
    for k, v in da.items():
        cur = ta.get(k)
        if k in {"highlights", "pitfalls"}:
            if not cur and v:
                ta[k] = v
                changes.append(f"groupAdvice.{k}: (空) -> {len(v)} 条")
        elif is_placeholder(cur) and not is_empty(v):
            ta[k] = v
            changes.append(f"groupAdvice.{k}: (空) -> {str(v)[:50]}")

    # price 补空缺
    tp = target.setdefault("price", {})
    dp = draft.get("price") or {}
    for k, v in dp.items():
        if is_placeholder(tp.get(k)) and not is_empty(v):
            tp[k] = v
            changes.append(f"price.{k}: (空) -> {v}")

    # safetyTags 并集（不删已有）
    tt = target.get("safetyTags") or []
    dt = draft.get("safetyTags") or []
    added = [t for t in dt if t not in tt]
    if added:
        target["safetyTags"] = tt + added
        changes.append(f"safetyTags: +{added}")

    # keywords 并集
    tk = target.get("keywords") or []
    dk = draft.get("keywords") or []
    kadded = [k for k in dk if k not in tk]
    if kadded:
        target["keywords"] = tk + kadded
        changes.append(f"keywords: +{len(kadded)} 个")

    # contributors 仅当既有为空时补
    if not target.get("contributors") and draft.get("contributors"):
        target["contributors"] = draft["contributors"]
        changes.append("contributors: (空) -> 已补署名")

    return changes


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="实际写入（默认仅预览）")
    args = parser.parse_args()

    catalog = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    cars: list[dict] = catalog["cars"]
    index = {c["id"]: c for c in cars}
    drafts = load_drafts()

    print(f"草稿 {len(drafts)} 份 | 生产库现有 {len(cars)} 台\n")

    to_append: list[dict] = []
    to_merge: list[tuple[dict, dict, list[str]]] = []
    skipped: list[str] = []

    for draft in drafts:
        cid = draft["id"]
        if cid in index:
            changes = merge_into_existing(index[cid], draft)
            if changes:
                to_merge.append((index[cid], draft, changes))
            else:
                skipped.append(f"{cid}（无需补充）")
        else:
            to_append.append(draft)

    print("=" * 70)
    print(f"【合并到既有车型】{len(to_merge)} 台")
    for target, draft, changes in to_merge:
        print(f"\n  {target['id']}  {target['brand']} {target['model']}")
        print(f"    dataSourceType 保持: {target['dataSourceType']}")
        print(f"    crashTests 保持: {len(target.get('crashTests') or [])} 条（不覆盖）")
        for ch in changes:
            print(f"      · {ch}")

    print()
    print("=" * 70)
    print(f"【新增车型】{len(to_append)} 台")
    for d in to_append:
        print(f"  + {d['id']:30} {d['brand']} {d['model']:22} {d['energyType']}/{d['bodyType']}")

    if skipped:
        print()
        print(f"【跳过】{len(skipped)}")
        for s in skipped:
            print(f"  - {s}")

    if not args.write:
        print()
        print("=" * 70)
        print("DRY-RUN：未写入。加 --write 执行。")
        return

    # 备份
    backup = CARS_JSON.with_suffix(".json.bak")
    shutil.copy2(CARS_JSON, backup)
    print(f"\n已备份原文件 -> {backup.name}")

    cars.extend(to_append)
    catalog["updatedAt"] = datetime.now().astimezone().strftime("%Y-%m-%d")
    CARS_JSON.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已写入 {CARS_JSON}")
    print(f"车型总数: {len(cars)} (新增 {len(to_append)}，合并 {len(to_merge)})")


if __name__ == "__main__":
    main()
