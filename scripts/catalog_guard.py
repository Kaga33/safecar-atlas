"""Read-only catalog snapshots and comparison. Python 3.10+, standard library only."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
from functools import cache
import hashlib
import json
import math
import ntpath
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
from collections import Counter
from urllib.parse import quote, urlsplit

CATALOG = "src/data/cars.json"
IMAGES = "public/images/"
VERSIONS = "src/data/versions.json"
VERSION_RULE = "scripts/version_catalog.py"
DATA_PATHS = (CATALOG, IMAGES, VERSIONS)
SITE = "https://www.safecar.dpdns.org/"
INITIAL = "9827e9cd0e247e1fcfec129e329d495dcb02342e"
PR1_BOOTSTRAP_BASE = "3b6b572755dfcaaf26cd096172ad9f2393077a29"
APPROVAL_POLICY_PATH = "scripts/approval_policy.json"
APPROVAL_PUBKEYS_PATH = "scripts/trusted_approvers.pub"
VERSION_NAMESPACE = "safecar-atlas-version-release"
VERSION_SCOPE = "version-initial-add"
WHOLE_SCOPE = "whole-car-verification"
WHOLE_NAMESPACE = "safecar-atlas-whole-car-verification"
MAX_BUNDLE_BYTES = 32768
MAX_TRANSPORT_BYTES = 4 * ((MAX_BUNDLE_BYTES + 2) // 3)
SSH_VERIFY_TIMEOUT_SECONDS = 30
GIT_SUBPROCESS_TIMEOUT_SECONDS = 60

PRINCIPAL_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
CORRECTION = "verified-safety-correction"
MIGRATION = "stage03-unknown-migration"
CIASI_ASSIST_NOTE = "ciasi-assist-note-correction"
D19_TRIM = "ciasi-d19-1016-model-correction"
D19_CAR = "leapmotor-d19-2026"
D19_BEFORE = "FZ6530BEVWD19E（2026款 纯电 620 智尊版 六座） / FFZ6530BEVWD19A（2026款 纯电 720 智尊版 六座）"
D19_AFTER = D19_BEFORE.replace("FFZ6530BEVWD19A", "FZ6530BEVWD19A")
# Git blob bytes at 553e701 and the same file with only the duplicated F removed.
D19_CATALOG_HASHES = (
    "8dec02f209b01ff4330131903e290dbc09095fad617138a8a15e8cddb1adc2f3",
    "81c1693c97e3f53f310861f2ae3180c5398e92c6d75c9e0fdccc6d40d9ec8ff4",
)
# Optional, one catalog transition only. These hashes reveal no unpublished text.
CONFIG_20261219 = "verified-config-20261219"
CONFIG_20261219_REVIEW = "46d2777cb8903ccb71baae5f962b00641419244d3fe7206c6ecaac730795355e"
CONFIG_20261219_PINS = {
    "catalogs": ("2bdd4d2ca1651c48a2e16893f9e76e98afdf5ebe32f9a3774835b57c233dcf09",
                 "5a0cc2625092c70013fc419d7191b87ddade6d3a8083eb9699919bc12ef98f15"),
    "changes": "5831a282693dc4818c058877dd18d9be638ace32b3856eb62536ebe482b83551",
    "structure": "274574667b8004a070b2c2078bb30be674452c804b7529b37eb8fd38846f1779",
    "images": "bcd2f93dc9fca84edfaf4da6e2e8976c229116004d24c7919201c3025c03f4e3",
    "evidence": "65f77e8845282ebab865c4892d8276e0e47f17719f59c49536bbccac1a33eaee",
}
# One verified model, three exact changes, no registration implied.
CAMRY_20261220 = "verified-camry-20261220"
CAMRY_20261220_REVIEW = "492589579c05e6161b396debb8a067c87b6fe3a8b213e04dd7a48df55d570266"
CAMRY_20261220_PINS = {
    "catalogs": ("c47be97c7ae3c0979388bdd8a35244117b6ea00fe2ba64e83aaac2e6168bf717",
                 "e768c093d5ffeaf517ce6311fc5ad4b61db495dc2cffc316235585d3cd98a434"),
    "changes": "88cbbf3111edb2ed37195fc799b0ccae1ec4a5a5bdae18a4be9ded43e5cb7101",
    "structure": "f08cfbfff2976e8721aa673fab44d45ec0196ed0c4f6b2ff483f165801149288",
    "images": "d6d74edd3e24b5f0d67b1d1d52d11acf8a1c56ebe880e081a62097cdb5aec012",
    "evidence": "7738f4c5adc7e93c46ce621955942edbe9c7a13cda06dab938abe340adf85944",
}
# One append to a four-photo gallery. No registration or public attribution data here.
RAV4_PHOTO = "verified-rav4-photo-20261224"
RAV4_PHOTO_CAR = "toyota-rav4-gen6-20"
RAV4_PHOTO_PINS = {
    "catalogs": ("1b6f14cdcd530e6d9049fc2100fc677c14be84056df55c3fc1a71cc8aa32bbf6",
                 "9477038121c9163f06b2754d1fadeea9b3bbd9f396572da5dc91df51aba1a258"),
    "changes": "b318fae64021e8d94e42526233a1b235c4b930bbc5fca389349b9eda00f24486",
    "structure": "d9368b254afdf12ae233a7129bcb4410596343f975e57a9453015f4eb463a729",
    "images": "65c670244b23c95faecd5a4b40c54a39732ae5110ce67294ba773fa58eea4ba3",
    "evidence": "6cc007dffcc3a14ca02fec9422b56c4956b88976fb1723661e01217e7d3e21a7",
}
# The two report links stay in order. Only one specific manufacturer link may follow.
SYLPHY_SPEC = "verified-sylphy-spec-20261225"
SYLPHY_SPEC_CAR = "nissan-sylphy-2024"
SYLPHY_SPEC_URL = "https://www.dongfeng-nissan.com.cn/car/sylphy-14th/detail"
SYLPHY_SPEC_PINS = {
    "catalogs": ("9477038121c9163f06b2754d1fadeea9b3bbd9f396572da5dc91df51aba1a258",
                 "6ab69fb728f2da179e94a03f8aa23462aeb770d50bf5e0dd1cf33773aa351060"),
    "changes": "2b3a6e08debeef19420b33530a4f3dc6ddbd452f239f8351098b966a3169f4fc",
    "structure": "ed1383bd7b6137345b68eb78769e6ff106f6b593d81faa70f76fa1e059adc27f",
    "images": "65c670244b23c95faecd5a4b40c54a39732ae5110ce67294ba773fa58eea4ba3",
    "evidence": "85050d3aa72b902194d2e0c8206de320ed22a3a7485251a9397d4c55c003ce63",
}
REQUIRED_SCOPES = frozenset({CORRECTION, MIGRATION})
ACTIVE_SCOPES = frozenset({
    CORRECTION, MIGRATION, CIASI_ASSIST_NOTE, D19_TRIM, CONFIG_20261219, CAMRY_20261220, RAV4_PHOTO, SYLPHY_SPEC,
})
CIASI_ASSIST_NOTE_PATH_RE = re.compile(r"\AcrashTests\[C-IASI:[0-9]+\]\.details\.additionalNotes\Z")
CIASI_ASSIST_RATE_RE = re.compile(r"(辅助安全得分率\s*[：:]?\s*)([0-9]+(?:\.[0-9]+)?)%")
CIASI_PERCENT_NUM_RE = re.compile(r"\A(?:0|[1-9][0-9]*)(?:\.[0-9]{1,2})?\Z")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
UTC_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
ED25519_WIRE_PREFIX = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"
EVIDENCE_TYPES = frozenset({
    "official-source", "unknown-deinference", "community-evidence", "rollback-reference",
})
CORE_NEVER_APPROVABLE = frozenset({
    "CAR_REMOVED_OR_RENAMED", "CAR_ADDED", "VERIFICATION", "IDENTITY", "IMAGE_REFERENCE",
    "LINK_REMOVED", "EVIDENCE_REMOVED", "REPORT_ORDER_OR_SET", "PREFERRED_REPORT_CHANGED",
    "REPORT_CHANGED", "REPORT_REMOVED", "REPORT_REASSIGNED", "REPORT_ADDED",
    "REPORT_URL_MISSING", "UNRECOGNIZED_REPORT_URL", "UNEXPLAINED_JSON_CHANGE",
    "IMAGE_REMOVED", "IMAGE_REPLACED",
})
# The trusted implementation caps each policy at known v2 fields and exact JSON types.
COMMON_FIELDS = {
    ("hardware", "airbags", "baseCount"): (int,),
    ("hardware", "airbags", "testedCount"): (int,),
    **{("hardware", "airbags", k): (bool,) for k in ("curtainStandard", "knee", "center", "rearSide")},
    **{("hardware", "airbags", k): (str,) for k in ("curtainType", "note")},
    **{("hardware", "activeSafety", k): (bool,) for k in ("aebStandard", "l2Standard", "blindSpotWarning")},
    **{("hardware", "seatbelts", row, k): (str,) for row in ("front", "rear")
       for k in ("type", "dlt", "trimWarning", "note")},
    ("safetyTags",): (list,),
    ("groupAdvice", "oneLiner"): (str,),
    ("groupAdvice", "recommendedTrim"): (str,),
    ("groupAdvice", "highlights"): (list,),
    ("groupAdvice", "pitfalls"): (list,),
}
SCOPE_FIELDS = {
    MIGRATION: COMMON_FIELDS,
    RAV4_PHOTO: {("evidenceImages",): (list,)},
    SYLPHY_SPEC: {("referenceLinks",): (list,)},
    CAMRY_20261220: {path: COMMON_FIELDS[path] for path in (
        ("hardware", "airbags", "curtainType"),
        ("hardware", "airbags", "note"),
        ("groupAdvice", "oneLiner"),
    )},
    CONFIG_20261219: {path: COMMON_FIELDS[path] for path in (
        ("hardware", "airbags", "baseCount"), ("hardware", "airbags", "curtainStandard"),
        ("hardware", "airbags", "curtainType"), ("hardware", "airbags", "note"),
        ("hardware", "activeSafety", "aebStandard"),
        ("groupAdvice", "oneLiner"), ("groupAdvice", "recommendedTrim"), ("groupAdvice", "pitfalls"),
    )},
    CORRECTION: {
        **COMMON_FIELDS,
        ("groupAdvice", "consensusLevel"): (str,),
        **{("hardware", "bodyStructure", k): (int, float, type(None))
           for k in ("highStrengthSteelRatio", "hotFormedSteelRatio")},
        **{("hardware", "bodyStructure", k): (str,)
           for k in ("frontBumperMaterial", "rearBumperMaterial")},
        ("hardware", "batterySafety"): (dict, type(None)),
        **{("hardware", "batterySafety", k): (str,)
           for k in ("chemistry", "packProtection", "cellSupplier", "note")},
    },
    CIASI_ASSIST_NOTE: {
        ("crashTests",): (list,),
    },
    D19_TRIM: {("crashTests",): (list,)},
}
ALLOWED_METADATA_KEYS = frozenset({"version", "updatedAt"})


class ApprovalError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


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
    env.pop("CATALOG_APPROVAL_BUNDLE", None)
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


def display(old, new, changes, full, approval_result=None):
    blocked = any(row["block"] for row in changes)
    approved = (blocked and approval_result is not None and approval_result.get("verified") is True
                and not any(row["code"] == "VERIFICATION" or row["code"].startswith("VERSION_") for row in changes))
    result = "PASS_APPROVED" if approved else ("BLOCKED" if blocked else "PASS")
    exit_code = 0 if (not blocked or approved) else 1
    if full:
        payload = {"base": summary(old), "candidate": summary(new),
                   "result": result, "changes": changes}
        if approval_result is not None:
            payload["approval"] = approval_result
        print(encoded(payload).decode())
    else:
        print("base", summary(old))
        print("candidate", summary(new))
        print(result, dict(Counter(row["code"] for row in changes)))
        for row in changes:
            def brief(key):
                if key not in row:
                    return "<missing>"
                value = encoded(row[key]).decode()
                return value if len(value) <= 160 else value[:157] + "..."
            # JSON-escape untrusted fields for log output; never emit CI commands from the data.
            print("BLOCK" if row["block"] else "INFO", row["code"],
                  encoded([row["target"], row["path"]]).decode(), brief("before"), "->", brief("after"))
        if approval_result is not None:
            print("APPROVAL", encoded(approval_result).decode())
    return exit_code


def _is_strict_int(value) -> bool:
    return type(value) is int


def _parse_utc_timestamp(value: object, field_name: str) -> datetime:
    if not isinstance(value, str) or not UTC_TS_RE.fullmatch(value):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", f"invalid UTC timestamp for {field_name}")
    try:
        dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", f"invalid calendar timestamp for {field_name}") from exc
    if dt.strftime("%Y-%m-%dT%H:%M:%SZ") != value:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", f"non-canonical timestamp for {field_name}")
    return dt


def _strict_b64decode(text: object, field_name: str, max_decoded_bytes: int) -> bytes:
    if not isinstance(text, str) or not text or text != text.strip():
        raise ApprovalError("APPROVAL_FORMAT_ERROR", f"{field_name} must be non-empty stripped ASCII base64")
    try:
        raw_ascii = text.encode("ascii")
        decoded = base64.b64decode(raw_ascii, validate=True)
    except Exception as exc:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", f"{field_name} invalid base64") from exc
    if base64.b64encode(decoded).decode("ascii") != text:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", f"{field_name} non-canonical base64")
    if not decoded or len(decoded) > max_decoded_bytes:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", f"{field_name} decoded size out of bounds")
    return decoded


def _check_no_control_chars(text: str, field_name: str, *, allow_newlines: bool = False):
    for ch in text:
        code = ord(ch)
        if allow_newlines and ch in ("\n", "\r"):
            continue
        if code < 32 or code == 127:
            raise ApprovalError("APPROVAL_FORMAT_ERROR", f"{field_name} contains control characters")


def parse_approval_policy(raw_bytes: bytes) -> dict:
    if not isinstance(raw_bytes, (bytes, bytearray)) or not raw_bytes or len(raw_bytes) > 65536:
        raise ApprovalError("APPROVAL_POLICY_INVALID", "policy file missing, empty, or oversized")
    try:
        policy = loads_strict(bytes(raw_bytes))
    except Exception as exc:
        raise ApprovalError("APPROVAL_POLICY_INVALID", f"policy JSON parse failed: {type(exc).__name__}") from exc
    if not isinstance(policy, dict):
        raise ApprovalError("APPROVAL_POLICY_INVALID", "policy root must be an object")
    expected_keys = {
        "policyVersion", "signatureNamespace", "allowedKeyTypes", "maxTtlHours",
        "maxClockSkewSeconds", "maxBundleBytes", "inlineItemsLimit", "requiredFileMode",
        "neverApprovableBlockCodes", "scopes", "approvers",
    }
    if policy.get("policyVersion") == 2:
        expected_keys.add("versionRelease")
    if "wholeCarVerification" in policy:
        expected_keys.add("wholeCarVerification")
    if set(policy.keys()) != expected_keys:
        raise ApprovalError("APPROVAL_POLICY_INVALID", "policy keys do not match exact schema")
    if policy["policyVersion"] not in (1, 2) or not _is_strict_int(policy["policyVersion"]):
        raise ApprovalError("APPROVAL_POLICY_INVALID", "unsupported policyVersion")
    ns = policy["signatureNamespace"]
    if ns != "safecar-atlas-catalog-approval":
        raise ApprovalError("APPROVAL_POLICY_INVALID", "invalid signatureNamespace")
    if policy["allowedKeyTypes"] != ["ssh-ed25519"]:
        raise ApprovalError("APPROVAL_POLICY_INVALID", "allowedKeyTypes must be ['ssh-ed25519']")
    for key, lo, hi in (("maxTtlHours", 1, 168), ("maxClockSkewSeconds", 0, 600),
                        ("maxBundleBytes", 1024, MAX_BUNDLE_BYTES), ("inlineItemsLimit", 0, 100)):
        val = policy[key]
        if not _is_strict_int(val) or not (lo <= val <= hi):
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"{key} out of allowed range")
    if policy["requiredFileMode"] != "100644":
        raise ApprovalError("APPROVAL_POLICY_INVALID", "requiredFileMode must be '100644'")
    never_list = policy["neverApprovableBlockCodes"]
    if (not isinstance(never_list, list) or not never_list
            or not all(isinstance(c, str) and re.fullmatch(r"[A-Z][A-Z0-9_]+", c) for c in never_list)
            or len(set(never_list)) != len(never_list)):
        raise ApprovalError("APPROVAL_POLICY_INVALID", "invalid neverApprovableBlockCodes")
    never_set = set(never_list)
    if not CORE_NEVER_APPROVABLE.issubset(never_set):
        raise ApprovalError("APPROVAL_POLICY_INVALID", "missing core neverApprovableBlockCodes")
    scopes = policy["scopes"]
    if not isinstance(scopes, dict) or not (REQUIRED_SCOPES <= set(scopes) <= ACTIVE_SCOPES):
        raise ApprovalError("APPROVAL_POLICY_INVALID", "unsupported approval scopes set")
    scope_keys = {
        "description", "maxAffectedCars", "allowedBlockCodes", "allowedInfoCodes",
        "allowedCatalogMetadata", "allowedCarFieldPaths", "allowCarAdditions",
        "allowCarRemovals", "allowCarReorder", "allowImageChanges",
    }
    for sname, sdef in scopes.items():
        if not isinstance(sname, str) or not PRINCIPAL_RE.fullmatch(sname) or not isinstance(sdef, dict):
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"invalid scope definition: {sname!r}")
        if set(sdef.keys()) != scope_keys:
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname} keys mismatch")
        if not isinstance(sdef["description"], str) or not sdef["description"].strip():
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname} missing description")
        max_cars = sdef["maxAffectedCars"]
        if max_cars is not None and (not _is_strict_int(max_cars) or max_cars < 1):
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname} invalid maxAffectedCars")
        for bkey in ("allowCarAdditions", "allowCarRemovals", "allowCarReorder", "allowImageChanges"):
            if type(sdef[bkey]) is not bool:
                raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname}.{bkey} must be bool")
            # Only this fixed transition requires an image. No general image authority.
            if sdef[bkey] != (sname == RAV4_PHOTO and bkey == "allowImageChanges"):
                raise ApprovalError("APPROVAL_POLICY_INVALID", "unsupported scope capability")
        if sname == CORRECTION and (max_cars is None or max_cars > 5):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "correction limit exceeds five cars")
        if sname == CIASI_ASSIST_NOTE and (max_cars is None or max_cars > 8):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "ciasi assist note limit exceeds eight cars")
        if sname == D19_TRIM and (max_cars != 1 or sdef["allowedBlockCodes"] != ["REPORT_CHANGED"]
                                  or sdef["allowedInfoCodes"] != [] or sdef["allowedCatalogMetadata"] != []):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "D19 scope requires exactly one report and no extras")
        for list_key in ("allowedBlockCodes", "allowedInfoCodes"):
            vals = sdef[list_key]
            if (not isinstance(vals, list)
                    or not all(isinstance(c, str) and re.fullmatch(r"[A-Z][A-Z0-9_]+", c) for c in vals)
                    or len(set(vals)) != len(vals)):
                raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname}.{list_key} invalid")
        if not sdef["allowedBlockCodes"]:
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname}.allowedBlockCodes cannot be empty")
        forbidden_overlap = never_set.intersection(sdef["allowedBlockCodes"])
        if sname in (CIASI_ASSIST_NOTE, D19_TRIM):
            forbidden_overlap.discard("REPORT_CHANGED")
        if forbidden_overlap:
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname} overlaps neverApprovableBlockCodes")
        if sname in (CIASI_ASSIST_NOTE, D19_TRIM):
            permitted = {"REPORT_CHANGED"}
            permitted_info = {"CATALOG"}
        elif sname == RAV4_PHOTO:
            permitted = {"VERIFIED_FIELD"}
            permitted_info = {"IMAGE_ADDED"}
        else:
            permitted = {"VERIFIED_FIELD", "SAFETY_FIELD_REMOVED", "SAFETY_TYPE_CHANGED"}
            if sname == MIGRATION:
                permitted.update({"BULK_SAFETY", "BULK_CLEAR"})
            permitted_info = {"CATALOG", "SAFETY"}
        if set(sdef["allowedBlockCodes"]) - permitted or set(sdef["allowedInfoCodes"]) - permitted_info:
            raise ApprovalError("APPROVAL_POLICY_INVALID", "unsupported change code")
        meta = sdef["allowedCatalogMetadata"]
        if (not isinstance(meta, list) or not all(isinstance(k, str) for k in meta)
                or (sname in (CORRECTION, CIASI_ASSIST_NOTE) and "version" in meta)
                or len(set(meta)) != len(meta) or not set(meta).issubset(ALLOWED_METADATA_KEYS)):
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname}.allowedCatalogMetadata invalid")
        paths = sdef["allowedCarFieldPaths"]
        if not isinstance(paths, list) or not paths:
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname}.allowedCarFieldPaths invalid")
        for pat in paths:
            if not isinstance(pat, list) or not pat or not all(isinstance(seg, str) for seg in pat):
                raise ApprovalError("APPROVAL_POLICY_INVALID", f"scope {sname} invalid path pattern")
            if tuple(pat) not in SCOPE_FIELDS[sname]:
                raise ApprovalError("APPROVAL_POLICY_INVALID", "unsupported field path for scope")
        if len(set(map(tuple, paths))) != len(paths):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "duplicate scope field")
        if sname == CONFIG_20261219 and (
                max_cars != 3 or sdef["allowedBlockCodes"] != ["VERIFIED_FIELD"]
                or sdef["allowedInfoCodes"] or meta or set(map(tuple, paths)) != set(SCOPE_FIELDS[sname])):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "expected the fixed three-car configuration scope")
        if sname == CAMRY_20261220 and (
                max_cars != 1 or sdef["allowedBlockCodes"] != ["VERIFIED_FIELD"]
                or sdef["allowedInfoCodes"] or meta or set(map(tuple, paths)) != set(SCOPE_FIELDS[sname])):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "expected the fixed Camry configuration scope")
        if sname == RAV4_PHOTO and (
                max_cars != 1 or sdef["allowedBlockCodes"] != ["VERIFIED_FIELD"]
                or sdef["allowedInfoCodes"] != ["IMAGE_ADDED"] or meta or paths != [["evidenceImages"]]):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "expected the fixed RAV4 photo scope")
        if sname == SYLPHY_SPEC and (
                max_cars != 1 or sdef["allowedBlockCodes"] != ["VERIFIED_FIELD"]
                or sdef["allowedInfoCodes"] or meta or paths != [["referenceLinks"]]):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "expected the fixed Sylphy spec link scope")
    approvers = policy["approvers"]
    if not isinstance(approvers, dict):
        raise ApprovalError("APPROVAL_POLICY_INVALID", "approvers must be an object")
    for principal, allowed_scopes in approvers.items():
        if not isinstance(principal, str) or not PRINCIPAL_RE.fullmatch(principal):
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"invalid approver principal: {principal!r}")
        if (not isinstance(allowed_scopes, list) or not allowed_scopes
                or not all(isinstance(s, str) and s in scopes for s in allowed_scopes)
                or len(set(allowed_scopes)) != len(allowed_scopes)):
            raise ApprovalError("APPROVAL_POLICY_INVALID", f"invalid scopes for approver {principal!r}")
    if "wholeCarVerification" in policy:
        # A separate, explicit owner designation. No ordinary approval scope
        # (including future ones) is ever allowed to waive VERIFICATION.
        slot = policy["wholeCarVerification"]
        if (not isinstance(slot, dict)
                or set(slot) != {"ownerId", "scope", "signatureNamespace", "repository"}
                or slot["scope"] != WHOLE_SCOPE or slot["signatureNamespace"] != WHOLE_NAMESPACE
                or not isinstance(slot["ownerId"], str) or slot["ownerId"] not in approvers
                or not isinstance(slot["repository"], str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}",
                                    slot["repository"])):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "invalid whole-car owner designation")
    if "versionRelease" in policy:
        release = policy["versionRelease"]
        if (not isinstance(release, dict)
                or set(release) != {"ownerId", "scope", "signatureNamespace", "repository"}
                or release["scope"] != VERSION_SCOPE or release["signatureNamespace"] != VERSION_NAMESPACE
                or not isinstance(release["ownerId"], str) or not PRINCIPAL_RE.fullmatch(release["ownerId"])
                or release["ownerId"] in approvers
                or not isinstance(release["repository"], str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}",
                                    release["repository"])
                or "VERSION_RELEASE_PENDING" in never_set):
            raise ApprovalError("APPROVAL_POLICY_INVALID", "invalid version release registration")
    return policy


def parse_allowed_signers(raw_bytes: bytes, policy: dict) -> dict[str, str]:
    if not isinstance(raw_bytes, (bytes, bytearray)) or len(raw_bytes) > 65536:
        raise ApprovalError("APPROVAL_PUBKEYS_INVALID", "pubkeys file missing or oversized")
    try:
        text = bytes(raw_bytes).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ApprovalError("APPROVAL_PUBKEYS_INVALID", "pubkeys file is not valid UTF-8") from exc
    owner = policy.get("versionRelease", {}).get("ownerId")
    allowed_types = set(policy["allowedKeyTypes"])
    signers: dict[str, str] = {}
    seen_keys: set[bytes] = set()
    for lineno, raw_line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        for ch in raw_line:
            if ord(ch) < 32 or ord(ch) == 127:
                raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"control character on line {lineno}")
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line != raw_line:
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"unexpected whitespace on line {lineno}")
        parts = line.split(" ")
        if any(not p for p in parts) or len(parts) != 4:
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"line {lineno} must have exactly 4 space-separated fields")
        principal, options, key_type, key_b64 = parts
        if not PRINCIPAL_RE.fullmatch(principal):
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"invalid principal on line {lineno}")
        namespace = VERSION_NAMESPACE if principal == owner else policy["signatureNamespace"]
        if principal == policy.get("wholeCarVerification", {}).get("ownerId"):
            namespace += "," + WHOLE_NAMESPACE
        if options != f'namespaces="{namespace}"':
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"invalid options on line {lineno}")
        if key_type not in allowed_types:
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"disallowed key type on line {lineno}")
        try:
            wire = base64.b64decode(key_b64.encode("ascii"), validate=True)
        except Exception as exc:
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"invalid key base64 on line {lineno}") from exc
        if base64.b64encode(wire).decode("ascii") != key_b64:
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"non-canonical key base64 on line {lineno}")
        if len(wire) != 51 or not wire.startswith(ED25519_WIRE_PREFIX):
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"invalid ssh-ed25519 key payload on line {lineno}")
        if principal in signers:
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"duplicate principal on line {lineno}")
        if wire in seen_keys:
            raise ApprovalError("APPROVAL_PUBKEYS_INVALID", f"duplicate public key on line {lineno}")
        seen_keys.add(wire)
        signers[principal] = f"{principal} {options} {key_type} {key_b64}"
    return signers


def validate_registry(policy_bytes: bytes, pubkeys_bytes: bytes):
    policy = parse_approval_policy(policy_bytes)
    signers = parse_allowed_signers(pubkeys_bytes, policy)
    expected = set(policy["approvers"])
    if "versionRelease" in policy:
        expected.add(policy["versionRelease"]["ownerId"])
    if not pubkeys_bytes.strip() or signers.keys() != expected:
        raise ApprovalError("APPROVAL_REGISTRY_INVALID", "expected matching signer and policy principals")
    return policy, signers


def _registration(rev: str):
    paths = (APPROVAL_POLICY_PATH, APPROVAL_PUBKEYS_PATH)
    if git_file_modes(rev, *paths) != {p: "100644" for p in paths}:
        raise ApprovalError("APPROVAL_INVALID_FILE_MODE", "registration requires two regular files")
    files = git_files(rev, *paths)
    return validate_registry(*(files[p] for p in paths))


def _check_version_key_history(base: str, owner_line: str):
    """A removed ordinary key cannot become a version key in a later registration."""
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ApprovalError("APPROVAL_REGISTRY_INVALID", "complete registration history required")
    key = owner_line.split()[-1].encode("ascii")
    namespace = f'namespaces="{VERSION_NAMESPACE}"'.encode("ascii")
    history = git("log", "--full-history", "--format=%H", base, "--", APPROVAL_PUBKEYS_PATH)
    for rev in history.decode("ascii").splitlines():
        raw = git_files(rev, APPROVAL_PUBKEYS_PATH).get(APPROVAL_PUBKEYS_PATH, b"")
        for line in raw.splitlines():
            if line.lstrip().startswith(b"#"):
                continue
            fields = line.split()
            if key in fields and (len(fields) != 4 or fields[1] != namespace):
                raise ApprovalError("APPROVAL_REGISTRY_INVALID", "previously registered ordinary key")


def validate_registration_commit(base: str, rev: str):
    old, before = _registration(base)
    new, after = _registration(rev)
    old_whole, new_whole = old.get("wholeCarVerification"), new.get("wholeCarVerification")
    if old_whole != new_whole:
        # Only the extra namespace for the designated principal may change.
        def ordinary(p, lines):
            return ({k: v for k, v in p.items() if k != "wholeCarVerification"},
                    {k: v.replace("," + WHOLE_NAMESPACE, "") for k, v in lines.items()})

        if ordinary(old, before) != ordinary(new, after):
            raise ApprovalError("APPROVAL_REGISTRY_INVALID", "whole-car registration must be isolated")
    elif new_whole and before[new_whole["ownerId"]] != after[new_whole["ownerId"]]:
        raise ApprovalError("APPROVAL_REGISTRY_INVALID", "revoke whole-car grant before rotating its key")
    previous, current = old.get("versionRelease"), new.get("versionRelease")
    if not (previous or current):
        return
    # Add, rotate or revoke the dedicated slot separately from ordinary grants.
    def split(policy, signers, release):
        common = {k: v for k, v in policy.items() if k not in ("policyVersion", "versionRelease")}
        ordinary = dict(signers)
        owner_line = ordinary.pop(release["ownerId"]) if release else None
        return (common, ordinary), (release, owner_line)

    old_common, old_slot = split(old, before, previous)
    new_common, new_slot = split(new, after, current)
    if old_slot != new_slot and old_common != new_common:
        raise ApprovalError("APPROVAL_REGISTRY_INVALID", "version registration must preserve ordinary grants")
    if current and old_slot != new_slot:
        _check_version_key_history(base, after[current["ownerId"]])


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


def _match_path_pattern(path_segments: list[str], patterns: list[list[str]]) -> bool:
    return path_segments in patterns


def _parse_ciasi_percent(token: str) -> float | None:
    if not CIASI_PERCENT_NUM_RE.fullmatch(token):
        return None
    val = float(token)
    if not math.isfinite(val) or not (0.0 <= val <= 100.0):
        return None
    return val


def _is_valid_ciasi_assist_note_change(before_note, after_note) -> bool:
    if type(before_note) is not str or type(after_note) is not str or before_note == after_note:
        return False
    b_matches = list(CIASI_ASSIST_RATE_RE.finditer(before_note))
    a_matches = list(CIASI_ASSIST_RATE_RE.finditer(after_note))
    if len(b_matches) != 1 or len(a_matches) != 1:
        return False
    bm, am = b_matches[0], a_matches[0]
    if (before_note[:bm.start()] != after_note[:am.start()]
            or bm.group(1) != am.group(1)
            or before_note[bm.end():] != after_note[am.end():]):
        return False
    b_val = _parse_ciasi_percent(bm.group(2))
    a_val = _parse_ciasi_percent(am.group(2))
    return b_val is not None and a_val is not None and b_val != a_val


def _check_ciasi_assist_note_diff(diff: dict):
    if tuple(diff["path"]) != ("crashTests",) or "before" not in diff or "after" not in diff:
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "ciasi assist note scope requires crashTests list diff")
    before, after = diff["before"], diff["after"]
    if type(before) is not list or type(after) is not list or not before or len(before) != len(after):
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "crashTests list length or type invalid for ciasi note scope")
    changed_reports = 0
    for b_rep, a_rep in zip(before, after):
        if type(b_rep) is not dict or type(a_rep) is not dict:
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "crashTests entry must be an object")
        if encoded(b_rep) == encoded(a_rep):
            continue
        if (b_rep.get("agency") != "C-IASI" or a_rep.get("agency") != "C-IASI"
                or set(b_rep.keys()) != set(a_rep.keys()) or "details" not in b_rep):
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "only existing C-IASI report details may change")
        for key in b_rep:
            if key != "details" and encoded(b_rep[key]) != encoded(a_rep[key]):
                raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"C-IASI report field {key!r} is read-only")
        b_det, a_det = b_rep["details"], a_rep["details"]
        if (type(b_det) is not dict or type(a_det) is not dict
                or set(b_det.keys()) != set(a_det.keys()) or "additionalNotes" not in b_det):
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "only C-IASI details.additionalNotes may change")
        for dkey in b_det:
            if dkey != "additionalNotes" and encoded(b_det[dkey]) != encoded(a_det[dkey]):
                raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"C-IASI details.{dkey} is read-only")
        if not _is_valid_ciasi_assist_note_change(b_det["additionalNotes"], a_det["additionalNotes"]):
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE",
                                "additionalNotes change must replace only the single assist-safety percentage")
        changed_reports += 1
    if changed_reports < 1:
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "expected at least one changed C-IASI assist note")


def _check_field_values(scope_name, diff):
    if scope_name == CIASI_ASSIST_NOTE:
        _check_ciasi_assist_note_diff(diff)
        return
    types = SCOPE_FIELDS[scope_name].get(tuple(diff["path"]), ())
    for side in ("before", "after"):
        if side not in diff:
            continue  # ABSENT is distinct from a present JSON null.
        value = diff[side]
        # All v2 arrays in either scope are flat arrays of strings. The only object
        # is batterySafety, whose children are emitted separately by _walk_struct_diff.
        if type(value) not in types or (type(value) is list and not all(type(v) is str for v in value)):
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "field type outside approval scope")


def _validate_metadata_change(path: list[str], item: dict, allowed_keys: set[str]):
    if len(path) != 1 or path[0] not in allowed_keys or "after" not in item:
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"unauthorized catalog metadata change: {path!r}")
    key = path[0]
    val = item["after"]
    if key == "updatedAt":
        if not isinstance(val, str) or not ISO_DATE_RE.fullmatch(val):
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "catalog.updatedAt must be YYYY-MM-DD")
        try:
            datetime.strptime(val, "%Y-%m-%d")
        except ValueError as exc:
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "catalog.updatedAt invalid calendar date") from exc
    elif key == "version":
        if not isinstance(val, str) or not SEMVER_RE.fullmatch(val):
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "catalog.version must be semantic X.Y.Z")
    else:
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"unsupported catalog metadata key: {key!r}")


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
            raise ApprovalError("APPROVAL_INVALID_FILE_MODE", f"invalid Git mode for {path}: {mode!r}")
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


def _check_d19_trim(changes, diffs, cars, catalog_hashes):
    expected = {"code": "REPORT_CHANGED", "block": True, "target": D19_CAR,
                "path": "crashTests[C-IASI:1016].testedTrim", "before": D19_BEFORE, "after": D19_AFTER}
    if (catalog_hashes != D19_CATALOG_HASHES or cars != [D19_CAR]
            or encoded(changes) != encoded([expected]) or len(diffs) != 1):
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "expected only the pinned D19 #1016 model correction")
    diff = diffs[0]
    reports = diff.get("before")
    if (diff.get("kind") != "car_field" or diff.get("target") != D19_CAR
            or diff.get("path") != ["crashTests"] or not isinstance(reports, list)):
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "unexpected D19 structural change")
    matches = [i for i, report in enumerate(reports) if isinstance(report, dict)
               and report.get("agency") == "C-IASI"
               and report.get("reportUrl") == "https://www.ciasi.org.cn/products/show-1016.html"]
    if len(matches) != 1 or reports[matches[0]].get("testedTrim") != D19_BEFORE:
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "unexpected original D19 report")
    corrected = reports.copy()
    corrected[matches[0]] = {**reports[matches[0]], "testedTrim": D19_AFTER}
    if encoded(diff.get("after")) != encoded(corrected):
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "unexpected additional D19 report changes")


def matches_config_20261219(changes, diffs, cars, *, catalog_hashes, image_manifest, evidence_refs):
    """Match the reviewed inputs, independently of registration or signing authority."""
    if (len(cars) != 3 or len(changes) != 14 or len(diffs) != 14
            or not isinstance(evidence_refs, list) or len(evidence_refs) != 10
            or not isinstance(image_manifest, list)
            or any(row["code"] != "VERIFIED_FIELD" or row["block"] is not True for row in changes)
            or any(d["kind"] != "car_field" for d in diffs)):
        return False
    counts = Counter(d["target"] for d in diffs)
    if sorted(counts.values()) != [2, 5, 7] or sorted(counts) != cars:
        return False
    return {
        "catalogs": catalog_hashes,
        "changes": digest(encoded(changes)),
        "structure": digest(encoded(diffs)),
        "images": digest(encoded(image_manifest)),
        "evidence": digest(encoded(evidence_refs)),
    } == CONFIG_20261219_PINS


def matches_camry_20261220(changes, diffs, cars, *, catalog_hashes, image_manifest, evidence_refs):
    """Match the complete transition even when no approval key is registered."""
    fields = set(SCOPE_FIELDS[CAMRY_20261220])
    if (cars != ["toyota-camry-2024"] or len(changes) != 3 or len(diffs) != 3
            or not isinstance(evidence_refs, list) or len(evidence_refs) != 4
            or not isinstance(image_manifest, list)
            or any(row["code"] != "VERIFIED_FIELD" or row["block"] is not True
                   or row["target"] != cars[0] for row in changes)
            or any(d["kind"] != "car_field" or d["target"] != cars[0] for d in diffs)
            or {tuple(row["path"].split(".")) for row in changes} != fields
            or {tuple(d["path"]) for d in diffs} != fields):
        return False
    return {
        "catalogs": catalog_hashes,
        "changes": digest(encoded(changes)),
        "structure": digest(encoded(diffs)),
        "images": digest(encoded(image_manifest)),
        "evidence": digest(encoded(evidence_refs)),
    } == CAMRY_20261220_PINS


def matches_rav4_photo(changes, diffs, cars, *, catalog_hashes, image_manifest, evidence_refs):
    """Match the complete, ordered gallery append independently of any registry."""
    if (cars != [RAV4_PHOTO_CAR] or len(changes) != 2 or len(diffs) != 2
            or not isinstance(image_manifest, list) or not isinstance(evidence_refs, list)
            or len(evidence_refs) != 2):
        return False
    # canonical_changes sorts by code, structural_business_diffs by kind.
    added, field = changes
    gallery, image = diffs
    before, after = gallery.get("before"), gallery.get("after")
    asset = image.get("after")
    if (added.get("code") != "IMAGE_ADDED" or added.get("block") is not False
            or field.get("code") != "VERIFIED_FIELD" or field.get("block") is not True
            or field.get("target") != RAV4_PHOTO_CAR or field.get("path") != "evidenceImages"
            or gallery.get("kind") != "car_field" or gallery.get("target") != RAV4_PHOTO_CAR
            or gallery.get("path") != ["evidenceImages"] or not isinstance(before, list) or len(before) != 4
            or not isinstance(after, list) or len(after) != 5 or encoded(after[:-1]) != encoded(before)
            or image.get("kind") != "image" or "before" in image or not isinstance(asset, dict)
            or asset.get("mode") != "100644" or not isinstance(asset.get("sha256"), str)
            or not SHA256_RE.fullmatch(asset["sha256"]) or not _is_strict_int(asset.get("size"))):
        return False
    url = f"/images/evidence/{RAV4_PHOTO_CAR}/review-{asset['sha256'][:24]}.webp"
    path = "public" + url
    item = after[-1]
    if (not isinstance(item, dict) or set(item) != {"url", "caption", "category", "source"}
            or item["url"] != url or item["category"] != "spec-sheet"
            or image.get("target") != path or added.get("target") != path
            or [path, "100644", asset["sha256"], asset["size"]] not in image_manifest):
        return False
    return {
        "catalogs": catalog_hashes,
        "changes": digest(encoded(changes)),
        "structure": digest(encoded(diffs)),
        "images": digest(encoded(image_manifest)),
        "evidence": digest(encoded(evidence_refs)),
    } == RAV4_PHOTO_PINS


def matches_sylphy_spec(changes, diffs, cars, *, catalog_hashes, image_manifest, evidence_refs):
    """Require the reviewed append, including the exact base and the two official sources."""
    if (cars != [SYLPHY_SPEC_CAR] or len(changes) != 1 or len(diffs) != 1
            or not isinstance(image_manifest, list) or not isinstance(evidence_refs, list)
            or len(evidence_refs) != 2):
        return False
    row, diff = changes[0], diffs[0]
    before, after = diff.get("before"), diff.get("after")
    if (row.get("code") != "VERIFIED_FIELD" or row.get("block") is not True
            or row.get("target") != SYLPHY_SPEC_CAR or row.get("path") != "referenceLinks"
            or diff.get("kind") != "car_field" or diff.get("target") != SYLPHY_SPEC_CAR
            or diff.get("path") != ["referenceLinks"] or not isinstance(before, list) or len(before) != 2
            or not isinstance(after, list) or len(after) != 3 or encoded(after[:-1]) != encoded(before)
            or not isinstance(after[-1], dict) or set(after[-1]) != {"label", "url", "type"}
            or after[-1]["type"] != "official-spec" or after[-1]["url"] != SYLPHY_SPEC_URL
            or encoded(row.get("before")) != encoded(before) or encoded(row.get("after")) != encoded(after)):
        return False
    return {
        "catalogs": catalog_hashes,
        "changes": digest(encoded(changes)),
        "structure": digest(encoded(diffs)),
        "images": digest(encoded(image_manifest)),
        "evidence": digest(encoded(evidence_refs)),
    } == SYLPHY_SPEC_PINS


def _check_reviewed_commits(scope_name, old, new, old_modes, changes, policy_bytes, pubkeys_bytes=None):
    """Enforce the entire Git path set, ancestry and the trusted registration for these two scopes."""
    if old_modes.get(CATALOG) != "100644":
        raise ApprovalError("APPROVAL_INVALID_FILE_MODE", "expected a regular base catalog")
    base, head = old["commit"], new["commit"]
    if not all(isinstance(rev, str) and COMMIT_RE.fullmatch(rev) for rev in (base, head)):
        raise ApprovalError("APPROVAL_GIT_COMMIT_REQUIRED", "expected two complete commit IDs")
    try:
        git("merge-base", "--is-ancestor", base, head)
    except subprocess.CalledProcessError as exc:
        raise ApprovalError("APPROVAL_BASE_MISMATCH", "expected a descendant of the approval base") from exc
    # Local CLI overrides must not turn an unregistered scope into a valid preflight.
    registration = (APPROVAL_POLICY_PATH, APPROVAL_PUBKEYS_PATH)
    trusted = git_files(base, *registration)
    if (git_file_modes(base, *registration) != {path: "100644" for path in registration}
            or policy_bytes != trusted.get(APPROVAL_POLICY_PATH)
            or (pubkeys_bytes is not None and pubkeys_bytes != trusted.get(APPROVAL_PUBKEYS_PATH))):
        raise ApprovalError("APPROVAL_REGISTRY_INVALID", "use the registration at the trusted base")
    validate_registry(policy_bytes, trusted[APPROVAL_PUBKEYS_PATH])
    paths = git("diff", "--no-renames", "--ignore-submodules=none", "--name-only", "-z", base, head, "--")
    expected = [CATALOG.encode()]
    if scope_name == RAV4_PHOTO:
        expected.append(changes[0]["target"].encode())
    elif scope_name != SYLPHY_SPEC:
        raise ApprovalError("APPROVAL_SCOPE_DENIED", "unexpected reviewed file scope")
    if sorted(paths.split(b"\0")) != sorted([b"", *expected]):
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "expected only the reviewed files")


def check_scope_authorization(policy: dict, scope_name: str, all_changes: list[dict],
                              struct_diffs: list[dict], affected_cars: list[str], *, catalog_hashes=None,
                              image_manifest=None, evidence_refs=None):
    if scope_name not in ACTIVE_SCOPES or scope_name not in policy["scopes"]:
        raise ApprovalError("APPROVAL_SCOPE_DENIED", "unknown scope")
    scope = policy["scopes"][scope_name]
    if scope_name == D19_TRIM:
        # The fixed policy is validated on load. Do not grant a general REPORT_CHANGED exception.
        _check_d19_trim(all_changes, struct_diffs, affected_cars, catalog_hashes)
        return
    never_set = set(policy["neverApprovableBlockCodes"])
    allowed_blocks = set(scope["allowedBlockCodes"])
    allowed_infos = set(scope["allowedInfoCodes"])
    allowed_meta = set(scope["allowedCatalogMetadata"])
    allowed_paths = scope["allowedCarFieldPaths"]

    for row in all_changes:
        code = row["code"]
        if row["block"]:
            blocked_by_never = code in never_set and not (scope_name == CIASI_ASSIST_NOTE and code == "REPORT_CHANGED")
            if blocked_by_never or code not in allowed_blocks:
                raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"blocking code {code} not allowed in scope {scope_name}")
            if scope_name == CIASI_ASSIST_NOTE and not CIASI_ASSIST_NOTE_PATH_RE.fullmatch(row["path"]):
                raise ApprovalError("APPROVAL_DISALLOWED_CHANGE",
                                    f"REPORT_CHANGED path {row['path']!r} not allowed in scope {scope_name}")
            if code == "BULK_CLEAR":
                segs = row["path"].split(".") if row["path"] else []
                if not _match_path_pattern(segs, allowed_paths):
                    raise ApprovalError("APPROVAL_DISALLOWED_CHANGE",
                                        f"BULK_CLEAR path {row['path']!r} not allowed in scope {scope_name}")
        else:
            if code not in allowed_infos:
                raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"info code {code} not allowed in scope {scope_name}")

    if scope_name == SYLPHY_SPEC:
        # Never extend the generic field checker to permit arbitrary arrays of link objects.
        if not matches_sylphy_spec(all_changes, struct_diffs, affected_cars, catalog_hashes=catalog_hashes,
                                  image_manifest=image_manifest, evidence_refs=evidence_refs):
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "expected only the reviewed Sylphy link and evidence")
        return

    if scope_name == RAV4_PHOTO:
        # A gallery consists of objects, unlike the ordinary scopes' string lists.
        # Check both exact diffs and both files together, never grant a general list edit.
        if not scope["allowImageChanges"] or not matches_rav4_photo(
                all_changes, struct_diffs, affected_cars, catalog_hashes=catalog_hashes,
                image_manifest=image_manifest, evidence_refs=evidence_refs):
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "expected only the reviewed RAV4 photo and evidence")
        return

    for sdiff in struct_diffs:
        kind = sdiff["kind"]
        if kind == "metadata":
            _validate_metadata_change(sdiff["path"], sdiff, allowed_meta)
        elif kind == "order":
            if not scope["allowCarReorder"]:
                raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"car reorder not allowed in scope {scope_name}")
        elif kind == "car_added":
            if not scope["allowCarAdditions"]:
                raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"car addition not allowed in scope {scope_name}")
        elif kind == "car_removed":
            if not scope["allowCarRemovals"]:
                raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"car removal not allowed in scope {scope_name}")
        elif kind == "image":
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"image change not allowed in scope {scope_name}")
        elif kind == "car_field":
            _check_field_values(scope_name, sdiff)
            if not _match_path_pattern(sdiff["path"], allowed_paths):
                raise ApprovalError("APPROVAL_DISALLOWED_CHANGE",
                                    f"car field path {'.'.join(sdiff['path'])!r} not allowed in scope {scope_name}")
        else:
            raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", f"unknown structural diff kind: {kind!r}")

    if scope_name == CONFIG_20261219 and not matches_config_20261219(
            all_changes, struct_diffs, affected_cars, catalog_hashes=catalog_hashes,
            image_manifest=image_manifest, evidence_refs=evidence_refs):
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "expected the reviewed 14 fields and exact evidence")
    if scope_name == CAMRY_20261220 and not matches_camry_20261220(
            all_changes, struct_diffs, affected_cars, catalog_hashes=catalog_hashes,
            image_manifest=image_manifest, evidence_refs=evidence_refs):
        raise ApprovalError("APPROVAL_DISALLOWED_CHANGE", "expected the reviewed Camry fields and evidence")

    max_cars = scope["maxAffectedCars"]
    if max_cars is not None and len(affected_cars) > max_cars:
        raise ApprovalError("APPROVAL_SCOPE_LIMIT_EXCEEDED",
                            f"affected cars ({len(affected_cars)}) exceed scope limit ({max_cars})")


def find_ssh_keygen() -> str:
    found = shutil.which("ssh-keygen")
    if found:
        return found
    if os.name == "nt":
        win_default = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "OpenSSH" / "ssh-keygen.exe"
        if win_default.is_file():
            return str(win_default)
    raise ApprovalError("APPROVAL_SSH_KEYGEN_MISSING", "ssh-keygen executable not found")


def _minimal_subprocess_env() -> dict[str, str]:
    keep = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "PROGRAMDATA", "WINDIR", "COMSPEC",
            "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "LC_ALL")
    return {k: os.environ[k] for k in keep if k in os.environ}


def _validate_ssh_signature_pem(sig_bytes: bytes):
    try:
        text = sig_bytes.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "signature must be ASCII PEM armor") from exc
    norm = text.replace("\r\n", "\n")
    if not norm.startswith("-----BEGIN SSH SIGNATURE-----\n") or not norm.endswith("-----END SSH SIGNATURE-----\n"):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "signature missing valid OpenSSH PEM boundaries or has trailing data")
    if norm.count("-----BEGIN SSH SIGNATURE-----") != 1 or norm.count("-----END SSH SIGNATURE-----") != 1:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "signature must contain exactly one OpenSSH PEM block")


def _verify_ssh_signature(payload_bytes: bytes, sig_bytes: bytes, signer_line: str,
                          approver_id: str, namespace: str):
    ssh_keygen = find_ssh_keygen()
    with tempfile.TemporaryDirectory(prefix="safecar-verify-") as tmp:
        tmp_dir = Path(tmp)
        try:
            os.chmod(tmp_dir, 0o700)
        except OSError:
            pass
        signers_file = tmp_dir / "allowed_signers"
        sig_file = tmp_dir / "payload.sig"
        signers_file.write_bytes((signer_line + "\n").encode("utf-8"))
        sig_file.write_bytes(sig_bytes)
        try:
            proc = subprocess.run(
                [ssh_keygen, "-Y", "verify", "-f", str(signers_file), "-I", approver_id,
                 "-n", namespace, "-s", str(sig_file)],
                input=payload_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=_minimal_subprocess_env(), timeout=SSH_VERIFY_TIMEOUT_SECONDS, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ApprovalError(
                "APPROVAL_SIGNATURE_TIMEOUT",
                f"OpenSSH signature verification timed out after {SSH_VERIFY_TIMEOUT_SECONDS}s",
            ) from exc
    expected_marker = f'Good "{namespace}" signature for {approver_id}'.encode("utf-8")
    if proc.returncode != 0 or expected_marker not in proc.stdout:
        raise ApprovalError("APPROVAL_SIGNATURE_INVALID", "OpenSSH signature verification failed")


def _validate_evidence_refs(refs: object):
    if not isinstance(refs, list) or not refs or len(refs) > 50:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "evidenceRefs must be a non-empty list (1..50)")
    for idx, item in enumerate(refs):
        if not isinstance(item, dict) or set(item.keys()) != {"type", "ref", "summary"}:
            raise ApprovalError("APPROVAL_FORMAT_ERROR", f"evidenceRefs[{idx}] must have exact keys type/ref/summary")
        if not isinstance(item["type"], str) or item["type"] not in EVIDENCE_TYPES:
            raise ApprovalError("APPROVAL_FORMAT_ERROR", f"evidenceRefs[{idx}].type invalid")
        for key, max_len in (("ref", 300), ("summary", 300)):
            val = item[key]
            if not isinstance(val, str) or not val.strip() or len(val) > max_len:
                raise ApprovalError("APPROVAL_FORMAT_ERROR", f"evidenceRefs[{idx}].{key} invalid")
            _check_no_control_chars(val, f"evidenceRefs[{idx}].{key}")


def build_approval_payload(old: dict, new: dict, old_modes: dict[str, str], new_modes: dict[str, str],
                           policy_bytes: bytes, *, approver_id: str, scope_name: str, reason: str,
                           evidence_refs: list[dict], ttl_hours: int,
                           now: datetime | None = None) -> tuple[dict, dict]:
    policy = parse_approval_policy(policy_bytes)
    if not old.get("commit") or not new.get("commit"):
        raise ApprovalError("APPROVAL_GIT_COMMIT_REQUIRED", "base and candidate must be Git commits, never WORKTREE")
    if not isinstance(approver_id, str) or not PRINCIPAL_RE.fullmatch(approver_id):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid approverId")
    if approver_id not in policy["approvers"] or scope_name not in policy["approvers"][approver_id]:
        raise ApprovalError("APPROVAL_SCOPE_DENIED", "approver not authorized for scope")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "reason must be non-empty string <= 500 chars")
    _check_no_control_chars(reason, "reason")
    _validate_evidence_refs(evidence_refs)
    if not _is_strict_int(ttl_hours) or not (1 <= ttl_hours <= policy["maxTtlHours"]):
        raise ApprovalError("APPROVAL_TTL_EXCEEDED", f"ttl_hours must be 1..{policy['maxTtlHours']}")

    req_mode = policy["requiredFileMode"]
    cat_mode = new_modes.get(CATALOG)
    if cat_mode != req_mode:
        raise ApprovalError("APPROVAL_INVALID_FILE_MODE", f"invalid Git mode for {CATALOG}: {cat_mode!r}")
    img_manifest = images_manifest(new, new_modes, req_mode)

    all_changes = canonical_changes(compare(old, new))
    if any(row["code"].startswith("VERSION_") for row in all_changes):
        raise ApprovalError("APPROVAL_SCOPE_DENIED", "version changes require separate authorization")
    blocking_changes = [row for row in all_changes if row["block"]]
    if not blocking_changes:
        raise ApprovalError("APPROVAL_NOT_REQUIRED", "no blocking changes detected; approval is not required")

    struct_diffs = structural_business_diffs(old, new, old_modes, new_modes)
    affected_cars = collect_affected_cars(old, new, all_changes, struct_diffs)
    check_scope_authorization(policy, scope_name, all_changes, struct_diffs, affected_cars,
                              catalog_hashes=(old["rawSha256"], new["rawSha256"]),
                              image_manifest=img_manifest, evidence_refs=evidence_refs)
    if scope_name in (RAV4_PHOTO, SYLPHY_SPEC):
        _check_reviewed_commits(scope_name, old, new, old_modes, all_changes, policy_bytes)

    items = blocking_items_summary(blocking_changes)
    inline_items = items if len(items) <= policy["inlineItemsLimit"] else None
    code_counts = dict(sorted(Counter(row["code"] for row in blocking_changes).items()))
    issued = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    expires = issued + timedelta(hours=ttl_hours)

    payload = {
        "schemaVersion": 1,
        "policyVersion": policy["policyVersion"],
        "policySha256": digest(policy_bytes),
        "baseCommit": old["commit"],
        "candidateCatalogMode": cat_mode,
        "candidateRawCatalogSha256": new["rawSha256"],
        "candidateCanonicalCatalogSha256": new["jsonSha256"],
        "candidateImagesCount": len(img_manifest),
        "candidateImagesManifestSha256": digest(encoded(img_manifest)),
        "allDiffCount": len(all_changes),
        "allDiffSha256": digest(encoded(all_changes)),
        "blockingDiffCount": len(blocking_changes),
        "blockingDiffSha256": digest(encoded(blocking_changes)),
        "blockingCodeCounts": code_counts,
        "approvedItemsDigest": digest(encoded(items)),
        "approvedItems": inline_items,
        "structuralDiffCount": len(struct_diffs),
        "structuralDiffSha256": digest(encoded(struct_diffs)),
        "affectedCarCount": len(affected_cars),
        "affectedCarsSha256": digest(encoded(affected_cars)),
        "approverId": approver_id,
        "scope": scope_name,
        "reason": reason.strip(),
        "evidenceRefs": evidence_refs,
        "issuedAt": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expiresAt": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    manifest = {
        "baseCommit": old["commit"],
        "candidateCommit": new["commit"],
        "scope": scope_name,
        "approverId": approver_id,
        "affectedCars": affected_cars,
        "blockingItems": items,
        "blockingChanges": blocking_changes,
        "allChanges": all_changes,
        "structuralDiffs": struct_diffs,
    }
    return payload, manifest


def _canonical_object(payload_bytes: bytes) -> dict:
    try:
        parsed = loads_strict(payload_bytes)
        canonical = encoded(parsed)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid payload JSON or encoding") from None
    if not isinstance(parsed, dict) or payload_bytes != canonical:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "expected canonical approval object")
    return parsed


def _canonical_payload(payload_bytes: bytes) -> dict:
    parsed = _canonical_object(payload_bytes)
    if not isinstance(parsed.get("scope"), str) or parsed["scope"] not in ACTIVE_SCOPES:
        raise ApprovalError("APPROVAL_SCOPE_DENIED", "unsupported approval scope")
    return parsed


def encode_transport(raw: bytes) -> bytes:
    if not raw or len(raw) > MAX_BUNDLE_BYTES:
        raise ApprovalError("APPROVAL_EXCEEDS_MAX_SIZE", "invalid bundle length")
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid bundle encoding") from None
    wire = base64.b64encode(raw)
    if len(wire) > MAX_TRANSPORT_BYTES:
        raise ApprovalError("APPROVAL_EXCEEDS_MAX_SIZE", "transport exceeds limit")
    return wire


def bundle_digests(raw: bytes) -> dict[str, str]:
    # The gate accepts only wire == b64encode(raw), so this recovers the exact input.
    return {"approvalBundleSha256": digest(raw), "transportSha256": digest(encode_transport(raw))}


def write_bundle_files(target: Path, raw: bytes):
    transport = encode_transport(raw)
    sidecar = Path(str(target) + ".b64")
    _check_outside_repo(target)
    _check_outside_repo(sidecar)

    def private_file(path, flags):
        return os.open(path, flags, 0o600)

    created = []
    try:
        for path, data in ((target, raw), (sidecar, transport)):
            with open(path, "xb", opener=private_file) as f:
                created.append(path)
                f.write(data)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise


def create_approval_bundle(payload_bytes: bytes, sig_bytes: bytes, max_bundle_bytes: int = MAX_BUNDLE_BYTES) -> bytes:
    _canonical_payload(payload_bytes)
    _validate_ssh_signature_pem(sig_bytes)
    bundle = {
        "bundleVersion": 1,
        "payloadBase64": base64.b64encode(payload_bytes).decode("ascii"),
        "signatureBase64": base64.b64encode(sig_bytes).decode("ascii"),
    }
    raw = encoded(bundle)
    if len(raw) > min(max_bundle_bytes, MAX_BUNDLE_BYTES):
        raise ApprovalError("APPROVAL_EXCEEDS_MAX_SIZE", "approval bundle exceeds limit")
    return raw


def _validate_payload_schema(payload: object, policy: dict, now: datetime) -> dict:
    if not isinstance(payload, dict):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "approval payload must be a JSON object")
    expected_keys = {
        "schemaVersion", "policyVersion", "policySha256", "baseCommit",
        "candidateCatalogMode", "candidateRawCatalogSha256", "candidateCanonicalCatalogSha256",
        "candidateImagesCount", "candidateImagesManifestSha256",
        "allDiffCount", "allDiffSha256", "blockingDiffCount", "blockingDiffSha256",
        "blockingCodeCounts", "approvedItemsDigest", "approvedItems",
        "structuralDiffCount", "structuralDiffSha256",
        "affectedCarCount", "affectedCarsSha256",
        "approverId", "scope", "reason", "evidenceRefs", "issuedAt", "expiresAt",
    }
    if set(payload.keys()) != expected_keys:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "approval payload keys do not match exact schema")
    if payload["schemaVersion"] != 1 or not _is_strict_int(payload["schemaVersion"]):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "unsupported approval schemaVersion")
    if not _is_strict_int(payload["policyVersion"]):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid policyVersion type")
    if not isinstance(payload["baseCommit"], str) or not COMMIT_RE.fullmatch(payload["baseCommit"]):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid baseCommit")
    for hkey in ("policySha256", "candidateRawCatalogSha256", "candidateCanonicalCatalogSha256",
                 "candidateImagesManifestSha256", "allDiffSha256", "blockingDiffSha256",
                 "approvedItemsDigest", "structuralDiffSha256", "affectedCarsSha256"):
        if not isinstance(payload[hkey], str) or not SHA256_RE.fullmatch(payload[hkey]):
            raise ApprovalError("APPROVAL_FORMAT_ERROR", f"invalid sha256 field: {hkey}")
    if payload["candidateCatalogMode"] not in ("100644", "100755"):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid candidateCatalogMode")
    for ckey in ("candidateImagesCount", "allDiffCount", "blockingDiffCount",
                 "structuralDiffCount", "affectedCarCount"):
        if not _is_strict_int(payload[ckey]) or payload[ckey] < 0:
            raise ApprovalError("APPROVAL_FORMAT_ERROR", f"invalid count field: {ckey}")
    counts = payload["blockingCodeCounts"]
    if (not isinstance(counts, dict) or not counts
            or not all(isinstance(k, str) and _is_strict_int(v) and v > 0 for k, v in counts.items())):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid blockingCodeCounts")
    if sum(counts.values()) != payload["blockingDiffCount"]:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "blockingCodeCounts sum mismatches blockingDiffCount")
    approved_items = payload["approvedItems"]
    if approved_items is not None:
        if not isinstance(approved_items, list) or len(approved_items) != payload["blockingDiffCount"]:
            raise ApprovalError("APPROVAL_FORMAT_ERROR", "approvedItems length mismatches blockingDiffCount")
        for idx, it in enumerate(approved_items):
            if not isinstance(it, dict) or set(it.keys()) != {"code", "target", "path", "itemDigest"}:
                raise ApprovalError("APPROVAL_FORMAT_ERROR", f"approvedItems[{idx}] schema invalid")
            if (not isinstance(it["code"], str) or not isinstance(it["target"], str)
                    or not isinstance(it["path"], str) or not isinstance(it["itemDigest"], str)
                    or not SHA256_RE.fullmatch(it["itemDigest"])):
                raise ApprovalError("APPROVAL_FORMAT_ERROR", f"approvedItems[{idx}] field types invalid")
    if not isinstance(payload["approverId"], str) or not PRINCIPAL_RE.fullmatch(payload["approverId"]):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid approverId")
    if not isinstance(payload["scope"], str) or not PRINCIPAL_RE.fullmatch(payload["scope"]):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid scope")
    if not isinstance(payload["reason"], str) or not payload["reason"].strip() or len(payload["reason"]) > 500:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid reason")
    _check_no_control_chars(payload["reason"], "reason")
    _validate_evidence_refs(payload["evidenceRefs"])
    issued = _parse_utc_timestamp(payload["issuedAt"], "issuedAt")
    expires = _parse_utc_timestamp(payload["expiresAt"], "expiresAt")
    if expires <= issued:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "expiresAt must be after issuedAt")
    if expires - issued > timedelta(hours=policy["maxTtlHours"]):
        raise ApprovalError("APPROVAL_TTL_EXCEEDED", "approval TTL exceeds policy maxTtlHours")
    now_utc = now.astimezone(timezone.utc)
    if issued > now_utc + timedelta(seconds=policy["maxClockSkewSeconds"]):
        raise ApprovalError("APPROVAL_FUTURE_ISSUED", "approval issuedAt is in the future")
    if now_utc > expires:
        raise ApprovalError("APPROVAL_EXPIRED", "approval has expired")
    return payload


def _decode_approval_bundle(bundle_raw: bytes | None, policy: dict) -> tuple[bytes, bytes]:
    if not bundle_raw or bundle_raw.isspace():
        raise ApprovalError("APPROVAL_MISSING", "high-risk catalog changes require a signed approval bundle")
    if len(bundle_raw) > policy["maxBundleBytes"]:
        raise ApprovalError("APPROVAL_EXCEEDS_MAX_SIZE", "approval bundle exceeds policy maxBundleBytes")

    try:
        bundle = loads_strict(bundle_raw)
        canonical = encoded(bundle)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "invalid approval bundle encoding") from None
    if canonical != bundle_raw:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "non-canonical approval bundle")
    if not isinstance(bundle, dict) or set(bundle.keys()) != {"bundleVersion", "payloadBase64", "signatureBase64"}:
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "approval bundle keys do not match exact schema")
    if bundle["bundleVersion"] != 1 or not _is_strict_int(bundle["bundleVersion"]):
        raise ApprovalError("APPROVAL_FORMAT_ERROR", "unsupported bundleVersion")

    payload_bytes = _strict_b64decode(bundle["payloadBase64"], "payloadBase64", policy["maxBundleBytes"])
    sig_bytes = _strict_b64decode(bundle["signatureBase64"], "signatureBase64", 4096)
    _validate_ssh_signature_pem(sig_bytes)
    return payload_bytes, sig_bytes


def _version_claims(payload: dict, policy: dict, now: datetime) -> dict:
    # Private decisions cannot be looked up by CI. Accept only a signed digest
    # and explicit owner attestations, never accounts or evidence contents.
    run, evidence = payload.get("runId"), payload.get("reviewEvidenceSha256")
    if (not isinstance(run, str) or not re.fullmatch(r"[a-f0-9]{12}4[a-f0-9]{3}[89ab][a-f0-9]{15}", run)
            or not isinstance(evidence, str) or not SHA256_RE.fullmatch(evidence) or evidence == "0" * 64):
        raise ApprovalError("VERSION_REVIEW_INVALID", "review identifiers required")
    times = {key: payload.get(key) for key in ("reviewedAt", "issuedAt", "expiresAt")}
    reviewed, issued, expires = (_parse_utc_timestamp(value, key) for key, value in times.items())
    if not reviewed <= issued < expires or expires - reviewed > timedelta(hours=policy["maxTtlHours"]):
        raise ApprovalError("VERSION_REVIEW_INVALID", "invalid review or release window")
    if issued > now + timedelta(seconds=policy["maxClockSkewSeconds"]) or now >= expires:
        raise ApprovalError("VERSION_WINDOW_INVALID", "release outside validity window")
    return dict(times, runId=run)


def whole_review_key(before, candidate, car_id, scope):
    """Bind both opinions to the same domestic scope, car, reports and image bytes."""
    if not isinstance(scope, str) or scope != scope.strip() or not 1 <= len(scope) <= 360:
        raise ValueError("请注明国内车型、年款和配置范围")
    if not re.fullmatch(r"[0-9a-f]{40}", before.get("commit") or ""):
        raise ValueError("请使用完整的可信主线提交")
    if car_id not in before["cars"] or car_id not in candidate["cars"]:
        raise ValueError("只核对同一公开编号的既有车型")
    original = before["cars"][car_id]["record"]
    car = candidate["cars"][car_id]["record"]
    for record in (original, car):
        if (record.get("verificationStatus") != "unverified" or "verifiedAt" in record or
                record.get("groupAdvice", {}).get("consensusLevel") != "pending-review"):
            raise ValueError("仅适用于待核验车型，不能更改状态、日期或原评级")
    if any(change["block"] for change in compare(before, candidate)):
        raise ValueError("目录存在受保护变化，须先核对原差异")
    if any(original.get(k) != car.get(k) for k in ("id", "brand", "model", "code", "energyType", "bodyType")):
        raise ValueError("车型身份发生变化")
    images = {path: entry["sha256"] for path, entry in candidate["images"].items()
              if any(ref[0] == car_id for ref in entry["references"])}
    if any(path not in images for path, _ in catalog_image_references(car)):
        raise ValueError("缺少核对图片")
    if any(not ch.isprintable() and ch != "　" for ch in scope):
        raise ValueError("核对范围包含不可见字符")
    return digest(encoded({
        "kind": "domestic-car-review-v1", "base": before["commit"], "id": car_id,
        "scope": scope, "original": before["cars"][car_id]["sha256"],
        "candidate": candidate["cars"][car_id]["sha256"], "images": images,
    }))


def whole_review_issues(key, notes):
    """This checks consistency of supplied notes, never who submitted them."""
    if not isinstance(notes, dict) or set(notes) != {"editor", "assistant", "openIssues"}:
        raise ValueError("核对单格式不符")
    if type(notes["openIssues"]) is not int or notes["openIssues"] < 0:
        raise ValueError("待处理问题数无效")
    result = []
    for role, title in (("editor", "人工"), ("assistant", "AI")):
        item = notes[role]
        if not isinstance(item, dict) or set(item) != {"key", "result"}:
            raise ValueError("缺少核对范围或结论")
        if item["result"] not in ("whole", "partial", "pending", "changes"):
            raise ValueError("请区分整车通过、单项核对、尚未确认和需要更正")
        if item["key"] != key:
            result.append(title + "核对与当前内容或范围不符")
        elif item["result"] != "whole":
            result.append(title + {"partial": "确认记录仅覆盖部分内容", "pending": "待确认整车范围",
                                 "changes": "要求更正后复核"}[item["result"]])
    if notes["openIssues"]:
        result.append("仍有影响结论的问题")
    return result


def whole_car_candidate(raw, car_id, day):
    """The sole supported transition. Never accept an arbitrary patch or a rating."""
    if not isinstance(car_id, str) or not re.fullmatch(r"[a-z0-9_-]{1,90}", car_id):
        raise ApprovalError("WHOLE_REVIEW_INVALID", "invalid car id")
    if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        raise ApprovalError("WHOLE_REVIEW_INVALID", "invalid review date")
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError as exc:
        raise ApprovalError("WHOLE_REVIEW_INVALID", "invalid calendar date") from exc
    catalog = loads_strict(raw)
    cars = [c for c in catalog["cars"] if c["id"] == car_id]
    if len(cars) != 1:
        raise ApprovalError("WHOLE_SCOPE_DENIED", "expected one existing vehicle")
    car = cars[0]
    # A cover alone never establishes any equipment. Keep the existing record
    # and all referenced images bound to both the notes and owner signature.
    # Agency reports (including overseas results) cannot serve as the only
    # configuration source. The human review must still decide applicability.
    reports = {test.get("reportUrl") for test in car["crashTests"]}
    agencies = tuple(host.removeprefix("www.") for host, _ in REPORT_PATHS.values())
    sources = [urlsplit(link.get("url") or "") for link in car["referenceLinks"]
               if link.get("type") == "official-spec" and link.get("url") not in reports
               and isinstance(link.get("label"), str) and link["label"].strip()]
    has_reference = any(u.scheme in {"https", "http"} and u.hostname and not u.username
                        and not any(u.hostname.rstrip(".") == h or u.hostname.rstrip(".").endswith("." + h)
                                    for h in agencies)
                        for u in sources)
    has_photo = any((photo.get("url") or "").startswith("/images/evidence/" + car_id + "/")
                    and (photo.get("caption") or "").strip() for photo in car.get("evidenceImages", []))
    if not has_reference and not has_photo:
        raise ApprovalError("WHOLE_REVIEW_INVALID", "a documented source or evidence photo is required")
    airbags = car["hardware"]["airbags"]
    count = airbags["baseCount"]
    price = car["price"]
    belts = car["hardware"]["seatbelts"]
    advice = car["groupAdvice"]
    if (car.get("verificationStatus") != "unverified" or "verifiedAt" in car
            or advice["consensusLevel"] != "pending-review"
            or not (car["crashTests"] or car.get("verificationSource") == "community-submission")
            or not _is_strict_int(count) or count <= 0
            or (not airbags.get("curtainStandard") and count >= 6 and count == airbags.get("testedCount")
                and airbags.get("curtainType") not in ("short", "high-trim-only", "none"))
            or (price["msrpMin"] <= 0 and not (price.get("note") or "").strip())
            or any(not belts[row]["type"] or belts[row]["type"] == "待核实" for row in ("front", "rear"))
            or not advice["oneLiner"].strip() or "待群友补充" in advice["oneLiner"]):
        raise ApprovalError("WHOLE_SCOPE_DENIED", "incomplete or ineligible record")
    car["verificationStatus"] = "community-verified"
    car["verifiedAt"] = day
    advice["consensusLevel"] = "unrated"
    return (json.dumps(catalog, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def whole_car_fields(car_id, day):
    return [
        {"target": car_id, "path": ["groupAdvice", "consensusLevel"],
         "before": "pending-review", "after": "unrated"},
        {"target": car_id, "path": ["verificationStatus"],
         "before": "unverified", "after": "community-verified"},
        {"target": car_id, "path": ["verifiedAt"], "after": day},
    ]


def check_whole_car_changes(car_id, day, structural, changes):
    expected = whole_car_fields(car_id, day)
    expected_struct = [dict(row, kind="car_field") for row in expected]
    expected_rows = []
    for row in expected:
        blocked = row["path"][0] != "groupAdvice"
        expected_rows.append(dict(row, path=".".join(row["path"]),
                                  code="VERIFICATION" if blocked else "SAFETY", block=blocked))

    # Compare canonical bytes, including absence vs null and boolean vs number.
    def normalized(rows):
        return sorted(encoded(row) for row in rows)

    if (normalized(structural) != normalized(expected_struct) or
            normalized(changes) != normalized(expected_rows)):
        raise ApprovalError("WHOLE_SCOPE_DENIED", "只能变更同一车的状态、日期及无评级标记")


def whole_car_payload(base, head, repository, review, issued_at, expires_at, *, now=None):
    """Rebuild the entire statement from Git. The owner attests to both private reviews."""
    if any(not COMMIT_RE.fullmatch(ref) or commit(ref) != ref for ref in (base, head)):
        raise ApprovalError("APPROVAL_GIT_COMMIT_REQUIRED", "expected exact commits")
    git("merge-base", "--is-ancestor", base, head)
    paths = git("diff", "--no-renames", "--ignore-submodules=none", "--name-only", "-z", base, head)
    if paths != CATALOG.encode() + b"\0":
        raise ApprovalError("WHOLE_SCOPE_DENIED", "only the catalog may change")
    required = (CATALOG, APPROVAL_POLICY_PATH, APPROVAL_PUBKEYS_PATH, "scripts/catalog_guard.py",
                "scripts/validate_cars.py", "scripts/discontinued_blacklist.json")
    if git_file_modes(base, *required) != dict.fromkeys(required, "100644"):
        raise ApprovalError("WHOLE_REVIEW_PENDING", "missing trusted inputs")
    trusted = git_files(base, *required)
    policy, _ = validate_registry(trusted[APPROVAL_POLICY_PATH], trusted[APPROVAL_PUBKEYS_PATH])
    slot = policy.get("wholeCarVerification")
    if not slot or repository != slot["repository"]:
        raise ApprovalError("WHOLE_REVIEW_PENDING", "no registered owner for repository")
    if not isinstance(review, dict) or set(review) != {"carId", "domesticScope", "date", "notes"}:
        raise ApprovalError("WHOLE_REVIEW_INVALID", "expected exact review fields")
    issued = _parse_utc_timestamp(issued_at, "issuedAt")
    expires = _parse_utc_timestamp(expires_at, "expiresAt")
    current = now or datetime.now(timezone.utc)
    if (not issued < expires <= issued + timedelta(hours=policy["maxTtlHours"])
            or issued > current + timedelta(seconds=policy["maxClockSkewSeconds"]) or current >= expires):
        raise ApprovalError("WHOLE_WINDOW_INVALID", "outside validity window")
    car_id, day = review["carId"], review["date"]
    proposed = whole_car_candidate(trusted[CATALOG], car_id, day)
    if day > issued.astimezone(timezone(timedelta(hours=8))).date().isoformat():
        raise ApprovalError("WHOLE_REVIEW_INVALID", "review date after signing")
    if git_files(head, CATALOG)[CATALOG] != proposed:
        raise ApprovalError("WHOLE_SCOPE_DENIED", "unexpected catalog bytes")
    old, new = read_snapshot(base), read_snapshot(head)
    before, after = (git_file_modes(rev, *DATA_PATHS) for rev in (base, head))
    if before != after:
        raise ApprovalError("WHOLE_SCOPE_DENIED", "file mode changed")
    images = images_manifest(old, before, policy["requiredFileMode"])
    changes = canonical_changes(compare(old, new))
    structural = structural_business_diffs(old, new, before, after)
    check_whole_car_changes(car_id, day, structural, changes)
    try:
        key = whole_review_key(old, old, car_id, review["domesticScope"])
        issues = whole_review_issues(key, review["notes"])
    except ValueError as exc:
        raise ApprovalError("WHOLE_REVIEW_INVALID", "invalid review") from exc
    if issues:
        raise ApprovalError("WHOLE_REVIEW_INVALID", "both reviews must cover the current dossier")
    return {
        "schema": "SafeCarWholeReviewV1", "scope": WHOLE_SCOPE, "signatureNamespace": WHOLE_NAMESPACE,
        "repository": repository, "branch": "main", "baseCommit": base,
        "policySha256": digest(trusted[APPROVAL_POLICY_PATH]), "pubkeysSha256": digest(trusted[APPROVAL_PUBKEYS_PATH]),
        "path": CATALOG, "mode": "100644", "baseCatalogSha256": old["rawSha256"],
        "candidateCatalogSha256": digest(proposed), "imagesSha256": digest(encoded(images)),
        "changesSha256": digest(encoded(changes)), "structuralDiffSha256": digest(encoded(structural)),
        "review": review, "decision": "approved", "ownerId": slot["ownerId"],
        "issuedAt": issued_at, "expiresAt": expires_at,
    }


def verify_whole_car(base, head, repository, bundle_raw, *, now=None):
    """The trusted base supplies the only policy, signer and permitted statement."""
    if not COMMIT_RE.fullmatch(base) or not COMMIT_RE.fullmatch(head):
        raise ApprovalError("APPROVAL_GIT_COMMIT_REQUIRED", "expected exact commits")
    policy, signers = _registration(base)
    raw, sig = _decode_approval_bundle(bundle_raw, policy)
    payload = _canonical_object(raw)
    expected = whole_car_payload(base, head, repository, payload.get("review"), payload.get("issuedAt"),
                                 payload.get("expiresAt"), now=now)
    if raw != encoded(expected):
        raise ApprovalError("WHOLE_REVIEW_MISMATCH", "signed statement does not match this release")
    owner = expected["ownerId"]
    _verify_ssh_signature(raw, sig, signers[owner], owner, WHOLE_NAMESPACE)
    return {"status": "PASS_WHOLE_CAR_AUTHORIZED", "baseCommit": base, "targetCommit": head,
            "repository": repository, "path": CATALOG, "mode": "100644",
            "proposedSha256": expected["candidateCatalogSha256"], "bundleSha256": digest(bundle_raw)}


def verify_whole_ci(base, head, policy_bytes, keys, bundle):
    """Only the required main-branch gate may consume this receipt, never a workbench."""
    event = os.environ.get("GITHUB_EVENT_NAME")
    on_main = ((event == "pull_request" and os.environ.get("GITHUB_BASE_REF") == "main")
               or (event == "push" and os.environ.get("GITHUB_REF") == "refs/heads/main"))
    repo = os.environ.get("GITHUB_REPOSITORY")
    if (not on_main or not repo or base != os.environ.get("BASE_SHA") or head != os.environ.get("TARGET_SHA")
            or not COMMIT_RE.fullmatch(base) or not COMMIT_RE.fullmatch(head)):
        raise ApprovalError("WHOLE_SCOPE_DENIED", "expected main branch and exact CI comparison")
    trusted = git_files(base, APPROVAL_POLICY_PATH, APPROVAL_PUBKEYS_PATH)
    if trusted != {APPROVAL_POLICY_PATH: policy_bytes, APPROVAL_PUBKEYS_PATH: keys}:
        raise ApprovalError("APPROVAL_POLICY_MISMATCH", "registry must match trusted base")
    return verify_whole_car(base, head, repo, bundle)


def verify_version_release(base: str, head: str, repository: str, bundle_raw: bytes,
                           *, now: datetime | None = None) -> dict:
    """One initial registration only. No overrides for policy, keys, hosts or snapshots."""
    if any(not COMMIT_RE.fullmatch(ref) or commit(ref) != ref for ref in (base, head)):
        raise ApprovalError("APPROVAL_GIT_COMMIT_REQUIRED", "expected exact commits")
    git("merge-base", "--is-ancestor", base, head)
    paths = git("diff", "--no-renames", "--ignore-submodules=none", "--name-only", "-z", base, head)
    if paths != VERSIONS.encode() + b"\0" or git_file_modes(head, VERSIONS) != {VERSIONS: "100644"}:
        raise ApprovalError("VERSION_SCOPE_DENIED", "expected only a regular version file")
    required = (APPROVAL_POLICY_PATH, APPROVAL_PUBKEYS_PATH, "scripts/catalog_guard.py", VERSION_RULE)
    if git_file_modes(base, *required) != dict.fromkeys(required, "100644"):
        raise ApprovalError("VERSION_RELEASE_PENDING", "missing trusted files")
    trusted = git_files(base, *required)
    policy_bytes, keys = trusted[APPROVAL_POLICY_PATH], trusted[APPROVAL_PUBKEYS_PATH]
    policy, signers = validate_registry(policy_bytes, keys)
    release = policy.get("versionRelease")
    if not release or repository != release["repository"]:
        raise ApprovalError("VERSION_RELEASE_PENDING", "no trusted version owner for repository")
    old, new = read_snapshot(base), read_snapshot(head)
    changes = compare(old, new)
    if (old.get("versions") or len(changes) != 1 or changes[0]["code"] != "VERSION_RELEASE_PENDING"
            or changes[0]["block"] is not True or changes[0]["target"] != VERSIONS):
        raise ApprovalError("VERSION_SCOPE_DENIED", "only the first identity addition is eligible")

    raw, sig = _decode_approval_bundle(bundle_raw, policy)
    payload = _canonical_object(raw)
    claims = _version_claims(payload, policy, now or datetime.now(timezone.utc))
    review = payload.get("review")
    if not isinstance(review, dict):
        raise ApprovalError("VERSION_REVIEW_INVALID", "missing frozen binding")
    proposed = git_files(head, VERSIONS)[VERSIONS]
    binding = version_rules()["initial_review_binding"](old, proposed, review.get("mappingRevision"))
    owner = release["ownerId"]
    audit = payload.get("reviewAuditSha256")
    evidence = version_rules()["release_evidence_sha256"](
        binding, claims["runId"], owner, claims["reviewedAt"], audit)
    expected = {
        "schema": "SafeCarVersionReleaseV1", "scope": VERSION_SCOPE, "signatureNamespace": VERSION_NAMESPACE,
        "repository": repository, "branch": "main", "baseCommit": base,
        "policyVersion": policy["policyVersion"], "policySha256": digest(policy_bytes),
        "pubkeysSha256": digest(keys), "path": VERSIONS, "mode": policy["requiredFileMode"],
        "diffSha256": digest(encoded(changes)), "catalogJsonSha256": new["versions"]["jsonSha256"],
        "review": binding, "reviewSha256": digest(encoded(binding)), "reviewerId": owner,
        "reviewAuditSha256": audit, "reviewEvidenceSha256": evidence,
        "approverId": owner, "decision": "approved", "ownerParticipatedInEditing": False, **claims,
    }
    if encoded(expected) != raw:
        raise ApprovalError("VERSION_REVIEW_MISMATCH", "signed release does not match trusted inputs")
    _check_version_key_history(base, signers[owner])
    _verify_ssh_signature(raw, sig, signers[owner], owner, VERSION_NAMESPACE)
    return {"status": "PASS_VERSION_AUTHORIZED", "baseCommit": base, "targetCommit": head,
            "repository": repository, "path": VERSIONS, "mode": "100644",
            "proposedSha256": digest(proposed), "bundleSha256": digest(bundle_raw)}


def verify_approval(old: dict, new: dict, old_modes: dict[str, str], new_modes: dict[str, str],
                    all_changes: list[dict], *, policy_bytes: bytes, pubkeys_bytes: bytes,
                    bundle_raw: bytes | None, now: datetime | None = None) -> dict:
    policy, signers = validate_registry(policy_bytes, pubkeys_bytes)
    if any(row["code"].startswith("VERSION_") for row in all_changes):
        raise ApprovalError("APPROVAL_SCOPE_DENIED", "version changes require separate authorization")

    if not old.get("commit") or not new.get("commit"):
        raise ApprovalError("APPROVAL_GIT_COMMIT_REQUIRED", "approval verification requires Git commits")
    req_mode = policy["requiredFileMode"]
    cat_mode = new_modes.get(CATALOG)
    if cat_mode != req_mode:
        raise ApprovalError("APPROVAL_INVALID_FILE_MODE", f"invalid Git mode for {CATALOG}: {cat_mode!r}")
    img_manifest = images_manifest(new, new_modes, req_mode)

    if not signers or not policy["approvers"]:
        raise ApprovalError("APPROVAL_NO_TRUSTED_APPROVERS",
                            "no formal approver public keys are registered in trusted baseline")
    payload_bytes, sig_bytes = _decode_approval_bundle(bundle_raw, policy)
    parsed_payload = _canonical_payload(payload_bytes)
    check_now = now or datetime.now(timezone.utc)
    payload = _validate_payload_schema(parsed_payload, policy, check_now)

    approver_id = payload["approverId"]
    scope_name = payload["scope"]
    if approver_id not in signers or approver_id not in policy["approvers"]:
        raise ApprovalError("APPROVAL_UNTRUSTED_APPROVER", "approver is not trusted")
    if scope_name not in policy["scopes"] or scope_name not in policy["approvers"][approver_id]:
        raise ApprovalError("APPROVAL_SCOPE_DENIED", "approver not authorized for scope")

    # Verify cryptographic signature over the EXACT payload_bytes buffer parsed above.
    _verify_ssh_signature(payload_bytes, sig_bytes, signers[approver_id], approver_id, policy["signatureNamespace"])

    if payload["policyVersion"] != policy["policyVersion"] or payload["policySha256"] != digest(policy_bytes):
        raise ApprovalError("APPROVAL_POLICY_MISMATCH", "approval policy version or digest mismatch")

    ordered_all = canonical_changes(all_changes)
    blocking_changes = [row for row in ordered_all if row["block"]]
    struct_diffs = structural_business_diffs(old, new, old_modes, new_modes)
    affected_cars = collect_affected_cars(old, new, ordered_all, struct_diffs)

    # Enforce minimal scope authorization across ALL changes (BLOCK + INFO) and full structural diffs.
    check_scope_authorization(policy, scope_name, ordered_all, struct_diffs, affected_cars,
                              catalog_hashes=(old["rawSha256"], new["rawSha256"]),
                              image_manifest=img_manifest, evidence_refs=payload["evidenceRefs"])
    if scope_name in (RAV4_PHOTO, SYLPHY_SPEC):
        _check_reviewed_commits(scope_name, old, new, old_modes, ordered_all, policy_bytes, pubkeys_bytes)

    if payload["baseCommit"] != old["commit"]:
        raise ApprovalError("APPROVAL_BASE_MISMATCH", "approval baseCommit does not match trusted BASE_SHA")
    if payload["candidateCatalogMode"] != cat_mode:
        raise ApprovalError("APPROVAL_INVALID_FILE_MODE", "candidateCatalogMode mismatch")
    if payload["candidateRawCatalogSha256"] != new["rawSha256"]:
        raise ApprovalError("APPROVAL_RAW_CATALOG_MISMATCH", "raw Git blob SHA-256 of cars.json changed after signing")
    if payload["candidateCanonicalCatalogSha256"] != new["jsonSha256"]:
        raise ApprovalError("APPROVAL_CANONICAL_CATALOG_MISMATCH", "canonical JSON SHA-256 mismatch")
    if (payload["candidateImagesCount"] != len(img_manifest)
            or payload["candidateImagesManifestSha256"] != digest(encoded(img_manifest))):
        raise ApprovalError("APPROVAL_IMAGES_MISMATCH", "candidate images manifest changed after signing")
    if (payload["allDiffCount"] != len(ordered_all)
            or payload["allDiffSha256"] != digest(encoded(ordered_all))):
        raise ApprovalError("APPROVAL_ALL_DIFF_MISMATCH", "full diff summary changed after signing")

    items = blocking_items_summary(blocking_changes)
    expected_inline = items if len(items) <= policy["inlineItemsLimit"] else None
    expected_code_counts = dict(sorted(Counter(row["code"] for row in blocking_changes).items()))
    if (payload["blockingDiffCount"] != len(blocking_changes)
            or payload["blockingDiffSha256"] != digest(encoded(blocking_changes))
            or payload["blockingCodeCounts"] != expected_code_counts
            or payload["approvedItemsDigest"] != digest(encoded(items))
            or payload["approvedItems"] != expected_inline):
        raise ApprovalError("APPROVAL_BLOCKING_DIFF_MISMATCH", "blocking diff items changed after signing")
    if (payload["structuralDiffCount"] != len(struct_diffs)
            or payload["structuralDiffSha256"] != digest(encoded(struct_diffs))):
        raise ApprovalError("APPROVAL_STRUCTURAL_DIFF_MISMATCH", "structural business diff changed after signing")
    if (payload["affectedCarCount"] != len(affected_cars)
            or payload["affectedCarsSha256"] != digest(encoded(affected_cars))):
        raise ApprovalError("APPROVAL_TARGETS_MISMATCH", "affected cars set changed after signing")

    return {
        "verified": True,
        **bundle_digests(bundle_raw),
        "approverId": approver_id,
        "scope": scope_name,
        "policyVersion": payload["policyVersion"],
        "baseCommit": payload["baseCommit"],
        "blockingDiffCount": payload["blockingDiffCount"],
        "blockingDiffSha256": payload["blockingDiffSha256"],
        "expiresAt": payload["expiresAt"],
    }


def check_output_location(target: Path, repo_root: Path) -> Path:
    """Keep new files and candidate directories out of every Git worktree."""
    if not target.is_absolute() or ".." in target.parts or target.drive.startswith("\\\\"):
        raise ValueError("output path must be an absolute local path without '..'")
    check_path("/".join(target.parts[1:]))
    if target.name.casefold() == ".git":
        raise ValueError("output cannot be a Git worktree marker")
    # Check every existing component before resolving it. A linked checkout
    # has a .git file instead of a directory. Also recheck the candidate
    # directory itself on later writes, even when its inode has not changed.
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


def _check_outside_repo(target: Path) -> Path:
    return check_output_location(target, Path(__file__).resolve().parents[1])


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
    diff.add_argument("--approval-policy", type=Path, help="trusted approval policy JSON file from BASE_SHA")
    diff.add_argument("--approval-pubkeys", type=Path, help="trusted allowed_signers file from BASE_SHA")
    delivery = diff.add_mutually_exclusive_group()
    delivery.add_argument("--approval-bundle-file", type=Path, help="optional signed approval bundle file")
    delivery.add_argument("--invalid-approval-transport", action="store_true", help=argparse.SUPPRESS)

    diff.add_argument("--check-registration", action="store_true", help="validate candidate registry with trusted code")

    version = sub.add_parser("verify-version")
    version.add_argument("ref")
    version.add_argument("candidate")
    version.add_argument("--repository", required=True)
    version.add_argument("--approval-bundle-file", type=Path, required=True)

    whole = sub.add_parser("prepare-whole-car", help="prepare a single unsigned review from stdin")
    whole.add_argument("ref")
    whole.add_argument("candidate")
    whole.add_argument("--repository", required=True)
    whole.add_argument("--ttl-hours", type=int, default=24)
    whole.add_argument("--out", type=Path, required=True, help="new unsigned file outside the repository")

    pack = sub.add_parser("bundle-whole-car", help="verify a detached owner signature before packaging")
    pack.add_argument("ref")
    pack.add_argument("candidate")
    pack.add_argument("--repository", required=True)
    pack.add_argument("--payload", type=Path, required=True)
    pack.add_argument("--sig", type=Path, required=True)
    pack.add_argument("--out", type=Path, required=True)

    prep = sub.add_parser("prepare-approval")
    prep.add_argument("ref", help="trusted base Git commit")
    prep.add_argument("candidate", help="candidate Git commit (WORKTREE rejected)")
    prep.add_argument("--out-dir", type=Path, required=True, help="new directory outside repository")
    prep.add_argument("--approver", required=True, help="opaque approver principal ID")
    prep.add_argument("--scope", required=True, help="policy scope name")
    prep.add_argument("--reason", required=True, help="non-sensitive reason for high-risk correction")
    prep.add_argument("--evidence-file", type=Path, required=True, help="JSON file containing evidenceRefs array")
    prep.add_argument("--policy", type=Path, help="optional policy file path (defaults to BASE:scripts/approval_policy.json)")
    prep.add_argument("--ttl-hours", type=int, default=72, help="approval validity window in hours (default 72)")

    bundle_cmd = sub.add_parser("bundle-approval")
    bundle_cmd.add_argument("--payload", type=Path, required=True, help="canonical approval-payload.json")
    bundle_cmd.add_argument("--sig", type=Path, required=True, help="OpenSSH .sig file produced by ssh-keygen -Y sign")
    bundle_cmd.add_argument("--out", type=Path, required=True, help="new raw bundle outside repository, plus a .b64 sidecar")
    bundle_cmd.add_argument("--verify-base", help="optional trusted base Git commit for offline self-verification")
    bundle_cmd.add_argument("--verify-candidate", help="optional candidate Git commit for offline self-verification")
    bundle_cmd.add_argument("--policy", type=Path, help="optional policy file for offline self-verification")
    bundle_cmd.add_argument("--pubkeys", type=Path, help="optional allowed_signers file for offline self-verification")

    args = parser.parse_args()
    os.environ.pop("CATALOG_APPROVAL_BUNDLE", None)
    if args.command == "verify-version":
        with args.approval_bundle_file.open("rb") as stream:
            bundle = stream.read(MAX_BUNDLE_BYTES + 1)
        result = verify_version_release(args.ref, args.candidate, args.repository, bundle)
        sys.stdout.buffer.write(encoded(result) + b"\n")
        return 0
    if args.command == "prepare-whole-car":
        raw = sys.stdin.buffer.read(4097)
        if len(raw) > 4096 or not 1 <= args.ttl_hours <= 168:
            raise ApprovalError("WHOLE_REVIEW_INVALID", "check request size and lifetime")
        now = datetime.now(timezone.utc).replace(microsecond=0)
        fmt = "%Y-%m-%dT%H:%M:%SZ"
        statement = whole_car_payload(args.ref, args.candidate, args.repository, loads_strict(raw),
                                      now.strftime(fmt), (now + timedelta(hours=args.ttl_hours)).strftime(fmt))
        _check_outside_repo(args.out)
        with open(args.out, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
            stream.write(encoded(statement))
        print("WHOLE_CAR_UNSIGNED", digest(encoded(statement)))
        return 0
    if args.command == "bundle-whole-car":
        with args.payload.open("rb") as stream:
            raw = stream.read(MAX_BUNDLE_BYTES + 1)
        with args.sig.open("rb") as stream:
            sig = stream.read(4097)
        _validate_ssh_signature_pem(sig)
        bundle = encoded({"bundleVersion": 1, "payloadBase64": base64.b64encode(raw).decode("ascii"),
                          "signatureBase64": base64.b64encode(sig).decode("ascii")})
        result = verify_whole_car(args.ref, args.candidate, args.repository, bundle)
        _check_outside_repo(args.out)
        write_bundle_files(args.out, bundle)
        print("LOCAL_WHOLE_CAR_VERIFY_PASS", encoded(result).decode())
        return 0
    if args.command == "prepare-approval":
        if args.ref == "WORKTREE" or args.candidate == "WORKTREE":
            parser.error("prepare-approval requires committed Git revisions, never WORKTREE")
        base_rev = commit(args.ref)
        cand_rev = commit(args.candidate)
        old = read_snapshot(base_rev)
        new = read_snapshot(cand_rev)
        old_modes = git_file_modes(base_rev, CATALOG, IMAGES)
        new_modes = git_file_modes(cand_rev, CATALOG, IMAGES)
        policy_bytes = (args.policy.read_bytes() if args.policy
                        else git("show", base_rev + ":" + APPROVAL_POLICY_PATH))
        evidence_refs = loads_strict(args.evidence_file.read_bytes())
        payload, manifest = build_approval_payload(
            old, new, old_modes, new_modes, policy_bytes,
            approver_id=args.approver, scope_name=args.scope,
            reason=args.reason, evidence_refs=evidence_refs, ttl_hours=args.ttl_hours,
        )
        _check_outside_repo(args.out_dir)
        args.out_dir.mkdir(mode=0o700, exist_ok=False)
        regular(args.out_dir)
        payload_bytes = encoded(payload)
        manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
        with (args.out_dir / "approval-payload.json").open("xb") as f:
            f.write(payload_bytes)
        with (args.out_dir / "diff-manifest.json").open("xb") as f:
            f.write(manifest_bytes)
        print("APPROVAL_PREPARED", encoded({
            "baseCommit": payload["baseCommit"],
            "scope": payload["scope"],
            "approverId": payload["approverId"],
            "affectedCarCount": payload["affectedCarCount"],
            "blockingDiffCount": payload["blockingDiffCount"],
            "blockingCodeCounts": payload["blockingCodeCounts"],
            "blockingDiffSha256": payload["blockingDiffSha256"],
            "expiresAt": payload["expiresAt"],
            "payloadBytes": len(payload_bytes),
        }).decode())
        return 0

    if args.command == "bundle-approval":
        _check_outside_repo(args.out)
        payload_bytes = args.payload.read_bytes()
        sig_bytes = args.sig.read_bytes()
        max_bytes = MAX_BUNDLE_BYTES
        policy_bytes = None
        if args.policy:
            policy_bytes = args.policy.read_bytes()
            max_bytes = parse_approval_policy(policy_bytes)["maxBundleBytes"]
        bundle_bytes = create_approval_bundle(payload_bytes, sig_bytes, max_bundle_bytes=max_bytes)
        if args.verify_base or args.verify_candidate:
            if not (args.verify_base and args.verify_candidate):
                parser.error("--verify-base and --verify-candidate must be provided together")
            if args.verify_base == "WORKTREE" or args.verify_candidate == "WORKTREE":
                parser.error("verification requires Git commits, never WORKTREE")
            base_rev = commit(args.verify_base)
            cand_rev = commit(args.verify_candidate)
            old = read_snapshot(base_rev)
            new = read_snapshot(cand_rev)
            old_modes = git_file_modes(base_rev, CATALOG, IMAGES)
            new_modes = git_file_modes(cand_rev, CATALOG, IMAGES)
            p_bytes = policy_bytes if policy_bytes is not None else git("show", base_rev + ":" + APPROVAL_POLICY_PATH)
            k_bytes = args.pubkeys.read_bytes() if args.pubkeys else git("show", base_rev + ":" + APPROVAL_PUBKEYS_PATH)
            changes = compare(old, new)
            res = verify_approval(old, new, old_modes, new_modes, changes,
                                  policy_bytes=p_bytes, pubkeys_bytes=k_bytes, bundle_raw=bundle_bytes)
        write_bundle_files(args.out, bundle_bytes)
        if args.verify_base:
            print("LOCAL_APPROVAL_VERIFY_PASS", encoded(res).decode())
        print("APPROVAL_BUNDLED", encoded({"bytes": len(bundle_bytes), **bundle_digests(bundle_bytes)}).decode())
        return 0

    if args.command != "snapshot" and args.ref == "WORKTREE":
        parser.error("a trusted Git revision is required")
    s = read_snapshot(args.ref)
    if args.command == "compare":
        has_delivery = args.approval_bundle_file is not None or args.invalid_approval_transport
        approval_flags = has_delivery or args.approval_policy is not None or args.approval_pubkeys is not None
        if approval_flags and not (args.approval_policy and args.approval_pubkeys):
            parser.error("--approval-policy and --approval-pubkeys must both be provided")
        current = read_snapshot(args.candidate)
        if args.check_registration:
            if not approval_flags or not current["commit"]:
                parser.error("registration requires a trusted policy and candidate commit")
            validate_registration_commit(s["commit"], current["commit"])
        changes = compare(s, current)
        approval_result = None
        if approval_flags:
            policy_bytes = args.approval_policy.read_bytes()
            pubkeys_bytes = args.approval_pubkeys.read_bytes()
            validate_registry(policy_bytes, pubkeys_bytes)
            blocked = any(row["block"] for row in changes)
            if not blocked:
                if has_delivery:
                    approval_result = {"verified": False, "status": "IGNORED_NO_BLOCKING_CHANGES"}
            elif args.invalid_approval_transport:
                approval_result = {"verified": False, "code": "APPROVAL_TRANSPORT_INVALID"}
            else:
                if args.candidate == "WORKTREE":
                    raise ApprovalError("APPROVAL_GIT_COMMIT_REQUIRED", "approval verification requires a Git commit")
                old_modes = git_file_modes(s["commit"], CATALOG, IMAGES)
                new_modes = git_file_modes(current["commit"], CATALOG, IMAGES)
                bundle_raw = (args.approval_bundle_file.read_bytes()
                              if args.approval_bundle_file is not None else None)
                try:
                    if any(row["code"] == "VERIFICATION" for row in changes):
                        if args.check_registration or not bundle_raw:
                            raise ApprovalError("WHOLE_REVIEW_PENDING", "separate whole-car authorization required")
                        receipt = verify_whole_ci(args.ref, args.candidate, policy_bytes, pubkeys_bytes, bundle_raw)
                        print(encoded(receipt).decode())
                        return 0
                    approval_result = verify_approval(
                        s, current, old_modes, new_modes, changes,
                        policy_bytes=policy_bytes, pubkeys_bytes=pubkeys_bytes, bundle_raw=bundle_raw,
                    )
                except ApprovalError as exc:
                    approval_result = {"verified": False, "code": exc.code}
        return display(s, current, changes, args.json, approval_result=approval_result)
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
    except ApprovalError as exc:
        sys.exit(f"BLOCKED: {exc.code}")
    except subprocess.TimeoutExpired:
        sys.exit("BLOCKED: GIT_TIMEOUT")
    except (ValueError, TypeError, RecursionError, OverflowError) as exc:
        if str(exc).startswith("PROFILE_PROTECTED_CHANGE:"):
            sys.exit("BLOCKED: PROFILE_PROTECTED_CHANGE")
        sys.exit("BLOCKED: APPROVAL_FORMAT_ERROR")
    except (OSError, KeyError, subprocess.CalledProcessError):
        sys.exit("BLOCKED: INTEGRITY_CHECK_FAILED")
