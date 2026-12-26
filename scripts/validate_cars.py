# /// script
# requires-python = ">=3.10"
# ///

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import math
import ntpath
import re
import stat
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
BLACKLIST_JSON = ROOT / "scripts" / "discontinued_blacklist.json"
PUBLIC_DIR = ROOT / "public"
EVIDENCE_DIR = PUBLIC_DIR / "images" / "evidence"

VALID_ENERGY = {"ice", "hybrid", "ev"}
VALID_BODY = {"sedan", "suv", "mpv"}
VALID_SILHOUETTES = {"sedan", "fastback", "shooting-brake", "hatchback", "suv", "mpv"}
VALID_DATA_SOURCE = {"official-tested", "trim-inferred", "community-untested"}
VALID_VERIFICATION_STATUS = {"community-verified", "unverified"}
VALID_VERIFICATION_SOURCE = {"community-submission", "maintainer-verified", "script-sync"}
# Keep historical values intact. A reviewed car may have no recommendation grade.
VALID_CONSENSUS = {"benchmark", "reliable", "caution-low-trim", "warning", "unrated", "pending-review"}
VALID_SAFETY_TAGS = {
    "ciasi-core-all-g",
    "ciasi-all-g-plus",
    "safety-parity",
    "rear-pretensioner",
    "high-strength-steel-80",
    "standard-curtain-airbag",
    "standard-center-airbag",
    "standard-aeb",
}
GENERAL_PRETENSIONER = "预紧限力式（机构未细分）"
VALID_SEATBELT_TYPES = {
    "火药双预紧限力",
    "电机预紧限力",
    "火药预紧限力",
    GENERAL_PRETENSIONER,
    "仅限力式",
    "普通锁止式",
    "待核实",
}
VALID_DLT = {"yes", "no", "unknown"}
VALID_CURTAIN_TYPES = {"full", "short", "high-trim-only", "none", "unknown"}
VALID_GRADES = {"G+", "G", "A", "M", "P", "N/A"}
VALID_AGENCIES = {"C-IASI", "C-NCAP", "IIHS", "Euro-NCAP"}
VALID_IIHS_AWARDS = {"TSP+", "TSP", "None"}
VALID_CIASI_DETAIL_KEYS = {
    "driverSmallOverlap25",
    "passengerSmallOverlap25",
    "sideImpact",
    "roofStrength",
    "whiplashSeats",
    "aebCarToCar",
    "aebVulnerableRoadUsers",
}
VALID_REF_TYPES = {"ciasi", "cncap", "iihs", "euroncap", "teardown", "official-spec", "other"}
VALID_EVIDENCE_CATEGORIES = {"airbag", "seatbelt", "body-structure", "spec-sheet", "other"}

DEMO_PLACEHOLDER_CONTRIBUTORS = {
    "@理想L6车主-老陈",
    "@被动安全参数校对组",
    "@大庆产线质量君",
    "@沃尔沃车友会-M",
    "@杭州奶爸老林",
    "@底盘参数校对-K",
    "@银河车友核对员-阿哲",
    "@SU7车主群校对组",
    "@TNGA结构研究组",
}


def _is_num(val: object) -> bool:
    if type(val) not in (int, float):
        return False
    try:
        return math.isfinite(val)
    except OverflowError:
        return False


def _is_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _reject_nonfinite(token: str):
    raise ValueError(f"non-finite JSON constant: {token}")


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        _reject_nonfinite(token)
    return value


def _finite_int(token: str) -> int:
    _finite_float(token)
    return int(token)


def _read_object(path: Path) -> dict:
    if _plain_directory(path):
        raise ValueError(f"{path.name} must be a regular file")
    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs,
                       parse_constant=_reject_nonfinite, parse_float=_finite_float, parse_int=_finite_int)
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must be an object")
    return value


def load_blacklist() -> tuple[set[str], set[tuple[str, str]], set[str]]:
    raw = _read_object(BLACKLIST_JSON)
    ids, models = raw.get("carIds", []), raw.get("models", [])
    shows, evaluations = raw.get("ciasiShowIds", []), raw.get("cncapEvalIds", [])
    if (not all(isinstance(group, list) for group in (ids, models, shows, evaluations))
            or not all(isinstance(s, str) and s.strip() for s in ids + evaluations)
            or not all(_is_int(number) and number > 0 for number in shows)
            or not all(isinstance(pair, list) and len(pair) == 2 and
                       all(isinstance(s, str) and s.strip() for s in pair) for pair in models)):
        raise ValueError("invalid discontinued blacklist")
    reports = {"C-IASI:" + str(show) for show in shows}
    reports.update("C-NCAP:" + eid for eid in evaluations)
    return set(ids), {(brand, model) for brand, model in models}, reports


VALID_GRADE_WEIGHT = {
    "G+": 5,
    "G": 4,
    "A": 3,
    "M": 2,
    "P": 1,
    "N/A": 0,
}
AGENCY_PRIORITY = {
    "C-IASI": 1,
    "C-NCAP": 2,
    "IIHS": 3,
    "Euro-NCAP": 4,
}


def sort_like_frontend(cars: list[dict]) -> list[dict]:
    # Mirror carFilters.ts: (tier, pin, evidence_tier, crash_score, verifiedAt), then ascending by orig_idx.
    from functools import cmp_to_key

    def tier_of(c: dict) -> int:
        if c.get("verificationStatus") != "community-verified":
            return 1
        if c.get("verificationSource") == "community-submission" or len(c.get("contributors") or []) > 0:
            return 3
        return 2

    def pin_of(c: dict) -> float:
        value = c.get("pinPriority")
        return value if _is_num(value) else 0

    def evidence_tier_of(c: dict) -> int:
        if c.get("verificationStatus") != "community-verified":
            return 0
        if c.get("crashTests"):
            return 4
        sb = (c.get("hardware") or {}).get("seatbelts") or {}
        front_type = (sb.get("front") or {}).get("type")
        rear_type = (sb.get("rear") or {}).get("type")
        if front_type in ("火药双预紧限力", "电机预紧限力") or rear_type in ("火药双预紧限力", "电机预紧限力"):
            return 3
        # This tier only requires a confirmed tensioner and load limiter.
        if any(t in ("火药预紧限力", GENERAL_PRETENSIONER) for t in (front_type, rear_type)):
            return 2
        return 1

    def crash_score_of(c: dict) -> float:
        if c.get("verificationStatus") != "community-verified":
            return 0.0
        tests = c.get("crashTests") or []
        if not tests:
            return 0.0
        primary = sorted(
            tests,
            key=lambda t: (AGENCY_PRIORITY.get(t.get("agency", ""), 99), -int(t.get("testYear") or 0)),
        )[0]
        ag = primary.get("agency")
        if ag == "C-IASI" and primary.get("summary"):
            s = primary["summary"]
            return (
                VALID_GRADE_WEIGHT.get(s.get("occupantSafety", ""), 0) * 100
                + VALID_GRADE_WEIGHT.get(s.get("pedestrianSafety", ""), 0) * 30
                + VALID_GRADE_WEIGHT.get(s.get("safetyAssist", ""), 0) * 30
                + VALID_GRADE_WEIGHT.get(s.get("crashworthinessAndRepair", ""), 0) * 10
            )
        if ag in ("C-NCAP", "Euro-NCAP") and primary.get("ncapScores"):
            ns = primary["ncapScores"]
            rate = ns.get("overallRate")
            if rate is None:
                rate = (
                    float(ns.get("occupantRate") or 0)
                    + float(ns.get("pedestrianRate") or 0)
                    + float(ns.get("activeSafetyRate") or 0)
                ) / 3.0
            return float(ns.get("stars") or 0) * 110.0 + float(rate)
        if ag == "IIHS" and primary.get("iihsSummary"):
            ih = primary["iihsSummary"]
            award = ih.get("award")
            award_score = 500 if award == "TSP+" else (400 if award == "TSP" else 200)
            detail_weight = sum(
                VALID_GRADE_WEIGHT.get(ih.get(k, ""), 0)
                for k in ("smallOverlapFront", "moderateOverlapFront", "sideImpact", "crashPrevention")
            )
            return award_score + detail_weight * 20
        return 0.0

    def cmp(a_pair: tuple[int, dict], b_pair: tuple[int, dict]) -> int:
        idx_a, a = a_pair
        idx_b, b = b_pair
        for va, vb in (
            (tier_of(b), tier_of(a)),
            (pin_of(b), pin_of(a)),
            (evidence_tier_of(b), evidence_tier_of(a)),
            (crash_score_of(b), crash_score_of(a)),
        ):
            if va != vb:
                return -1 if va < vb else 1
        date_a = str(a.get("verifiedAt") or "")
        date_b = str(b.get("verifiedAt") or "")
        if date_b != date_a:
            return -1 if date_b < date_a else 1
        return -1 if idx_a < idx_b else (1 if idx_a > idx_b else 0)

    return [c for _, c in sorted(enumerate(cars), key=cmp_to_key(cmp))]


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


def _check_old(car, field, result):
    if field.startswith("crashTests"):
        return
    _, group, key = field.split(".")
    old = car["hardware"][group].get(key)
    value = result["value"]
    tag = {"curtainStandard": "standard-curtain-airbag", "curtainType": "standard-curtain-airbag",
           "center": "standard-center-airbag", "aebStandard": "standard-aeb"}.get(key)
    if tag in car["safetyTags"]:
        _need(value == ("full" if key == "curtainType" else "standard"), "conflicting standard tag")
    if value == "unknown":
        return
    if result["kind"] == "count":
        _need(type(old) is int and old == result["count"], "legacy count mismatch")
    elif key == "curtainType":
        curtain_std = car["hardware"]["airbags"]["curtainStandard"]
        _need(old in (None, "unknown", value), "legacy curtain shape mismatch")
        if value == "full":
            _need(curtain_std is True, "legacy curtain shape mismatch")
        elif value in ("none", "high-trim-only"):
            _need(curtain_std is False, "legacy curtain shape mismatch")
        else:
            _need(type(curtain_std) is bool, "legacy curtain shape mismatch")
    else:
        _need(old is (value == "standard"), "legacy availability mismatch")
        if key == "curtainStandard":
            shape = car["hardware"]["airbags"].get("curtainType")
            if shape == "short" and "standard-curtain-airbag" in car["safetyTags"]:
                _need(False, "conflicting standard tag")
            valid = {"standard": (None, "full", "short", "unknown"), "absent": (None, "none", "unknown"),
                     "partial": (None, "short", "high-trim-only", "unknown")}
            _need(shape in valid[value], "curtain supply conflicts with shape")


def _profile_semantics(car, samples):
    p = car["safetyProfile"]
    sources = p["sources"]

    def checked(ids):
        return all(sources[k]["review"]["status"] == "checked" for k in ids)

    def both(ids, key):
        return (any(sources[k]["kind"] == "crash" and sources[k]["ref"]["reportKey"] == key for k in ids)
                and any(sources[k]["ref"]["type"] == "link" for k in ids))

    for key, link in samples.items():
        ids, subject = link["sourceIds"], link["comparedTo"]
        if link["relation"] != "unknown":
            v = p["versions"][subject["versionId"]]
            _need(checked(ids + v["basisSourceIds"]) and both(ids, key)
                  and "unknown" not in (v["modelYear"], link["sampleModelYear"], link["sampleTrim"],
                                        link["testMarket"], subject["scope"]["kind"]), "unsubstantiated comparison")
    previous = []
    for claim in p["claims"].values():
        target, subject, result = claim["target"], claim["appliesTo"], claim["result"]
        field, key = target["fieldKey"], target.get("reportKey")
        ids, value = claim["sourceIds"], result["value"]
        vid, scope = subject["versionId"], subject["scope"]
        v = p["versions"][vid]
        if vid == p["currentVersionId"]:
            _check_old(car, field, result)
        for other in previous:
            other_subject = other["appliesTo"]
            if vid != other_subject["versionId"] or key != other["target"].get("reportKey"):
                continue
            other_scope = other_subject["scope"]
            overlap = (not scope.get("trimIds") or not other_scope.get("trimIds")
                       or set(scope["trimIds"]).intersection(other_scope["trimIds"]))
            if field == other["target"]["fieldKey"] and result != other["result"]:
                _need(not overlap and not set(ids).intersection(other["sourceIds"]), "conflicting claims")
            if overlap and {field, other["target"]["fieldKey"]} == {
                    "hardware.airbags.curtainStandard", "hardware.airbags.curtainType"}:
                pair = {value, other["result"]["value"]}
                _need("absent" not in pair or "unknown" in pair, "shape of absent curtain")
                _need(pair != {"partial", "full"}, "full curtain requires standard availability")
        previous.append(claim)
        if claim["review"]["status"] == "pending":
            _need(value == "unknown", "pending conclusion")
            continue
        _need(checked(ids + v["basisSourceIds"]), "unchecked source or basis")
        if key:
            _need(checked(samples[key]["sourceIds"]), "unchecked sample source")
        if value == "unknown":
            continue
        _need(v["modelYear"] != "unknown" and scope["kind"] != "unknown", "unknown version or scope")
        if key:
            link = samples[key]
            _need(any(sources[k]["kind"] == "crash" for k in ids)
                  and "unknown" not in (link["testMarket"], link["sampleModelYear"], link["sampleTrim"]),
                  "unproven sample")
            if field == "crashTests.domesticDiffNote":
                _need(link["testMarket"] in ("EU", "US") and link["relation"] != "unknown" and both(ids, key),
                      "difference needs domestic and foreign evidence")
            continue
        if value == "standard":
            _need(scope["kind"] == "all" and vid == p["currentVersionId"], "not current range")
        if field.endswith("baseCount"):
            _need(scope["kind"] == "entry", "entry trim required")
        if scope["kind"] == "package":
            _need(result.get("mode") == "package" or result["kind"] == "shape", "wrong package conclusion")
        # A table locator must retain row/header context and a public legend
        # excerpt. Human review still establishes their meaning and authenticity.
        def sufficient(src):
            loc = src["locator"]
            if src["credit"] != "official" or "section" not in loc or "excerpt" not in loc:
                return False
            if re.search(r"如配备|如有配备|若配备|if equipped", loc["excerpt"], re.I):
                return False
            if value == "standard" and not re.search(r"标配|标准配置|standard", loc["excerpt"], re.I):
                return False
            if src["kind"] == "notice":
                return value != "absent"
            if src["kind"] != "spec" or src["ref"].get("linkType") != "official-spec":
                return False
            if not re.search(r"图例|符号|legend|[●○—]", loc["excerpt"], re.I):
                return False
            return value != "absent" or re.search(r"无|未配备|不提供", loc["excerpt"])
        _need(any(sufficient(sources[k]) for k in ids), "insufficient official scope/legend evidence")


def _plain_directory(path: Path) -> bool:
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)
            or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))):
        raise ValueError(f"catalog or image path must not use a link or special file: {path.name}")
    return stat.S_ISDIR(info.st_mode)


def _check_public_directory(path: Path):
    current = PUBLIC_DIR
    if not _plain_directory(current):
        raise ValueError("invalid public directory")
    for part in path.relative_to(PUBLIC_DIR).parts:
        current /= part
        if not _plain_directory(current):
            raise ValueError("invalid image directory")


def _image_file(url: str, *, evidence: bool) -> Path:
    # Keep the URL contract aligned with catalog_guard.catalog_image_path.
    # This file must also run on its own in the isolated workbench validator.
    folder = r"evidence/(?!(?:tests|__tests__)/)[a-z0-9_-]+" if evidence else "cars"
    if not isinstance(url, str) or not re.fullmatch(
            r"/images/" + folder + r"/[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.webp(?:\?v=[0-9]+)?", url):
        raise ValueError("invalid catalog image URL")
    relative = Path(url[1:].partition("?")[0])
    if not evidence and relative.name.endswith("-illustration.webp"):
        raise ValueError("illustrations require separate approval")
    for part in relative.parts:
        if (ntpath.isreserved(part) if hasattr(ntpath, "isreserved")
                else re.fullmatch(r"con|aux|nul|prn|(?:com|lpt)[1-9]", part.partition(".")[0])):
            raise ValueError("reserved image path")
    path = PUBLIC_DIR / relative
    _check_public_directory(path.parent)
    if _plain_directory(path) or not path.resolve(strict=True).is_relative_to(PUBLIC_DIR.resolve(strict=True)):
        raise ValueError("invalid public image file")
    return path


def _evidence_files():
    try:
        _check_public_directory(EVIDENCE_DIR)
    except FileNotFoundError:
        return
    pending = [EVIDENCE_DIR]
    while pending:
        for path in pending.pop().iterdir():
            if _plain_directory(path):
                pending.append(path)
            else:
                yield path


def _photo_digest(url):
    path = _image_file(url, evidence=True)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_safety_profile(car):
    if "safetyProfile" not in car:
        return
    try:
        _profile_semantics(car, _profile_structure(car, _photo_digest))
    except (TypeError, KeyError, AttributeError, OSError, IndexError) as exc:
        raise ValueError("safetyProfile: invalid data or unresolved reference") from exc


def _unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def _reference_url(url: str) -> bool:
    if not isinstance(url, str) or re.search(r"[\s\x00-\x1f\x7f\\]", url):
        return False
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        return bool(parsed.scheme in ("http", "https") and host and "." in host
                    and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", part)
                            for part in host.split("."))
                    and parsed.username is None and not parsed.netloc.endswith(":")
                    and parsed.port != 0 and parsed.path not in ("", "/"))
    except ValueError:
        return False


def _valid_date(value) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _structure(car: dict):
    for key in ("id", "brand", "model", "code"):
        if not isinstance(car.get(key), str) or not car[key].strip():
            raise ValueError(f"{key} must be a non-empty string")
    if "imageUrl" not in car:
        raise ValueError("imageUrl is required (use null for no cover)")
    for path in ("price", "groupAdvice", "hardware", "hardware.airbags", "hardware.seatbelts",
                 "hardware.seatbelts.front", "hardware.seatbelts.rear", "hardware.bodyStructure",
                 "hardware.activeSafety"):
        node = car
        for part in path.split("."):
            node = node.get(part)
            if not isinstance(node, dict):
                raise ValueError(f"{path} must be an object")
    for key in ("crashTests", "referenceLinks", "evidenceImages", "contributors"):
        items = car.get(key, [] if key in ("evidenceImages", "contributors") else None)
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValueError(f"{key} must be an array of objects")
    for key, items in (("safetyTags", car.get("safetyTags")), ("keywords", car.get("keywords")),
                       ("highlights", car["groupAdvice"].get("highlights")),
                       ("pitfalls", car["groupAdvice"].get("pitfalls"))):
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            raise ValueError(f"{key} must be an array of strings")
    if any(not item.strip() for item in car["keywords"]):
        raise ValueError("keywords must contain non-empty strings")
    quotes = car["price"].get("quotes", [])
    if not isinstance(quotes, list) or not all(isinstance(item, dict) for item in quotes):
        raise ValueError("price.quotes must be an array of objects")
    invalid_quotes = [f"price.quotes[{i}].{key}"
                      for i, item in enumerate(quotes)
                      for key in ("date", "source", "priceText", "conditions")
                      if not isinstance(item.get(key), str) or not item[key].strip()]
    if invalid_quotes:
        raise ValueError("expected non-empty strings: " + ", ".join(invalid_quotes))


def _choice(value, choices) -> bool:
    return isinstance(value, str) and value in choices


def validate() -> tuple[list[str], list[str], dict[str, int]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not CARS_JSON.exists():
        return [f"Missing catalog file: {CARS_JSON.name}"], warnings, {}

    try:
        data = _read_object(CARS_JSON)
        for key in ("version", "disclaimer"):
            if key in data and not isinstance(data[key], str):
                raise ValueError(f"{key} must be a string")
        cars = data.get("cars")
        if not isinstance(cars, list) or not all(isinstance(c, dict) for c in cars):
            raise ValueError("cars must be an array of objects")
        black_ids, black_models, black_reports = load_blacklist()
    except OSError:
        return ["[Group1] cannot read vehicle catalog or blacklist"], warnings, {}
    except (ValueError, TypeError, RecursionError) as exc:
        return [f"[Group1] {exc}"], warnings, {}

    seen_ids: set[str] = set()
    referenced_evidence_files: set[Path] = set()
    sortable: list[dict] = []
    verified_count = 0
    unverified_count = 0

    for c in cars:
        error_count = len(errors)
        cid = str(c.get("id") or "<missing>")
        brand = str(c.get("brand") or "")
        model = str(c.get("model") or "")

        try:
            _structure(c)
        except ValueError as exc:
            errors.append(f"[Group1] {cid}: {exc}")
            continue

        try:
            validate_safety_profile(c)
        except ValueError as exc:
            errors.append(f"[Group1] {cid}: safetyProfile {exc}")

        # Group 1: Schema, uniqueness, URLs & discontinued blacklist
        if cid in seen_ids:
            errors.append(f"[Group1] Duplicate id: {cid}")
        seen_ids.add(cid)

        if cid in black_ids or (brand, model) in black_models:
            errors.append(f"[Group1] Blacklisted discontinued car present: {cid} ({brand} {model})")

        if not _choice(c.get("energyType"), VALID_ENERGY):
            errors.append(f"[Group1] {cid}: invalid energyType {c.get('energyType')}")
        if not _choice(c.get("bodyType"), VALID_BODY):
            errors.append(f"[Group1] {cid}: invalid bodyType {c.get('bodyType')}")
        if not _choice(c.get("dataSourceType"), VALID_DATA_SOURCE):
            errors.append(f"[Group1] {cid}: invalid dataSourceType {c.get('dataSourceType')}")

        vstatus = c.get("verificationStatus")
        if not _choice(vstatus, VALID_VERIFICATION_STATUS):
            errors.append(f"[Group1] {cid}: invalid verificationStatus {vstatus}")
        vsource = c.get("verificationSource")
        if vsource is not None and not _choice(vsource, VALID_VERIFICATION_SOURCE):
            errors.append(f"[Group1] {cid}: invalid verificationSource {vsource}")
        if "pinPriority" in c and not _is_num(c["pinPriority"]):
            errors.append(f"[Group1] {cid}: pinPriority must be a finite number")

        if "silhouette" in c and not _choice(c["silhouette"], VALID_SILHOUETTES):
            errors.append(f"[Group1] {cid}: invalid silhouette")
        if "dataSourceNote" in c and not isinstance(c["dataSourceNote"], str):
            errors.append(f"[Group1] {cid}: dataSourceNote must be a string")
        if "syncedAt" in c and not _valid_date(c["syncedAt"]):
            errors.append(f"[Group1] {cid}: syncedAt must be YYYY-MM-DD")
        if "verifiedAt" in c and c["verifiedAt"] is None:
            errors.append(f"[Group1] {cid}: optional field 'verifiedAt' must be omitted instead of null")

        image_url = c["imageUrl"]
        if image_url is not None:
            try:
                _image_file(image_url, evidence=False)
            except (ValueError, OSError):
                errors.append(f"[Group1] {cid}: invalid or missing imageUrl file")

        price = c.get("price") or {}
        for pkey in ("msrpMin", "msrpMax"):
            pval = price.get(pkey)
            if not _is_num(pval) or pval < 0:
                errors.append(f"[Group1] {cid}: price.{pkey} must be number >= 0, got {pval!r}")
        msrp_min = price.get("msrpMin")
        msrp_max = price.get("msrpMax")
        if _is_num(msrp_min) and _is_num(msrp_max) and msrp_min > 0 and msrp_max > 0 and msrp_min > msrp_max:
            errors.append(f"[Group1] {cid}: price.msrpMin ({msrp_min}) > price.msrpMax ({msrp_max})")
        for pkey in ("referenceOtdMin", "referenceOtdMax"):
            if pkey in price and (not _is_num(price[pkey]) or price[pkey] < 0):
                errors.append(f"[Group1] {cid}: price.{pkey} must be number >= 0 when present, got {price[pkey]!r}")
        otd_min = price.get("referenceOtdMin")
        otd_max = price.get("referenceOtdMax")
        if _is_num(otd_min) and _is_num(otd_max) and otd_min > 0 and otd_max > 0 and otd_min > otd_max:
            errors.append(f"[Group1] {cid}: price.referenceOtdMin ({otd_min}) > price.referenceOtdMax ({otd_max})")
        if "note" in price and not isinstance(price["note"], str):
            errors.append(f"[Group1] {cid}: price.note must be string when present")

        advice = c.get("groupAdvice") or {}
        consensus = advice.get("consensusLevel")
        if not isinstance(consensus, str) or consensus not in VALID_CONSENSUS:
            errors.append(f"[Group1] {cid}: invalid consensusLevel {consensus}")
        for akey in ("oneLiner", "recommendedTrim"):
            if not isinstance(advice.get(akey), str) or not advice[akey].strip():
                errors.append(f"[Group1] {cid}: groupAdvice.{akey} must be non-empty string")

        tags = c.get("safetyTags") or []
        if len(set(tags)) != len(tags):
            errors.append(f"[Group1] {cid}: duplicate safetyTags")
        for tag in tags:
            if tag not in VALID_SAFETY_TAGS:
                errors.append(f"[Group1] {cid}: invalid safetyTag {tag}")

        hw = c.get("hardware") or {}
        airbags = hw.get("airbags") or {}
        for num_key in ("baseCount", "testedCount"):
            aval = airbags.get(num_key)
            if not _is_int(aval) or aval < 0:
                errors.append(f"[Group1] {cid}: hardware.airbags.{num_key} must be int >= 0, got {aval!r}")
        for bool_key in ("curtainStandard", "knee", "center", "rearSide"):
            if not isinstance(airbags.get(bool_key), bool):
                errors.append(f"[Group1] {cid}: hardware.airbags.{bool_key} must be bool, got {airbags.get(bool_key)!r}")
        curtain_type = airbags.get("curtainType")
        if "curtainType" in airbags and not _choice(curtain_type, VALID_CURTAIN_TYPES):
            errors.append(f"[Group1] {cid}: invalid hardware.airbags.curtainType {curtain_type!r}")
        if "note" in airbags and not isinstance(airbags["note"], str):
            errors.append(f"[Group1] {cid}: hardware.airbags.note must be string when present")

        sb = hw.get("seatbelts") or {}
        for row_name in ("front", "rear"):
            row = sb.get(row_name) or {}
            if not isinstance(row.get("type"), str) or row["type"] not in VALID_SEATBELT_TYPES:
                errors.append(f"[Group1] {cid}: invalid {row_name} seatbelt type {row.get('type')}")
            if not isinstance(row.get("dlt"), str) or row["dlt"] not in VALID_DLT:
                errors.append(f"[Group1] {cid}: invalid {row_name} seatbelt dlt {row.get('dlt')}")
            if "trimWarning" in row and not isinstance(row["trimWarning"], str):
                errors.append(f"[Group1] {cid}: seatbelts.{row_name}.trimWarning must be string when present")
            if "note" in row and not isinstance(row["note"], str):
                errors.append(f"[Group1] {cid}: seatbelts.{row_name}.note must be string when present")

        body_st = hw.get("bodyStructure") or {}
        if not isinstance(body_st.get("frontBumperMaterial"), str) or not body_st["frontBumperMaterial"].strip():
            errors.append(f"[Group1] {cid}: hardware.bodyStructure.frontBumperMaterial must be non-empty string")
        if "rearBumperMaterial" in body_st and not isinstance(body_st["rearBumperMaterial"], str):
            errors.append(f"[Group1] {cid}: hardware.bodyStructure.rearBumperMaterial must be string when present")
        for ratio_key in ("highStrengthSteelRatio", "hotFormedSteelRatio"):
            rval = body_st.get(ratio_key)
            if rval is not None and (not _is_num(rval) or not 0 <= rval <= 100):
                errors.append(f"[Group1] {cid}: hardware.bodyStructure.{ratio_key} must be 0–100 or null, got {rval!r}")

        active_sf = hw.get("activeSafety") or {}
        for bool_key in ("aebStandard", "l2Standard"):
            if not isinstance(active_sf.get(bool_key), bool):
                errors.append(f"[Group1] {cid}: hardware.activeSafety.{bool_key} must be bool, got {active_sf.get(bool_key)!r}")
        if "blindSpotWarning" in active_sf and not isinstance(active_sf["blindSpotWarning"], bool):
            errors.append(f"[Group1] {cid}: hardware.activeSafety.blindSpotWarning must be bool when present")

        crash_tests = c.get("crashTests") or []
        seen_reports: set[str] = set()
        for t in crash_tests:
            if not _is_int(t.get("testYear")) or not 1000 <= t["testYear"] <= 9999:
                errors.append(f"[Group1] {cid}: crashTest.testYear must be a four-digit int, got {t.get('testYear')!r}")
            for field in ("protocolVersion", "testedTrim"):
                if not isinstance(t.get(field), str) or not t[field].strip():
                    errors.append(f"[Group1] {cid}: crashTest.{field} must be non-empty string")
            if t.get("trimWarning") is not None and not isinstance(t["trimWarning"], str):
                errors.append(f"[Group1] {cid}: crashTest.trimWarning must be string")
            # All agencies display the notes. Euro NCAP also reads them to identify the protocol.
            details = t.get("details")
            if details is not None:
                if not isinstance(details, dict):
                    errors.append(f"[Group1] {cid}: crashTest.details must be object")
                elif details.get("additionalNotes") is not None and not isinstance(details["additionalNotes"], str):
                    errors.append(f"[Group1] {cid}: details.additionalNotes must be string")
            ag = t.get("agency")
            if not _choice(ag, VALID_AGENCIES):
                errors.append(f"[Group1] {cid}: invalid crashTest.agency {ag!r}")
                continue
            key = report_key(t)
            if ":url:" in key or key.endswith(":missing-url"):
                errors.append(f"[Group1] {cid}: missing or invalid {ag} reportUrl")
            elif key in seen_reports:
                errors.append(f"[Group1] {cid}: duplicate report assignment {key}")
            elif key in black_reports:
                errors.append(f"[Group1] {cid}: blacklisted report {key}")
            seen_reports.add(key)
            if ag == "C-IASI":
                s = t.get("summary")
                if not isinstance(s, dict):
                    errors.append(f"[Group1] {cid}: C-IASI record missing summary object")
                    continue
                for k in ("crashworthinessAndRepair", "occupantSafety", "pedestrianSafety", "safetyAssist"):
                    if not _choice(s.get(k), VALID_GRADES):
                        errors.append(f"[Group1] {cid}: invalid C-IASI grade {k}={s.get(k)}")
                if isinstance(details, dict):
                    for dk, dv in details.items():
                        if dk == "additionalNotes":
                            continue
                        if dk not in VALID_CIASI_DETAIL_KEYS:
                            errors.append(f"[Group1] {cid}: unknown C-IASI details key {dk!r}")
                        elif not _choice(dv, VALID_GRADES):
                            errors.append(f"[Group1] {cid}: invalid C-IASI detail grade {dk}={dv!r}")
            elif ag in ("C-NCAP", "Euro-NCAP"):
                ns = t.get("ncapScores")
                if not isinstance(ns, dict):
                    errors.append(f"[Group1] {cid}: {ag} record missing ncapScores object")
                else:
                    stars = ns.get("stars")
                    if not _is_num(stars) or stars < 0 or stars > 5.5:
                        errors.append(f"[Group1] {cid}: {ag} ncapScores.stars invalid: {stars!r}")
                    for rk in ("occupantRate", "pedestrianRate", "activeSafetyRate"):
                        rv = ns.get(rk)
                        if not _is_num(rv) or rv < 0 or rv > 100:
                            errors.append(f"[Group1] {cid}: {ag} ncapScores.{rk} invalid: {rv!r}")
                    for opt_rk in ("overallRate", "childOccupantRate"):
                        if opt_rk in ns and ns[opt_rk] is not None:
                            rv = ns[opt_rk]
                            if not _is_num(rv) or rv < 0 or rv > 100:
                                errors.append(f"[Group1] {cid}: {ag} ncapScores.{opt_rk} invalid: {rv!r}")
            elif ag == "IIHS":
                iihs = t.get("iihsSummary")
                if not isinstance(iihs, dict):
                    errors.append(f"[Group1] {cid}: IIHS record missing iihsSummary object")
                else:
                    if not _choice(iihs.get("award"), VALID_IIHS_AWARDS):
                        errors.append(f"[Group1] {cid}: invalid IIHS award {iihs.get('award')!r}")
                    for ik in ("smallOverlapFront", "moderateOverlapFront", "sideImpact", "crashPrevention"):
                        if not _choice(iihs.get(ik), VALID_GRADES):
                            errors.append(f"[Group1] {cid}: invalid IIHS grade {ik}={iihs.get(ik)!r}")
                    if "headlights" in iihs and iihs["headlights"] is not None:
                        if not _choice(iihs["headlights"], VALID_GRADES):
                            errors.append(f"[Group1] {cid}: invalid IIHS headlights={iihs['headlights']!r}")
            if ag in ("IIHS", "Euro-NCAP") and (
                    not isinstance(t.get("domesticDiffNote"), str) or not t["domesticDiffNote"].strip()):
                errors.append(f"[Group3] {cid}: {ag} record missing domesticDiffNote")
            elif t.get("domesticDiffNote") is not None and not isinstance(t["domesticDiffNote"], str):
                errors.append(f"[Group1] {cid}: crashTest.domesticDiffNote must be string")

        for lk in c.get("referenceLinks") or []:
            if not _choice(lk.get("type"), VALID_REF_TYPES):
                errors.append(f"[Group1] {cid}: invalid referenceLink type {lk.get('type')}")
            if not isinstance(lk.get("label"), str) or not lk["label"].strip():
                errors.append(f"[Group1] {cid}: referenceLink label must be a non-empty string")
            if not _reference_url(lk.get("url")):
                errors.append(f"[Group1] {cid}: homepage/invalid referenceLink url")

        for index, img in enumerate(c.get("evidenceImages", [])):
            try:
                referenced_evidence_files.add(_image_file(img.get("url"), evidence=True))
            except (ValueError, OSError):
                errors.append(f"[Group1] {cid}: invalid or missing evidenceImages[{index}] file")
            if not isinstance(img.get("caption"), str) or not img["caption"].strip():
                errors.append(f"[Group1] {cid}: evidenceImage missing caption")
            if "source" in img and not isinstance(img["source"], str):
                errors.append(f"[Group1] {cid}: evidenceImages[{index}].source must be a string")
            cat = img.get("category")
            if cat is not None and not _choice(cat, VALID_EVIDENCE_CATEGORIES):
                errors.append(f"[Group1] {cid}: invalid evidenceImage category {cat}")

        for index, contrib in enumerate(c.get("contributors", [])):
            if "date" in contrib and not _valid_date(contrib["date"]):
                errors.append(f"[Group1] {cid}: contributors[{index}].date must be YYYY-MM-DD")
            cname = contrib.get("name")
            citems = contrib.get("items")
            if not isinstance(cname, str) or not cname.strip():
                errors.append(f"[Group1] {cid}: contributors[{index}].name must be a non-empty string")
            elif cname.strip() in DEMO_PLACEHOLDER_CONTRIBUTORS:
                errors.append(f"[Group2] {cid}: contains demo placeholder contributor {cname.strip()}")
            if not isinstance(citems, list) or not citems or any(not isinstance(it, str) or not it.strip() for it in citems):
                errors.append(f"[Group1] {cid}: contributors[{index}].items must be a non-empty list of non-empty strings")

        # Group 2: Verification visibility & anti-misleading rules
        verified_at = c.get("verifiedAt")
        if vstatus == "unverified":
            unverified_count += 1
            if consensus != "pending-review":
                errors.append(f"[Group2] {cid}: unverified car must have consensusLevel='pending-review', got {consensus}")
            if "verifiedAt" in c:
                errors.append(f"[Group2] {cid}: unverified car must not have verifiedAt ({verified_at})")
        elif vstatus == "community-verified":
            verified_count += 1
            if not _valid_date(verified_at):
                errors.append(f"[Group2] {cid}: community-verified car missing valid YYYY-MM-DD verifiedAt ({verified_at})")
            if consensus == "pending-review":
                errors.append(f"[Group2] {cid}: community-verified car cannot have consensusLevel='pending-review'")
            if not _is_int(airbags.get("baseCount")) or airbags["baseCount"] <= 0:
                errors.append(f"[Group2] {cid}: community-verified car must have airbags.baseCount > 0")
            if (sb.get("front") or {}).get("type") == "待核实" or (sb.get("rear") or {}).get("type") == "待核实":
                errors.append(f"[Group2] {cid}: community-verified car cannot have '待核实' seatbelts")
            one_liner = str(advice.get("oneLiner") or "")
            if "待群友补充" in one_liner:
                errors.append(f"[Group2] {cid}: community-verified oneLiner still contains script placeholder '待群友补充'")
            if _is_num(msrp_min) and msrp_min <= 0:
                if not str(price.get("note") or "").strip():
                    errors.append(f"[Group2] {cid}: community-verified car with msrpMin <= 0 must provide price.note")
                else:
                    warnings.append(f"{cid}: community-verified car has msrpMin=0 ({price.get('note')})")

        # Group 3: Cross-field semantic consistency
        rear_type = str((sb.get("rear") or {}).get("type") or "")
        has_rear_pre = "预紧" in rear_type
        has_rear_tag = "rear-pretensioner" in tags
        if has_rear_pre != has_rear_tag:
            errors.append(
                f"[Group3] {cid}: rear seatbelt '{rear_type}' inconsistent with safetyTags 'rear-pretensioner'={has_rear_tag}"
            )
        if has_rear_pre:
            combined_text = " ".join([str(advice.get("oneLiner") or ""), *[str(p) for p in advice.get("pitfalls") or []]])
            if "无预紧" in combined_text and not re.search(r"20\d{2}款|2\d款|误标", combined_text):
                errors.append(f"[Group3] {cid}: rear seatbelt has pretensioner but text mentions '无预紧'")

        base_cnt, tested_cnt = airbags.get("baseCount"), airbags.get("testedCount")
        counts_valid = _is_int(base_cnt) and _is_int(tested_cnt)
        if counts_valid and tested_cnt > 0 and base_cnt < tested_cnt and "safety-parity" in tags:
            errors.append(f"[Group3] {cid}: baseCount ({base_cnt}) < testedCount ({tested_cnt}) forbids 'safety-parity'")

        curtain_type = airbags.get("curtainType")
        if not airbags.get("curtainStandard") and "standard-curtain-airbag" in tags:
            errors.append(f"[Group3] {cid}: curtainStandard=false forbids 'standard-curtain-airbag'")
        if curtain_type == "short" and "standard-curtain-airbag" in tags:
            errors.append(f"[Group3] {cid}: curtainType='short' forbids 'standard-curtain-airbag'")

        if curtain_type == "full" and not airbags.get("curtainStandard"):
            errors.append(f"[Group3] {cid}: curtainType='full' requires curtainStandard=true")
        if curtain_type in ("high-trim-only", "none") and airbags.get("curtainStandard"):
            errors.append(f"[Group3] {cid}: curtainType='{curtain_type}' contradicts curtainStandard=true")
        if (
            vstatus == "community-verified"
            and not airbags.get("curtainStandard")
            and counts_valid
            and base_cnt >= 6
            and base_cnt == tested_cnt
            and curtain_type not in ("short", "high-trim-only", "none")
        ):
            errors.append(
                f"[Group3] {cid}: community-verified car with {base_cnt} airbags and curtainStandard=false "
                "must set curtainType ('short' | 'high-trim-only' | 'none')"
            )

        if not active_sf.get("aebStandard") and "standard-aeb" in tags:
            errors.append(f"[Group3] {cid}: aebStandard=false forbids 'standard-aeb'")

        if "standard-center-airbag" in tags and airbags.get("center") is not True:
            errors.append(f"[Group3] {cid}: standard-center-airbag requires center=true")
        ratio = body_st.get("highStrengthSteelRatio")
        if "high-strength-steel-80" in tags and (not _is_num(ratio) or ratio <= 80):
            errors.append(f"[Group3] {cid}: high-strength-steel-80 requires highStrengthSteelRatio > 80")
        # Match the first C-IASI report used for comparisons, regardless of report date.
        summary = next((t.get("summary") for t in crash_tests if t.get("agency") == "C-IASI"), None)
        for tag, accepted in (("ciasi-core-all-g", ("G", "G+")), ("ciasi-all-g-plus", ("G+",))):
            if tag in tags and (not isinstance(summary, dict) or any(
                    summary.get(k) not in accepted for k in ("occupantSafety", "pedestrianSafety", "safetyAssist"))):
                errors.append(f"[Group3] {cid}: {tag} requires matching grades in the first C-IASI report")
        if len(errors) == error_count:
            sortable.append(c)

    try:
        for fp in _evidence_files():
            if fp not in referenced_evidence_files:
                errors.append(f"[Group1] Orphaned evidence image not referenced in cars.json: {fp.name}")
    except (ValueError, OSError):
        errors.append("[Group1] invalid or unreadable evidence directory")

    # Group 4: Default recommendation sort invariant
    # Sorting assumes valid numeric and structured fields; report the original errors instead.
    sorted_cars = sort_like_frontend(sortable)
    seen_unverified = False
    seen_non_submission_verified = False
    for c in sorted_cars:
        if c.get("verificationStatus") != "community-verified":
            seen_unverified = True
        else:
            if seen_unverified:
                errors.append(f"[Group4] Default sort placed unverified before verified ({c.get('id')})")
                break
            is_sub = c.get("verificationSource") == "community-submission" or len(c.get("contributors") or []) > 0
            if not is_sub:
                seen_non_submission_verified = True
            elif seen_non_submission_verified:
                errors.append(f"[Group4] Default sort placed non-submission verified before community submission ({c.get('id')})")
                break

    stats = {
        "total": len(cars),
        "verified": verified_count,
        "unverified": unverified_count,
        "blacklisted": len(black_ids),
    }
    return errors, warnings, stats


def main() -> None:
    errors, warnings, stats = validate()
    print(
        f"[validate_cars] 总车型: {stats.get('total', 0)} 台 | "
        f"已核验: {stats.get('verified', 0)} 台 | "
        f"待核验底表: {stats.get('unverified', 0)} 台 | "
        f"停售黑名单: {stats.get('blacklisted', 0)} 台"
    )
    if warnings:
        print(f"[WARN] 发现 {len(warnings)} 项待补充提醒：")
        for warn in warnings:
            print(f"  - {warn}")
    if errors:
        print(f"[FAIL] 发现 {len(errors)} 项验收不通过：", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(1)
    print("[PASS] 全部四组验收标准校验通过。")


if __name__ == "__main__":
    main()
