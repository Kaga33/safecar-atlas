"""Read-only whole-car review checklist. No catalog edits or approval credentials."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog_guard as guard


review_key = guard.whole_review_key
assess = guard.whole_review_issues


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
