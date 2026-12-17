"""One-version candidate files, isolated from the whole-car exporter and release ledger."""
from __future__ import annotations

import hashlib
import json
import math
import re

from . import versions
from .errors import WorkbenchError
from .rules_engine import _git_in_repo, _preserve_base_numeric_repr, validate_car_payload_strict

SCHEMA = "SafeCarVersionV1"
KEYS = {"schema", "baseCommit", "catalogSha256", "carSha256", "mappingRevision", "mapping", "changes"}
MAP_KEYS = {"carId", "versionId", "market", "seriesId", "seriesName", "modelYear", "generation",
            "trim", "power", "sourceIds"}
PRICE = ("msrpMin", "msrpMax", "referenceOtdMin", "referenceOtdMax")


def encoded(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(encoded(data)).hexdigest()


def validate_changes(changes):
    if not isinstance(changes, dict) or set(changes) - {"price", "keywords"}:
        versions.invalid()
    if "price" in changes:
        price = changes["price"]
        if (not isinstance(price, dict) or not price or set(price) - set(PRICE) or
                not all(type(v) in (int, float) and 0 <= v < 1000000 and math.isfinite(v) for v in price.values())):
            versions.invalid()
    if "keywords" in changes:
        words = changes["keywords"]
        if (not isinstance(words, list) or not 1 <= len(words) <= 64 or
                any(not isinstance(w, str) or not re.fullmatch(r"[\w +.·（）()-]{1,64}", w) for w in words)):
            versions.invalid()


def reviewed_changes(service, conn, base, car, binding, sub_id):
    versions._text(sub_id, 64)
    row = conn.execute("""SELECT s.*, v.version_id, v.mapping_revision FROM submissions s
        JOIN submission_versions v ON v.submission_id=s.id WHERE s.id=?""", (sub_id,)).fetchone()
    if (not row or row["status"] != "human_approved_blocked_v1_paused" or row["risk_class"] != "low_risk_ready"
            or row["base_commit"] != base or row["target_car_id"] != car["id"]
            or row["version_id"] != binding["versionId"] or row["mapping_revision"] != binding["mappingRevision"]
            or not row["human_approved_by"] or row["human_approved_by"] == row["author_id"]
            or row["human_approved_by"] in json.loads(row["participant_user_ids_json"])):
        versions.conflict("VERSION_EXPORT_BLOCKED")
    ok, _, evaluation, images = service._verify_frozen_snapshot_no_drift(conn, row)
    if not ok or not evaluation or evaluation.risk_class != "low_risk_ready" or images or evaluation.blocking_codes:
        versions.conflict("VERSION_EXPORT_BLOCKED")
    after = _preserve_base_numeric_repr(json.loads(row["payload_json"]), car)
    changes = {}
    if after.get("keywords") != car.get("keywords"):
        changes["keywords"] = after["keywords"]
    for field in PRICE:
        if after["price"].get(field) != car["price"].get(field) and field in after["price"]:
            changes.setdefault("price", {})[field] = after["price"][field]
    reconstructed = {**car, **changes, "price": {**car["price"], **changes.get("price", {})}}
    if not changes or encoded(reconstructed) != encoded(after):
        versions.conflict("VERSION_EXPORT_BLOCKED")
    return project_changes(car, changes)


def project_changes(car, changes):
    # Only explicitly added words
    # belong to this version. Never expose the unchanged whole-car defaults.
    if "keywords" in changes:
        if not isinstance(changes["keywords"], list) or not all(isinstance(w, str) for w in changes["keywords"]):
            versions.invalid()
        inherited = {versions.normalized_label(word) for word in car.get("keywords", [])}
        added = [word for word in changes["keywords"] if versions.normalized_label(word) not in inherited]
        if not added:
            versions.conflict("VERSION_NO_NEW_KEYWORDS")
        changes = {**changes, "keywords": added}
    validate_changes(changes)
    return changes


def approval_record(conn, request_id):
    """Snapshot the exact private decision and mapping inside the approving transaction."""
    row = conn.execute("""SELECT r.id, r.base_commit, r.car_id, r.author_id, r.reviewer_id, r.revision,
        r.state, r.proposal, r.reason, r.updated_at, v.mapping_revision, v.mapping
        FROM version_requests r JOIN approved_versions v
          ON v.request_id=r.id AND v.base_commit=r.base_commit AND v.car_id=r.car_id
        WHERE r.id=? AND r.state='approved'""", (request_id,)).fetchone()
    if not row:
        versions.conflict("VERSION_APPROVAL_MISSING")
    return dict(row)


def make_package(service, conn, base, snapshot, body):
    if set(body) != {"baseCommit", "carId", "mappingRevision", "versionId", "submissionId"}:
        versions.invalid()
    cid, vid = body["carId"], body["versionId"]
    versions._text(cid, 81)
    versions._text(vid, 64)
    entry = snapshot["cars"].get(cid)
    if not entry or not body["mappingRevision"]:
        versions.invalid()
    mapping = versions.check_scope(conn, base, entry["record"], vid, body["mappingRevision"], snapshot)
    public = versions.public_rows(snapshot).get(vid)
    if not mapping or (public and all(public[k] == v for k, v in mapping.items())):
        versions.conflict("VERSION_EXPORT_BLOCKED")
    versions.check_source(versions.source_policy(service), mapping["sourceIds"][0])
    # Reconstruct the public identity from the reviewed proposal, not from caller input.
    approval = conn.execute("""SELECT r.proposal,r.author_id,r.reviewer_id FROM approved_versions v
        JOIN version_requests r ON r.id=v.request_id WHERE v.base_commit=? AND v.car_id=?
        AND r.base_commit=v.base_commit AND r.car_id=v.car_id AND r.state='approved'
        AND v.mapping=? ORDER BY v.mapping_revision DESC LIMIT 1""",
        (base, cid, json.dumps(mapping, ensure_ascii=False))).fetchone()
    if not approval or not approval["reviewer_id"] or approval["author_id"] == approval["reviewer_id"]:
        versions.conflict("VERSION_EXPORT_BLOCKED")
    proposal = json.loads(approval["proposal"])
    if (any(proposal[k] != mapping[k] for k in (*versions.IDENTITY, "seriesId", "seriesName"))
            or mapping["sourceIds"] != [proposal["sourceUrl"]]):
        versions.conflict("VERSION_EXPORT_BLOCKED")
    changes = {} if body["submissionId"] is None else reviewed_changes(
        service, conn, base, entry["record"], body, body["submissionId"])
    package = dict(schema=SCHEMA, baseCommit=base, catalogSha256=snapshot["jsonSha256"],
                   carSha256=entry["sha256"], mappingRevision=body["mappingRevision"],
                   mapping=mapping, changes=changes)
    validate_package(package)
    return {"contents": encoded({**package, "sha256": digest(package)}).decode(), "sha256": digest(package)}


def rebind(service, conn, session, body, snapshot, now):
    if (set(body) != {"submissionId", "baseCommit", "expectedVersion", "oldVersionId", "oldRevision",
                      "versionId", "mappingRevision", "confirmed"}
            or body["confirmed"] is not True or type(body["expectedVersion"]) is not int
            or type(body["oldRevision"]) is not int):
        versions.invalid()
    sid = body["submissionId"]
    versions._text(sid, 80)
    row = conn.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone()
    if not row or row["author_id"] != session.user_id:
        raise WorkbenchError(403, "FORBIDDEN", "Only the author may rebind a draft")
    base, cid = body["baseCommit"], row["target_car_id"]
    binding = conn.execute("SELECT * FROM submission_versions WHERE submission_id=?", (sid,)).fetchone()
    prior = binding["version_id"] if binding else cid
    revision = binding["mapping_revision"] if binding else 0
    returned = row["status"] == "changes_requested"
    # A returned legacy whole-car draft cannot be saved after public mappings become visible.
    # Preserve the return and its reason. Never retarget a returned version-specific review.
    legacy_return = returned and prior == cid and revision == 0
    if (row["kind"] != "edit_car" or (not legacy_return and row["status"] not in ("draft", "validation_failed", "stale_conflict"))
            or row["base_commit"] != base or row["version"] != body["expectedVersion"]
            or prior != body["oldVersionId"] or revision != body["oldRevision"]
            or body["versionId"] == cid or not isinstance(body["versionId"], str)
            or (prior == body["versionId"] and revision == body["mappingRevision"])):
        versions.conflict()
    entry = snapshot["cars"].get(cid)
    if not entry or row["base_car_sha256"] != entry["sha256"]:
        versions.conflict("BASE_RECHECK_FAILED")
    car = entry["record"]
    versions.check_scope(conn, base, car, body["versionId"], body["mappingRevision"], snapshot)
    versions.claim_draft(conn, sid, session)
    payload = json.loads(row["payload_json"])
    # Do not silently transfer evidence, AI suggestions or protected fields to another version.
    allowed = {"keywords", "price", "dataSourceNote", "referenceLinks", "groupAdvice"}
    def fixed(value):
        return {k: v for k, v in value.items() if k not in allowed}
    if (encoded(fixed(_preserve_base_numeric_repr(payload, car))) != encoded(fixed(car))
            or conn.execute("SELECT 1 FROM ai_candidate_batches WHERE submission_id=?", (sid,)).fetchone()
            or conn.execute("SELECT 1 FROM evidence_assets WHERE submission_id=? AND deleted=0", (sid,)).fetchone()):
        versions.conflict("REBIND_PROTECTED")
    validate_car_payload_strict(payload, kind="edit_car", target_car_id=cid, base_car=car,
        staged_evidence_urls=set(), submission_mode=row["submission_mode"],
        allowed_reference_domains=service.config.allowed_reference_domains)
    conn.execute("""INSERT INTO submission_versions VALUES (?,?,?)
        ON CONFLICT(submission_id) DO UPDATE SET version_id=excluded.version_id,
        mapping_revision=excluded.mapping_revision""", (sid, body["versionId"], body["mappingRevision"]))
    after = row["status"] if returned else "draft"
    conn.execute("""UPDATE submissions SET status=?,version=version+1,updated_at=?,
        frozen_rules_digests_json=NULL,frozen_base_raw_sha256=NULL,frozen_target_car_sha256=NULL,
        frozen_updated_at=NULL,frozen_candidate_raw_json=NULL,frozen_candidate_raw_sha256=NULL,
        frozen_candidate_json_sha256=NULL,frozen_images_manifest_json=NULL,frozen_images_manifest_sha256=NULL,
        frozen_evidence_bindings_json=NULL,frozen_evidence_bindings_sha256=NULL,frozen_diff_json=NULL,
        frozen_diff_sha256=NULL,frozen_structural_diffs_sha256=NULL,risk_class=NULL,risk_reasons_json=NULL,
        eligible_03c_scopes_json=NULL,validation_errors_json=NULL,validation_warnings_json=NULL,
        human_approved_by=NULL,human_approved_at=NULL,last_review_reason=? WHERE id=?""",
        (after, now, row["last_review_reason"] if returned else None, sid))
    return row["status"], after, dict(carId=cid, oldVersionId=prior, oldRevision=revision,
                               versionId=body["versionId"], mappingRevision=body["mappingRevision"])


def validate_package(package):
    if (not isinstance(package, dict) or set(package) != KEYS or package["schema"] != SCHEMA
            or type(package["mappingRevision"]) is not int or package["mappingRevision"] < 1
            or not isinstance(package["mapping"], dict) or set(package["mapping"]) != MAP_KEYS):
        versions.invalid()
    m = package["mapping"]
    for key, width in (("baseCommit", 40), ("catalogSha256", 64), ("carSha256", 64)):
        if not isinstance(package[key], str) or not re.fullmatch("[a-f0-9]{%d}" % width, package[key]):
            versions.invalid()
    if (not isinstance(m["versionId"], str) or not re.fullmatch("v_[a-f0-9]{24}", m["versionId"])
            or m["market"] != "CN" or not isinstance(m["sourceIds"], list) or len(m["sourceIds"]) != 1):
        versions.invalid()
    versions._text(m["carId"], 81)
    versions._text(m["sourceIds"][0], 2048)
    validate_changes(package["changes"])


def check_origin(rules, base, current, cid, proposal):
    """Treat old packages as untrusted evidence. Never import an approval or old safety fields."""
    origin = proposal.get("origin")
    if not isinstance(origin, dict) or set(origin) != {"baseCommit", "carSha256", "catalogSha256",
                                                      "mappingRevision", "mappingSha256", "changed"}:
        versions.invalid()
    mapping = {k: proposal.get(k) for k in (*versions.IDENTITY, "versionId", "seriesId", "seriesName")}
    mapping.update(carId=cid, market="CN", sourceIds=[proposal.get("sourceUrl")])
    validate_package({k: origin[k] for k in ("baseCommit", "carSha256", "catalogSha256", "mappingRevision")} |
                     dict(mapping=mapping, schema=SCHEMA, changes={}))
    old = origin["baseCommit"]
    if old == base or digest(mapping) != origin["mappingSha256"] or cid not in current["cars"]:
        versions.invalid()
    try:
        _git_in_repo(rules.repo_root, "merge-base", "--is-ancestor", old, base)
        snapshot, _, _ = rules.read_base_snapshot(old)
    except (WorkbenchError, ValueError, KeyError):
        versions.conflict("BASE_RECHECK_FAILED")
    before = snapshot["cars"].get(cid)
    after = current["cars"][cid]
    if (not before or snapshot["jsonSha256"] != origin["catalogSha256"] or before["sha256"] != origin["carSha256"]
            or origin["changed"] is not (before["sha256"] != after["sha256"])
            or any(before["record"][k] != after["record"][k] for k in ("brand", "model"))):
        versions.conflict("BASE_RECHECK_FAILED")


def preview(service, conn, base, snapshot, raw):
    if not isinstance(raw, str) or len(raw.encode()) > 65536:
        versions.invalid()
    try:
        package = service.rules._guard.loads_strict(raw)
        if not isinstance(package, dict) or package.pop("sha256", None) != digest(package):
            versions.invalid()
    except (ValueError, RecursionError, UnicodeError):
        versions.invalid()
    validate_package(package)
    m = package["mapping"]
    cid = m["carId"]
    if cid not in snapshot["cars"]:
        versions.conflict("BASE_RECHECK_FAILED")
    origin = {k: package[k] for k in ("baseCommit", "catalogSha256", "carSha256", "mappingRevision")}
    origin.update(mappingSha256=digest(m), changed=package["carSha256"] != snapshot["cars"][cid]["sha256"])
    proposal = {k: m[k] for k in (*versions.IDENTITY, "versionId", "seriesId", "seriesName")}
    proposal.update(kind="recheck", sourceUrl=m["sourceIds"][0], note="待人工复核", origin=origin)
    check_origin(service.rules, base, snapshot, cid, proposal)
    versions.mapping_for(proposal, snapshot["cars"][cid]["record"], snapshot["cars"],
                         versions.registry(conn, base, snapshot), "", service.config.allowed_reference_domains,
                         versions.source_policy(service))
    return {"carId": cid, "proposal": {**proposal, "note": ""}, "excludedChanges": list(package["changes"])}
