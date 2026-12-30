"""Private, commit-bound version registry. Only reviewed identity fields enter the registry."""
from __future__ import annotations

import hashlib
import json
import secrets
import time
import unicodedata
from urllib.parse import urlsplit

from .auth import enforce_no_self_review
from .errors import WorkbenchError
from .evidence import validate_external_reference_url
from .report_leads import version_targets

KINDS = ("initial", "year", "generation", "power", "trim", "correction")
FIELDS = {"kind", "seriesId", "seriesName", "versionId", "generation", "modelYear", "power",
          "trim", "sourceUrl", "note"}
IDENTITY = ("generation", "modelYear", "power", "trim")
LEASE_SECONDS = 120


def invalid(message="Invalid version request"):
    raise WorkbenchError(400, "VALIDATION_ERROR", message)


def conflict(code="VERSION_CONFLICT"):
    raise WorkbenchError(409, code, "Refresh the workbench before continuing")


def _device_busy(expires, epoch):
    # Expose only the wait for this draft at the time of the failed write.
    details = None
    if type(expires) is int and epoch <= expires <= epoch + LEASE_SECONDS:
        details = {"retryAfterSeconds": expires - epoch}
    raise WorkbenchError(409, "DEVICE_BUSY", "This draft is still protected after a recent save", details)


def public_rows(snapshot):
    """The pinned commit fixes the public revision independently of local approval counts."""
    if "versions" not in snapshot:
        return {}
    return {r["versionId"]: r for r in snapshot["versions"]["catalog"]["mappings"]}


def registry(conn, base, snapshot):
    """Overlay local approvals without writing public rows to the approval ledger."""
    if snapshot["commit"] != base:
        conflict("BASE_RECHECK_FAILED")
    index = {}
    owners = {}
    for vid, row in public_rows(snapshot).items():
        owners[vid] = row["carId"]
        index.setdefault(row["carId"], {})[vid] = {k: v for k, v in row.items() if k != "revision"}
    for row in conn.execute("""
        SELECT car_id, mapping_revision, mapping FROM approved_versions
        WHERE base_commit=? ORDER BY car_id, mapping_revision
    """, (base,)):
        item = json.loads(row["mapping"])
        versions = index.setdefault(row["car_id"], {})
        vid = item["versionId"]
        if item["carId"] != row["car_id"] or owners.setdefault(vid, item["carId"]) != item["carId"]:
            conflict("BASE_RECHECK_FAILED")
        old = versions.get(vid)
        if old and ((old["seriesId"], old["seriesName"]) != (item["seriesId"], item["seriesName"])
                    or replaces_identity(old, item)):
            conflict("BASE_RECHECK_FAILED")
        versions[vid] = item
    # Reject old local rows that would conflict with a now visible public entry.
    combinations = set()
    for group in index.values():
        first = next(iter(group.values()))
        group_key = first["seriesId"], first["seriesName"]
        anchor = next(iter(index.get(first["seriesId"], {}).values()), None)
        if not anchor or (anchor["seriesId"], anchor["seriesName"]) != group_key:
            conflict("BASE_RECHECK_FAILED")
        for item in group.values():
            key = (item["seriesId"], *identity(item))
            if (key in combinations or (item["seriesId"], item["seriesName"]) != group_key):
                conflict("BASE_RECHECK_FAILED")
            combinations.add(key)
    return index


def targets(car, index, public):
    rows = tuple(index.get(car["id"], {}).values())
    sources = frozenset(source for row in rows for source in row["sourceIds"])
    result = version_targets(car, rows, sources)
    for target, row in zip(result, rows):
        original = public.get(row["versionId"])
        if original:
            target["publicRevision"] = original["revision"]
            target["origin"] = "public" if all(original[k] == v for k, v in row.items()) else "correction"
        else:
            target["origin"] = "local"
    return result


def revision(conn, base, car_id):
    return conn.execute("SELECT COUNT(*) FROM approved_versions WHERE base_commit=? AND car_id=?",
                        (base, car_id)).fetchone()[0]


def check_scope(conn, base, car, version_id, expected, snapshot):
    current = revision(conn, base, car["id"])
    if type(expected) is not int or expected != current:
        conflict()
    rows = registry(conn, base, snapshot).get(car["id"])
    if rows:
        if not isinstance(version_id, str) or version_id not in rows:
            invalid("Select one approved version")
        return rows[version_id]
    elif version_id != car["id"]:
        invalid("Unknown legacy target")


def version_bound(conn, row):
    binding = conn.execute("SELECT version_id, mapping_revision FROM submission_versions WHERE submission_id=?",
                           (row["id"],)).fetchone()
    return bool(binding and (binding["mapping_revision"] or binding["version_id"] != row["target_car_id"]))


def check_draft(conn, row, base, snapshot):
    if row["kind"] != "edit_car":
        return
    binding = conn.execute("SELECT * FROM submission_versions WHERE submission_id=?", (row["id"],)).fetchone()
    expected = binding["mapping_revision"] if binding else 0
    vid = binding["version_id"] if binding else row["target_car_id"]
    if (expected or vid != row["target_car_id"]) and row["base_commit"] != base:
        conflict()
    return check_scope(conn, base, {"id": row["target_car_id"]}, vid, expected, snapshot)


def claim_draft(conn, submission_id, session):
    """Same-account device lease, independent of author and participant permissions."""
    digest = hashlib.sha256(session.session_id.encode()).hexdigest()
    epoch = int(time.time())
    result = conn.execute("""
        INSERT INTO draft_devices(submission_id, user_id, digest, expires) VALUES (?,?,?,?)
        ON CONFLICT(submission_id, user_id) DO UPDATE SET digest=excluded.digest, expires=excluded.expires
        WHERE draft_devices.digest=excluded.digest OR draft_devices.expires<=?
    """, (submission_id, session.user_id, digest, epoch + LEASE_SECONDS, epoch))
    if result.rowcount != 1:
        lease = conn.execute("SELECT expires FROM draft_devices WHERE submission_id=? AND user_id=?",
                             (submission_id, session.user_id)).fetchone()
        _device_busy(lease["expires"] if lease else None, epoch)


def check_create_available(conn, base, car_id):
    if conn.execute("""SELECT 1 FROM version_requests WHERE base_commit=? AND car_id=?
                       AND state IN ('draft','submitted','reviewing','returned')""", (base, car_id)).fetchone():
        conflict("APPLICATION_BUSY")


def check_available(conn, base, car_id, *, ordinary_id=None, request_id=None):
    if conn.execute("""
        SELECT 1 FROM version_requests WHERE base_commit=? AND car_id=? AND id!=?
        AND state IN ('submitted','reviewing','returned')
    """, (base, car_id, request_id or "")).fetchone() or conn.execute("""
        SELECT 1 FROM submissions WHERE base_commit=? AND target_car_id=? AND id!=?
        AND status IN ('submitted','changes_requested','human_approved_low_risk_ready','exporting_manual_pr')
    """, (base, car_id, ordinary_id or "")).fetchone():
        conflict("APPLICATION_BUSY")


def _text(value, limit, required=True):
    if (not isinstance(value, str) or len(value) > limit or value != value.strip()
            or (required and not value) or not value.isprintable()):
        invalid()


def normalized_label(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def identity(row):
    return (row["generation"], row["modelYear"], row["power"],
            normalized_label(row["trim"]) if row["trim"] is not None else None)


def replaces_identity(old, entry):
    return any(old[k] != entry[k] and old[k] != (None if k == "trim" else "unknown") for k in IDENTITY)


def source_policy(service):
    # Reuse the materialized BASE validator. Synthetic domains never enter the public allowlist.
    if not hasattr(service.rules._guard, "version_rules"):
        return None
    rules = service.rules._guard.version_rules()
    hosts = rules["SOURCE_HOSTS"]
    if service.config.demo_auth_allowed:
        hosts = hosts.union(service.config.extra_allowed_reference_domains)
    return rules["_source"], hosts


def check_source(policy, url):
    if policy is None:
        conflict("BASE_RECHECK_FAILED")
    validate, hosts = policy
    try:
        validate(url, hosts)
    except ValueError:
        raise WorkbenchError(400, "VERSION_SOURCE_INVALID", "Use an approved public detail URL") from None


def mapping_for(proposal, car, cars, index, request_id, domains, policy):
    """Revalidate both on submission and on approval. The caller never supplies a new ID."""
    p = proposal
    recheck = isinstance(p, dict) and p.get("kind") == "recheck"
    if not isinstance(p, dict) or set(p) != (FIELDS | {"origin"} if recheck else FIELDS) or (
            not recheck and p["kind"] not in KINDS):
        invalid()
    _text(p["seriesName"], 100)
    _text(p["note"], 1000)
    _text(p["seriesId"], 81)
    if p["trim"] is not None:
        _text(p["trim"], 120)
    try:
        source = validate_external_reference_url(p["sourceUrl"], allowed_domains=domains)
        parsed = urlsplit(source)
    except ValueError:
        invalid("Malformed source URL")
    if "?" in source or "#" in source or parsed.path in ("", "/"):
        invalid("Provide a public source page, without query or fragment")
    check_source(policy, source)
    anchor = cars.get(p["seriesId"])
    if not anchor or anchor["record"]["brand"] != car["brand"]:
        invalid("Series must belong to this brand")
    previous = index.get(car["id"], {})
    if not recheck and bool(previous) == (p["kind"] == "initial"):
        invalid("First mapping required exactly once")
    if p["seriesId"] != car["id"] and not index.get(p["seriesId"]):
        invalid("Choose an existing series or start with this car")
    for item in (*previous.values(), *index.get(p["seriesId"], {}).values()):
        if (item["seriesId"], item["seriesName"]) != (p["seriesId"], p["seriesName"]):
            invalid("Inconsistent series")
    correcting = p["kind"] == "correction"
    if correcting:
        _text(p["versionId"], 64)
        if p["versionId"] not in previous:
            invalid("Unknown correction target")
    elif recheck:
        if any(p["versionId"] in group for group in index.values()):
            conflict("VERSION_ALREADY_MAPPED")
    elif p["versionId"] is not None:
        invalid("New version ID must be assigned by server")
    version_id = p["versionId"] if correcting or recheck else "v_" + request_id[3:]
    if version_id in cars or (not correcting and any(version_id in rows for rows in index.values())):
        conflict("VERSION_ALREADY_MAPPED")
    entry = {k: p[k] for k in (*IDENTITY, "seriesId", "seriesName")}
    entry.update(carId=car["id"], market="CN", versionId=version_id, sourceIds=[source])
    entry["power"] = version_targets(car, (entry,), frozenset([source]))[0]["power"]
    dimension = {"year": "modelYear", "generation": "generation", "power": "power", "trim": "trim"}.get(p["kind"])
    # The category describes intent. A year or power can occur in multiple combinations.
    if dimension and entry[dimension] == (None if dimension == "trim" else "unknown"):
        invalid("Supply the selected dimension")
    if all(entry[k] == "unknown" for k in ("generation", "modelYear", "power")) and entry["trim"] is None:
        invalid("Supply at least one version detail")
    if correcting:
        old = previous[version_id]
        # Never clear or replace a known dimension on the same ID, even across several requests.
        if replaces_identity(old, entry):
            raise WorkbenchError(400, "VERSION_IDENTITY_CHANGED", "Known version identity changed")
        if old == entry:
            raise WorkbenchError(400, "VERSION_UNCHANGED", "No change to identity or source")
    for group in index.values():
        for other in group.values():
            if correcting and (other["carId"], other["versionId"]) == (car["id"], version_id):
                continue
            if other["seriesId"] == entry["seriesId"] and identity(other) == identity(entry):
                raise WorkbenchError(400, "VERSION_DUPLICATE", "Duplicate version combination")
    return entry


def describe(row, session):
    return dict(id=row["id"], carId=row["car_id"], revision=row["revision"], state=row["state"],
                mine=row["author_id"] == session.user_id, reviewing=row["reviewer_id"] == session.user_id,
                proposal=json.loads(row["proposal"]), reason=row["reason"], updatedAt=row["updated_at"])


def list_requests(conn, base, session):
    rows = conn.execute("""
        SELECT * FROM version_requests WHERE base_commit=? AND
        (author_id=? OR (?='admin' AND state IN ('submitted','reviewing','approved','rejected')))
        ORDER BY updated_at DESC, rowid DESC
    """, (base, session.user_id, session.role))
    return [describe(row, session) for row in rows]


def apply(conn, session, body, snapshot, domains, now, verify_origin, policy):
    cars = snapshot["cars"]
    action = body.get("action")
    transitions = {
        "create": ((), "draft"), "save": (("draft", "returned"), "draft"),
        "submit": (("draft", "returned"), "submitted"), "withdraw": (("submitted",), "draft"),
        "cancel": (("draft", "returned"), "cancelled"), "start": (("submitted",), "reviewing"),
        "return": (("reviewing",), "returned"), "approve": (("reviewing",), "approved"),
        "reject": (("reviewing",), "rejected"), "release": (("reviewing",), "submitted"),
    }
    if not isinstance(action, str) or action not in transitions:
        invalid()
    review = action in ("start", "return", "approve", "reject", "release")
    writing = action in ("create", "save", "submit")
    fields = {"action", "baseCommit", "carId", "expectedRevision", "mappingRevision"}
    if action != "create":
        fields.add("id")
    if writing:
        fields.add("proposal")
    if not review:
        fields.add("device")
    if review and action not in ("start", "release"):
        fields.add("reason")
    if set(body) != fields or type(body["expectedRevision"]) is not int:
        invalid()
    base, car_id = body["baseCommit"], body["carId"]
    _text(car_id, 81)
    if car_id not in cars:
        invalid()
    if type(body["mappingRevision"]) is not int or body["mappingRevision"] != revision(conn, base, car_id):
        conflict()
    device = None
    if not review:
        _text(body["device"], 128)
        device = hashlib.sha256((session.session_id + ":" + body["device"]).encode()).hexdigest()
    epoch = int(time.time())
    allowed, state = transitions[action]
    if action == "create":
        if body["expectedRevision"] != 0:
            conflict()
        check_create_available(conn, base, car_id)
        request_id = "vr_" + secrets.token_hex(12)
        old, reviewer, reason = None, None, ""
    else:
        request_id = body["id"]
        _text(request_id, 64)
        row = conn.execute("SELECT * FROM version_requests WHERE id=? AND base_commit=? AND car_id=?",
                           (request_id, base, car_id)).fetchone()
        if not row:
            raise WorkbenchError(404, "NOT_FOUND", "Version request not found")
        old, reviewer, reason = row["state"], row["reviewer_id"], row["reason"]
        if review:
            enforce_no_self_review(session, row["author_id"], [])
            if action != "start" and reviewer != session.user_id:
                raise WorkbenchError(403, "FORBIDDEN", "Only the assigned reviewer may decide")
            reviewer = session.user_id
            reason = body.get("reason", "")
            if action not in ("start", "release"):
                _text(reason, 500)
        elif session.user_id != row["author_id"]:
            raise WorkbenchError(403, "FORBIDDEN", "Only the author may edit")
        elif row["lease_until"] > epoch and row["device_digest"] != device:
            _device_busy(row["lease_until"], epoch)
        if old not in allowed or row["revision"] != body["expectedRevision"]:
            conflict()
    if action in ("submit", "approve"):
        check_available(conn, base, car_id, request_id=request_id)
    if writing:
        proposal = body["proposal"]
    else:
        proposal = json.loads(row["proposal"])
    if writing or action == "approve":
        if isinstance(proposal, dict) and proposal.get("kind") == "recheck":
            verify_origin(car_id, proposal)
        if action != "create":
            saved = json.loads(row["proposal"])
            if isinstance(proposal, dict) and proposal.get("origin") != saved.get("origin"):
                invalid()
        mapping = mapping_for(proposal, cars[car_id]["record"], cars, registry(conn, base, snapshot),
                              request_id, domains, policy)
        proposal = {**proposal, "power": mapping["power"]}
    if state not in ("draft", "returned") or review:
        device = None
    if action in ("submit", "release"):
        reviewer, reason = None, ""
    payload = json.dumps(proposal, ensure_ascii=False)
    until = epoch + LEASE_SECONDS if device else 0
    if action == "create":
        conn.execute("""INSERT INTO version_requests
            (id,base_commit,car_id,author_id,revision,state,proposal,device_digest,lease_until,updated_at)
            VALUES (?,?,?,?,1,?,?,?,?,?)""",
            (request_id, base, car_id, session.user_id, state, payload, device, until, now))
    else:
        conn.execute("""UPDATE version_requests SET revision=revision+1, state=?, proposal=?, reviewer_id=?,
                        reason=?, device_digest=?, lease_until=?, updated_at=? WHERE id=?""",
                     (state, payload, reviewer, reason, device, until, now, request_id))
    if action == "approve":
        conn.execute("""INSERT INTO approved_versions(request_id,base_commit,car_id,mapping_revision,mapping)
                        VALUES (?,?,?,?,?)""",
                     (request_id, base, car_id, body["mappingRevision"] + 1, json.dumps(mapping, ensure_ascii=False)))
    result = conn.execute("SELECT * FROM version_requests WHERE id=?", (request_id,)).fetchone()
    return old, describe(result, session)
