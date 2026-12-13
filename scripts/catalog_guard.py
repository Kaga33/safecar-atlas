"""Read-only catalog snapshots and comparison. Python 3.10+, standard library only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess
import sys
from collections import Counter
from urllib.parse import quote, urlsplit

CATALOG = "src/data/cars.json"
IMAGES = "public/images/"
SITE = "https://www.safecar.dpdns.org/"
INITIAL = "9827e9cd0e247e1fcfec129e329d495dcb02342e"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encoded(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def git(*args, stdin=None) -> bytes:
    return subprocess.run(["git", "--no-replace-objects", *args], input=stdin,
                          stdout=subprocess.PIPE, check=True).stdout


def commit(ref: str) -> str:
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def git_files(rev: str, *paths: str) -> dict[str, bytes]:
    """Read blobs directly. No checkout, filters, submodules or symlinks."""
    entries = {}
    for row in git("ls-tree", "-rz", rev, "--", *paths).split(b"\0"):
        if not row:
            continue
        info, name = row.split(b"\t", 1)
        mode, kind, oid = info.split()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ValueError(f"non-regular Git entry: {name!r}")
        entries[name.decode("utf-8")] = oid
    from io import BytesIO
    stream = BytesIO(git("cat-file", "--batch", stdin=b"".join(v + b"\n" for v in entries.values())))
    files = {}
    for name, oid in entries.items():
        actual, kind, size = stream.readline().split()
        data = stream.read(int(size))
        if actual != oid or kind != b"blob" or len(data) != int(size) or stream.read(1) != b"\n":
            raise ValueError(f"incomplete Git blob: {name}")
        files[name] = data
    return files


def check_path(name: str):
    if not name or "\\" in name or ":" in name or any(
        part in ("", ".", "..") or part.endswith((" ", ".")) or
        PureWindowsPath(part).is_reserved() or any(ord(c) < 32 for c in part)
        for part in name.split("/")
    ):
        raise ValueError(f"unsafe path: {name!r}")


def regular(path: Path):
    mode = path.lstat()
    if stat.S_ISLNK(mode.st_mode) or getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"link/reparse point: {path}")
    if not (stat.S_ISREG(mode.st_mode) or stat.S_ISDIR(mode.st_mode)):
        raise ValueError(f"special file: {path}")


def local_files(root: Path) -> dict[str, bytes]:
    for name in ("src", "src/data", CATALOG, "public", "public/images"):
        regular(root / name)
    files = {CATALOG: (root / CATALOG).read_bytes()}
    def fail(error):
        raise error
    for parent, dirs, names in os.walk(root / IMAGES, onerror=fail):
        for name in dirs + names:
            regular(Path(parent, name))
        for name in names:
            path = Path(parent, name)
            files[path.relative_to(root).as_posix()] = path.read_bytes()
    return files


REPORT_PATHS = {
    "C-IASI": ("www.ciasi.org.cn", r"/products/show-([0-9]+)\.html"),
    "C-NCAP": ("www.c-ncap.org.cn", r"/evaluation/([A-Za-z0-9]+)/?"),
    # The existing smart #3 report uses %23. Do not decode reserved path bytes.
    "Euro-NCAP": ("www.euroncap.com", r"/assessments/(?:[A-Za-z0-9._+-]|%23)+/(?:[A-Za-z0-9._+-]|%23)+/([0-9]+)/?"),
    # Do not case-fold path segments. Only the known lowercase IIHS form is trusted.
    "IIHS": ("www.iihs.org", r"(/ratings/vehicle/[a-z0-9._~-]+/[a-z0-9._~-]+/[0-9]{4})/?"),
}


def report_key(test: dict) -> str:
    agency = test["agency"]
    url = test.get("reportUrl")
    if not isinstance(url, str) or not url:
        return agency + ":missing-url"
    invalid = agency + ":url:" + url
    if re.search(r"[\x00-\x20\x7f?#\\]", url):
        return invalid
    parsed = urlsplit(url)
    host, pattern = REPORT_PATHS[agency]

    def unreserved(match):
        char = chr(int(match[1], 16))
        return char if re.fullmatch(r"[A-Za-z0-9._~-]", char) else match[0]

    path = re.sub(r"%([0-9A-Fa-f]{2})", unreserved, parsed.path)
    if any(segment in (".", "..") for segment in path.split("/")):
        return invalid
    match = re.fullmatch(pattern, path)
    if parsed.scheme == "https" and parsed.netloc.lower() == host and match:
        return agency + ":" + match[1]
    return invalid


def array(obj, key, item_type=dict, *, optional=False):
    values = obj.get(key, [] if optional else None)
    if not isinstance(values, list) or not all(isinstance(v, item_type) for v in values):
        raise ValueError(f"{key} must be an array of {item_type.__name__}")
    return values


def require_types(obj, **types):
    for key, expected in types.items():
        allowed = expected if isinstance(expected, tuple) else (expected,)
        if key not in obj or type(obj[key]) not in allowed:
            raise ValueError(f"missing or invalid field: {key}")


def check_containers(car):
    """Guard structural invariants independently of the candidate's validator."""
    require_types(car, price=dict, hardware=dict, groupAdvice=dict)
    array(car, "safetyTags", str)
    array(car, "keywords", str)
    array(car, "referenceLinks")
    array(car, "evidenceImages", optional=True)
    array(car["price"], "quotes", optional=True)
    for contributor in array(car, "contributors", optional=True):
        array(contributor, "items", str)
    for key in ("highlights", "pitfalls"):
        array(car["groupAdvice"], key, str)
    hw = car["hardware"]
    require_types(hw, airbags=dict, seatbelts=dict, activeSafety=dict, bodyStructure=dict,
                  batterySafety=(dict, type(None)))
    require_types(hw["seatbelts"], front=dict, rear=dict)
    for row in ("front", "rear"):
        require_types(hw["seatbelts"][row], type=str, dlt=str)
    require_types(hw["airbags"], baseCount=int, testedCount=int, curtainStandard=bool,
                  knee=bool, center=bool, rearSide=bool)
    require_types(hw["activeSafety"], aebStandard=bool, l2Standard=bool)
    if "blindSpotWarning" in hw["activeSafety"]:
        require_types(hw["activeSafety"], blindSpotWarning=bool)
    if hw["batterySafety"] is not None:
        require_types(hw["batterySafety"], chemistry=str, packProtection=str)
        for key in ("cellSupplier", "note"):
            if key in hw["batterySafety"]:
                require_types(hw["batterySafety"], **{key: str})
    ratio = (int, float, type(None))
    require_types(hw["bodyStructure"], highStrengthSteelRatio=ratio, hotFormedSteelRatio=ratio)
    for test in array(car, "crashTests"):
        require_types(test, agency=str, testYear=int, protocolVersion=str, testedTrim=str)
        if test["agency"] not in REPORT_PATHS:
            raise ValueError("unknown report agency")
        if "reportUrl" in test:
            require_types(test, reportUrl=(str, type(None)))
        required = {"C-IASI": "summary", "IIHS": "iihsSummary"}.get(test["agency"], "ncapScores")
        for key in ("summary", "iihsSummary", "ncapScores", "details"):
            if key == required or key in test:
                require_types(test, **{key: dict})
        if required == "summary":
            require_types(test[required], crashworthinessAndRepair=str, occupantSafety=str,
                          pedestrianSafety=str, safetyAssist=str)
        elif required == "iihsSummary":
            require_types(test[required], award=str, smallOverlapFront=str, moderateOverlapFront=str,
                          sideImpact=str, crashPrevention=str)
        else:
            number = (int, float)
            require_types(test[required], stars=number, occupantRate=number, pedestrianRate=number,
                          activeSafetyRate=number)


def snapshot(files: dict[str, bytes], rev: str | None) -> dict:
    raw = files[CATALOG]
    data = json.loads(raw, object_pairs_hook=unique_keys)
    cars, reports, verified, links, images = {}, {}, {}, {}, {}
    counts = Counter()
    for path, content in files.items():
        if path.startswith(IMAGES):
            check_path(path)
            images[path] = {"sha256": digest(content), "size": len(content), "references": []}
    if not isinstance(data, dict):
        raise ValueError("catalog must be an object")
    for car in array(data, "cars"):
        check_containers(car)
        cid = car["id"]
        if not isinstance(cid, str) or not cid.strip() or cid in cars:
            raise ValueError(f"invalid/duplicate car id: {cid!r}")
        cars[cid] = {"sha256": digest(encoded(car)), "url": SITE + "?car=" + quote(cid, safe=""),
                     "record": car}
        if car.get("verificationStatus") == "community-verified":
            verified[cid] = {k: car[k] for k in ("verificationStatus", "verificationSource",
                             "verifiedAt", "syncedAt", "contributors") if k in car}
        links[cid] = car["referenceLinks"]
        for test in car["crashTests"]:
            key = report_key(test)
            owners = reports.setdefault(key, {})
            if cid in owners:
                raise ValueError(f"duplicate report assignment: {cid} {key}")
            owners[cid] = digest(encoded(test))
            counts[test["agency"]] += 1
        for url in [car.get("imageUrl"), *(i["url"] for i in car.get("evidenceImages", []))]:
            if url:
                path = "public" + urlsplit(url).path
                if path in images:
                    images[path]["references"].append([cid, url])
    return {"format": 1, "commit": rev, "rawSha256": digest(raw), "jsonSha256": digest(encoded(data)),
            "metadata": {k: v for k, v in data.items() if k != "cars"},
            "order": list(cars), "cars": cars, "verified": verified, "links": links,
            "reports": reports, "agencyCounts": dict(counts), "images": images}


def read_snapshot(ref: str):
    if ref == "WORKTREE":
        return snapshot(local_files(Path.cwd()), None)
    rev = commit(ref)
    return snapshot(git_files(rev, CATALOG, IMAGES), rev)


def summary(s):
    return {"commit": s["commit"], "version": s["metadata"]["version"],
            "cars": len(s["cars"]), "verified": len(s["verified"]),
            "reports": sum(s["agencyCounts"].values()), "agencyCounts": s["agencyCounts"],
            "links": sum(map(len, s["links"].values())), "images": len(s["images"]),
            "rawSha256": s["rawSha256"], "jsonSha256": s["jsonSha256"]}


ABSENT = object()
SAFETY = {"hardware", "safetyTags", "crashTests", "groupAdvice"}
IDENTITY = {"brand", "model", "code", "energyType", "bodyType", "dataSourceType"}
VERIFICATION = {"verificationStatus", "verificationSource", "verifiedAt", "contributors"}


def clear_kind(value):
    if value is ABSENT:
        return "removed"
    if value is None:
        return "null"
    if value is False:
        return "false"
    if type(value) in (int, float) and value == 0:
        return "zero"
    if not value:
        return {str: "empty-string", list: "empty-array", dict: "empty-object"}.get(type(value))
    return None


def safety_type_changed(before, after, path):
    if before is ABSENT or after is ABSENT or type(before) is type(after):
        return False
    if path in ("hardware.bodyStructure.highStrengthSteelRatio", "hardware.bodyStructure.hotFormedSteelRatio"):
        return False  # Independently checked as number or null above.
    if path == "hardware.batterySafety" and before is None and isinstance(after, dict):
        return False
    return not (type(before) in (int, float) and type(after) in (int, float))


def fields(before, after, path=""):
    """Compare JSON types as well as values (Python otherwise equates False and 0)."""
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            yield from fields(before.get(key, ABSENT), after.get(key, ABSENT),
                              f"{path}.{key}" if path else key)
    elif before is ABSENT or after is ABSENT or encoded(before) != encoded(after):
        yield path, before, after


def preferred_reports(records):
    """Mirror carFilters.ts and CompareModal.tsx. Ties retain array order."""
    priority = {"C-IASI": 1, "C-NCAP": 2, "IIHS": 3, "Euro-NCAP": 4}
    primary = min(records, key=lambda key: (priority[records[key]["agency"]], -records[key]["testYear"]))
    comparison = next((key for key in records if records[key]["agency"] == "C-IASI"), primary)
    return {"primary": primary, "comparison": comparison}


def compare(old, new):
    changes = []
    def note(code, target, path="", before=ABSENT, after=ABSENT, *, block=False):
        item = {"code": code, "target": target, "path": path, "block": block}
        if before is not ABSENT:
            item["before"] = before
        if after is not ABSENT:
            item["after"] = after
        changes.append(item)

    a, b = old["cars"], new["cars"]
    removed, added = a.keys() - b.keys(), b.keys() - a.keys()
    for cid in sorted(removed):
        note("CAR_REMOVED_OR_RENAMED", cid, before=a[cid]["record"], block=True)
    for cid in sorted(added):
        car = b[cid]["record"]
        note("CAR_ADDED", cid, after=car, block=car.get("verificationStatus") != "unverified")
        for key in sorted(SAFETY & car.keys()):
            note("NEW_SAFETY", cid, key, after=car[key])
    for path, before, after in fields(old["metadata"], new["metadata"]):
        note("CATALOG", "catalog", path, before, after)
    if [i for i in old["order"] if i in b] != [i for i in new["order"] if i in a]:
        note("ORDER", "cars", before=old["order"], after=new["order"])

    touched, cleared = set(), {}
    for cid in sorted(a.keys() & b.keys()):
        left, right = a[cid]["record"], b[cid]["record"]
        if a[cid]["sha256"] == b[cid]["sha256"]:
            continue
        verified = cid in old["verified"]
        for path, before, after in fields(left, right):
            top = path.split(".", 1)[0]
            if path == "crashTests":
                continue  # compare by stable identity below
            code, block = "FIELD", False
            if top in SAFETY:
                code = "SAFETY"
                touched.add(cid)
                value = clear_kind(after)
                if value is not None:
                    cleared.setdefault((path, value), set()).add(cid)
            if top in VERIFICATION:
                code, block = "VERIFICATION", True
            elif top in IDENTITY:
                code, block = "IDENTITY", True
            elif verified:
                code, block = "VERIFIED_FIELD", True
            elif top == "imageUrl" and before:
                code, block = "IMAGE_REFERENCE", True
            elif top in SAFETY and (after is ABSENT or (isinstance(before, dict) and after is None)):
                code, block = "SAFETY_FIELD_REMOVED", True
            elif top in SAFETY and safety_type_changed(before, after, path):
                code, block = "SAFETY_TYPE_CHANGED", True
            note(code, cid, path, before, after, block=block)
        for key in ("referenceLinks", "evidenceImages"):
            def urls(car):
                return Counter((item.get("type"), item["url"]) for item in car.get(key, []))
            for (kind, url), count in (urls(left) - urls(right)).items():
                note("LINK_REMOVED" if key == "referenceLinks" else "EVIDENCE_REMOVED",
                     cid, key, [kind, url, count], block=True)
        x, y = ({report_key(t): t for t in c["crashTests"]} for c in (left, right))
        if list(x) != list(y):
            touched.add(cid)
            shared = x.keys() & y.keys()
            def history(records, agency):
                return [k for k in records if k in shared and records[k]["agency"] == agency]
            reordered = any(history(x, ag) != history(y, ag) for ag in REPORT_PATHS)
            note("REPORT_ORDER_OR_SET", cid, "crashTests", list(x), list(y), block=verified or reordered)
            # A first report has no predecessor. Removals and score edits are blocked separately.
            if x and y:
                previous, current = preferred_reports(x), preferred_reports(y)
                for view, key in previous.items():
                    if key != current[view]:
                        note("PREFERRED_REPORT_CHANGED", cid, view, key, current[view], block=True)
        for key in sorted(x.keys() & y.keys()):
            for path, before, after in fields(x[key], y[key]):
                touched.add(cid)
                note("REPORT_CHANGED", cid, f"crashTests[{key}].{path}", before, after, block=True)

    for key in sorted(old["reports"].keys() | new["reports"].keys()):
        owners = set(old["reports"].get(key, {}))
        current = set(new["reports"].get(key, {}))
        for cid in sorted(owners - current):
            note("REPORT_REMOVED", cid, "crashTests", key, block=True)
            touched.add(cid)
        for cid in sorted(current - owners):
            test = next(t for t in b[cid]["record"]["crashTests"] if report_key(t) == key)
            note("REPORT_REASSIGNED" if owners else "REPORT_ADDED", cid, key,
                 sorted(owners), test, block=bool(owners) or cid in old["verified"] or len(current) > 1)
            if cid in a:
                touched.add(cid)
        if key.endswith(":missing-url") and current:
            note("REPORT_URL_MISSING", key, after=sorted(current), block=True)
        elif ":url:" in key and current:
            note("UNRECOGNIZED_REPORT_URL", key, after=sorted(current), block=True)

    if not changes and old["jsonSha256"] != new["jsonSha256"]:
        note("UNEXPLAINED_JSON_CHANGE", CATALOG, "jsonSha256", old["jsonSha256"], new["jsonSha256"], block=True)

    for path in sorted(old["images"].keys() | new["images"].keys()):
        previous, latest = old["images"].get(path), new["images"].get(path)
        if previous != latest:
            if previous is None:
                note("IMAGE_ADDED", path, after=latest)
            elif latest is None or previous["sha256"] != latest["sha256"]:
                note("IMAGE_REMOVED" if latest is None else "IMAGE_REPLACED",
                     path, before=previous, after=latest, block=True)

    if touched and (len(touched) >= 10 or len(touched) * 100 >= len(a) * 5):
        note("BULK_SAFETY", "cars", after=sorted(touched), block=True)
    for (path, value), ids in sorted(cleared.items()):
        if len(ids) >= 5:
            note("BULK_CLEAR", value, path, after=sorted(ids), block=True)
    if not changes and old["jsonSha256"] == new["jsonSha256"] and old["rawSha256"] != new["rawSha256"]:
        note("FORMATTING", CATALOG, "rawSha256", old["rawSha256"], new["rawSha256"])
    return changes


def display(old, new, changes, full):
    blocked = any(row["block"] for row in changes)
    result = "BLOCKED" if blocked else "PASS"
    if full:
        print(encoded({"base": summary(old), "candidate": summary(new),
                       "result": result, "changes": changes}).decode())
    else:
        print("base", summary(old))
        print("candidate", summary(new))
        print(result, dict(Counter(row["code"] for row in changes)))
        for row in changes:
            def brief(key):
                if key not in row:
                    return "<missing>"
                value = encoded(row[key]).decode()
                return value if len(value) <= 160 else value[:157] + "..."
            # JSON-escape untrusted fields for log output; never emit CI commands from the data.
            print("BLOCK" if row["block"] else "INFO", row["code"],
                  encoded([row["target"], row["path"]]).decode(), brief("before"), "->", brief("after"))
    return int(blocked)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot")
    snap.add_argument("ref", help="Git ref or WORKTREE")
    snap.add_argument("--full", action="store_true", help="print full manifest to stdout")
    verify = sub.add_parser("verify")
    verify.add_argument("ref")
    diff = sub.add_parser("compare")
    diff.add_argument("ref", help="trusted previous Git revision")
    diff.add_argument("candidate", nargs="?", default="WORKTREE")
    diff.add_argument("--json", action="store_true", help="full machine-readable report")
    args = parser.parse_args()
    if args.command != "snapshot" and args.ref == "WORKTREE":
        parser.error("a trusted Git revision is required")
    s = read_snapshot(args.ref)
    if args.command == "compare":
        current = read_snapshot(args.candidate)
        return display(s, current, compare(s, current), args.json)
    if args.command == "snapshot":
        print(encoded(s if args.full else summary(s)).decode())
        return 0
    current = read_snapshot("WORKTREE")
    print(encoded(summary(current)).decode())
    return int(s["jsonSha256"] != current["jsonSha256"] or s["images"] != current["images"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"BLOCKED: cannot establish integrity: {exc!r}")
