"""Read-only review of a private suggestion. The file never establishes an approval or an identity."""
from copy import deepcopy
from hashlib import sha256
import json
import re

from . import versions
from .db import read_conn
from .errors import WorkbenchError
from .evidence import validate_external_reference_url
from .rules_engine import validate_car_payload_strict


def require(valid):
    if not valid:
        raise WorkbenchError(400, "TEAM_FILE_INVALID", "Check the team review file")


def safe_text(value, limit, required=False):
    return (isinstance(value, str) and len(value.encode("utf-16-le")) <= limit * 2
            and not re.search(r"[\x00-\x09\x0b-\x1f\x7f]", value) and (not required or value.strip()))


def read_file(guard, raw):
    require(isinstance(raw, str) and 0 < len(raw.encode("utf-8")) <= 65536)
    try:
        data = guard.loads_strict(raw)
        json.dumps(data, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise WorkbenchError(400, "TEAM_FILE_INVALID", "Malformed team review file") from None
    require(isinstance(data, dict) and set(data) == {"schema", "catalogSha256", "kind", "target", "fields"})
    require(data["schema"] == "SafeCarTeamReviewV1" and data["kind"] in ("edit_car", "version"))
    require(isinstance(data["target"], str) and isinstance(data["fields"], dict) and data["fields"])
    return data


def apply_fields(service, original, fields):
    # Start from the pinned Git record. No generic traversal, deletion, or partial adoption.
    car = deepcopy(original)
    for key, value in fields.items():
        if key in ("price.msrpMin", "price.msrpMax", "price.note"):
            leaf = key[6:]
            if leaf == "note":
                require(safe_text(value, 500))
            else:
                require(type(value) in (int, float) and 0 <= value <= 100000)
            require(car["price"].get(leaf) != value)
            car["price"][leaf] = value
        elif key == "keywords":
            require(isinstance(value, list) and len(value) <= 60 and value != original.get(key))
            require(all(safe_text(word, 80, True) for word in value))
            car[key] = value
        elif key == "dataSourceNote":
            require(value != original.get(key))
            if value is None:
                require(key in car)
                del car[key]
            else:
                require(safe_text(value, 500))
                car[key] = value
        elif key == "referenceLinks":
            old = original[key]
            require(isinstance(value, list) and len(old) < len(value) <= len(old) + 10 and value[:len(old)] == old)
            policy = versions.source_policy(service)
            if policy is None:
                versions.conflict("BASE_RECHECK_FAILED")
            for row in value[len(old):]:
                require(isinstance(row, dict) and set(row) == {"type", "url", "label"})
                require(safe_text(row["label"], 100, True) and safe_text(row["url"], 1024, True)
                        and isinstance(row["type"], str))
                url = row["url"]
                if url.startswith("https://www.gac-toyota.com.cn/"):
                    # The OEM uses a model query for its trim tables. Keep the
                    # pinned detail-page rules on every other reference.
                    require(row["type"] == "official-spec")
                    validate_external_reference_url(url, official_spec=True, allowed_domains=())
                else:
                    versions.check_source(policy, url)
            car[key] = value
        else:
            require(False)
    require(not car["price"].get("msrpMax") or car["price"]["msrpMin"] <= car["price"]["msrpMax"])
    return car


def review_version(service, conn, base, snap, target, fields):
    # Team suggestions carry neither a series nor an ID. Never infer either from the legacy car.
    require(set(fields) == {*versions.IDENTITY, "sourceUrl"})
    year, generation, trim = fields["modelYear"], fields["generation"], fields["trim"]
    require(year == "unknown" or (type(year) is int and 1000 <= year <= 9999))
    require(generation == "unknown" or (type(generation) is int and 1 <= generation < 2**53))
    require(fields["power"] in ("ICE", "HEV", "PHEV", "REEV", "BEV", "unknown"))
    require(trim is None or (safe_text(trim, 120, True) and trim == trim.strip() and trim.isprintable()))
    require(any(fields[key] != "unknown" for key in ("generation", "modelYear", "power")) or trim is not None)
    url = fields["sourceUrl"]
    require(safe_text(url, 1024, True))
    versions.check_source(versions.source_policy(service), url)
    validate_external_reference_url(url, allowed_domains=service.config.allowed_reference_domains)
    versions.check_create_available(conn, base, target)
    versions.check_available(conn, base, target)
    index = versions.registry(conn, base, snap)
    existing = next(iter(index.get(target, {}).values()), None)
    if existing:
        key = versions.identity(fields)
        for group in index.values():
            for row in group.values():
                if row["seriesId"] == existing["seriesId"] and versions.identity(row) == key:
                    versions.conflict("VERSION_ALREADY_MAPPED")
    return versions.revision(conn, base, target)


def preview(service, body):
    require(set(body) == {"baseCommit", "raw"})
    raw = body["raw"]
    data = read_file(service.rules._guard, raw)
    target = data["target"]
    with read_conn(service.config.db_path) as conn:
        conn.execute("BEGIN")
        service.require_enabled(conn)
        base = service.get_active_base_commit(conn)
        if base != body["baseCommit"] or service.rules.current_head_commit() != base:
            raise WorkbenchError(409, "BASE_RECHECK_FAILED", "Refresh the pinned baseline")
        snap, _, _ = service.rules.read_base_snapshot(base)
        if data["catalogSha256"] != snap["rawSha256"]:
            raise WorkbenchError(409, "TEAM_CATALOG_CHANGED", "Team and local catalogs differ")
        require(target in snap["cars"])
        receipt = {"sha256": sha256(raw.encode("utf-8")).hexdigest(), "target": target, "baseCommit": base,
                   "catalogSha256": snap["rawSha256"], "kind": data["kind"], "fields": data["fields"]}
        if data["kind"] == "version":
            revision = review_version(service, conn, base, snap, target, data["fields"])
            return {**receipt, "mappingRevision": revision}
        require(target not in snap["verified"])
        original = snap["cars"][target]["record"]
        require(original["verificationStatus"] == "unverified")
        versions.check_scope(conn, base, original, target, 0, snap)
    car = apply_fields(service, original, data["fields"])
    validate_car_payload_strict(car, kind="edit_car", target_car_id=target, base_car=original,
                                staged_evidence_urls=set(), allowed_reference_domains=service.config.allowed_reference_domains)
    result = service.rules.evaluate_candidate(kind="edit_car", target_car_id=target,
                                              car_payload=car, staged_images={}, base_commit=base)
    if (result.risk_class != "low_risk_ready" or result.blocking_codes or not result.validation_ok
            or result.affected_cars != [target] or result.base_catalog_raw_sha256 != data["catalogSha256"]):
        raise WorkbenchError(409, "TEAM_CHECK_FAILED", "Review halted by the pinned catalog rules")
    return {**receipt, "warnings": len(result.validation_warnings)}
