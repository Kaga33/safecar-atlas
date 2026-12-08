# /// script
# requires-python = ">=3.10"
# ///

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
CARS_JSON = ROOT / "src" / "data" / "cars.json"
BLACKLIST_JSON = ROOT / "scripts" / "discontinued_blacklist.json"
PUBLIC_DIR = ROOT / "public"
EVIDENCE_DIR = PUBLIC_DIR / "images" / "evidence"

VALID_ENERGY = {"ice", "hybrid", "ev"}
VALID_BODY = {"sedan", "suv", "mpv"}
VALID_DATA_SOURCE = {"official-tested", "trim-inferred", "community-untested"}
VALID_VERIFICATION_STATUS = {"community-verified", "unverified"}
VALID_VERIFICATION_SOURCE = {"community-submission", "maintainer-verified", "script-sync"}
VALID_CONSENSUS = {"benchmark", "reliable", "caution-low-trim", "warning", "pending-review"}
VALID_CONSENSUS_WEIGHT = {
    "benchmark": 4,
    "reliable": 3,
    "caution-low-trim": 2,
    "warning": 1,
    "pending-review": 0,
}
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
VALID_SEATBELT_TYPES = {
    "火药双预紧限力",
    "电机预紧限力",
    "火药预紧限力",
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
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _is_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def load_blacklist() -> tuple[set[str], set[tuple[str, str]]]:
    if not BLACKLIST_JSON.exists():
        return set(), set()
    raw = json.loads(BLACKLIST_JSON.read_text(encoding="utf-8"))
    ids = set(raw.get("carIds", []))
    models = {(str(pair[0]), str(pair[1])) for pair in raw.get("models", []) if len(pair) == 2}
    return ids, models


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
    # Sort descending by (tier, pin, evidence_tier, crash_score, consensus_weight, verifiedAt), then ascending by orig_idx
    from functools import cmp_to_key

    def tier_of(c: dict) -> int:
        if c.get("verificationStatus") != "community-verified":
            return 1
        if c.get("verificationSource") == "community-submission" or len(c.get("contributors") or []) > 0:
            return 3
        return 2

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
        if front_type == "火药预紧限力" or rear_type == "火药预紧限力":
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

    def warning_tier_of(c: dict) -> int:
        return 0 if (c.get("groupAdvice") or {}).get("consensusLevel") == "warning" else 1

    def cmp(a_pair: tuple[int, dict], b_pair: tuple[int, dict]) -> int:
        idx_a, a = a_pair
        idx_b, b = b_pair
        for va, vb in (
            (tier_of(b), tier_of(a)),
            (int(b.get("pinPriority") or 0), int(a.get("pinPriority") or 0)),
            (evidence_tier_of(b), evidence_tier_of(a)),
            (warning_tier_of(b), warning_tier_of(a)),
            (crash_score_of(b), crash_score_of(a)),
            (
                VALID_CONSENSUS_WEIGHT.get(b.get("groupAdvice", {}).get("consensusLevel", ""), 0),
                VALID_CONSENSUS_WEIGHT.get(a.get("groupAdvice", {}).get("consensusLevel", ""), 0),
            ),
        ):
            if va != vb:
                return -1 if va < vb else 1
        date_a = str(a.get("verifiedAt") or "")
        date_b = str(b.get("verifiedAt") or "")
        if date_b != date_a:
            return -1 if date_b < date_a else 1
        return -1 if idx_a < idx_b else (1 if idx_a > idx_b else 0)

    return [c for _, c in sorted(enumerate(cars), key=cmp_to_key(cmp))]


def validate() -> tuple[list[str], list[str], dict[str, int]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not CARS_JSON.exists():
        return [f"Missing catalog file: {CARS_JSON}"], warnings, {}

    data = json.loads(CARS_JSON.read_text(encoding="utf-8"))
    cars: list[dict] = data.get("cars", [])
    black_ids, black_models = load_blacklist()

    seen_ids: set[str] = set()
    referenced_evidence_files: set[Path] = set()
    verified_count = 0
    unverified_count = 0

    for c in cars:
        cid = str(c.get("id") or "<missing>")
        brand = str(c.get("brand") or "")
        model = str(c.get("model") or "")

        # Group 1: Schema, uniqueness, URLs & discontinued blacklist
        if cid in seen_ids:
            errors.append(f"[Group1] Duplicate id: {cid}")
        seen_ids.add(cid)

        if cid in black_ids or (brand, model) in black_models:
            errors.append(f"[Group1] Blacklisted discontinued car present: {cid} ({brand} {model})")

        if c.get("energyType") not in VALID_ENERGY:
            errors.append(f"[Group1] {cid}: invalid energyType {c.get('energyType')}")
        if c.get("bodyType") not in VALID_BODY:
            errors.append(f"[Group1] {cid}: invalid bodyType {c.get('bodyType')}")
        if c.get("dataSourceType") not in VALID_DATA_SOURCE:
            errors.append(f"[Group1] {cid}: invalid dataSourceType {c.get('dataSourceType')}")

        vstatus = c.get("verificationStatus")
        if vstatus not in VALID_VERIFICATION_STATUS:
            errors.append(f"[Group1] {cid}: invalid verificationStatus {vstatus}")
        vsource = c.get("verificationSource")
        if vsource is not None and vsource not in VALID_VERIFICATION_SOURCE:
            errors.append(f"[Group1] {cid}: invalid verificationSource {vsource}")

        for opt_key in ("silhouette", "verifiedAt", "dataSourceNote", "syncedAt"):
            if opt_key in c and c[opt_key] is None:
                errors.append(f"[Group1] {cid}: optional field '{opt_key}' must be omitted instead of null")

        image_url = c.get("imageUrl")
        if image_url is not None:
            if not isinstance(image_url, str) or not image_url.strip():
                errors.append(f"[Group1] {cid}: imageUrl must be non-empty string or null, got {image_url!r}")
            else:
                img_path = urlparse(image_url).path
                if not img_path.startswith("/images/"):
                    errors.append(f"[Group1] {cid}: imageUrl must start with /images/: {image_url}")
                else:
                    target_img = (PUBLIC_DIR / img_path.lstrip("/")).resolve()
                    if not target_img.is_file():
                        errors.append(f"[Group1] {cid}: missing imageUrl file {target_img}")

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
            if pkey in price and not _is_num(price[pkey]):
                errors.append(f"[Group1] {cid}: price.{pkey} must be number when present, got {price[pkey]!r}")
        otd_min = price.get("referenceOtdMin")
        otd_max = price.get("referenceOtdMax")
        if _is_num(otd_min) and _is_num(otd_max) and otd_min > 0 and otd_max > 0 and otd_min > otd_max:
            errors.append(f"[Group1] {cid}: price.referenceOtdMin ({otd_min}) > price.referenceOtdMax ({otd_max})")
        if "note" in price and not isinstance(price["note"], str):
            errors.append(f"[Group1] {cid}: price.note must be string when present")

        advice = c.get("groupAdvice") or {}
        consensus = advice.get("consensusLevel")
        if consensus not in VALID_CONSENSUS:
            errors.append(f"[Group1] {cid}: invalid consensusLevel {consensus}")
        for akey in ("oneLiner", "recommendedTrim"):
            if not isinstance(advice.get(akey), str) or not advice[akey].strip():
                errors.append(f"[Group1] {cid}: groupAdvice.{akey} must be non-empty string")

        tags = c.get("safetyTags") or []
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
        if "curtainType" in airbags and curtain_type not in VALID_CURTAIN_TYPES:
            errors.append(f"[Group1] {cid}: invalid hardware.airbags.curtainType {curtain_type!r}")
        if "note" in airbags and not isinstance(airbags["note"], str):
            errors.append(f"[Group1] {cid}: hardware.airbags.note must be string when present")

        sb = hw.get("seatbelts") or {}
        for row_name in ("front", "rear"):
            row = sb.get(row_name) or {}
            if row.get("type") not in VALID_SEATBELT_TYPES:
                errors.append(f"[Group1] {cid}: invalid {row_name} seatbelt type {row.get('type')}")
            if row.get("dlt") not in VALID_DLT:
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
            if rval is not None and not _is_num(rval):
                errors.append(f"[Group1] {cid}: hardware.bodyStructure.{ratio_key} must be number or null, got {rval!r}")

        active_sf = hw.get("activeSafety") or {}
        for bool_key in ("aebStandard", "l2Standard"):
            if not isinstance(active_sf.get(bool_key), bool):
                errors.append(f"[Group1] {cid}: hardware.activeSafety.{bool_key} must be bool, got {active_sf.get(bool_key)!r}")
        if "blindSpotWarning" in active_sf and not isinstance(active_sf["blindSpotWarning"], bool):
            errors.append(f"[Group1] {cid}: hardware.activeSafety.blindSpotWarning must be bool when present")

        crash_tests = c.get("crashTests") or []
        for t in crash_tests:
            if not _is_int(t.get("testYear")):
                errors.append(f"[Group1] {cid}: crashTest.testYear must be int, got {t.get('testYear')!r}")
            if not isinstance(t.get("testedTrim"), str) or not t["testedTrim"].strip():
                errors.append(f"[Group1] {cid}: crashTest.testedTrim must be non-empty string")
            ag = t.get("agency")
            if ag not in VALID_AGENCIES:
                errors.append(f"[Group1] {cid}: invalid crashTest.agency {ag!r}")
            rurl = str(t.get("reportUrl") or "")
            if rurl:
                parsed = urlparse(rurl)
                if parsed.scheme not in ("http", "https") or parsed.path in ("", "/"):
                    errors.append(f"[Group1] {cid}: homepage/invalid reportUrl {rurl}")
            if ag == "C-IASI":
                s = t.get("summary") or {}
                for k in ("crashworthinessAndRepair", "occupantSafety", "pedestrianSafety", "safetyAssist"):
                    if s.get(k) not in VALID_GRADES:
                        errors.append(f"[Group1] {cid}: invalid C-IASI grade {k}={s.get(k)}")
                details = t.get("details")
                if details is not None:
                    if not isinstance(details, dict):
                        errors.append(f"[Group1] {cid}: C-IASI details must be object")
                    else:
                        for dk, dv in details.items():
                            if dk == "additionalNotes":
                                if dv is not None and not isinstance(dv, str):
                                    errors.append(f"[Group1] {cid}: details.additionalNotes must be string")
                            elif dk not in VALID_CIASI_DETAIL_KEYS:
                                errors.append(f"[Group1] {cid}: unknown C-IASI details key {dk!r}")
                            elif dv not in VALID_GRADES:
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
                    if iihs.get("award") not in VALID_IIHS_AWARDS:
                        errors.append(f"[Group1] {cid}: invalid IIHS award {iihs.get('award')!r}")
                    for ik in ("smallOverlapFront", "moderateOverlapFront", "sideImpact", "crashPrevention"):
                        if iihs.get(ik) not in VALID_GRADES:
                            errors.append(f"[Group1] {cid}: invalid IIHS grade {ik}={iihs.get(ik)!r}")
                    if "headlights" in iihs and iihs["headlights"] is not None:
                        if iihs["headlights"] not in VALID_GRADES:
                            errors.append(f"[Group1] {cid}: invalid IIHS headlights={iihs['headlights']!r}")
            if ag in ("IIHS", "Euro-NCAP") and not str(t.get("domesticDiffNote") or "").strip():
                errors.append(f"[Group3] {cid}: {ag} record missing domesticDiffNote")

        for lk in c.get("referenceLinks") or []:
            if lk.get("type") not in VALID_REF_TYPES:
                errors.append(f"[Group1] {cid}: invalid referenceLink type {lk.get('type')}")
            lurl = str(lk.get("url") or "")
            parsed = urlparse(lurl)
            if parsed.scheme not in ("http", "https") or parsed.path in ("", "/"):
                errors.append(f"[Group1] {cid}: homepage/invalid referenceLink url {lurl}")

        for img in c.get("evidenceImages") or []:
            if not isinstance(img, dict):
                errors.append(f"[Group1] {cid}: evidenceImages item must be object")
                continue
            iurl = str(img.get("url") or "")
            if not iurl.startswith("/images/evidence/"):
                errors.append(f"[Group1] {cid}: evidenceImage url must start with /images/evidence/: {iurl}")
            else:
                target_file = (PUBLIC_DIR / urlparse(iurl).path.lstrip("/")).resolve()
                if not target_file.is_file():
                    errors.append(f"[Group1] {cid}: missing evidenceImage file {target_file}")
                else:
                    referenced_evidence_files.add(target_file)
            if not str(img.get("caption") or "").strip():
                errors.append(f"[Group1] {cid}: evidenceImage missing caption ({iurl})")
            cat = img.get("category")
            if cat is not None and cat not in VALID_EVIDENCE_CATEGORIES:
                errors.append(f"[Group1] {cid}: invalid evidenceImage category {cat}")

        for contrib in c.get("contributors") or []:
            if not isinstance(contrib, dict):
                errors.append(f"[Group1] {cid}: contributor must be {{name, items}} object, got {type(contrib).__name__}")
                continue
            cname = str(contrib.get("name") or "").strip()
            citems = contrib.get("items")
            if not cname:
                errors.append(f"[Group1] {cid}: contributor missing name")
            if cname in DEMO_PLACEHOLDER_CONTRIBUTORS:
                errors.append(f"[Group2] {cid}: contains demo placeholder contributor {cname}")
            if not isinstance(citems, list) or not citems or any(not str(it or "").strip() for it in citems):
                errors.append(f"[Group1] {cid}: contributor '{cname}' must have non-empty items list")

        # Group 2: Verification visibility & anti-misleading rules
        verified_at = c.get("verifiedAt")
        if vstatus == "unverified":
            unverified_count += 1
            if consensus != "pending-review":
                errors.append(f"[Group2] {cid}: unverified car must have consensusLevel='pending-review', got {consensus}")
            if verified_at:
                errors.append(f"[Group2] {cid}: unverified car must not have verifiedAt ({verified_at})")
        elif vstatus == "community-verified":
            verified_count += 1
            if not isinstance(verified_at, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", verified_at):
                errors.append(f"[Group2] {cid}: community-verified car missing valid YYYY-MM-DD verifiedAt ({verified_at})")
            if consensus == "pending-review":
                errors.append(f"[Group2] {cid}: community-verified car cannot have consensusLevel='pending-review'")
            if int(airbags.get("baseCount") or 0) <= 0:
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

        base_cnt = int(airbags.get("baseCount") or 0)
        tested_cnt = int(airbags.get("testedCount") or 0)
        if tested_cnt > 0 and base_cnt < tested_cnt and "safety-parity" in tags:
            errors.append(f"[Group3] {cid}: baseCount ({base_cnt}) < testedCount ({tested_cnt}) forbids 'safety-parity'")

        if not airbags.get("curtainStandard") and "standard-curtain-airbag" in tags:
            errors.append(f"[Group3] {cid}: curtainStandard=false forbids 'standard-curtain-airbag'")

        curtain_type = airbags.get("curtainType")
        if curtain_type == "full" and not airbags.get("curtainStandard"):
            errors.append(f"[Group3] {cid}: curtainType='full' requires curtainStandard=true")
        if curtain_type in ("short", "high-trim-only", "none", "unknown") and airbags.get("curtainStandard"):
            errors.append(f"[Group3] {cid}: curtainType='{curtain_type}' contradicts curtainStandard=true")
        if (
            vstatus == "community-verified"
            and not airbags.get("curtainStandard")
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

        if not crash_tests and ("ciasi-core-all-g" in tags or "ciasi-all-g-plus" in tags):
            errors.append(f"[Group3] {cid}: empty crashTests forbids ciasi-* safetyTags")

    if EVIDENCE_DIR.exists():
        for fp in EVIDENCE_DIR.rglob("*"):
            if fp.is_file() and fp.resolve() not in referenced_evidence_files:
                errors.append(f"[Group1] Orphaned evidence image not referenced in cars.json: {fp}")

    # Group 4: Default recommendation sort invariant
    sorted_cars = sort_like_frontend(cars)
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
