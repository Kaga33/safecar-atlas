"""Read-only catalog snapshots, high-risk diff detection, and review summaries. Python 3.10+, stdlib only."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from functools import cache
import hashlib
import json
import math
import ntpath
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
from urllib.parse import quote, urlsplit

CATALOG = "src/data/cars.json"
IMAGES = "public/images/"
VERSIONS = "src/data/versions.json"
VERSION_RULE = "scripts/version_catalog.py"
DATA_PATHS = (CATALOG, IMAGES, VERSIONS)
SITE = "https://www.safecar.dpdns.org/"
INITIAL = "9827e9cd0e247e1fcfec129e329d495dcb02342e"
GIT_SUBPROCESS_TIMEOUT_SECONDS = 60
UTC_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

# GitHub PR label applied by repo maintainers after reviewing high-risk diffs.
HIGH_RISK_REVIEW_LABEL = "maintainer-approved-high-risk"

# Hard redlines: ALWAYS block CI and CANNOT be overridden by PR label or --allow-manual-review.
HARD_REDLINE_CODES = frozenset({
    "CAR_REMOVED_OR_RENAMED",
    "IDENTITY",
    "REPORT_REMOVED",
    "REPORT_REASSIGNED",
    "REPORT_URL_MISSING",
    "UNRECOGNIZED_REPORT_URL",
    "UNEXPLAINED_JSON_CHANGE",
    "BULK_CLEAR",
    "BULK_SAFETY",
    "PROFILE_PROTECTED_CHANGE",
    "VERSION_REMOVAL",
    "VERSION_INVALID_CHANGE",
    "VERSION_BINDING_CHANGED",
    "VERSION_RELEASE_PENDING",
})

# Manual review items: blocked by default; pass when --allow-manual-review is granted
# via GitHub PR review + maintainer label (or post-merge push to protected main).
# Any unknown blocking code not listed here fails closed as a hard redline.
MANUAL_REVIEW_CODES = frozenset({
    "VERIFIED_FIELD",
    "VERIFICATION",
    "CAR_ADDED",
    "REPORT_CHANGED",
    "REPORT_ADDED",
    "REPORT_ORDER_OR_SET",
    "PREFERRED_REPORT_CHANGED",
    "SAFETY_FIELD_REMOVED",
    "SAFETY_TYPE_CHANGED",
    "LINK_REMOVED",
    "EVIDENCE_REMOVED",
    "IMAGE_REFERENCE",
    "IMAGE_REMOVED",
    "IMAGE_REPLACED",
})


def reject_nonfinite(token: str):
    raise ValueError(f"non-finite JSON constant: {token}")


def finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        reject_nonfinite(token)
    return value


def finite_int(token: str) -> int:
    # A Python integer may exceed the finite Number range used by the site.
    finite_float(token)
    return int(token)


def loads_strict(raw: bytes | str):
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    return json.loads(text, object_pairs_hook=unique_keys, parse_constant=reject_nonfinite,
                      parse_float=finite_float, parse_int=finite_int)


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
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    kwargs = {"stdout": subprocess.PIPE, "env": env,
              "timeout": GIT_SUBPROCESS_TIMEOUT_SECONDS, "check": True}
    if stdin is None:
        kwargs["stdin"] = subprocess.DEVNULL
    else:
        kwargs["input"] = stdin
    return subprocess.run(["git", "--no-replace-objects", *args], **kwargs).stdout


def commit(ref: str) -> str:
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def check_version_entry(name, mode):
    if name == VERSIONS and mode != b"100644":
        raise ValueError("version catalog must be a regular 100644 blob")
    if name.startswith(VERSIONS + "/"):
        raise ValueError("version catalog cannot be a directory")


def check_version_history(rev, present):
    if not present:
        if git("rev-parse", "--is-shallow-repository").strip() != b"false":
            raise ValueError("full history required to establish version absence")
        if git("log", "-1", "--full-history", "--format=%H", rev, "--", VERSIONS).strip():
            raise ValueError("previously tracked version catalog missing")


@cache
def version_rules():
    # In CI this is a private directory containing only verified base scripts.
    if __file__ == "<stdin>":
        raise ValueError("trusted version rules not materialized")
    path = Path(__file__).with_name("version_catalog.py")
    regular(path)
    if not path.is_file():
        raise ValueError("version rules must be a file")
    return runpy.run_path(str(path))


def git_file_modes(rev: str, *paths: str) -> dict[str, str]:
    """Read Git tree blob modes without checkout or filters."""
    modes = {}
    for row in git("ls-tree", "-rz", rev, "--", *paths).split(b"\0"):
        if not row:
            continue
        info, name = row.split(b"\t", 1)
        mode, kind, _oid = info.split()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ValueError(f"non-regular Git entry: {name!r}")
        decoded = name.decode("utf-8")
        check_path(decoded)
        check_version_entry(decoded, mode)
        modes[decoded] = mode.decode("ascii")
    return modes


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
        decoded = name.decode("utf-8")
        check_version_entry(decoded, mode)
        entries[decoded] = oid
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


def _windows_reserved(part: str) -> bool:
    # Validate the Windows destination even when CI is running on Linux.
    # ntpath.isreserved arrived in 3.13. PurePath.is_reserved is gone in 3.15.
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    stem = part.partition(".")[0].rstrip(" ").upper()
    return bool(re.search(r'[<>:"/\\|?*\x00-\x1f]', part) or part.endswith((" ", "."))
                or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", stem))


def check_path(name: str):
    if not name or "\\" in name or ":" in name or any(
        part in ("", ".", "..") or _windows_reserved(part)
        for part in name.split("/")
    ):
        raise ValueError(f"unsafe path: {name!r}")


def catalog_image_path(url: str, *, evidence: bool) -> str:
    # The validator and the BASE guard run independently. Match the entire
    # original spelling before stripping the optional cache version.
    folder = r"evidence/(?!(?:tests|__tests__)/)[a-z0-9_-]+" if evidence else "cars"
    if not isinstance(url, str) or not re.fullmatch(
            r"/images/" + folder + r"/[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.webp(?:\?v=[0-9]+)?", url):
        raise ValueError("invalid catalog image URL")
    path = "public" + url.partition("?")[0]
    check_path(path)
    if not evidence and path.endswith("-illustration.webp"):
        raise ValueError("illustrations require separate approval")
    return path


def catalog_image_references(car: dict):
    cover = car.get("imageUrl")
    if cover is not None:
        yield catalog_image_path(cover, evidence=False), cover
    for image in car.get("evidenceImages", []):
        url = image.get("url")
        yield catalog_image_path(url, evidence=True), url


def regular(path: Path):
    mode = path.lstat()
    if (stat.S_ISLNK(mode.st_mode) or getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (stat.S_ISREG(mode.st_mode) and mode.st_nlink != 1)):
        raise ValueError(f"link/reparse point: {path}")
    if not (stat.S_ISREG(mode.st_mode) or stat.S_ISDIR(mode.st_mode)):
        raise ValueError(f"special file: {path}")


def local_files(root: Path) -> dict[str, bytes]:
    for name in ("src", "src/data", CATALOG, "public", "public/images"):
        regular(root / name)
    files = {CATALOG: (root / CATALOG).read_bytes()}
    for path in (root / "src/data").iterdir():
        if path.name.casefold() == "versions.json":
            regular(path)
            if path.name != "versions.json" or not path.is_file():
                raise ValueError("noncanonical version path")
            files[VERSIONS] = path.read_bytes()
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
    "C-IASI": ("www.ciasi.org.cn", r"/products/show-([1-9][0-9]*)\.html"),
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
    try:
        parsed = urlsplit(url)
    except ValueError:
        return invalid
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


# Standalone profile boundary. Keep in sync in guard and validator: CI reads
# the former from stdin, the workbench copies only the latter and blacklist.
PROFILE_KEYS = {
    "hardware.airbags." + k for k in
    ("curtainStandard", "curtainType", "center", "rearSide", "knee", "baseCount", "testedCount")
} | {"hardware.activeSafety." + k for k in ("aebStandard", "l2Standard", "blindSpotWarning")}
SAMPLE_KEYS = {"hardware.airbags.testedCount", "crashTests", "crashTests.domesticDiffNote"}
# Exact authority, restricted public paths only. No query, fragment, credentials or encoded path.
PROFILE_HOSTS = frozenset("""
www.miit.gov.cn www.samr.gov.cn www.catarc.ac.cn www.bydauto.com.cn www.lixiang.com
www.nio.com www.xiaopeng.com www.xiaomiev.com www.tesla.cn www.tesla.com www.volvocars.com
www.vw.com.cn www.faw-vw.com www.svw-volkswagen.com www.toyota.com.cn www.honda.com.cn
www.geely.com www.chery.cn www.changan.com.cn www.gwm.com.cn www.zeekrlife.com www.aito.auto
www.im-motors.com www.avatr.com www.leapmotor.com www.deepal.com.cn www.lynkco.com
""".split())


def _need(condition, reason):
    if not condition:
        raise ValueError(f"safetyProfile: {reason}")


def _closed(obj, required, optional=""):
    keys = set(required.split())
    _need(type(obj) is dict and keys <= obj.keys() <= keys.union(optional.split()),
          f"expected {required} (optional {optional})")


def _profile_id(key, prefix):
    _need(isinstance(key, str) and re.fullmatch(prefix + r"-[a-z0-9][a-z0-9_-]{0,47}", key)
          and key.split("-", 1)[1] not in ("prototype", "constructor", "tostring", "valueof"),
          f"invalid {prefix} id")


def _entities(obj, prefix):
    _need(type(obj) is dict and obj, f"empty or invalid {prefix} map")
    for key in obj:
        _profile_id(key, prefix)
    return obj.items()


def _refs(ids, pool):
    _need(type(ids) is list and ids and all(isinstance(k, str) and k in pool for k in ids)
          and len(set(ids)) == len(ids), "invalid or duplicate references")
    return ids


def _year(year):
    _need(year == "unknown" or (type(year) is int and 1000 <= year <= 9999), "invalid model year")


def _positive(value):
    _need(type(value) is int and 0 < value <= 9007199254740991, "invalid positive integer")


def _public_text(value, limit=120):
    _need(isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value
          and not re.search(r"[\x00-\x1f\x7f-\x9f<>\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff\\@]"
                            r"|://|(?:^/|\s/(?!\s)|(?:^|\s)\.\.?/)|(?:token|password|secret|workbench|preview|assetId)\b"
                            r"|(?:file|data|javascript):|(?:localhost|\.local|\.internal)\b"
                            r"|问卷|手机号|身份证|1[3-9][0-9]{9}", value, re.I)
          and not re.fullmatch(r"(?:详?见|参见|参考|查阅)?(?:用户|使用|车辆)?(?:手册|说明书|官网|附件|原文|配置表|报告)[。.]?",
                               re.sub(r"\s+", "", value)), "unsafe or vague public text")


def _review(review):
    _closed(review, "status", "checkedAt")
    if review["status"] == "pending":
        _closed(review, "status")
        return
    date = review.get("checkedAt")
    _need(review["status"] == "checked" and isinstance(date, str)
          and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date), "invalid review")
    datetime.strptime(date, "%Y-%m-%d")


def _subject(obj, versions, sale=False):
    _closed(obj, "versionId scope" + (" kind" if sale else ""))
    version = versions[obj["versionId"]]
    scope = obj["scope"]
    kind = scope["kind"]
    if kind in ("all", "unknown"):
        _closed(scope, "kind")
    else:
        _need(kind in ("entry", "mid_high", "specific", "package"), "unknown scope")
        _closed(scope, "kind trimIds" + (" packageId" if kind == "package" else ""))
        pool = version["trims"] if kind != "package" else version["packages"][scope["packageId"]]["trimIds"]
        _refs(scope["trimIds"], pool)
    return (obj["versionId"], kind, tuple(sorted(scope.get("trimIds", []))), scope.get("packageId"))


def _source(car, source, versions, tests, image_digest):
    _closed(source, "kind ref locator subject credit review")
    _review(source["review"])
    _need(source["credit"] in ("official", "agency", "anonymous"), "unknown credit")
    loc = source["locator"]
    _closed(loc, "", "page section excerpt region")
    _need(loc, "empty locator")
    for key, value in loc.items():
        if key == "page":
            _positive(value)
        else:
            _public_text(value, 160 if key == "excerpt" else 120)
    subject, ref, kind = source["subject"], source["ref"], source["kind"]
    if subject["kind"] == "sale":
        _subject(subject, versions, True)
    else:
        _closed(subject, "kind reportKey")
        _need(subject["kind"] == "sample" and subject["reportKey"] in tests, "invalid sample")
    if ref["type"] == "link":
        _closed(ref, "type linkType url")
        url = ref["url"]
        match = re.fullmatch(r"https://([a-z0-9.-]+)(/[A-Za-z0-9_./~-]*)?", url)
        _need(match and match[1] in PROFILE_HOSTS and len(url) <= 1024
              and not re.search(r"//|(?:^|/)\.{1,2}(?:/|$)|survey|questionnaire|preview|workbench|private|token|password|login",
                                match[2] or "", re.I), "unapproved public URL")
        _need(kind in ("manual", "spec", "notice") and subject["kind"] == "sale"
              and ref["linkType"] in ("official-spec", "other")
              and sum(link["url"] == url and link["type"] == ref["linkType"]
                      for link in car["referenceLinks"]) == 1, "invalid same-car publication")
        _need("section" in loc or "excerpt" in loc or ("page" in loc and url.lower().endswith(".pdf")),
              "missing web or PDF locator")
    elif ref["type"] == "image":
        _closed(ref, "type url sha256")
        url = ref["url"]
        _need(kind == "photo" and "region" in loc and re.fullmatch(r"[a-z0-9][a-z0-9_-]*", car["id"])
              and re.fullmatch(r"/images/evidence/" + re.escape(car["id"]) + r"/[a-z0-9_-]+\.webp", url)
              and sum(img["url"] == url for img in car.get("evidenceImages", [])) == 1
              and re.fullmatch("[0-9a-f]{64}", ref["sha256"]), "invalid same-car photo")
        if image_digest is not None:
            _need(image_digest(url) == ref["sha256"], "photo digest mismatch")
    else:
        _closed(ref, "type reportKey")
        _need(ref["type"] == "report" and kind == "crash" and subject["kind"] == "sample"
              and ref["reportKey"] == subject["reportKey"], "invalid official report reference")


def _result(field, result, scope):
    value = result["value"]
    expected = ("report" if field.startswith("crashTests") else "count" if field.endswith("Count")
                else "shape" if field.endswith("curtainType") else "availability")
    _need(result["kind"] == expected, "target/result mismatch")
    if expected == "count" and value == "known":
        _closed(result, "kind value count")
        _positive(result["count"])
    elif expected == "availability" and value == "partial":
        _closed(result, "kind value mode")
        _need(result["mode"] in ("high_trim", "option", "package") and "trimIds" in scope
              and (result["mode"] == "package") == (scope["kind"] == "package")
              and (result["mode"] != "high_trim" or scope["kind"] in ("mid_high", "specific")),
              "partial requires matching subset")
    else:
        _closed(result, "kind value")
        values = {"count": (), "availability": ("standard", "absent"),
                  "shape": ("full", "short"), "report": ("confirmed",)}
        _need(value == "unknown" or value in values[expected], "unsupported result")


def _source_bindings(sources, ids, dest, report):
    for sid in ids:
        subject = sources[sid]["subject"]
        if subject["kind"] == "sample":
            _need(subject["reportKey"] == report, "wrong sample source")
        else:
            _need(subject["versionId"] == dest["versionId"], "wrong version source")
            scope, requested = subject["scope"], dest["scope"]
            if scope["kind"] == "all":
                continue
            _need(scope["kind"] == requested["kind"] and scope.get("packageId") == requested.get("packageId")
                  and set(requested.get("trimIds", [])) <= set(scope.get("trimIds", [])), "insufficient scope")


def _profile_structure(car, image_digest):
    p = car["safetyProfile"]
    _closed(p, "schemaVersion seriesId currentVersionId versions sources claims", "reports")
    _need(type(p["schemaVersion"]) is int and p["schemaVersion"] == 1, "unsupported schema")
    _profile_id(p["seriesId"], "series")
    versions, sources = p["versions"], p["sources"]
    for _, v in _entities(versions, "v"):
        _closed(v, "market modelYear generationId revisionId trims basisSourceIds", "packages")
        _need(v["market"] == "CN", "unsupported market")
        _year(v["modelYear"])
        for attr, prefix in (("generationId", "g"), ("revisionId", "rev")):
            if v[attr] != "unknown":
                _profile_id(v[attr], prefix)
        for _, name in _entities(v["trims"], "t"):
            _public_text(name)
        if "packages" in v:
            for _, package in _entities(v["packages"], "pkg"):
                _closed(package, "name trimIds")
                _public_text(package["name"])
                _refs(package["trimIds"], v["trims"])
        _refs(v["basisSourceIds"], sources)
    _need(p["currentVersionId"] in versions, "missing current version")
    tests = {}
    for test in car["crashTests"]:
        key = report_key(test)
        _need(":url:" not in key and not key.endswith(":missing-url") and key not in tests, "bad report identity")
        tests[key] = test
    for _, source in _entities(sources, "s"):
        _source(car, source, versions, tests, image_digest)
    for vid, v in versions.items():
        for sid in v["basisSourceIds"]:
            source = sources[sid]
            _need(source["ref"]["type"] == "link" and source["subject"]["versionId"] == vid,
                  "missing independent version basis")
    samples = {}
    if "reports" in p:
        for _, link in _entities(p["reports"], "r"):
            _closed(link, "reportKey testMarket sampleModelYear sampleTrim comparedTo relation comparedFields sourceIds")
            key = link["reportKey"]
            _need(key in tests and key not in samples and link["testMarket"] in ("CN", "EU", "US", "unknown"),
                  "invalid or duplicate sample")
            samples[key] = link
            _year(link["sampleModelYear"])
            _public_text(link["sampleTrim"])
            _subject(link["comparedTo"], versions)
            _refs(link["sourceIds"], sources)
            _source_bindings(sources, link["sourceIds"], link["comparedTo"], key)
            _need(any(sources[k]["kind"] == "crash" for k in link["sourceIds"]), "missing original sample")
            _need(link["relation"] in ("unknown", "different", "matched_fields"), "invalid relation")
            if link["comparedFields"] != [] or link["relation"] == "matched_fields":
                _refs(link["comparedFields"], PROFILE_KEYS)
    seen = set()
    for _, claim in _entities(p["claims"], "c"):
        _closed(claim, "target appliesTo result sourceIds review")
        target = claim["target"]
        field = target["fieldKey"]
        _need(field in PROFILE_KEYS | SAMPLE_KEYS, "invalid target")
        _closed(target, "fieldKey reportKey" if field in SAMPLE_KEYS else "fieldKey")
        scope = _subject(claim["appliesTo"], versions)
        if field in SAMPLE_KEYS:
            sample = samples[target["reportKey"]]
            _need(scope == _subject(sample["comparedTo"], versions), "wrong sample scope")
            if field == "crashTests.domesticDiffNote":
                _need(tests[target["reportKey"]].get("domesticDiffNote", "").strip(), "missing difference note")
        identity = (scope, field, target.get("reportKey"))
        _need(identity not in seen, "duplicate canonical target")
        seen.add(identity)
        _refs(claim["sourceIds"], sources)
        _source_bindings(sources, claim["sourceIds"], claim["appliesTo"], target.get("reportKey"))
        _review(claim["review"])
        _result(field, claim["result"], claim["appliesTo"]["scope"])
    return samples


def _check_optional_date(obj, key):
    if key not in obj:
        return
    value = obj[key]
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError(f"{key} must be YYYY-MM-DD")
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"{key} must be YYYY-MM-DD") from exc


def check_containers(car):
    """Guard structural invariants independently of the candidate's validator."""
    require_types(car, price=dict, hardware=dict, groupAdvice=dict, imageUrl=(str, type(None)))
    for key in ("brand", "model", "code"):
        if not isinstance(car.get(key), str) or not car[key].strip():
            raise ValueError(f"{key} must be a non-empty string")
    if "silhouette" in car:
        require_types(car, silhouette=str)
        if car["silhouette"] not in {"sedan", "fastback", "shooting-brake", "hatchback", "suv", "mpv"}:
            raise ValueError("invalid silhouette")
    if "dataSourceNote" in car:
        require_types(car, dataSourceNote=str)
    _check_optional_date(car, "syncedAt")
    array(car, "safetyTags", str)
    if any(not item.strip() for item in array(car, "keywords", str)):
        raise ValueError("keywords must contain non-empty strings")
    for link in array(car, "referenceLinks"):
        require_types(link, label=str)
        if not link["label"].strip():
            raise ValueError("empty reference link label")
    for image in array(car, "evidenceImages", optional=True):
        if "source" in image:
            require_types(image, source=str)
    invalid_quotes = [f"price.quotes[{i}].{key}"
                      for i, item in enumerate(array(car["price"], "quotes", optional=True))
                      for key in ("date", "source", "priceText", "conditions")
                      if not isinstance(item.get(key), str) or not item[key].strip()]
    if invalid_quotes:
        raise ValueError("expected non-empty strings: " + ", ".join(invalid_quotes))
    for contributor in array(car, "contributors", optional=True):
        require_types(contributor, name=str)
        _check_optional_date(contributor, "date")
        if not contributor["name"].strip():
            raise ValueError("empty contributor name")
        items = array(contributor, "items", str)
        if not items or any(not item.strip() for item in items):
            raise ValueError("empty contributor items")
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
        for key in ("protocolVersion", "testedTrim"):
            if not test[key].strip():
                raise ValueError(f"{key} must be a non-empty string")
        for key in ("trimWarning", "domesticDiffNote"):
            if test.get(key) is not None:
                require_types(test, **{key: str})
        if test["agency"] not in REPORT_PATHS:
            raise ValueError("unknown report agency")
        if "reportUrl" in test:
            require_types(test, reportUrl=(str, type(None)))
        required = {"C-IASI": "summary", "IIHS": "iihsSummary"}.get(test["agency"], "ncapScores")
        for key in ("summary", "iihsSummary", "ncapScores", "details"):
            if key == required or key in test:
                require_types(test, **{key: dict})
        if "details" in test and test["details"].get("additionalNotes") is not None:
            require_types(test["details"], additionalNotes=str)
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

    if "safetyProfile" in car:
        try:
            _profile_structure(car, None)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            raise ValueError("PROFILE_PROTECTED_CHANGE: invalid safetyProfile or references") from exc


def snapshot(files: dict[str, bytes], rev: str | None) -> dict:
    raw = files[CATALOG]
    data = loads_strict(raw)
    cars, reports, verified, links, images = {}, {}, {}, {}, {}
    counts = Counter()
    for path, content in files.items():
        if path.startswith(IMAGES):
            check_path(path)
            images[path] = {"sha256": digest(content), "size": len(content), "references": []}
    if not isinstance(data, dict):
        raise ValueError("catalog must be an object")
    for key in ("version", "disclaimer"):
        if key in data:
            require_types(data, **{key: str})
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
        for path, url in catalog_image_references(car):
            if path in images:
                images[path]["references"].append([cid, url])
    version_info = {}
    if VERSIONS in files:
        rules = version_rules()
        catalog = rules["read_catalog"](files[VERSIONS], cars, rules["SOURCE_HOSTS"])
        version_info = {"versions": {"rawSha256": digest(files[VERSIONS]),
                                     "jsonSha256": digest(encoded(catalog)), "catalog": catalog}}
    return {**version_info, "format": 1, "commit": rev, "rawSha256": digest(raw), "jsonSha256": digest(encoded(data)),
            "metadata": {k: v for k, v in data.items() if k != "cars"},
            "order": list(cars), "cars": cars, "verified": verified, "links": links,
            "reports": reports, "agencyCounts": dict(counts), "images": images}


def read_snapshot(ref: str):
    if ref == "WORKTREE":
        return snapshot(local_files(Path.cwd()), None)
    rev = commit(ref)
    files = git_files(rev, *DATA_PATHS)
    check_version_history(rev, VERSIONS in files)
    return snapshot(files, rev)


def summary(s):
    versions = s.get("versions")
    extra = {} if not versions else {"versions": {"rawSha256": versions["rawSha256"],
            "jsonSha256": versions["jsonSha256"], "revision": versions["catalog"]["revision"],
            "count": len(versions["catalog"]["mappings"])}}
    return {**extra, "commit": s["commit"], "version": s["metadata"]["version"],
            "cars": len(s["cars"]), "verified": len(s["verified"]),
            "reports": sum(s["agencyCounts"].values()), "agencyCounts": s["agencyCounts"],
            "links": sum(map(len, s["links"].values())), "images": len(s["images"]),
            "rawSha256": s["rawSha256"], "jsonSha256": s["jsonSha256"]}


ABSENT = object()
SAFETY = {"safetyProfile", "hardware", "safetyTags", "crashTests", "groupAdvice"}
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


def _json_values_equal(before, after) -> bool:
    """Compare JSON values semantically: finite non-bool int/float with equal numeric value are equal
    (e.g. 75.0 == 75, -0.0 == 0), while bool/int, number/str, number/None, and non-finite remain distinct."""
    if before is ABSENT or after is ABSENT:
        return before is after
    if isinstance(before, bool) or isinstance(after, bool):
        return type(before) is type(after) and before is after
    if isinstance(before, (int, float)) and isinstance(after, (int, float)):
        try:
            return math.isfinite(before) and math.isfinite(after) and before == after
        except OverflowError:
            # Callers may pass Python integers beyond the JSON reader's finite range.
            return False
    if type(before) is not type(after):
        return False
    if isinstance(before, list):
        return len(before) == len(after) and all(_json_values_equal(x, y) for x, y in zip(before, after))
    if isinstance(before, dict):
        return before.keys() == after.keys() and all(_json_values_equal(before[k], after[k]) for k in before)
    return before == after


def _reconstructed_catalog_sha256(snap: dict) -> str:
    data = {**snap["metadata"], "cars": [snap["cars"][cid]["record"] for cid in snap["order"]]}
    return digest(encoded(data))


def _is_numeric_formatting_only(old: dict, new: dict) -> bool:
    """True only when both snapshots' jsonSha256 genuinely match their records and the sole
    JSON difference is semantically equal finite numeric representation (e.g. 75.0 vs 75)."""
    if old["order"] != new["order"]:
        return False
    if not _json_values_equal(old["metadata"], new["metadata"]):
        return False
    if not all(_json_values_equal(old["cars"][cid]["record"], new["cars"][cid]["record"]) for cid in old["order"]):
        return False
    return (
        _reconstructed_catalog_sha256(old) == old["jsonSha256"]
        and _reconstructed_catalog_sha256(new) == new["jsonSha256"]
    )


def fields(before, after, path=""):
    """Compare JSON types as well as values (Python otherwise equates False and 0)."""
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            yield from fields(before.get(key, ABSENT), after.get(key, ABSENT),
                              f"{path}.{key}" if path else key)
    elif before is ABSENT or after is ABSENT or not _json_values_equal(before, after):
        yield path, before, after


def preferred_reports(records):
    """Mirror carFilters.ts and CompareModal.tsx. Ties retain array order."""
    priority = {"C-IASI": 1, "C-NCAP": 2, "IIHS": 3, "Euro-NCAP": 4}
    primary = min(records, key=lambda key: (priority[records[key]["agency"]], -records[key]["testYear"]))
    comparison = next((key for key in records if records[key]["agency"] == "C-IASI"), primary)
    return {"primary": primary, "comparison": comparison}


def _profile_dependencies(car, profile, images):
    """Compare by stable identity, including referenced bytes even if car JSON is identical."""
    result = {"hardware": car["hardware"], "safetyTags": car["safetyTags"]}
    reports = {r["reportKey"] for r in profile.get("reports", {}).values()}
    for sid, source in profile["sources"].items():
        ref = source["ref"]
        if ref["type"] == "report":
            reports.add(ref["reportKey"])
            continue
        photo = ref["type"] == "image"
        collection = "evidenceImages" if photo else "referenceLinks"
        result[sid] = [row for row in car.get(collection, []) if row["url"] == ref["url"]]
        if photo:
            result[sid + ".digest"] = images.get("public" + ref["url"], {}).get("sha256")
        if source["subject"]["kind"] == "sample":
            reports.add(source["subject"]["reportKey"])
    result["reports"] = {report_key(t): t for t in car["crashTests"] if report_key(t) in reports}
    return result


def _profile_changes(before, after, cleared, cid):
    """Only permit appending pending locators. Aggregate losses by meaning, not car-local IDs."""
    protected = False
    if before:
        for key in ("currentVersionId", "schemaVersion", "seriesId"):
            if before[key] != after.get(key):
                protected = True
    for collection in ("versions", "sources", "reports", "claims"):
        previous, current = before.get(collection, {}), after.get(collection, {})
        for key, entity in previous.items():
            replacement = current.get(key)
            if _json_values_equal(entity, replacement):
                continue
            protected = True
            group = "safetyProfile." + collection
            if collection == "claims":
                group += "." + entity["target"]["fieldKey"]
                if replacement and replacement["target"] != entity["target"]:
                    replacement = None
            if replacement is None:
                cleared.setdefault((group, "removed"), set()).add(cid)
            for path, old, new in fields(entity, replacement or {}):
                kind = clear_kind(new)
                if old is not ABSENT and new in ("unknown", "pending") and old != new:
                    kind = new
                if kind:
                    # Per-version trim/package keys are local to each car too.
                    path = re.sub(r"^(trims|packages)\.[^.]+", r"\1.*", path)
                    cleared.setdefault((group + "." + path, kind), set()).add(cid)
        for key in current.keys() - previous.keys():
            entity = current[key]
            if collection in ("claims", "sources") and entity["review"]["status"] != "pending":
                protected = True
            if collection == "claims" and entity["result"]["value"] != "unknown":
                protected = True
            if collection == "reports" and entity["relation"] != "unknown":
                protected = True
    return protected


def _protect_profiles(old, new, note, touched, cleared):
    for cid in sorted(old["cars"].keys() | new["cars"].keys()):
        left = old["cars"].get(cid, {}).get("record", {})
        right = new["cars"].get(cid, {}).get("record", {})
        before, after = left.get("safetyProfile", {}), right.get("safetyProfile", {})
        if not (before or after):
            continue
        protected = _profile_changes(before, after, cleared, cid)
        if not _json_values_equal(before, after):
            touched.add(cid)
            if left.get("verificationStatus") != "unverified" or right.get("verificationStatus") != "unverified":
                protected = True
        if before and right:
            previous = _profile_dependencies(left, before, old["images"])
            current = _profile_dependencies(right, before, new["images"])
            if not _json_values_equal(previous, current):
                protected = True
        for source in after.get("sources", {}).values():
            ref = source["ref"]
            if ref["type"] == "image" and new["images"].get("public" + ref["url"], {}).get("sha256") != ref["sha256"]:
                protected = True
        if protected:
            touched.add(cid)
            note("PROFILE_PROTECTED_CHANGE", cid, "safetyProfile", block=True)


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
    previous, proposed = old.get("versions"), new.get("versions")
    if previous != proposed:
        code = "VERSION_REMOVAL"
        if proposed:
            try:
                version_rules()["check_transition"](
                    previous["catalog"] if previous else {"revision": 0, "mappings": []},
                    proposed["catalog"])
                code = "VERSION_RELEASE_PENDING"
            except ValueError:
                code = "VERSION_INVALID_CHANGE"
        note(code, VERSIONS, before=summary(old).get("versions"), after=summary(new).get("versions"), block=True)
    if previous:
        for cid in sorted({r["carId"] for r in previous["catalog"]["mappings"]}):
            if cid not in b or any(not _json_values_equal(a[cid]["record"].get(k, ABSENT),
                                                          b[cid]["record"].get(k, ABSENT)) for k in IDENTITY):
                note("VERSION_BINDING_CHANGED", cid, block=True)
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
    _protect_profiles(old, new, note, touched, cleared)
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

    numeric_formatting_only = False
    if not changes and old["jsonSha256"] != new["jsonSha256"]:
        if _is_numeric_formatting_only(old, new):
            numeric_formatting_only = True
        else:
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
    if (
        not changes
        and (old["jsonSha256"] == new["jsonSha256"] or numeric_formatting_only)
        and old["rawSha256"] != new["rawSha256"]
    ):
        note("FORMATTING", CATALOG, "rawSha256", old["rawSha256"], new["rawSha256"])
    return changes


def classify_blocking_changes(changes: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split blocking changes into (hard_redlines, manual_reviews). Unknown codes fail closed as hard redlines."""
    hard_redlines: list[dict] = []
    manual_reviews: list[dict] = []
    for row in changes:
        if not row.get("block"):
            continue
        code = row.get("code", "")
        if code in MANUAL_REVIEW_CODES and code not in HARD_REDLINE_CODES:
            manual_reviews.append(row)
        else:
            hard_redlines.append(row)
    return hard_redlines, manual_reviews


def _brief_value_clipped(row: dict, key: str, limit: int = 160) -> tuple[str, bool]:
    if key not in row:
        return "<missing>", False
    value = encoded(row[key]).decode()
    if len(value) <= limit:
        return value, False
    return value[: limit - 3] + "...", True


def _brief_value(row: dict, key: str, limit: int = 160) -> str:
    return _brief_value_clipped(row, key, limit)[0]


def _md_cell_clipped(text: str, limit: int = 120, *, pre_clipped: bool = False) -> tuple[str, bool]:
    compact = text.replace("\r\n", " ").replace("\n", " ").replace("|", "\\|")
    clipped = pre_clipped
    if len(compact) > limit:
        compact = compact[: limit - 3] + "..."
        clipped = True
    return "`" + compact.replace("`", "'") + "`", clipped


def _md_cell(text: str, limit: int = 120) -> str:
    return _md_cell_clipped(text, limit)[0]


def render_markdown_summary(
    old: dict,
    new: dict,
    changes: list[dict],
    *,
    result: str,
    allow_manual_review: bool = False,
) -> str:
    """Build a human-readable Markdown summary suitable for GitHub Actions Job Summary."""
    hard_redlines, manual_reviews = classify_blocking_changes(changes)
    infos = [row for row in changes if not row.get("block")]
    badges = {
        "PASS": "✅ PASS（无高风险变更）",
        "PASS_MANUAL_REVIEW": "🟡 PASS_MANUAL_REVIEW（人工复核项已确认放行）",
        "BLOCKED_REVIEW_REQUIRED": "⛔ BLOCKED_REVIEW_REQUIRED（需站长核对后放行）",
        "BLOCKED_HARD_REDLINE": "🔴 BLOCKED_HARD_REDLINE（命中硬红线，禁止标签放行）",
    }
    base_sum, cand_sum = summary(old), summary(new)
    lines = [
        "### SafeCar Atlas 目录变更护栏摘要",
        "",
        f"- **结论**：{badges.get(result, result)}",
        f"- **目录概览**：车型 `{base_sum['cars']} -> {cand_sum['cars']}` · "
        f"已核验 `{base_sum['verified']} -> {cand_sum['verified']}` · "
        f"报告 `{base_sum['reports']} -> {cand_sum['reports']}` · "
        f"图片 `{base_sum['images']} -> {cand_sum['images']}`",
        f"- **差异统计**：硬红线 `{len(hard_redlines)}` 项 · 人工复核 `{len(manual_reviews)}` 项 · "
        f"常规变更 `{len(infos)}` 项（`allow_manual_review={str(allow_manual_review).lower()}`）",
    ]
    if result == "BLOCKED_REVIEW_REQUIRED":
        lines.append(
            f"- **下一步**：请站长逐项核对下表前后差异；确认无误后，由管理员/维护者账号为本 PR 的最新提交添加标签 "
            f"`{HIGH_RISK_REVIEW_LABEL}`。须先解决所有 `changes_requested`。新提交需复核后移除并重新打标。"
        )
    elif result == "BLOCKED_HARD_REDLINE":
        lines.append(
            "- **下一步**：已命中硬红线（如删车、删报告、异常链接、批量清空或批量安全变更），"
            "无法通过 PR 标签放行；请排查误操作或回退异常改动。"
        )
    if changes:
        lines.extend([
            "",
            "| 级别 | 代码 | 目标 | 字段路径 | 变更前 | 变更后 |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        hard_ids = {id(row) for row in hard_redlines}
        manual_ids = {id(row) for row in manual_reviews}
        ordered = [*hard_redlines, *manual_reviews, *infos]
        max_rows = 80
        shown = ordered[:max_rows]
        omitted = ordered[max_rows:]
        truncated_cells = 0
        for row in shown:
            if id(row) in hard_ids:
                level = "🔴 硬红线"
            elif id(row) in manual_ids:
                level = "🟡 人工复核"
            else:
                level = "ℹ️ 常规"
            target_cell, target_cut = _md_cell_clipped(str(row["target"]), 60)
            path_cell, path_cut = _md_cell_clipped(str(row.get("path") or "-"), 60)
            before_raw, before_raw_cut = _brief_value_clipped(row, "before", 120)
            before_cell, before_cut = _md_cell_clipped(before_raw, 120, pre_clipped=before_raw_cut)
            after_raw, after_raw_cut = _brief_value_clipped(row, "after", 120)
            after_cell, after_cut = _md_cell_clipped(after_raw, 120, pre_clipped=after_raw_cut)
            truncated_cells += int(target_cut) + int(path_cut) + int(before_cut) + int(after_cut)
            lines.append(
                f"| {level} | `{row['code']}` | {target_cell} | {path_cell} | {before_cell} | {after_cell} |"
            )
        if omitted:
            omitted_hard = sum(1 for row in omitted if id(row) in hard_ids)
            omitted_manual = sum(1 for row in omitted if id(row) in manual_ids)
            omitted_info = len(omitted) - omitted_hard - omitted_manual
            parts = []
            if omitted_hard:
                parts.append(f"硬红线 `{omitted_hard}` 项")
            if omitted_manual:
                parts.append(f"人工复核 `{omitted_manual}` 项")
            if omitted_info:
                parts.append(f"常规变更 `{omitted_info}` 项")
            breakdown = "、".join(parts)
            lines.append("")
            if omitted_hard or omitted_manual:
                lines.append(
                    f"> ⚠️ 另有 {len(omitted)} 条差异未在摘要表展开（含 {breakdown}）。"
                    "放行前请务必在本地运行 `py -3 -B -X utf8 scripts/catalog_guard.py compare origin/main --json` "
                    "或查看本步骤完整日志逐项核对。"
                )
            else:
                lines.append(
                    f"> 另有 {omitted_info} 条常规变更未在摘要表展开，如需查看全量详情请在本地运行 "
                    "`py -3 -B -X utf8 scripts/catalog_guard.py compare origin/main --json`。"
                )
        if truncated_cells:
            lines.append("")
            lines.append(
                f"> ℹ️ 上表中有 {truncated_cells} 处长字段值已按摘要长度截断（以 `...` 结尾）；"
                "核对完整原文请在本地运行 `py -3 -B -X utf8 scripts/catalog_guard.py compare origin/main --json` "
                "或在 PR `Files changed` 查看完整差异。"
            )
    lines.append("")
    return "\n".join(lines)


def display(
    old: dict,
    new: dict,
    changes: list[dict],
    full: bool,
    *,
    allow_manual_review: bool = False,
    summary_file: Path | None = None,
) -> int:
    hard_redlines, manual_reviews = classify_blocking_changes(changes)
    if hard_redlines:
        result = "BLOCKED_HARD_REDLINE"
        exit_code = 1
    elif manual_reviews and allow_manual_review:
        result = "PASS_MANUAL_REVIEW"
        exit_code = 0
    elif manual_reviews:
        result = "BLOCKED_REVIEW_REQUIRED"
        exit_code = 1
    else:
        result = "PASS"
        exit_code = 0

    if summary_file is not None:
        md = render_markdown_summary(old, new, changes, result=result, allow_manual_review=allow_manual_review)
        with summary_file.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(md)

    if full:
        payload = {
            "base": summary(old),
            "candidate": summary(new),
            "result": result,
            "hardRedlineCodes": sorted({row["code"] for row in hard_redlines}),
            "manualReviewCodes": sorted({row["code"] for row in manual_reviews}),
            "manualReviewAllowed": bool(allow_manual_review),
            "changes": changes,
        }
        print(encoded(payload).decode())
    else:
        print("base", summary(old))
        print("candidate", summary(new))
        print(result, dict(Counter(row["code"] for row in changes)))
        hard_set = {id(row) for row in hard_redlines}
        for row in changes:
            tag = "REDLINE" if id(row) in hard_set else ("REVIEW" if row["block"] else "INFO")
            # JSON-escape untrusted fields for log output; never emit CI commands from the data.
            print(tag, row["code"],
                  encoded([row["target"], row["path"]]).decode(),
                  _brief_value(row, "before"), "->", _brief_value(row, "after"))
    return exit_code


def _parse_utc_timestamp(value: object, field_name: str) -> datetime:
    if not isinstance(value, str) or not UTC_TS_RE.fullmatch(value):
        raise ValueError(f"invalid UTC timestamp for {field_name}")
    dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if dt.strftime("%Y-%m-%dT%H:%M:%SZ") != value:
        raise ValueError(f"non-canonical timestamp for {field_name}")
    return dt


def _expand_dict_leaves(obj: dict, path: tuple[str, ...], side: str):
    for key in sorted(obj.keys()):
        child_path = (*path, key)
        val = obj[key]
        if side == "before":
            yield child_path, val, ABSENT
        else:
            yield child_path, ABSENT, val
        if isinstance(val, dict):
            yield from _expand_dict_leaves(val, child_path, side)


def _walk_struct_diff(before, after, path: tuple[str, ...] = ()):
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            yield from _walk_struct_diff(before.get(key, ABSENT), after.get(key, ABSENT), (*path, key))
        return
    if before is ABSENT or after is ABSENT or not _json_values_equal(before, after):
        yield path, before, after
        if isinstance(before, dict):
            yield from _expand_dict_leaves(before, path, "before")
        elif isinstance(after, dict):
            yield from _expand_dict_leaves(after, path, "after")


def structural_business_diffs(old: dict, new: dict, old_modes: dict[str, str],
                              new_modes: dict[str, str]) -> list[dict]:
    """Independent full structural diff covering metadata, order, cars, nested fields, lists, and images."""
    diffs: list[dict] = []

    def add(kind: str, target: str, path: tuple[str, ...], before=ABSENT, after=ABSENT):
        item = {"kind": kind, "target": target, "path": list(path)}
        if before is not ABSENT:
            item["before"] = before
        if after is not ABSENT:
            item["after"] = after
        diffs.append(item)

    for path, before, after in _walk_struct_diff(old["metadata"], new["metadata"]):
        add("metadata", "catalog", path, before, after)

    old_cars, new_cars = old["cars"], new["cars"]
    if [cid for cid in old["order"] if cid in new_cars] != [cid for cid in new["order"] if cid in old_cars]:
        add("order", "cars", (), old["order"], new["order"])

    for cid in sorted(old_cars.keys() - new_cars.keys()):
        add("car_removed", cid, (), before=old_cars[cid]["record"])
    for cid in sorted(new_cars.keys() - old_cars.keys()):
        add("car_added", cid, (), after=new_cars[cid]["record"])

    for cid in sorted(old_cars.keys() & new_cars.keys()):
        if old_cars[cid]["sha256"] == new_cars[cid]["sha256"]:
            continue
        for path, before, after in _walk_struct_diff(old_cars[cid]["record"], new_cars[cid]["record"]):
            add("car_field", cid, path, before, after)

    for img_path in sorted(old["images"].keys() | new["images"].keys()):
        o_img, n_img = old["images"].get(img_path), new["images"].get(img_path)
        o_entry = (None if o_img is None else {
            "sha256": o_img["sha256"], "size": o_img["size"], "mode": old_modes.get(img_path),
        })
        n_entry = (None if n_img is None else {
            "sha256": n_img["sha256"], "size": n_img["size"], "mode": new_modes.get(img_path),
        })
        if o_entry != n_entry:
            add("image", img_path, (img_path,),
                before=ABSENT if o_entry is None else o_entry,
                after=ABSENT if n_entry is None else n_entry)

    diffs.sort(key=lambda item: (item["kind"], item["target"], tuple(item["path"]), encoded(item)))
    return diffs


def canonical_changes(changes: list[dict]) -> list[dict]:
    return sorted(changes, key=lambda row: (row["code"], row["target"], row["path"], encoded(row)))


def blocking_items_summary(blocking_changes: list[dict]) -> list[dict]:
    items = [
        {"code": row["code"], "target": row["target"], "path": row["path"], "itemDigest": digest(encoded(row))}
        for row in blocking_changes
    ]
    items.sort(key=lambda it: (it["code"], it["target"], it["path"], it["itemDigest"]))
    return items


def images_manifest(snap: dict, modes: dict[str, str], required_mode: str) -> list[list]:
    rows = []
    for path in sorted(snap["images"].keys()):
        mode = modes.get(path)
        if mode != required_mode:
            raise ValueError(f"invalid Git mode for {path}: {mode!r}")
        entry = snap["images"][path]
        rows.append([path, mode, entry["sha256"], entry["size"]])
    return rows


def collect_affected_cars(old: dict, new: dict, all_changes: list[dict], struct_diffs: list[dict]) -> list[str]:
    known_cars = old["cars"].keys() | new["cars"].keys()
    affected = set()
    for sdiff in struct_diffs:
        if sdiff["kind"] in ("car_field", "car_added", "car_removed"):
            affected.add(sdiff["target"])
    for row in all_changes:
        if row["target"] in known_cars:
            affected.add(row["target"])
    return sorted(affected)


def check_output_location(target: Path, repo_root: Path) -> Path:
    """Keep new files and candidate directories out of every Git worktree."""
    if not target.is_absolute() or ".." in target.parts or target.drive.startswith("\\\\"):
        raise ValueError("output path must be an absolute local path without '..'")
    check_path("/".join(target.parts[1:]))
    if target.name.casefold() == ".git":
        raise ValueError("output cannot be a Git worktree marker")
    for item in (*reversed(target.parents), target):
        try:
            regular(item)
        except FileNotFoundError:
            if item == target:
                break
            raise
        if item.samefile(repo_root):
            raise ValueError("output path must be outside the repository")
        if item == target and item.is_file():
            break
        try:
            (item / ".git").lstat()
        except FileNotFoundError:
            continue
        raise ValueError("output path must be outside Git worktrees")
    resolved = target.resolve()
    if resolved.is_relative_to(repo_root) or repo_root.is_relative_to(resolved):
        raise ValueError("output path overlaps repository")
    return resolved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot")
    snap.add_argument("ref", help="Git ref or WORKTREE")
    snap.add_argument("--full", action="store_true", help="print full manifest to stdout")
    verify = sub.add_parser("verify")
    verify.add_argument("ref", nargs="?", default="HEAD")
    diff = sub.add_parser("compare")
    diff.add_argument("ref", help="trusted previous Git revision")
    diff.add_argument("candidate", nargs="?", default="WORKTREE")
    diff.add_argument("--json", action="store_true", help="full machine-readable report")
    diff.add_argument(
        "--allow-manual-review",
        action="store_true",
        help="allow maintainer-reviewed high-risk items (never overrides hard redlines)",
    )
    diff.add_argument(
        "--summary-file",
        type=Path,
        help="optional path to append a Markdown before/after diff summary (e.g. GITHUB_STEP_SUMMARY)",
    )

    args = parser.parse_args()
    if args.command != "snapshot" and args.ref == "WORKTREE":
        parser.error("a trusted Git revision is required")
    s = read_snapshot(args.ref)
    if args.command == "compare":
        current = read_snapshot(args.candidate)
        changes = compare(s, current)
        return display(
            s,
            current,
            changes,
            args.json,
            allow_manual_review=args.allow_manual_review,
            summary_file=args.summary_file,
        )
    if args.command == "snapshot":
        print(encoded(s if args.full else summary(s)).decode())
        return 0
    current = read_snapshot("WORKTREE")
    print(encoded(summary(current)).decode())
    return int(s["jsonSha256"] != current["jsonSha256"] or s["images"] != current["images"]
               or s.get("versions") != current.get("versions"))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.TimeoutExpired:
        sys.exit("BLOCKED: GIT_TIMEOUT")
    except (ValueError, TypeError, RecursionError, OverflowError) as exc:
        if str(exc).startswith("PROFILE_PROTECTED_CHANGE:"):
            sys.exit("BLOCKED: PROFILE_PROTECTED_CHANGE")
        sys.exit(f"BLOCKED: {exc}")
    except (OSError, KeyError, subprocess.CalledProcessError):
        sys.exit("BLOCKED: INTEGRITY_CHECK_FAILED")
