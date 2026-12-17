"""Read-only 07-B.3 contract. No file I/O, signing, approval or publication.

The caller supplies the pinned catalog_guard snapshot, trusted exact source
hosts and actual Git blob bytes. Neither a package checksum nor a matching
review binding authenticates a person or authorizes a release.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from urllib.parse import unquote, urlsplit

# Exact public host spellings from the reference list at introduction.
# Never import configuration or additional demo domains from the candidate tree.
SOURCE_HOSTS = frozenset((
    "www.ciasi.org.cn",
    "ciasi.org.cn",
    "www.c-ncap.org.cn",
    "c-ncap.org.cn",
    "www.iihs.org",
    "iihs.org",
    "www.euroncap.com",
    "euroncap.com",
    "www.miit.gov.cn",
    "www.samr.gov.cn",
    "www.catarc.ac.cn",
    "www.autohome.com.cn",
    "www.dongchedi.com",
    "www.yiche.com",
    "www.bydauto.com.cn",
    "www.lixiang.com",
    "www.nio.com",
    "www.xiaopeng.com",
    "www.xiaomiev.com",
    "www.tesla.cn",
    "www.tesla.com",
    "www.volvocars.com",
    "www.vw.com.cn",
    "www.faw-vw.com",
    "www.svw-volkswagen.com",
    "www.toyota.com.cn",
    "www.honda.com.cn",
    "www.geely.com",
    "www.chery.cn",
    "www.changan.com.cn",
    "www.gwm.com.cn",
    "www.zeekrlife.com",
    "www.aito.auto",
    "www.im-motors.com",
    "www.avatr.com",
    "www.leapmotor.com",
    "www.deepal.com.cn",
    "www.lynkco.com",
))
SCHEMA = "SafeCarVersionCatalogV1"
IDENTITY = ("modelYear", "generation", "power", "trim")
MAPPING = {"carId", "seriesId", "seriesName", "versionId", "market", "sourceIds", *IDENTITY}
PACKAGE = {"schema", "baseCommit", "catalogSha256", "carSha256", "mappingRevision",
           "mapping", "changes", "sha256"}


def _require(condition, code):
    if not condition:
        raise ValueError(code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _reject_number(_):
    raise ValueError("only integers allowed")


def _parse(raw, limit):
    _require(isinstance(raw, bytes) and 0 < len(raw) <= limit, "invalid document size")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_constant=_reject_number, parse_float=_reject_number)
    except RecursionError:
        raise ValueError("excessive nesting") from None


def _positive(value):
    return type(value) is int and 1 <= value < 2**53


def _text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()
            and value == value.strip())


def _hex(value, size):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{%d}" % size, value)


def _source(url, hosts):
    _require(_text(url, 2048) and not re.search(r"[\s\\?#]", url), "invalid source")
    parsed = urlsplit(url)
    _require(parsed.scheme == "https" and parsed.hostname in hosts
             and parsed.netloc == parsed.hostname and url.startswith("https://")
             and parsed.hostname and "." in parsed.hostname
             and re.fullmatch(r"[a-z0-9.-]+\.[a-z]+", parsed.hostname), "unapproved source host")
    path = unquote(parsed.path, errors="strict")
    _require(any(part.strip() for part in path.split("/")) and path.isprintable() and not re.search(r"[\\?#%]", path)
             and not {".", ".."}.intersection(path.split("/")), "invalid detail page")


def _row(row, cars, hosts):
    _require(isinstance(row, dict) and set(row) == MAPPING | {"revision"}, "unexpected version fields")
    _require(_positive(row["revision"]) and row["market"] == "CN", "invalid revision or market")
    vid = row["versionId"]
    _require(_text(vid, 26) and re.fullmatch(r"v_[a-f0-9]{24}", vid) and vid not in cars, "invalid ID")
    for field in ("carId", "seriesId"):
        _require(_text(row[field], 81) and row[field] in cars, "unknown car or anchor")
    _require(_text(row["seriesName"], 100), "invalid series name")
    year, generation, power, trim = (row[k] for k in IDENTITY)
    _require(year == "unknown" or (_positive(year) and 1000 <= year <= 9999), "invalid model year")
    _require(generation == "unknown" or _positive(generation), "invalid generation")
    _require(power in ("unknown", "BEV", "PHEV", "HEV", "ICE", "REEV"), "invalid power")
    _require(trim is None or _text(trim, 120), "invalid trim")
    _require((year, generation, power, trim) != ("unknown", "unknown", "unknown", None), "empty identity")
    sources = row["sourceIds"]
    _require(isinstance(sources, list) and len(sources) == 1, "one public source required")
    _source(sources[0], hosts)


def read_catalog(raw: bytes, cars: dict, hosts: frozenset[str]) -> dict:
    """Check a present, complete public snapshot. Missing files are handled separately."""
    _require(isinstance(hosts, frozenset) and hosts, "trusted hosts required")
    data = _parse(raw, 4 * 1024 * 1024)
    _require(isinstance(data, dict) and set(data) == {"schema", "revision", "mappings"}
             and data["schema"] == SCHEMA and _positive(data["revision"]), "invalid catalog")
    rows = data["mappings"]
    _require(isinstance(rows, list) and rows, "empty catalog")
    seen, combinations, parents = set(), set(), {}
    for row in rows:
        _row(row, cars, hosts)
        vid, cid, anchor = row["versionId"], row["carId"], row["seriesId"]
        _require(vid not in seen, "duplicate version ID")
        seen.add(vid)
        _require(cars[cid]["record"]["brand"] == cars[anchor]["record"]["brand"], "different brand")
        parent = (anchor, row["seriesName"])
        _require(parents.setdefault(cid, parent) == parent, "conflicting series")
        trim = row["trim"]
        label = " ".join(unicodedata.normalize("NFKC", trim).casefold().split()) if trim else None
        key = (anchor, row["modelYear"], row["generation"], row["power"], label)
        _require(key not in combinations, "duplicate combination")
        combinations.add(key)
    for parent in parents.values():
        _require(parents.get(parent[0]) == parent, "missing or inconsistent anchor")
    _require([r["versionId"] for r in rows] == sorted(seen), "unstable order")
    _require(sum(r["revision"] for r in rows) == data["revision"], "inconsistent revision")
    return data


def check_transition(old: dict, new: dict) -> tuple[dict, int]:
    """Compare two already validated public snapshots, without granting release."""
    _require(new["revision"] == old["revision"] + 1, "wrong catalog revision")
    before = {r["versionId"]: r for r in old["mappings"]}
    after = {r["versionId"]: r for r in new["mappings"]}
    _require(before.keys() <= after.keys(), "deletion forbidden")
    changed = [r for vid, r in after.items() if before.get(vid) != r]
    _require(len(changed) == 1, "expected one changed version")
    row = changed[0]
    vid = row["versionId"]
    prior = before.get(vid)
    if prior:
        for field in ("carId", "seriesId", "seriesName", *IDENTITY):
            unknown = field in IDENTITY and prior[field] == (None if field == "trim" else "unknown")
            _require(unknown or prior[field] == row[field], "identity replacement")
        _require(any(prior[k] != row[k] for k in MAPPING), "unchanged version")
    revision = prior["revision"] if prior else 0
    _require(row["revision"] == revision + 1, "wrong version revision")
    return row, revision


def review_binding(base: dict, previous: bytes | None, proposed: bytes, candidate: bytes,
                   hosts: frozenset[str]) -> dict:
    """Describe one exact change for independent review, never return publishable data.

    previous=None is permitted only for an absence established at the trusted commit.
    The local mapping counter is intentionally distinct from the public revision.
    """
    _require(_hex(base["commit"], 40) and _hex(base["jsonSha256"], 64), "untrusted baseline")
    cars = base["cars"]
    old = read_catalog(previous, cars, hosts) if previous is not None else {"revision": 0, "mappings": []}
    new = read_catalog(proposed, cars, hosts)
    row, revision = check_transition(old, new)
    package = _parse(candidate, 65536)
    _require(isinstance(package, dict) and set(package) == PACKAGE
             and package["schema"] == "SafeCarVersionV1" and package["changes"] == {}
             and _positive(package["mappingRevision"]), "expected identity-only candidate")
    checksum = package.pop("sha256")
    _require(checksum == _sha(_canonical(package)), "candidate digest mismatch")
    _require(package["baseCommit"] == base["commit"] and package["catalogSha256"] == base["jsonSha256"],
             "stale baseline")
    mapping = package["mapping"]
    _require(isinstance(mapping, dict) and set(mapping) == MAPPING, "invalid candidate fields")
    _require(_canonical(mapping) == _canonical({k: row[k] for k in MAPPING}), "candidate mismatch")
    cid, vid = row["carId"], row["versionId"]
    car_hash = cars[cid]["sha256"]
    _require(_hex(car_hash, 64) and package["carSha256"] == car_hash, "wrong car digest")
    return {"schema": "SafeCarVersionReviewV1", "baseCommit": base["commit"],
            "catalogSha256": base["jsonSha256"], "carId": cid, "carSha256": car_hash,
            "versionId": vid, "operation": "correct" if revision else "add",
            "previousSha256": _sha(previous) if previous is not None else None,
            "proposedSha256": _sha(proposed), "candidateSha256": checksum,
            "mappingRevision": package["mappingRevision"], "previousRevision": revision,
            "revision": row["revision"], "catalogRevision": new["revision"]}


def initial_review_binding(base: dict, proposed: bytes, mapping_revision: int) -> dict:
    """Reconstruct the workbench identity-only checksum from the first public Git blob.

    The caller proves historical absence. The local counter is an owner attestation,
    never inferred from the public revision or treated as proof of freshness.
    """
    _require(not base.get("versions") and _positive(mapping_revision), "expected initial registration")
    catalog = read_catalog(proposed, base["cars"], SOURCE_HOSTS)
    _require(catalog["revision"] == 1 and len(catalog["mappings"]) == 1, "first entry only")
    row = catalog["mappings"][0]
    _require(row["carId"] == row["seriesId"], "expected self anchor")
    package = {"schema": "SafeCarVersionV1", "baseCommit": base["commit"],
               "catalogSha256": base["jsonSha256"], "carSha256": base["cars"][row["carId"]]["sha256"],
               "mappingRevision": mapping_revision, "mapping": {k: row[k] for k in MAPPING}, "changes": {}}
    candidate = _canonical({**package, "sha256": _sha(_canonical(package))})
    return review_binding(base, None, proposed, candidate, SOURCE_HOSTS)


def release_evidence_sha256(review: dict, run_id: str, owner: str, reviewed_at: str, audit_sha256: str) -> str:
    """Bind the private, anchored approval digest to exactly one frozen release review."""
    _require(_hex(audit_sha256, 64) and audit_sha256 != "0" * 64, "invalid audit digest")
    evidence = {"schema": "SafeCarVersionEvidenceV1", "runId": run_id, "reviewerId": owner,
                "reviewedAt": reviewed_at, "reviewAuditSha256": audit_sha256,
                "reviewSha256": _sha(_canonical(review)), "decision": "approved",
                "ownerParticipatedInEditing": False}
    return _sha(_canonical(evidence))


def check_review_drift(frozen: bytes, base: dict, previous: bytes | None, proposed: bytes,
                       candidate: bytes, hosts: frozenset[str]) -> None:
    """Compare with a separately frozen review record. Provenance is the caller's responsibility."""
    current = review_binding(base, previous, proposed, candidate, hosts)
    _require(_canonical(_parse(frozen, 8192)) == _canonical(current), "review binding changed")
