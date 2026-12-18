"""Collectors may preview or create new review files outside this checkout."""
import argparse
import json
import os
from pathlib import Path
import re

from catalog_guard import _json_values_equal, check_path, regular, report_key

ROOT = Path(__file__).resolve().parents[1]


def positive_limit(raw):
    value = int(raw)
    if value <= 0:
        raise argparse.ArgumentTypeError("limit 必须为正整数，省略表示不限制数量")
    return value


def add_options(parser):
    parser.add_argument("--limit", type=positive_limit, help="每个来源最多处理 N 条，N 必须大于 0")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--dry-run", action="store_true", help="仅预览（默认），不保存文件")
    output.add_argument("--candidate-dir", type=Path, help="仓库外全新目录的绝对路径，父目录必须已存在")


def check_location(folder):
    if not folder.is_absolute() or ".." in folder.parts or folder.drive.startswith("\\\\"):
        raise ValueError("use an absolute local path without '..'")
    check_path("/".join(folder.parts[1:]))
    # Reject links even if their current target looks safe. Includes Windows junctions.
    for parent in reversed(folder.parents):
        regular(parent)
        if parent.samefile(ROOT):
            raise ValueError("candidate inside checkout")
    location = folder.resolve()
    if location.is_relative_to(ROOT) or ROOT.is_relative_to(location):
        raise ValueError("candidate overlaps checkout")
    return location


class Candidates:
    def __init__(self, folder):
        self.folder = folder
        if folder is not None:
            self.location = check_location(folder)
            folder.mkdir(mode=0o700, exist_ok=False)
            regular(folder)
            self.identity = folder.stat()
        else:
            print("[预览] 不保存文件，不会修改正式数据或图片。")

    def write(self, filename, data):
        check_path(filename)
        if "/" in filename or not re.fullmatch(r"[a-z0-9_-]+\.webp|candidate\.json", filename):
            raise ValueError("invalid candidate filename")
        if filename.endswith(".webp") and (len(data) <= 20 or data[:4] != b"RIFF"
                or int.from_bytes(data[4:8], "little") != len(data) - 8
                or data[8:12] != b"WEBP" or data[12:16] not in (b"VP8 ", b"VP8L", b"VP8X")):
            raise ValueError("invalid WebP candidate")
        if self.folder is None:
            return
        regular(self.folder)
        if (check_location(self.folder) != self.location
                or not os.path.samestat(self.identity, self.folder.stat())):
            raise ValueError("candidate directory changed")
        with (self.folder / filename).open("xb") as stream:
            stream.write(data)

    def finish(self, catalog, original, *, scope, successes, failed, restricted=False, skipped=0,
               incomplete_reasons=None, extra_counts=None, extra_fields=None):
        if failed:
            raise SystemExit(f"采集失败 {failed} 条，未生成候选。")
        if not successes or any(count <= 0 for count in successes.values()):
            raise SystemExit("采集范围内无有效结果，未生成候选。")
        limited = restricted or scope["limit"] is not None

        def assignments(data):
            result = set()
            for car in data["cars"]:
                for test in car["crashTests"]:
                    key = report_key(test)
                    pair = (car["id"], key)
                    if ":url:" in key or key.endswith(":missing-url") or pair in result:
                        raise ValueError(f"无法确认报告身份或同车重复关联 {pair}")
                    result.add(pair)
            return result

        lost = sorted(assignments(original) - assignments(catalog))
        for cid, report in lost:
            print(f"[高风险] 候选缺失原报告关联 {cid} {report}")
        reasons = list(incomplete_reasons or [])
        if lost and "missing_existing_assignments" not in reasons:
            reasons.append("missing_existing_assignments")
        incomplete = limited or bool(lost) or bool(reasons)
        if incomplete:
            print("[不完整] 限制采集范围、完整性无法确认或缺少历史报告，禁止直接使用。")
        if self.folder is not None:
            # Deliberately incompatible with the public catalog. Never install this as cars.json.
            counts = {"succeeded": sum(successes.values()), "bySource": successes,
                      "failed": failed, "missing": len(lost), "skipped": skipped}
            if extra_counts:
                for key, value in extra_counts.items():
                    if key in counts:
                        raise ValueError(f"reserved count key: {key}")
                    counts[key] = value
            envelope = {"reviewRequired": True, "limited": limited, "incomplete": incomplete,
                        "scope": scope, "counts": counts, "missingAssignments": lost}
            if incomplete_reasons is not None:
                envelope["incompleteReasons"] = reasons
            if extra_fields:
                reserved = {"reviewRequired", "limited", "incomplete", "scope", "counts",
                            "missingAssignments", "proposedCatalog", "incompleteReasons", "cars"}
                for key, value in extra_fields.items():
                    if key in reserved:
                        raise ValueError(f"reserved envelope key: {key}")
                    envelope[key] = value
            envelope["proposedCatalog"] = catalog
            self.write("candidate.json", (json.dumps(envelope, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())
            print(f"[仅供人工复核] {self.folder}，正式目录未变。")

    def finish_reports(self, original, observations, *, scope, restricted=False, skipped=0):
        """Compare the observed report fields only. Never infer an assignment or a vehicle."""
        owners = {}
        counts = dict.fromkeys(scope["agencies"], 0)
        energy = {car["id"]: car.get("energyType") for car in original["cars"]}
        for car in original["cars"]:
            for test in car["crashTests"]:
                if test["agency"] in counts:
                    owners.setdefault(report_key(test), {})[car["id"]] = test

        rows = []
        seen = set()
        compared = set()
        for entry in observations:
            report = entry["report"]
            agency = report["agency"]
            key = report_key(report)
            hint = entry.get("mappedCarId")
            if (agency not in counts or ":url:" in key or key.endswith(":missing-url")
                    or (key, hint) in seen or not _json_values_equal(entry, entry)):
                raise ValueError(f"报告身份、重复记录或数值异常 {key}")
            seen.add((key, hint))
            counts[agency] += 1
            history = owners.get(key, {})
            reasons = []
            if not history:
                reasons.append("new_report")
            elif hint and hint not in history:
                reasons.append("mapping_conflict")
            if len(history) > 1:
                reasons.append("shared_report")
            # A mapped-only run (including --limit) covers only the requested domestic car.
            comparisons = []
            for cid, previous in history.items():
                if scope.get("mappedCarsOnly") and cid != hint:
                    continue
                compared.add((cid, key))
                diff = [field for field, value in report.items()
                        if field not in previous or not _json_values_equal(previous[field], value)]
                check = {"carId": cid, "differentFields": diff}
                if agency == "C-NCAP" and energy[cid] == "ev":
                    displacement = str(entry["sourceEvidence"].get("carDisplacement", "")).strip()
                    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", displacement) and float(displacement) > 0:
                        check["powertrainReview"] = True
                comparisons.append(check)
            if any(item.get("powertrainReview") for item in comparisons):
                reasons.append("ev_with_reported_displacement")
            if agency == "Euro-NCAP" and "postCrashSafety" in report.get("ncapScores", {}):
                reasons.append("four_pillar_protocol")
            if any(item["differentFields"] for item in comparisons):
                reasons.append("report_fields_differ")
            rows.append({**entry, "reportKey": key, "existingOwnerCarIds": sorted(history),
                         "comparisons": comparisons, "reviewReasons": reasons})
            if reasons:
                print(f"[人工核对] {key} {hint or ''} {', '.join(reasons)}")

        unseen = sorted((cid, key) for key, cars in owners.items() for cid in cars
                        if (cid, key) not in compared)
        print(f"报告观察 {len(rows)} 条，比较 {len(compared)} 个历史关联，未覆盖 {len(unseen)} 个。原目录保持不变。")
        self.finish(original, original, scope=scope, successes=counts, failed=0,
                    restricted=restricted, skipped=skipped,
                    incomplete_reasons=["unobserved_existing_assignments"] if unseen else [],
                    extra_counts={"compared": len(compared), "unobserved": len(unseen)},
                    extra_fields={"audit": {"observations": rows, "unobservedAssignments": unseen}})
