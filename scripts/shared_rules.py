"""Shared catalog, report URL, official host and frozen safetyProfile rules.

Stdlib only. Designed to be loaded via runpy.run_path() even under `python -I` isolated mode
inside materialized temp directories (CI gate, local workbench, and backup restore checks).
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote, urlsplit

_RULES_PATH = Path(__file__).with_name("shared_rules.json")
SHARED_RULES = json.loads(_RULES_PATH.read_text(encoding="utf-8"))

REPORT_PATHS: dict[str, tuple[str, str]] = {
    agency: (pair[0], pair[1]) for agency, pair in SHARED_RULES["reportPaths"].items()
}
PROFILE_KEYS: set[str] = set(SHARED_RULES["profileKeys"])
SAMPLE_KEYS: set[str] = set(SHARED_RULES["sampleKeys"])
PROFILE_HOSTS: frozenset[str] = frozenset(SHARED_RULES["officialEvidenceHosts"])
ALLOWED_REFERENCE_DOMAINS: tuple[str, ...] = tuple(
    SHARED_RULES["agencySourceHosts"]
    + SHARED_RULES["officialEvidenceHosts"][:3]
    + SHARED_RULES["mediaSourceHosts"]
    + SHARED_RULES["officialEvidenceHosts"][3:]
)
SOURCE_HOSTS: frozenset[str] = frozenset(ALLOWED_REFERENCE_DOMAINS)

CAR_ID_RE = re.compile(SHARED_RULES["carIdPattern"])
CATALOG_IMAGE_PATH_RE = re.compile(SHARED_RULES["catalogImagePathPattern"])
PUBLIC_TEXT_FORBIDDEN_RE = re.compile(SHARED_RULES["publicTextForbiddenPattern"])
PUBLIC_TEXT_VAGUE_RE = re.compile(SHARED_RULES["publicTextVaguePattern"])
EVIDENCE_URL_FORBIDDEN_PATH_RE = re.compile(SHARED_RULES["evidenceUrlForbiddenPathPattern"], re.I)


def is_car_id(value: object) -> bool:
    return isinstance(value, str) and CAR_ID_RE.fullmatch(value) is not None


def validate_battery_safety(hardware: dict):
    if "batterySafety" not in hardware:
        raise ValueError("hardware.batterySafety is required (use null if unknown)")
    battery = hardware["batterySafety"]
    if battery is None:
        return
    if type(battery) is not dict:
        raise ValueError("hardware.batterySafety must be an object or null")
    for key in ("chemistry", "packProtection"):
        if type(battery.get(key)) is not str or not battery[key].strip():
            raise ValueError(f"hardware.batterySafety.{key} must be a non-empty string")
    for key in ("cellSupplier", "note"):
        if key in battery and type(battery[key]) is not str:
            raise ValueError(f"hardware.batterySafety.{key} must be a string")


def catalog_image_url_path(url: str, *, evidence: bool) -> str:
    """Check the raw spelling and image kind before dropping a numeric cache version."""
    if not isinstance(url, str):
        raise ValueError("invalid catalog image URL")
    path, sep, query = url.partition("?")
    match = CATALOG_IMAGE_PATH_RE.fullmatch(path)
    if (not match or match[1].partition("/")[0] != ("evidence" if evidence else "cars")
            or (sep and not re.fullmatch(r"v=[0-9]+", query))):
        raise ValueError("invalid catalog image URL")
    if not evidence and match[2].endswith("-illustration.webp"):
        raise ValueError("illustrations require separate approval")
    return path


def official_spec_url(url: str) -> bool | None:
    """Match the raw OEM route. Other domains still need ordinary reference validation."""
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return None
    pattern = SHARED_RULES["officialSpecRoutes"].get(host)
    if pattern is None:
        return None
    prefix = f"https://{host}"
    match = re.fullmatch(pattern, url[len(prefix):]) if url.startswith(prefix) else None
    if not match:
        return False
    # Only the GAC Toyota model name may be percent-encoded.
    if not match.lastindex:
        return True
    try:
        model = unquote(match[1], errors="strict")
    except UnicodeDecodeError:
        return False
    return model == model.strip() and bool(re.fullmatch(SHARED_RULES["officialSpecModelPattern"], model))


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


# Frozen safetyProfile (Stage 05) boundary — single Python implementation shared by
# catalog_guard.py (structure guard) and validate_cars.py (full structure + semantics).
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
    _need(isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value,
          "unsafe or vague public text")
    # Match fieldEvidence.ts without rewriting the evidence shown to readers.
    folded = unicodedata.normalize("NFKC", value).replace("İ", "i").replace("ı", "i").lower()
    _need(not PUBLIC_TEXT_FORBIDDEN_RE.search(folded)
          and not PUBLIC_TEXT_VAGUE_RE.fullmatch(re.sub(r"\s+", "", folded)),
          "unsafe or vague public text")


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
              and not EVIDENCE_URL_FORBIDDEN_PATH_RE.search(match[2] or ""), "unapproved public URL")
        _need(kind in ("manual", "spec", "notice") and subject["kind"] == "sale"
              and ref["linkType"] in ("official-spec", "other")
              and sum(link["url"] == url and link["type"] == ref["linkType"]
                      for link in car["referenceLinks"]) == 1, "invalid same-car publication")
        _need("section" in loc or "excerpt" in loc or ("page" in loc and url.lower().endswith(".pdf")),
              "missing web or PDF locator")
    elif ref["type"] == "image":
        _closed(ref, "type url sha256")
        url = ref["url"]
        _need(kind == "photo" and "region" in loc and is_car_id(car["id"])
              and CATALOG_IMAGE_PATH_RE.fullmatch(url) and url.startswith(f"/images/evidence/{car['id']}/")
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


def _profile_structure(car, image_digest=None):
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


def validate_safety_profile(car, image_digest=None):
    if "safetyProfile" not in car:
        return
    try:
        _profile_semantics(car, _profile_structure(car, image_digest))
    except (TypeError, KeyError, AttributeError, OSError, IndexError) as exc:
        raise ValueError("safetyProfile: invalid data or unresolved reference") from exc
