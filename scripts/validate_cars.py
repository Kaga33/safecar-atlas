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
import runpy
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


_SHARED = runpy.run_path(str(Path(__file__).with_name("shared_rules.py")))
REPORT_PATHS = _SHARED["REPORT_PATHS"]
report_key = _SHARED["report_key"]
PROFILE_KEYS = _SHARED["PROFILE_KEYS"]
SAMPLE_KEYS = _SHARED["SAMPLE_KEYS"]
PROFILE_HOSTS = _SHARED["PROFILE_HOSTS"]
_public_text = _SHARED["_public_text"]
_profile_structure = _SHARED["_profile_structure"]
_profile_semantics = _SHARED["_profile_semantics"]
_validate_safety_profile_shared = _SHARED["validate_safety_profile"]
# Stage 06/08 still calls these helpers through trial_contract.v1 until P1-PR3.
_positive = _SHARED["_positive"]
_year = _SHARED["_year"]
_refs = _SHARED["_refs"]
_subject = _SHARED["_subject"]
_result = _SHARED["_result"]
_source = _SHARED["_source"]
_check_old = _SHARED["_check_old"]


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
    _validate_safety_profile_shared(car, _photo_digest)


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
