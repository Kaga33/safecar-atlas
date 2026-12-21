"""整车核对登记预检。只做隔离验证，不写主站数据、不认证身份、不产生凭证。"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
from workbench_server.errors import WorkbenchError
from workbench_server.rules_engine import TrustedRulesEngine, validate_candidate_data_contract

LIMIT = 4096


def verify_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("请填写整车核对日期")
    if date.fromisoformat(value) > datetime.now(timezone(timedelta(hours=8))).date():
        raise ValueError("不能预填未来核验日期")


def inspect_car(engine, car_id, scope, day, raw):
    """Read committed evidence only. Do not take a candidate catalog or approval input."""
    verify_day(day)
    if not re.fullmatch(r"[a-z0-9_-]{1,90}", car_id) or not 0 < len(raw) <= LIMIT:
        raise ValueError("车型编号或核对单大小不符")
    engine.verify_rules_unmodified()
    if not engine.repo_root.samefile(Path.cwd()):
        raise ValueError("请从已核对的仓库根目录运行")
    g = engine._guard
    old, files, modes = engine.read_base_snapshot()
    policy, _ = g._registration(engine.base_commit)
    if ("VERIFICATION" not in g.CORE_NEVER_APPROVABLE or
            "VERIFICATION" not in policy["neverApprovableBlockCodes"] or
            modes[g.CATALOG] != policy["requiredFileMode"]):
        raise ValueError("核验保护或目录模式已变化，须先独立复核")
    images = g.images_manifest(old, modes, policy["requiredFileMode"])
    key = g.whole_review_key(old, old, car_id, scope)
    notes = g.loads_strict(raw)
    issues = g.whole_review_issues(key, notes)
    result = {"status": "REVIEW_ONLY", "baseCommit": engine.base_commit,
              "ownerRegistered": "wholeCarVerification" in policy,
              "id": car_id, "reviewKey": key, "issues": issues}
    if issues:
        return result

    candidate = dict(files)
    candidate[g.CATALOG] = g.whole_car_candidate(files[g.CATALOG], car_id, day)
    new = g.snapshot(candidate, None)
    changes = g.canonical_changes(g.compare(old, new))
    structural = g.structural_business_diffs(old, new, modes, modes)
    g.check_whole_car_changes(car_id, day, structural, changes)
    if validate_candidate_data_contract(new["cars"][car_id]["record"]):
        raise ValueError("档案资料不符合工作台字段约定")
    ok, errors, warnings = engine._run_trusted_validate_cars(candidate)
    if not ok or errors:
        raise ValueError("资料或资源未通过可信校验")
    result.update({
        "reviewedOn": day,
        "baseCatalogSha256": old["rawSha256"],
        "previewCatalogSha256": new["rawSha256"],
        "structuralDiffSha256": g.digest(g.encoded(structural)),
        "imageManifestSha256": g.digest(g.encoded(images)),
        "fields": g.whole_car_fields(car_id, day),
        "validationWarnings": len(warnings),
        "blockedByPolicy": [row["path"] for row in changes if row["block"]],
    })
    return result


def preview(base, car_id, scope, day, raw):
    if not re.fullmatch(r"[0-9a-f]{40}", base):
        raise ValueError("请使用完整的可信提交号")
    head = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD^{commit}"],
                                   stderr=subprocess.DEVNULL).decode("ascii").strip()
    if head != base:
        raise ValueError("提交不符")
    with tempfile.TemporaryDirectory(prefix="atlas-car-review-") as cache:
        return inspect_car(TrustedRulesEngine(ROOT, base, Path(cache)), car_id, scope, day, raw)


def main():
    parser = argparse.ArgumentParser(description="根据指定提交和标准输入的人工及 AI 核对单进行整车预检，忽略未提交数据。")
    parser.add_argument("base", help="已核对并与 HEAD 相同的完整提交号")
    parser.add_argument("car_id")
    parser.add_argument("--scope", required=True, help="与核对编号完全相同的国内车型和配置范围")
    parser.add_argument("--date", required=True, help="实际核验日期 YYYY-MM-DD")
    args = parser.parse_args()
    try:
        result = preview(args.base, args.car_id, args.scope, args.date, sys.stdin.buffer.read(LIMIT + 1))
        if result["issues"]:
            print("保留待核验。", "。".join(result["issues"]))
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        state = "已登记整车签发人。" if result["ownerRegistered"] else "尚未登记整车签发人。"
        print(state + "仅预检通过。未认证身份或改动主站，仍需负责人单独签发和发布。", file=sys.stderr)
        return 0
    except (AttributeError, KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError,
            WorkbenchError, RecursionError):
        print("未完成预检，请核对可信提交、核对单、资料和保护规则。未改动目录。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
