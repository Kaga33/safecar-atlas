"""Read-only whole-car review checklist. No catalog edits or approval credentials."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog_guard as guard


def review_key(before, candidate, car_id, scope):
    """Bind both opinions to the same domestic scope, car, reports and image bytes."""
    if not isinstance(scope, str) or scope != scope.strip() or not 1 <= len(scope) <= 360:
        raise ValueError("请注明国内车型、年款和配置范围")
    if not re.fullmatch(r"[0-9a-f]{40}", before.get("commit") or ""):
        raise ValueError("请使用完整的可信主线提交")
    if car_id not in before["cars"] or car_id not in candidate["cars"]:
        raise ValueError("只核对同一公开编号的既有车型")
    original = before["cars"][car_id]["record"]
    car = candidate["cars"][car_id]["record"]
    for record in (original, car):
        if (record.get("verificationStatus") != "unverified" or "verifiedAt" in record or
                record.get("groupAdvice", {}).get("consensusLevel") != "pending-review"):
            raise ValueError("仅适用于待核验车型，不能更改状态、日期或原评级")
    if any(change["block"] for change in guard.compare(before, candidate)):
        raise ValueError("目录存在受保护变化，须先核对原差异")
    if any(original.get(k) != car.get(k) for k in ("id", "brand", "model", "code", "energyType", "bodyType")):
        raise ValueError("车型身份发生变化")
    images = {path: entry["sha256"] for path, entry in candidate["images"].items()
              if any(ref[0] == car_id for ref in entry["references"])}
    return guard.digest(guard.encoded({
        "kind": "domestic-car-review-v1", "base": before["commit"], "id": car_id,
        "scope": scope, "original": before["cars"][car_id]["sha256"],
        "candidate": candidate["cars"][car_id]["sha256"], "images": images,
    }))


def assess(key, notes):
    """This checks consistency of supplied notes, never who submitted them."""
    if not isinstance(notes, dict) or set(notes) != {"editor", "assistant", "openIssues"}:
        raise ValueError("核对单格式不符")
    if type(notes["openIssues"]) is not int or notes["openIssues"] < 0:
        raise ValueError("待处理问题数无效")
    result = []
    for role, title in (("editor", "人工"), ("assistant", "AI")):
        item = notes[role]
        if not isinstance(item, dict) or set(item) != {"key", "result"}:
            raise ValueError("缺少核对范围或结论")
        if item["result"] not in ("whole", "partial", "pending", "changes"):
            raise ValueError("请区分整车通过、单项核对、尚未确认和需要更正")
        if item["key"] != key:
            result.append(title + "核对与当前内容或范围不符")
        elif item["result"] != "whole":
            result.append(title + {"partial": "确认记录仅覆盖部分内容", "pending": "待确认整车范围",
                                 "changes": "要求更正后复核"}[item["result"]])
    if notes["openIssues"]:
        result.append("仍有影响结论的问题")
    return result


def main():
    parser = argparse.ArgumentParser(description="只核对同一车型的两份意见，不能授权、签名或改动正式数据。")
    parser.add_argument("base", help="已核对的完整主线提交")
    parser.add_argument("car_id", help="现有车型编号")
    parser.add_argument("--scope", required=True, help="国内车型、年款和配置范围")
    parser.add_argument("--check", action="store_true", help="从标准输入读取仓外核对单")
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", args.base) or guard.commit("HEAD") != args.base:
            raise ValueError("本地提交与指定主线不符")
        if not re.fullmatch(r"[a-z0-9_-]{1,90}", args.car_id):
            raise ValueError("车型编号无效")
        key = review_key(guard.read_snapshot(args.base), guard.read_snapshot("WORKTREE"), args.car_id, args.scope)
        print("仅供核对，未核实身份或公开在售状态，不能改变主站核验状态。")
        print("核对编号", key)
        if not args.check:
            return 0
        raw = sys.stdin.buffer.read(4097)
        if len(raw) > 4096:
            raise ValueError("核对单过大")
        issues = assess(key, guard.loads_strict(raw))
        if issues:
            print("保留待核验。", "。".join(issues))
            return 1
        print("两方记录均为整车通过，可交负责人核实证据与发布路径。主站仍待核验。")
        return 0
    except (AttributeError, KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError):
        print("核对未完成。请检查目录保护、主线提交、车型范围及核对单，未更改资料。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
