"""Single-authority rule engine: pins trusted rule bytes directly from Git baseCommit tree,
materializes read-only verified copies, runs real catalog_guard + validate_cars,
validates complete CarModel data contract, and fails closed on unknown diff kinds."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import importlib.util
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from typing import Any

from .config import DEFAULT_ALLOWED_REFERENCE_DOMAINS, check_no_links_in_path
from .errors import WorkbenchError
from .evidence import (
    CANONICAL_EVIDENCE_URL_RE,
    CAR_ID_RE,
    VALID_EVIDENCE_CATEGORIES,
    VALID_REF_TYPES,
    validate_external_reference_url,
)

VERSION_RULE = "scripts/version_catalog.py"
VERSIONS = "src/data/versions.json"
TRUSTED_RULE_FILES = (
    "scripts/catalog_guard.py",
    "scripts/validate_cars.py",
    "scripts/discontinued_blacklist.json",
)
SHARED_RULE_FILES = (
    "scripts/shared_rules.py",
    "scripts/shared_rules.json",
)

# Verified-car safety fields that the local workbench routes to maintainer high-risk review
# rather than immediate policy_redline (still hard-blocked from low-risk v1 export).
_WORKBENCH_VERIFIED_SAFETY_PATHS = frozenset({
    ("hardware", "airbags", "baseCount"),
    ("hardware", "airbags", "testedCount"),
    ("hardware", "airbags", "curtainStandard"),
    ("hardware", "airbags", "curtainType"),
    ("hardware", "airbags", "knee"),
    ("hardware", "airbags", "center"),
    ("hardware", "airbags", "rearSide"),
    ("hardware", "airbags", "note"),
    ("hardware", "activeSafety", "aebStandard"),
    ("hardware", "activeSafety", "l2Standard"),
    ("hardware", "activeSafety", "blindSpotWarning"),
    ("hardware", "seatbelts", "front", "type"),
    ("hardware", "seatbelts", "front", "dlt"),
    ("hardware", "seatbelts", "front", "trimWarning"),
    ("hardware", "seatbelts", "front", "note"),
    ("hardware", "seatbelts", "rear", "type"),
    ("hardware", "seatbelts", "rear", "dlt"),
    ("hardware", "seatbelts", "rear", "trimWarning"),
    ("hardware", "seatbelts", "rear", "note"),
    ("hardware", "bodyStructure", "highStrengthSteelRatio"),
    ("hardware", "bodyStructure", "hotFormedSteelRatio"),
    ("hardware", "bodyStructure", "frontBumperMaterial"),
    ("hardware", "bodyStructure", "rearBumperMaterial"),
    ("hardware", "batterySafety"),
    ("hardware", "batterySafety", "chemistry"),
    ("hardware", "batterySafety", "packProtection"),
    ("hardware", "batterySafety", "cellSupplier"),
    ("hardware", "batterySafety", "note"),
    ("safetyTags",),
    ("groupAdvice", "oneLiner"),
    ("groupAdvice", "consensusLevel"),
    ("groupAdvice", "recommendedTrim"),
    ("groupAdvice", "highlights"),
    ("groupAdvice", "pitfalls"),
})
_WORKBENCH_VERIFIED_SAFETY_BLOCK_CODES = frozenset({
    "VERIFIED_FIELD",
    "SAFETY_FIELD_REMOVED",
    "SAFETY_TYPE_CHANGED",
})

# Exact schema whitelist matching src/types/car.ts and scripts/validate_cars.py.
ALLOWED_CAR_KEYS = frozenset({
    "id", "brand", "model", "code", "imageUrl", "energyType", "bodyType", "silhouette",
    "dataSourceType", "dataSourceNote", "verificationStatus", "verificationSource",
    "pinPriority", "syncedAt", "verifiedAt", "price", "safetyTags", "keywords", "safetyProfile",
    "crashTests", "hardware", "groupAdvice", "referenceLinks", "evidenceImages", "contributors",
})
ALLOWED_PRICE_KEYS = frozenset({"msrpMin", "msrpMax", "referenceOtdMin", "referenceOtdMax", "note", "quotes"})
ALLOWED_QUOTE_KEYS = frozenset({"date", "source", "priceText", "conditions"})
ALLOWED_HARDWARE_KEYS = frozenset({"airbags", "seatbelts", "bodyStructure", "activeSafety", "batterySafety"})
ALLOWED_AIRBAG_KEYS = frozenset({"baseCount", "testedCount", "curtainStandard", "curtainType", "knee", "center", "rearSide", "note"})
ALLOWED_SEATBELT_KEYS = frozenset({"front", "rear"})
ALLOWED_SEATBELT_ROW_KEYS = frozenset({"type", "dlt", "trimWarning", "note"})
ALLOWED_BODY_KEYS = frozenset({"highStrengthSteelRatio", "hotFormedSteelRatio", "frontBumperMaterial", "rearBumperMaterial"})
ALLOWED_ACTIVE_SAFETY_KEYS = frozenset({"aebStandard", "l2Standard", "blindSpotWarning"})
ALLOWED_BATTERY_KEYS = frozenset({"chemistry", "packProtection", "cellSupplier", "note"})
ALLOWED_GROUP_ADVICE_KEYS = frozenset({"oneLiner", "consensusLevel", "recommendedTrim", "highlights", "pitfalls"})
ALLOWED_CRASH_TEST_KEYS = frozenset({
    "agency", "testYear", "protocolVersion", "testedTrim", "trimWarning",
    "domesticDiffNote", "summary", "ncapScores", "iihsSummary", "details", "reportUrl",
})
ALLOWED_CIASI_SUMMARY_KEYS = frozenset({"crashworthinessAndRepair", "occupantSafety", "pedestrianSafety", "safetyAssist"})
ALLOWED_NCAP_KEYS = frozenset({"stars", "overallRate", "occupantRate", "childOccupantRate", "pedestrianRate", "activeSafetyRate"})
ALLOWED_IIHS_KEYS = frozenset({"award", "smallOverlapFront", "moderateOverlapFront", "sideImpact", "crashPrevention", "headlights"})
ALLOWED_CIASI_DETAILS_KEYS = frozenset({
    "driverSmallOverlap25", "passengerSmallOverlap25", "sideImpact", "roofStrength",
    "whiplashSeats", "aebCarToCar", "aebVulnerableRoadUsers", "additionalNotes",
})
ALLOWED_REF_LINK_KEYS = frozenset({"label", "url", "type"})
ALLOWED_EVIDENCE_IMG_KEYS = frozenset({"url", "caption", "category", "source"})
ALLOWED_CONTRIBUTOR_KEYS = frozenset({"name", "items", "date"})

VALID_SILHOUETTES = frozenset({"sedan", "fastback", "shooting-brake", "hatchback", "suv", "mpv"})

# Strictest v1 low-risk allowed fields on existing unverified cars only.
V1_LOW_RISK_CAR_TOP_KEYS = frozenset({
    "price", "keywords", "dataSourceNote", "silhouette", "pinPriority", "syncedAt",
    "referenceLinks", "evidenceImages",
})
LOCKED_VERIFICATION_KEYS = frozenset({"verificationStatus", "verificationSource", "verifiedAt", "contributors"})
KNOWN_STRUCT_DIFF_KINDS = frozenset({"metadata", "order", "car_added", "car_removed", "car_field", "image"})
KNOWN_NONBLOCKING_CHANGE_CODES = frozenset({
    "CATALOG", "FORMATTING", "FIELD", "IMAGE_ADDED", "SAFETY", "NEW_SAFETY",
    "CAR_ADDED", "REPORT_ADDED", "REPORT_ORDER_OR_SET", "ORDER",
})
FROZEN_DIFF_REQUIRED_KEYS = frozenset({
    "changes",
    "structuralDiffs",
    "riskClass",
    "blockingCodes",
    "affectedCars",
    "safetyTouchedCars",
    "clearedFields",
})
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def build_canonical_frozen_diff(
    *,
    changes: list[dict[str, Any]],
    structural_diffs: list[dict[str, Any]],
    risk_class: str,
    blocking_codes: list[str],
    affected_cars: list[str],
    safety_touched_cars: list[str],
    cleared_fields: dict[str, list[str]],
) -> dict[str, Any]:
    """P1-R2-03: Single authoritative canonical frozen diff structure used across
    generation, persistence, SHA-256 digest computation, review verification, and export verification."""
    return {
        "changes": list(changes),
        "structuralDiffs": list(structural_diffs),
        "riskClass": str(risk_class),
        "blockingCodes": sorted(str(c) for c in blocking_codes),
        "affectedCars": sorted(str(c) for c in affected_cars),
        "safetyTouchedCars": sorted(str(c) for c in safety_touched_cars),
        "clearedFields": {
            str(k): sorted(str(cid) for cid in v)
            for k, v in sorted(cleared_fields.items())
        },
    }


def validate_frozen_diff_structure(obj: Any) -> tuple[bool, str]:
    """P1-R2-03: Strict exact-schema verification of frozen diff payload.
    Rejects missing required keys, unknown extra keys, or malformed field types."""
    if not isinstance(obj, dict):
        return False, "Frozen diff payload must be a JSON object"
    keys = set(obj.keys())
    missing = sorted(FROZEN_DIFF_REQUIRED_KEYS - keys)
    if missing:
        return False, f"Frozen diff payload missing required field(s): {', '.join(missing)}"
    unknown = sorted(keys - FROZEN_DIFF_REQUIRED_KEYS)
    if unknown:
        return False, f"Frozen diff payload contains unknown field(s): {', '.join(unknown)}"
    if not isinstance(obj["changes"], list) or any(not isinstance(item, dict) for item in obj["changes"]):
        return False, "Frozen diff 'changes' must be a list of objects"
    if not isinstance(obj["structuralDiffs"], list) or any(not isinstance(item, dict) for item in obj["structuralDiffs"]):
        return False, "Frozen diff 'structuralDiffs' must be a list of objects"
    if not isinstance(obj["riskClass"], str) or not obj["riskClass"].strip():
        return False, "Frozen diff 'riskClass' must be a non-empty string"
    for str_list_key in ("blockingCodes", "affectedCars", "safetyTouchedCars"):
        val = obj[str_list_key]
        if not isinstance(val, list) or any(not isinstance(item, str) for item in val):
            return False, f"Frozen diff '{str_list_key}' must be a list of strings"
    cleared = obj["clearedFields"]
    if not isinstance(cleared, dict):
        return False, "Frozen diff 'clearedFields' must be an object"
    for k, v in cleared.items():
        if not isinstance(k, str) or not isinstance(v, list) or any(not isinstance(cid, str) for cid in v):
            return False, "Frozen diff 'clearedFields' must map strings to lists of strings"
    return True, ""


def _check_regular_file(path: Path) -> None:
    check_no_links_in_path(path, allow_missing_leaf=False)
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise WorkbenchError(500, "UNTRUSTED_RULE_FILE", f"Non-regular rule file rejected: {path.name}")


def _working_rule_matches(path: Path, pinned: bytes) -> bool:
    _check_regular_file(path)
    current = path.read_bytes()
    # Windows Git checkouts may differ from the original blob only in CRLF.
    return current == pinned or current.replace(b"\r\n", b"\n") == pinned.replace(b"\r\n", b"\n")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _minimal_subprocess_env() -> dict[str, str]:
    keep = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "PROGRAMDATA", "WINDIR", "COMSPEC",
            "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "LC_ALL")
    return {k: os.environ[k] for k in keep if k in os.environ}


def _git_in_repo(repo_root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    env = _minimal_subprocess_env()
    env["GIT_TERMINAL_PROMPT"] = "0"
    kwargs: dict[str, Any] = {
        "cwd": str(repo_root),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "env": env,
        "timeout": 60,
        "check": False,
    }
    if stdin is None:
        kwargs["stdin"] = subprocess.DEVNULL
    else:
        kwargs["input"] = stdin
    proc = subprocess.run(["git", "--no-replace-objects", *args], **kwargs)
    if proc.returncode != 0:
        raise WorkbenchError(500, "GIT_READ_FAILED", f"Git read failed for {args[0] if args else 'command'}")
    return proc.stdout


def _check_allowed_keys(obj: Any, allowed: frozenset[str], path: str) -> None:
    if not isinstance(obj, dict):
        raise WorkbenchError(400, "VALIDATION_ERROR", f"{path} must be an object")
    unknown = sorted(set(obj.keys()) - allowed)
    if unknown:
        raise WorkbenchError(
            400,
            "UNKNOWN_FIELD",
            f"Unknown field(s) at {path}: {', '.join(unknown)}",
            {"path": path, "unknownFields": unknown},
        )


def _reject_nonfinite_numbers(obj: Any, path: str = "car") -> None:
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        raise WorkbenchError(400, "VALIDATION_ERROR", f"Non-finite number at {path}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _reject_nonfinite_numbers(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _reject_nonfinite_numbers(item, f"{path}[{idx}]")


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def _preserve_base_numeric_repr(candidate: Any, base: Any) -> Any:
    """Preserve untouched float/int representation from base catalog when numeric values are equal
    (e.g. browser JSON.stringify serializes 75.0 as 75), without altering bools or real edits."""
    if _is_finite_number(candidate) and _is_finite_number(base) and candidate == base:
        return base
    if type(candidate) is dict and type(base) is dict:
        return {
            k: (_preserve_base_numeric_repr(v, base[k]) if k in base else v)
            for k, v in candidate.items()
        }
    if type(candidate) is list and type(base) is list and len(candidate) == len(base):
        return [_preserve_base_numeric_repr(c_item, b_item) for c_item, b_item in zip(candidate, base)]
    return candidate


def _is_nonempty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _is_valid_iso_date(val: Any) -> bool:
    if not isinstance(val, str) or not ISO_DATE_RE.fullmatch(val):
        return False
    try:
        datetime.strptime(val, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def validate_candidate_data_contract(car: dict[str, Any]) -> list[str]:
    """P1-7: Complete TypeScript CarModel data contract validation beyond validate_cars.py.
    Returns list of contract errors; any error marks submission as validation_failed."""
    errors: list[str] = []
    cid = str(car.get("id") or "<missing>")
    for req_str in ("brand", "model", "code"):
        if not _is_nonempty_str(car.get(req_str)):
            errors.append(f"[Contract] {cid}: '{req_str}' must be a non-empty string")
    if "imageUrl" not in car:
        errors.append(f"[Contract] {cid}: imageUrl is required (use null for no cover)")

    if "silhouette" in car and (not isinstance(car["silhouette"], str) or car["silhouette"] not in VALID_SILHOUETTES):
        errors.append(f"[Contract] {cid}: invalid silhouette {car['silhouette']!r}")
    if "pinPriority" in car and type(car["pinPriority"]) is not int:
        errors.append(f"[Contract] {cid}: pinPriority must be integer")
    if "syncedAt" in car and not _is_valid_iso_date(car["syncedAt"]):
        errors.append(f"[Contract] {cid}: syncedAt must be YYYY-MM-DD")
    if "dataSourceNote" in car and not isinstance(car["dataSourceNote"], str):
        errors.append(f"[Contract] {cid}: dataSourceNote must be string")

    kws = car.get("keywords")
    if not isinstance(kws, list) or any(not _is_nonempty_str(k) for k in kws):
        errors.append(f"[Contract] {cid}: keywords must be array of non-empty strings")

    price = car.get("price") or {}
    if "quotes" in price:
        quotes = price["quotes"]
        if not isinstance(quotes, list):
            errors.append(f"[Contract] {cid}: price.quotes must be an array")
        else:
            for idx, q in enumerate(quotes):
                if not isinstance(q, dict):
                    errors.append(f"[Contract] {cid}: price.quotes[{idx}] must be an object")
                    continue
                for qfield in ("date", "source", "priceText", "conditions"):
                    if not _is_nonempty_str(q.get(qfield)):
                        errors.append(
                            f"[Contract] {cid}: price.quotes[{idx}].{qfield} is required non-empty string"
                        )

    ref_links = car.get("referenceLinks") or []
    for idx, lk in enumerate(ref_links):
        if not _is_nonempty_str(lk.get("label")):
            errors.append(f"[Contract] {cid}: referenceLinks[{idx}].label must be non-empty string")

    ev_imgs = car.get("evidenceImages") or []
    for idx, ev in enumerate(ev_imgs):
        if "source" in ev and not isinstance(ev["source"], str):
            errors.append(f"[Contract] {cid}: evidenceImages[{idx}].source must be string")

    advice = car.get("groupAdvice") or {}
    for arr_key in ("highlights", "pitfalls"):
        arr = advice.get(arr_key)
        if not isinstance(arr, list) or any(not isinstance(it, str) for it in arr):
            errors.append(f"[Contract] {cid}: groupAdvice.{arr_key} must be array of strings")

    hw = car.get("hardware") or {}
    bat = hw.get("batterySafety")
    if bat is not None:
        if not isinstance(bat, dict):
            errors.append(f"[Contract] {cid}: hardware.batterySafety must be object or null")
        else:
            for bfield in ("chemistry", "packProtection"):
                if not _is_nonempty_str(bat.get(bfield)):
                    errors.append(f"[Contract] {cid}: hardware.batterySafety.{bfield} must be non-empty string")
            for opt_b in ("cellSupplier", "note"):
                if opt_b in bat and not isinstance(bat[opt_b], str):
                    errors.append(f"[Contract] {cid}: hardware.batterySafety.{opt_b} must be string")

    for idx, contrib in enumerate(car.get("contributors") or []):
        if not _is_nonempty_str(contrib.get("name")):
            errors.append(f"[Contract] {cid}: contributors[{idx}].name must be a non-empty string")
        items = contrib.get("items")
        if not isinstance(items, list) or not items or not all(map(_is_nonempty_str, items)):
            errors.append(f"[Contract] {cid}: contributors[{idx}].items must be a non-empty list of non-empty strings")
        if "date" in contrib and not _is_valid_iso_date(contrib["date"]):
            errors.append(f"[Contract] {cid}: contributors[{idx}].date must be YYYY-MM-DD")

    return errors


def _lock_reports(car: dict, base: dict | None) -> None:
    expected = base["crashTests"] if base is not None else []
    actual = car.get("crashTests")
    _reject_nonfinite_numbers(actual)
    normalized = _preserve_base_numeric_repr(actual, expected)
    if json.dumps(normalized, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True, allow_nan=False):
        raise WorkbenchError(400, "LOCKED_FIELD", "crashTests is read-only", {"field": "crashTests"})


def _lock_profile(car: dict, base: dict | None) -> None:
    # Only the pinned guard may establish the base structure. Comparing JSON
    # bytes also distinguishes absent/null, integers/floats and true/1.
    base = base or {}
    if "safetyProfile" not in car and "safetyProfile" not in base:
        return
    profile = car.get("safetyProfile")
    if (not isinstance(profile, dict) or type(profile.get("schemaVersion")) is not int
            or profile["schemaVersion"] != 1
            or not all(isinstance(profile.get(k), dict) and profile[k] for k in ("versions", "sources", "claims"))
            or json.dumps(profile, sort_keys=True, allow_nan=False)
            != json.dumps(base.get("safetyProfile"), sort_keys=True, allow_nan=False)):
        raise WorkbenchError(400, "LOCKED_FIELD", "safetyProfile is read-only", {"field": "safetyProfile"})


def validate_car_payload_strict(
    car: Any,
    *,
    kind: str,
    target_car_id: str,
    base_car: dict[str, Any] | None,
    staged_evidence_urls: set[str],
    submission_mode: str = "standard",
    allowed_reference_domains: tuple[str, ...] = DEFAULT_ALLOWED_REFERENCE_DOMAINS,
) -> dict[str, Any]:
    """Validate candidate car payload against strict schema, path safety, locked fields, and HTTPS domain rules."""
    if submission_mode not in ("standard", "high_risk_proposal"):
        raise WorkbenchError(400, "VALIDATION_ERROR", "submissionMode must be 'standard' or 'high_risk_proposal'")
    _reject_nonfinite_numbers(car)
    _check_allowed_keys(car, ALLOWED_CAR_KEYS, "car")
    _lock_profile(car, None if kind == "new_car" else base_car)

    cid = car.get("id")
    if not isinstance(cid, str) or not CAR_ID_RE.fullmatch(cid):
        raise WorkbenchError(400, "VALIDATION_ERROR", "car.id must match ^[a-z0-9][a-z0-9-]{1,80}$")
    if cid != target_car_id:
        raise WorkbenchError(400, "CROSS_CAR_PATH", "car.id must match targetCarId")

    _check_allowed_keys(car.get("price"), ALLOWED_PRICE_KEYS, "car.price")
    quotes = car["price"].get("quotes")
    if quotes is not None:
        if not isinstance(quotes, list):
            raise WorkbenchError(400, "VALIDATION_ERROR", "car.price.quotes must be an array")
        for idx, q in enumerate(quotes):
            _check_allowed_keys(q, ALLOWED_QUOTE_KEYS, f"car.price.quotes[{idx}]")

    hw = car.get("hardware")
    _check_allowed_keys(hw, ALLOWED_HARDWARE_KEYS, "car.hardware")
    _check_allowed_keys(hw.get("airbags"), ALLOWED_AIRBAG_KEYS, "car.hardware.airbags")
    sb = hw.get("seatbelts")
    _check_allowed_keys(sb, ALLOWED_SEATBELT_KEYS, "car.hardware.seatbelts")
    _check_allowed_keys(sb.get("front"), ALLOWED_SEATBELT_ROW_KEYS, "car.hardware.seatbelts.front")
    _check_allowed_keys(sb.get("rear"), ALLOWED_SEATBELT_ROW_KEYS, "car.hardware.seatbelts.rear")
    _check_allowed_keys(hw.get("bodyStructure"), ALLOWED_BODY_KEYS, "car.hardware.bodyStructure")
    _check_allowed_keys(hw.get("activeSafety"), ALLOWED_ACTIVE_SAFETY_KEYS, "car.hardware.activeSafety")
    if hw.get("batterySafety") is not None:
        _check_allowed_keys(hw.get("batterySafety"), ALLOWED_BATTERY_KEYS, "car.hardware.batterySafety")

    _check_allowed_keys(car.get("groupAdvice"), ALLOWED_GROUP_ADVICE_KEYS, "car.groupAdvice")

    _lock_reports(car, base_car if kind == "edit_car" else None)
    crash_tests = car.get("crashTests")
    if not isinstance(crash_tests, list):
        raise WorkbenchError(400, "VALIDATION_ERROR", "car.crashTests must be an array")
    for idx, test in enumerate(crash_tests):
        _check_allowed_keys(test, ALLOWED_CRASH_TEST_KEYS, f"car.crashTests[{idx}]")
        if "summary" in test and test["summary"] is not None:
            _check_allowed_keys(test["summary"], ALLOWED_CIASI_SUMMARY_KEYS, f"car.crashTests[{idx}].summary")
        if "ncapScores" in test and test["ncapScores"] is not None:
            _check_allowed_keys(test["ncapScores"], ALLOWED_NCAP_KEYS, f"car.crashTests[{idx}].ncapScores")
        if "iihsSummary" in test and test["iihsSummary"] is not None:
            _check_allowed_keys(test["iihsSummary"], ALLOWED_IIHS_KEYS, f"car.crashTests[{idx}].iihsSummary")
        if "details" in test and test["details"] is not None:
            _check_allowed_keys(test["details"], ALLOWED_CIASI_DETAILS_KEYS, f"car.crashTests[{idx}].details")
        rurl = test.get("reportUrl")
        if rurl is not None and rurl != "":
            validate_external_reference_url(
                rurl,
                field_name=f"car.crashTests[{idx}].reportUrl",
                allowed_domains=allowed_reference_domains,
            )

    ref_links = car.get("referenceLinks")
    if not isinstance(ref_links, list):
        raise WorkbenchError(400, "VALIDATION_ERROR", "car.referenceLinks must be an array")
    base_ref_urls = {
        lk.get("url") for lk in (base_car.get("referenceLinks") or []) if isinstance(lk, dict)
    } if base_car else set()
    for idx, lk in enumerate(ref_links):
        _check_allowed_keys(lk, ALLOWED_REF_LINK_KEYS, f"car.referenceLinks[{idx}]")
        if not isinstance(lk.get("type"), str) or lk["type"] not in VALID_REF_TYPES:
            raise WorkbenchError(400, "VALIDATION_ERROR", f"Invalid referenceLinks[{idx}].type")
        if not isinstance(lk.get("label"), str) or not lk["label"].strip():
            raise WorkbenchError(400, "VALIDATION_ERROR", f"referenceLinks[{idx}].label must be non-empty")
        # Validate every newly added or modified external URL against positive HTTPS domain allowlist.
        if not isinstance(lk.get("url"), str) or lk["url"] not in base_ref_urls:
            validate_external_reference_url(
                lk.get("url"),
                field_name=f"car.referenceLinks[{idx}].url",
                official_spec=lk.get("type") == "official-spec",
                allowed_domains=allowed_reference_domains,
            )

    if "imageUrl" not in car:
        raise WorkbenchError(400, "VALIDATION_ERROR", "imageUrl is required (use null for no cover)")
    image_url = car["imageUrl"]
    expected_car_img = f"/images/cars/{cid}.webp"
    # Only preserve an existing same-car cache version verbatim, never add or edit it here.
    base_image = (base_car.get("imageUrl") if kind == "edit_car" and base_car and base_car.get("id") == cid
                  else None)
    if isinstance(base_image, str) and re.fullmatch(re.escape(expected_car_img) + r"\?v=[0-9]+", base_image):
        if image_url != base_image:
            raise WorkbenchError(400, "CROSS_CAR_PATH", "Versioned imageUrl must match the original cover")
    elif image_url is not None and image_url != expected_car_img:
        raise WorkbenchError(400, "CROSS_CAR_PATH", f"imageUrl must be null or exact '{expected_car_img}'")

    base_evidence_urls = {
        item["url"]
        for item in (base_car.get("evidenceImages") or [])
        if isinstance(item, dict) and isinstance(item.get("url"), str)
    } if base_car else set()

    evidence_imgs = car.get("evidenceImages")
    if evidence_imgs is not None:
        if not isinstance(evidence_imgs, list):
            raise WorkbenchError(400, "VALIDATION_ERROR", "car.evidenceImages must be an array")
        for idx, ev in enumerate(evidence_imgs):
            _check_allowed_keys(ev, ALLOWED_EVIDENCE_IMG_KEYS, f"car.evidenceImages[{idx}]")
            ev_url = ev.get("url")
            if not isinstance(ev_url, str):
                raise WorkbenchError(400, "VALIDATION_ERROR", f"evidenceImages[{idx}].url must be string")
            m = CANONICAL_EVIDENCE_URL_RE.fullmatch(ev_url)
            if not m:
                raise WorkbenchError(400, "CROSS_CAR_PATH", f"Unsafe or non-canonical evidence URL: {ev_url}")
            if m.group(1) != cid:
                raise WorkbenchError(400, "CROSS_CAR_PATH", f"Cross-car evidence path rejected: {ev_url} does not belong to {cid}")
            if ev_url not in base_evidence_urls and ev_url not in staged_evidence_urls:
                raise WorkbenchError(400, "UNSTAGED_EVIDENCE_PATH", f"New evidence image must be uploaded via secure pipeline: {ev_url}")
            if not isinstance(ev.get("caption"), str) or not ev["caption"].strip():
                raise WorkbenchError(400, "VALIDATION_ERROR", f"evidenceImages[{idx}].caption required")
            cat = ev.get("category")
            if cat is not None and (not isinstance(cat, str) or cat not in VALID_EVIDENCE_CATEGORIES):
                raise WorkbenchError(400, "VALIDATION_ERROR", f"Invalid evidenceImages[{idx}].category")

    contributors = car.get("contributors")
    if contributors is not None:
        if not isinstance(contributors, list):
            raise WorkbenchError(400, "VALIDATION_ERROR", "car.contributors must be an array")
        for idx, contrib in enumerate(contributors):
            _check_allowed_keys(contrib, ALLOWED_CONTRIBUTOR_KEYS, f"car.contributors[{idx}]")

    vstatus = car.get("verificationStatus")
    if "verifiedAt" in car:
        vat = car["verifiedAt"]
        if vstatus == "unverified":
            raise WorkbenchError(400, "LOCKED_FIELD", "verifiedAt must be omitted on unverified cars", {"field": "verifiedAt"})
        if not _is_valid_iso_date(vat):
            raise WorkbenchError(400, "LOCKED_FIELD", "verifiedAt must be a valid YYYY-MM-DD date or omitted")

    if kind == "new_car":
        if vstatus != "unverified":
            raise WorkbenchError(400, "LOCKED_FIELD", "New cars must have verificationStatus='unverified'")
        if "verifiedAt" in car:
            raise WorkbenchError(400, "LOCKED_FIELD", "New cars must omit verifiedAt")
        if "verificationSource" in car:
            raise WorkbenchError(400, "LOCKED_FIELD", "New cars must omit locked verificationSource")
        if car.get("contributors"):
            raise WorkbenchError(400, "LOCKED_FIELD", "New cars must not set locked contributors directly")
    else:
        assert base_car is not None
        if car.get("verifiedAt") != base_car.get("verifiedAt") or ("verifiedAt" in car) != ("verifiedAt" in base_car):
            if not (submission_mode == "high_risk_proposal" and car.get("verificationStatus") == "unverified" and "verifiedAt" not in car):
                raise WorkbenchError(400, "LOCKED_FIELD", "verifiedAt is locked and cannot be directly modified")
        if submission_mode == "standard":
            for locked_key in LOCKED_VERIFICATION_KEYS:
                if (locked_key in car) != (locked_key in base_car) or car.get(locked_key) != base_car.get(locked_key):
                    raise WorkbenchError(400, "LOCKED_FIELD", f"Field '{locked_key}' is locked in standard editing mode", {"field": locked_key})

    return car


@dataclass(frozen=True)
class EvaluationResult:
    base_commit: str
    base_catalog_raw_sha256: str
    base_catalog_json_sha256: str
    base_car_sha256: str | None
    rules_digests: dict[str, str]
    candidate_updated_at: str
    candidate_raw_bytes: bytes
    candidate_raw_sha256: str
    candidate_json_sha256: str
    candidate_images_manifest: list[list[Any]]
    candidate_images_manifest_sha256: str
    validation_ok: bool
    validation_errors: list[str]
    validation_warnings: list[str]
    changes: list[dict[str, Any]]
    structural_diffs: list[dict[str, Any]]
    structural_diffs_sha256: str
    affected_cars: list[str]
    blocking_codes: list[str]
    safety_touched_cars: list[str]
    cleared_fields: dict[str, list[str]]
    risk_class: str
    risk_reasons: list[str]
    eligible_03c_scopes: list[str]
    frozen_diff: dict[str, Any]
    diff_sha256: str


class TrustedRulesEngine:
    """P1-6: Reads & pins the 4 trusted rule files directly from Git baseCommit tree,
    materializes verified read-only immutable copies into runtime_dir/trusted_rules/,
    executes ONLY those verified bytes, and rejects working-tree tampering fail-closed."""

    def __init__(self, repo_root: Path, base_commit: str, trusted_rules_cache_dir: Path) -> None:
        # R2-09: Verify raw paths and existing ancestors BEFORE resolving symlinks/junctions!
        check_no_links_in_path(repo_root, allow_missing_leaf=False)
        check_no_links_in_path(trusted_rules_cache_dir, allow_missing_leaf=True)
        self.repo_root = repo_root.resolve()
        self.base_commit = base_commit
        self._legacy_version_absence: set[str] = set()
        self.trusted_rules_cache_dir = trusted_rules_cache_dir.resolve()

        # 1) Read exact rule bytes from trusted Git baseCommit tree (NEVER mutable working tree).
        self._trusted_rule_bytes = self._read_rules_from_git_commit(self.repo_root, base_commit)
        self.pinned_rules_digests: dict[str, str] = {
            rel: _sha256_bytes(raw) for rel, raw in sorted(self._trusted_rule_bytes.items())
        }
        # 2) Materialize verified immutable copies into private read-only directory.
        self._materialized_paths: dict[str, Path] = self._materialize_verified_rules()
        # 3) Load catalog_guard exclusively from the materialized verified file.
        self._guard = self._load_trusted_catalog_guard()

    @staticmethod
    def _read_rules_from_git_commit(repo_root: Path, rev: str) -> dict[str, bytes]:
        result: dict[str, bytes] = {}
        for rel in (*TRUSTED_RULE_FILES, *SHARED_RULE_FILES, VERSION_RULE):
            raw_tree = _git_in_repo(repo_root, "ls-tree", "-z", rev, "--", rel)
            rows = [r for r in raw_tree.split(b"\0") if r]
            if rel in SHARED_RULE_FILES and not rows and b"shared_rules.py" not in result["scripts/catalog_guard.py"]:
                continue  # Older trusted guards predate shared_rules SSOT.
            if rel == VERSION_RULE and not rows and b'VERSIONS = "src/data/versions.json"' not in result["scripts/catalog_guard.py"]:
                continue  # Older trusted guards predate version files.
            if len(rows) != 1:
                raise WorkbenchError(500, "UNTRUSTED_RULE_FILE", f"Missing trusted rule in {rev[:12]}: {rel}")
            info, name = rows[0].split(b"\t", 1)
            mode, kind, oid = info.split()
            if rel == VERSION_RULE and mode != b"100644":
                raise WorkbenchError(500, "UNTRUSTED_RULE_FILE", "Invalid version rule mode")
            if mode not in (b"100644", b"100755") or kind != b"blob" or name.decode("utf-8") != rel:
                raise WorkbenchError(500, "UNTRUSTED_RULE_FILE", f"Invalid Git rule blob in {rev[:12]}: {rel}")
            result[rel] = _git_in_repo(repo_root, "cat-file", "blob", oid.decode("ascii"))
        return result

    @classmethod
    def working_rule_changes(cls, repo_root: Path, rev: str) -> list[str]:
        """Read-only diagnostic. Never execute rules or create the runtime cache."""
        rules = cls._read_rules_from_git_commit(repo_root, rev)
        return [rel for rel, pinned in rules.items() if not _working_rule_matches(repo_root / rel, pinned)]

    def _materialize_verified_rules(self) -> dict[str, Path]:
        combined_sha = _sha256_bytes(
            json.dumps(self.pinned_rules_digests, sort_keys=True).encode("utf-8")
        )[:16]
        target_dir = self.trusted_rules_cache_dir / f"{self.base_commit[:12]}-{combined_sha}"
        target_dir.mkdir(parents=True, exist_ok=True)
        check_no_links_in_path(target_dir, allow_missing_leaf=False)

        paths: dict[str, Path] = {}
        for rel, content in self._trusted_rule_bytes.items():
            dest = target_dir / Path(rel).name
            if dest.exists():
                _check_regular_file(dest)
                if _sha256_bytes(dest.read_bytes()) != self.pinned_rules_digests[rel]:
                    raise WorkbenchError(
                        409,
                        "RULES_BASELINE_MISMATCH",
                        f"Materialized trusted rule file tampered: {dest.name}",
                    )
            else:
                dest.write_bytes(content)
                try:
                    os.chmod(dest, stat.S_IREAD)
                except OSError:
                    pass
            paths[rel] = dest
        return paths

    def verify_rules_unmodified(self) -> dict[str, str]:
        """Verify BOTH: (1) materialized verified bytes match pinned baseCommit digests, AND
        (2) repository working tree rule files match trusted baseCommit (reject tampered working tree!)."""
        for rel, expected_sha in self.pinned_rules_digests.items():
            mat_path = self._materialized_paths[rel]
            _check_regular_file(mat_path)
            if _sha256_bytes(mat_path.read_bytes()) != expected_sha:
                raise WorkbenchError(
                    409,
                    "RULES_BASELINE_MISMATCH",
                    f"Materialized verified rule file drifted: {rel}",
                )
            if not _working_rule_matches(self.repo_root / rel, self._trusted_rule_bytes[rel]):
                raise WorkbenchError(
                    409,
                    "RULES_BASELINE_MISMATCH",
                    f"Working tree rule file '{rel}' does not match trusted baseCommit {self.base_commit[:12]}; refusing fail-closed",
                )
        return dict(self.pinned_rules_digests)

    @property
    def executed_guard_path(self) -> Path:
        return self._materialized_paths["scripts/catalog_guard.py"]

    def _load_trusted_catalog_guard(self):
        guard_path = self._materialized_paths["scripts/catalog_guard.py"]
        _check_regular_file(guard_path)
        mod_name = f"_safecar_verified_catalog_guard_{self.pinned_rules_digests['scripts/catalog_guard.py'][:16]}"
        for extra_rel in (*SHARED_RULE_FILES, VERSION_RULE):
            if extra_rel in self.pinned_rules_digests:
                mod_name += "_" + self.pinned_rules_digests[extra_rel][:12]
        if mod_name in sys.modules:
            return sys.modules[mod_name]
        spec = importlib.util.spec_from_file_location(mod_name, str(guard_path))
        if spec is None or spec.loader is None:
            raise WorkbenchError(500, "RULE_ENGINE_LOAD_FAILED", "Unable to load verified catalog_guard.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if hasattr(module, "version_rules"):
            if VERSION_RULE not in self._materialized_paths:
                raise WorkbenchError(500, "UNTRUSTED_RULE_FILE", "Missing version rules")
            module.version_rules()  # Cache alongside this guard before a temporary materialization expires.
        sys.modules[mod_name] = module
        return module

    def current_head_commit(self) -> str:
        return _git_in_repo(self.repo_root, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()

    def read_git_files_and_modes(self, rev: str) -> tuple[dict[str, bytes], dict[str, str]]:
        paths = (self._guard.CATALOG, self._guard.IMAGES, VERSIONS)
        entries: dict[str, tuple[str, bytes]] = {}
        raw_tree = _git_in_repo(self.repo_root, "ls-tree", "-rz", rev, "--", *paths)
        for row in raw_tree.split(b"\0"):
            if not row:
                continue
            info, name = row.split(b"\t", 1)
            mode, kind, oid = info.split()
            if mode not in (b"100644", b"100755") or kind != b"blob":
                raise WorkbenchError(500, "BASE_TREE_INVALID", f"Non-regular Git entry in base tree: {name!r}")
            decoded = name.decode("utf-8")
            self._guard.check_path(decoded)
            if decoded.startswith(VERSIONS + "/") or (decoded == VERSIONS and
                    (mode != b"100644" or getattr(self._guard, "VERSIONS", None) != VERSIONS)):
                raise WorkbenchError(500, "BASE_TREE_INVALID", "Unsupported version catalog or mode")
            entries[decoded] = (mode.decode("ascii"), oid)

        # The repository may differ from the server's current working directory.
        if VERSIONS not in entries and rev not in self._legacy_version_absence:
            if (_git_in_repo(self.repo_root, "rev-parse", "--is-shallow-repository").strip() != b"false"
                    or _git_in_repo(self.repo_root, "log", "-1", "--full-history", "--format=%H",
                                    rev, "--", VERSIONS).strip()):
                raise WorkbenchError(409, "BASE_RECHECK_FAILED", "Cannot establish legacy version absence")
            if re.fullmatch(r"[a-f0-9]{40}", rev):
                self._legacy_version_absence.add(rev)

        batch_in = b"".join(oid + b"\n" for _, oid in entries.values())
        stream = BytesIO(_git_in_repo(self.repo_root, "cat-file", "--batch", stdin=batch_in))
        files: dict[str, bytes] = {}
        modes: dict[str, str] = {}
        for name, (mode, oid) in entries.items():
            actual, kind, size = stream.readline().split()
            data = stream.read(int(size))
            if actual != oid or kind != b"blob" or len(data) != int(size) or stream.read(1) != b"\n":
                raise WorkbenchError(500, "BASE_TREE_INVALID", f"Incomplete Git blob: {name}")
            files[name] = data
            modes[name] = mode
        return files, modes

    def read_base_snapshot(self, rev: str | None = None) -> tuple[dict[str, Any], dict[str, bytes], dict[str, str]]:
        target_rev = rev or self.base_commit
        files, modes = self.read_git_files_and_modes(target_rev)
        snap = self._guard.snapshot(files, target_rev)
        if "safetyProfile" not in self._guard.SAFETY and any(
            "safetyProfile" in item["record"] for item in snap["cars"].values()
        ):
            raise WorkbenchError(409, "RULES_BASELINE_MISMATCH", "Pinned rules do not support safetyProfile")
        return snap, files, modes

    def read_base_catalog_object(self, rev: str | None = None) -> dict[str, Any]:
        _, files, _ = self.read_base_snapshot(rev)
        return self._guard.loads_strict(files[self._guard.CATALOG])

    def _run_trusted_validate_cars(
        self,
        candidate_files: dict[str, bytes],
    ) -> tuple[bool, list[str], list[str]]:
        """Execute exact verified bytes of validate_cars.py + discontinued_blacklist.json from baseCommit in an isolated temp dir."""
        validate_bytes = self._materialized_paths["scripts/validate_cars.py"].read_bytes()
        blacklist_bytes = self._materialized_paths["scripts/discontinued_blacklist.json"].read_bytes()
        if _sha256_bytes(validate_bytes) != self.pinned_rules_digests["scripts/validate_cars.py"]:
            raise WorkbenchError(409, "RULES_BASELINE_MISMATCH", "Verified validate_cars.py bytes tampered")
        if _sha256_bytes(blacklist_bytes) != self.pinned_rules_digests["scripts/discontinued_blacklist.json"]:
            raise WorkbenchError(409, "RULES_BASELINE_MISMATCH", "Verified discontinued_blacklist.json bytes tampered")

        with tempfile.TemporaryDirectory(prefix="safecar-wb-validate-") as tmp:
            tmp_root = Path(tmp)
            scripts_dir = tmp_root / "scripts"
            scripts_dir.mkdir(parents=True, exist_ok=True)
            (scripts_dir / "validate_cars.py").write_bytes(validate_bytes)
            (scripts_dir / "discontinued_blacklist.json").write_bytes(blacklist_bytes)
            for rel in SHARED_RULE_FILES:
                if rel in self._materialized_paths:
                    shared_bytes = self._materialized_paths[rel].read_bytes()
                    if _sha256_bytes(shared_bytes) != self.pinned_rules_digests[rel]:
                        raise WorkbenchError(409, "RULES_BASELINE_MISMATCH", f"Verified {Path(rel).name} bytes tampered")
                    (scripts_dir / Path(rel).name).write_bytes(shared_bytes)

            for rel_path, content in candidate_files.items():
                self._guard.check_path(rel_path)
                target = (tmp_root / rel_path).resolve()
                if not target.is_relative_to(tmp_root.resolve()):
                    raise WorkbenchError(400, "CROSS_CAR_PATH", f"Path escapes isolated validation root: {rel_path}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)

            proc = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", str(scripts_dir / "validate_cars.py")],
                cwd=str(tmp_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=_minimal_subprocess_env(),
                timeout=60,
                check=False,
            )
            stdout_text = proc.stdout.decode("utf-8", errors="replace")
            stderr_text = proc.stderr.decode("utf-8", errors="replace")

        errors: list[str] = []
        warnings: list[str] = []
        for line in stderr_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("- "):
                errors.append(stripped[2:])
            elif stripped and not stripped.startswith("[FAIL]"):
                errors.append(stripped)
        for line in stdout_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("- "):
                warnings.append(stripped[2:])

        if proc.returncode != 0 and not errors:
            errors.append(f"validate_cars.py exited with status {proc.returncode}")
        return proc.returncode == 0, errors, warnings

    def evaluate_candidate(
        self,
        *,
        kind: str,
        target_car_id: str,
        car_payload: dict[str, Any],
        staged_images: dict[str, bytes],
        candidate_updated_at: str | None = None,
        base_commit: str | None = None,
    ) -> EvaluationResult:
        """Synthesize candidate cars.json + staged images, run verified catalog_guard + validate_cars + contract checks."""
        rules_digests = self.verify_rules_unmodified()
        rev = base_commit or self.base_commit
        base_snap, base_files, base_modes = self.read_base_snapshot(rev)
        catalog_obj = self._guard.loads_strict(base_files[self._guard.CATALOG])

        cars_list: list[dict[str, Any]] = catalog_obj["cars"]
        base_car_entry = base_snap["cars"].get(target_car_id)
        _lock_profile(car_payload, base_car_entry["record"] if base_car_entry else None)
        _lock_reports(car_payload, base_car_entry["record"] if base_car_entry else None)
        base_car_sha256 = base_car_entry["sha256"] if base_car_entry else None

        if kind == "edit_car":
            if base_car_entry is None:
                raise WorkbenchError(404, "NOT_FOUND", f"Target car '{target_car_id}' not found in base catalog")
            effective_payload = _preserve_base_numeric_repr(car_payload, base_car_entry["record"])
            replaced = False
            new_cars = []
            for item in cars_list:
                if item["id"] == target_car_id:
                    new_cars.append(effective_payload)
                    replaced = True
                else:
                    new_cars.append(item)
            if not replaced:
                raise WorkbenchError(404, "NOT_FOUND", f"Target car '{target_car_id}' not found in base catalog")
            catalog_obj["cars"] = new_cars
        elif kind == "new_car":
            if base_car_entry is not None:
                raise WorkbenchError(400, "VALIDATION_ERROR", f"Car '{target_car_id}' already exists in base catalog")
            catalog_obj["cars"] = [*cars_list, car_payload]
        else:
            raise WorkbenchError(400, "VALIDATION_ERROR", f"Unsupported submission kind: {kind}")

        updated_at = candidate_updated_at or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if not ISO_DATE_RE.fullmatch(updated_at):
            raise WorkbenchError(400, "VALIDATION_ERROR", "candidate_updated_at must be YYYY-MM-DD")
        catalog_obj["updatedAt"] = updated_at

        candidate_raw_bytes = (
            json.dumps(catalog_obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        ).encode("utf-8")

        candidate_files = dict(base_files)
        candidate_modes = dict(base_modes)
        candidate_files[self._guard.CATALOG] = candidate_raw_bytes
        candidate_modes[self._guard.CATALOG] = "100644"

        for rel_path, img_bytes in sorted(staged_images.items()):
            self._guard.check_path(rel_path)
            if rel_path in base_files:
                raise WorkbenchError(400, "IMAGE_COLLISION", f"Staged image collides with existing file: {rel_path}")
            candidate_files[rel_path] = img_bytes
            candidate_modes[rel_path] = "100644"

        try:
            cand_snap = self._guard.snapshot(candidate_files, None)
        except Exception as exc:
            cand_json_sha = _sha256_bytes(self._guard.encoded(catalog_obj))
            failed_frozen_diff = build_canonical_frozen_diff(
                changes=[],
                structural_diffs=[],
                risk_class="validation_failed",
                blocking_codes=[],
                affected_cars=[target_car_id],
                safety_touched_cars=[],
                cleared_fields={},
            )
            return EvaluationResult(
                base_commit=rev,
                base_catalog_raw_sha256=base_snap["rawSha256"],
                base_catalog_json_sha256=base_snap["jsonSha256"],
                base_car_sha256=base_car_sha256,
                rules_digests=rules_digests,
                candidate_updated_at=updated_at,
                candidate_raw_bytes=candidate_raw_bytes,
                candidate_raw_sha256=_sha256_bytes(candidate_raw_bytes),
                candidate_json_sha256=cand_json_sha,
                candidate_images_manifest=[],
                candidate_images_manifest_sha256=_sha256_bytes(b"[]"),
                validation_ok=False,
                validation_errors=[f"[catalog_guard] {exc}"],
                validation_warnings=[],
                changes=[],
                structural_diffs=[],
                structural_diffs_sha256=_sha256_bytes(b"[]"),
                affected_cars=[target_car_id],
                blocking_codes=[],
                safety_touched_cars=[],
                cleared_fields={},
                risk_class="validation_failed",
                risk_reasons=[f"Candidate failed catalog_guard structural snapshot: {exc}"],
                eligible_03c_scopes=[],
                frozen_diff=failed_frozen_diff,
                diff_sha256=_sha256_bytes(self._guard.encoded(failed_frozen_diff)),
            )

        img_manifest = self._guard.images_manifest(cand_snap, candidate_modes, "100644")
        img_manifest_sha = _sha256_bytes(self._guard.encoded(img_manifest))

        all_changes = self._guard.canonical_changes(self._guard.compare(base_snap, cand_snap))
        struct_diffs = self._guard.structural_business_diffs(base_snap, cand_snap, base_modes, candidate_modes)
        struct_diffs_sha = _sha256_bytes(self._guard.encoded(struct_diffs))
        affected_cars = self._guard.collect_affected_cars(base_snap, cand_snap, all_changes, struct_diffs)
        blocking_changes = [row for row in all_changes if row["block"]]
        blocking_codes = sorted({row["code"] for row in blocking_changes})

        # Run BOTH real validate_cars.py AND full CarModel data contract check (P1-7).
        val_ok_cli, val_errors_cli, val_warnings = self._run_trusted_validate_cars(candidate_files)
        contract_errors = validate_candidate_data_contract(car_payload)
        all_val_errors = [*val_errors_cli, *contract_errors]
        val_ok = val_ok_cli and len(contract_errors) == 0

        safety_touched: set[str] = set()
        cleared_fields: dict[str, set[str]] = {}
        for row in all_changes:
            code = row["code"]
            if code in ("SAFETY", "NEW_SAFETY", "VERIFIED_FIELD", "SAFETY_FIELD_REMOVED",
                        "SAFETY_TYPE_CHANGED", "REPORT_ADDED", "REPORT_CHANGED",
                        "REPORT_REMOVED", "REPORT_ORDER_OR_SET", "PROFILE_PROTECTED_CHANGE"):
                if row["target"] in cand_snap["cars"] or row["target"] in base_snap["cars"]:
                    safety_touched.add(row["target"])
            if code == "SAFETY" and row.get("path"):
                ck = self._guard.clear_kind(row.get("after", self._guard.ABSENT))
                if ck is not None and row["target"] in cand_snap["cars"]:
                    cleared_fields.setdefault(f"{row['path']}|{ck}", set()).add(row["target"])

        # Include losses below BULK_CLEAR for the cumulative export ledger.
        if "safetyProfile" in self._guard.SAFETY:
            profile_clears: dict[tuple[str, str], set[str]] = {}
            for cid in safety_touched:
                old = base_snap["cars"].get(cid, {}).get("record", {})
                new = cand_snap["cars"].get(cid, {}).get("record", {})
                if "safetyProfile" in old:
                    self._guard._profile_changes(old["safetyProfile"], new.get("safetyProfile", {}), profile_clears, cid)
            for (path, clear_type), ids in profile_clears.items():
                cleared_fields.setdefault(f"{path}|{clear_type}", set()).update(ids)

        risk_class, risk_reasons, eligible_03c_scopes = self.classify_risk(
            base_snap=base_snap,
            all_changes=all_changes,
            struct_diffs=struct_diffs,
            affected_cars=affected_cars,
            blocking_changes=blocking_changes,
            val_ok=val_ok,
            val_errors=all_val_errors,
        )

        sorted_safety_touched = sorted(safety_touched)
        sorted_cleared_fields = {k: sorted(v) for k, v in sorted(cleared_fields.items())}
        frozen_diff = build_canonical_frozen_diff(
            changes=all_changes,
            structural_diffs=struct_diffs,
            risk_class=risk_class,
            blocking_codes=blocking_codes,
            affected_cars=affected_cars,
            safety_touched_cars=sorted_safety_touched,
            cleared_fields=sorted_cleared_fields,
        )
        diff_sha = _sha256_bytes(self._guard.encoded(frozen_diff))

        return EvaluationResult(
            base_commit=rev,
            base_catalog_raw_sha256=base_snap["rawSha256"],
            base_catalog_json_sha256=base_snap["jsonSha256"],
            base_car_sha256=base_car_sha256,
            rules_digests=rules_digests,
            candidate_updated_at=updated_at,
            candidate_raw_bytes=candidate_raw_bytes,
            candidate_raw_sha256=cand_snap["rawSha256"],
            candidate_json_sha256=cand_snap["jsonSha256"],
            candidate_images_manifest=img_manifest,
            candidate_images_manifest_sha256=img_manifest_sha,
            validation_ok=val_ok,
            validation_errors=all_val_errors,
            validation_warnings=val_warnings,
            changes=all_changes,
            structural_diffs=struct_diffs,
            structural_diffs_sha256=struct_diffs_sha,
            affected_cars=frozen_diff["affectedCars"],
            blocking_codes=frozen_diff["blockingCodes"],
            safety_touched_cars=frozen_diff["safetyTouchedCars"],
            cleared_fields=frozen_diff["clearedFields"],
            risk_class=risk_class,
            risk_reasons=risk_reasons,
            eligible_03c_scopes=eligible_03c_scopes,
            frozen_diff=frozen_diff,
            diff_sha256=diff_sha,
        )

    def classify_risk(
        self,
        *,
        base_snap: dict[str, Any],
        all_changes: list[dict[str, Any]],
        struct_diffs: list[dict[str, Any]],
        affected_cars: list[str],
        blocking_changes: list[dict[str, Any]],
        val_ok: bool,
        val_errors: list[str],
    ) -> tuple[str, list[str], list[str]]:
        if not val_ok:
            return "validation_failed", [f"数据契约或 validate_cars.py 校验未通过（{len(val_errors)} 项错误）"], []

        meaningful_changes = [
            row for row in all_changes
            if row["code"] not in ("CATALOG", "FORMATTING")
        ]
        if not meaningful_changes:
            return "validation_failed", ["未检测到任何实质性车型或证据变更"], []

        if blocking_changes:
            hard_redlines = getattr(self._guard, "HARD_REDLINE_CODES", frozenset())
            blocking_code_set = {row["code"] for row in blocking_changes}
            redline_hits = sorted(blocking_code_set & (hard_redlines | {"PROFILE_PROTECTED_CHANGE"}))
            if redline_hits:
                return (
                    "policy_redline",
                    [f"命中 catalog_guard 策略硬红线：{', '.join(redline_hits)}"],
                    [],
                )

            info_ok = all(row["code"] in ("CATALOG", "SAFETY") for row in all_changes if not row["block"])
            block_ok = blocking_code_set.issubset(_WORKBENCH_VERIFIED_SAFETY_BLOCK_CODES)
            struct_ok = len(affected_cars) <= 5 and all(
                (sdiff.get("kind") == "metadata" and sdiff.get("path") == ["updatedAt"])
                or (sdiff.get("kind") == "car_field" and tuple(sdiff.get("path") or ()) in _WORKBENCH_VERIFIED_SAFETY_PATHS)
                for sdiff in struct_diffs
            )
            if info_ok and block_ok and struct_ok:
                return (
                    "awaiting_03c",
                    [
                        f"命中高风险人工复核门禁（{', '.join(sorted(blocking_code_set))}），"
                        "仅涉及已核验车型的安全配置或共识说明；首版工作台暂停直接导出，请走人工复核 PR 流程"
                    ],
                    ["verified-safety-correction"],
                )

            return (
                "policy_redline",
                [
                    f"命中高风险门禁（{', '.join(sorted(blocking_code_set))}）且超出安全配置人工复核范围"
                ],
                [],
            )

        # P2-1: Fail-closed on any unknown non-blocking change code.
        for row in all_changes:
            if row.get("code") not in KNOWN_NONBLOCKING_CHANGE_CODES:
                return (
                    "policy_redline",
                    [f"未识别的变更代码 '{row.get('code')}'（fail-closed 硬阻塞）"],
                    [],
                )

        # Priority 3 + P2-1: Check every structural diff; unknown kinds default fail-closed!
        v1_pause_reasons: list[str] = []
        for sdiff in struct_diffs:
            kind = sdiff.get("kind")
            path = sdiff.get("path") or []
            target = str(sdiff.get("target") or "")
            if kind not in KNOWN_STRUCT_DIFF_KINDS:
                return (
                    "policy_redline",
                    [f"未识别的结构差异类型 '{kind}'（fail-closed 硬阻塞）"],
                    [],
                )
            if kind == "car_added":
                v1_pause_reasons.append(f"新增车型 '{target}'（首版暂停自动导出/发布）")
            elif kind == "car_removed":
                return "policy_redline", [f"删除车型 '{target}' 触发策略红线"], []
            elif kind == "order":
                v1_pause_reasons.append("调整车型排序（首版暂停自动导出/发布）")
            elif kind == "metadata":
                if path != ["updatedAt"]:
                    v1_pause_reasons.append(f"修改目录元数据 {'.'.join(path)}（首版暂停自动导出/发布）")
            elif kind == "image":
                img_path = path[0] if path else target
                if not img_path.startswith("public/images/evidence/"):
                    v1_pause_reasons.append(f"非证据图片变更 {img_path}（首版暂停自动导出/发布）")
            elif kind == "car_field":
                if target in base_snap["verified"]:
                    return "policy_redline", [f"已核验车型 '{target}' 禁止低风险通道修改"], []
                top = path[0] if path else ""
                if top == "crashTests":
                    v1_pause_reasons.append(f"新增或变更碰撞报告 '{target}'（首版暂停自动导出/发布）")
                elif top in self._guard.SAFETY:
                    v1_pause_reasons.append(f"修改安全字段 {target}.{'.'.join(path)}（首版暂停自动导出/发布）")
                elif top not in V1_LOW_RISK_CAR_TOP_KEYS:
                    v1_pause_reasons.append(f"修改非首版白名单字段 {target}.{'.'.join(path)}（首版暂停自动导出/发布）")

        if v1_pause_reasons:
            deduped = list(dict.fromkeys(v1_pause_reasons))
            return "v1_paused", deduped, []

        return (
            "low_risk_ready",
            ["仅修改现有待核验车型的非安全/非身份/非核验白名单字段或新增合规证据，catalog_guard 0 BLOCK 且 validate_cars PASS"],
            [],
        )
