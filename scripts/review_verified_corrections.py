"""Read-only preflight for corrections of already reviewed vehicles. Never approves."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from workbench_server.config import validate_outside_repo_no_links
from workbench_server.errors import WorkbenchError
from workbench_server.rules_engine import TrustedRulesEngine, validate_candidate_data_contract

SCHEMA = "SafeCarVerifiedReviewV1"
LIMIT = 1024 * 1024


class ReviewError(ValueError):
    """The text of these errors is safe for the console."""


def require(ok, message):
    if not ok:
        raise ReviewError(message)


def propose(g, old, catalog_bytes, policy, request):
    """Overlay only named fields. Omitting 'before' means that the key must be absent."""
    require(isinstance(request, dict) and set(request) == {
        "schema", "baseCatalogSha256", "evidenceRefs", "changes"
    } and request["schema"] == SCHEMA, "请检查核对单的格式和版本")
    require(request["baseCatalogSha256"] == old["rawSha256"] == g.digest(catalog_bytes),
            "目录已变化，请重新比对原值和依据")
    refs, rows = request["evidenceRefs"], request["changes"]
    g._validate_evidence_refs(refs)
    require(isinstance(rows, list) and rows, "核对单没有修改项")
    scope = policy["scopes"][g.CORRECTION]
    allowed = {tuple(path) for path in scope["allowedCarFieldPaths"]}
    require(len(rows) <= scope["maxAffectedCars"] * len(allowed), "修改项过多")
    document = g.loads_strict(catalog_bytes)
    cars = {c["id"]: c for c in document["cars"]}
    used, edits = set(), set()
    for i, row in enumerate(rows, 1):
        prefix = f"第 {i} 项"
        required = {"carId", "field", "after", "evidence"}
        require(isinstance(row, dict) and set(row) in (required, required | {"before"}),
                prefix + "字段不完整或有多余内容")
        cid, field, indices = row["carId"], row["field"], row["evidence"]
        require(isinstance(cid, str) and cid in old["verified"], prefix + "仅适用于已核验车")
        require(isinstance(field, str) and tuple(field.split(".")) in allowed,
                prefix + "超出配置更正范围")
        require(not any(other == cid and ((path + ".").startswith(field + ".") or
                                          (field + ".").startswith(path + ".")) for other, path in edits),
                prefix + "重复或交叉修改同一字段")
        require(isinstance(indices, list) and indices and all(
            type(n) is int and 1 <= n <= len(refs) for n in indices
        ) and len(set(indices)) == len(indices), prefix + "需要有效的依据编号")
        used.update(indices)
        edits.add((cid, field))
        parent = cars[cid]
        *path, key = field.split(".")
        for part in path:
            parent = parent.get(part)
            require(isinstance(parent, dict), prefix + "缺少对应的上级字段")
        before = parent.get(key, g.ABSENT)
        require(g._json_values_equal(before, row.get("before", g.ABSENT)), prefix + "与原值不符")
        require(not g._json_values_equal(before, row["after"]), prefix + "没有实际变化")
        parent[key] = row["after"]
    require(len(used) == len(refs), "有未对应到改动的依据")
    return document, edits


def inspect_request(engine, content):
    engine.verify_rules_unmodified()
    require(engine.repo_root.samefile(Path.cwd()), "请在可信仓库根目录运行")
    g = engine._guard
    old, files, modes = engine.read_base_snapshot()
    policy, _ = g._registration(engine.base_commit)
    require(modes[g.CATALOG] == policy["requiredFileMode"], "目录文件模式异常")
    images = g.images_manifest(old, modes, policy["requiredFileMode"])
    request = g.loads_strict(content)
    # Also reject 1e999. The standard JSON loader only calls parse_constant for
    # literal Infinity or NaN. No data from the input is echoed on failure.
    request_hash = g.digest(g.encoded(request))
    document, edits = propose(g, old, files[g.CATALOG], policy, request)
    # Model the exact LF serialization separately from the canonical JSON digest.
    files[g.CATALOG] = (json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    new = g.snapshot(files, None)
    changes = g.canonical_changes(g.compare(old, new))
    structural = g.structural_business_diffs(old, new, modes, modes)
    affected = g.collect_affected_cars(old, new, changes, structural)
    g.check_scope_authorization(policy, g.CORRECTION, changes, structural, affected)
    require(all(not validate_candidate_data_contract(new["cars"][cid]["record"]) for cid in affected),
            "车型字段未通过工作台数据校验")
    actual = {(d["target"], ".".join(d["path"])) for d in structural if d["kind"] == "car_field"}
    require(len(structural) == len(edits) and actual == edits, "完整结构差异与逐项核对单不一致")
    ok, errors, warnings = engine._run_trusted_validate_cars(files)
    require(ok, f"车型或资源校验未通过，共 {len(errors)} 项")
    blocked = [row for row in changes if row["block"]]
    exact = request_hash == g.CONFIG_20261219_REVIEW and g.matches_config_20261219(
        changes, structural, affected, catalog_hashes=(old["rawSha256"], new["rawSha256"]),
        image_manifest=images, evidence_refs=request["evidenceRefs"])
    camry = request_hash == g.CAMRY_20261220_REVIEW and g.matches_camry_20261220(
        changes, structural, affected, catalog_hashes=(old["rawSha256"], new["rawSha256"]),
        image_manifest=images, evidence_refs=request["evidenceRefs"])
    grants = list(policy["approvers"].values())
    return {
        "status": "REVIEW_ONLY",
        "baseCommit": engine.base_commit,
        "baseCatalogSha256": old["rawSha256"],
        "requestSha256": request_hash,
        "policySha256": g.digest(engine._policy_bytes),
        "blockingDiffSha256": g.digest(g.encoded(blocked)),
        "previewRawCatalogSha256": new["rawSha256"],
        "candidateCanonicalCatalogSha256": new["jsonSha256"],
        "structuralDiffSha256": g.digest(g.encoded(structural)),
        "scope": g.CORRECTION,
        "registeredApprovers": sum(g.CORRECTION in scopes for scopes in grants),
        "fixedReview": {
            "scope": g.CONFIG_20261219,
            "matches": exact,
            "registeredApprovers": sum(g.CONFIG_20261219 in scopes for scopes in grants),
        },
        "camryReview": {
            "scope": g.CAMRY_20261220,
            "matches": camry,
            "registeredApprovers": sum(g.CAMRY_20261220 in scopes for scopes in grants),
        },
        "fields": {cid: sorted(field for car, field in edits if car == cid) for cid in affected},
        "blockingCodeCounts": dict(Counter(row["code"] for row in blocked)),
        "validationWarnings": len(warnings),
    }


def review(path, base_commit, root=ROOT):
    require(path.is_absolute() and ".." not in path.parts and not path.drive.startswith("\\\\"),
            "请使用仓库外的本机绝对路径")
    try:
        path = validate_outside_repo_no_links(path, root, label="review")
    except WorkbenchError:
        raise ReviewError("请使用仓库外的独立普通文件，路径中不能包含链接") from None
    require(path.is_file() and path.stat().st_nlink == 1, "核对单应是独立的普通文件")
    with path.open("rb") as stream:
        content = stream.read(LIMIT + 1)
    require(0 < len(content) <= LIMIT, "核对单应为 1 MiB 以内的非空文件")
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "--verify", "HEAD^{commit}"],
                                   stderr=subprocess.DEVNULL).decode("ascii").strip()
    require(base_commit == head, "请在已核对的可信提交运行，传入与 HEAD 一致的完整提交号")
    with tempfile.TemporaryDirectory(prefix="atlas-verified-review-") as temp:
        engine = TrustedRulesEngine(root, head, Path(temp))
        return inspect_request(engine, content)


def main():
    parser = argparse.ArgumentParser(description="预查已核验车型配置更正。仅输出核对摘要，不签发、不写入目录。")
    parser.add_argument("base_commit", help="已核对的完整基线提交号")
    parser.add_argument("request", type=Path, help="仓外的逐项核对单")
    args = parser.parse_args()
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    os.environ.pop("CATALOG_APPROVAL_BUNDLE", None)
    try:
        os.chdir(ROOT)
        result = review(args.request, args.base_commit)
    except ReviewError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (ValueError, TypeError, OSError, KeyError, AttributeError, IndexError, OverflowError,
            RecursionError, WorkbenchError, subprocess.SubprocessError):
        print("核对失败，请检查输入格式、可信基线和配置更正范围。未签发或写入。", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
