"""Secure image sanitization (killable subprocess isolation + bounded queue/concurrency + EXIF strip + WebP verify),
server-generated opaque evidence filenames, semantic fieldPath validation, and positive-allowlist HTTPS URL validation."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import struct
import subprocess
import sys
import threading
from urllib.parse import parse_qsl, unquote, urlsplit

from .config import DEFAULT_ALLOWED_REFERENCE_DOMAINS, OFFICIAL_SPEC_MODEL_RE, OFFICIAL_SPEC_ROUTES
from .errors import WorkbenchError

_IMAGE_WORKER_SCRIPT = Path(__file__).with_name("_image_worker.py")

CAR_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,80}$")
SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,48}$")
CANONICAL_EVIDENCE_URL_RE = re.compile(
    r"^/images/evidence/(?!(?:tests|__tests__)/)([a-z0-9_-]+)/([a-z0-9_-]+)\.webp$"
)
VALID_EVIDENCE_CATEGORIES = frozenset({"airbag", "seatbelt", "body-structure", "spec-sheet", "other"})
VALID_REF_TYPES = frozenset({"ciasi", "cncap", "iihs", "euroncap", "teardown", "official-spec", "other"})

# P2-3: Strict semantic allowlist of legal CarModel field paths for evidence binding.
ALLOWED_SEMANTIC_FIELD_PATHS = frozenset({
    "evidenceImages",
    "referenceLinks",
    "dataSourceNote",
    "keywords",
    "price",
    "price.msrpMin",
    "price.msrpMax",
    "price.referenceOtdMin",
    "price.referenceOtdMax",
    "price.note",
    "price.quotes",
    "crashTests",
    "safetyTags",
    "hardware.airbags",
    "hardware.airbags.baseCount",
    "hardware.airbags.testedCount",
    "hardware.airbags.curtainStandard",
    "hardware.airbags.curtainType",
    "hardware.airbags.knee",
    "hardware.airbags.center",
    "hardware.airbags.rearSide",
    "hardware.airbags.note",
    "hardware.seatbelts",
    "hardware.seatbelts.front",
    "hardware.seatbelts.front.type",
    "hardware.seatbelts.front.dlt",
    "hardware.seatbelts.front.trimWarning",
    "hardware.seatbelts.front.note",
    "hardware.seatbelts.rear",
    "hardware.seatbelts.rear.type",
    "hardware.seatbelts.rear.dlt",
    "hardware.seatbelts.rear.trimWarning",
    "hardware.seatbelts.rear.note",
    "hardware.bodyStructure",
    "hardware.bodyStructure.highStrengthSteelRatio",
    "hardware.bodyStructure.hotFormedSteelRatio",
    "hardware.bodyStructure.frontBumperMaterial",
    "hardware.bodyStructure.rearBumperMaterial",
    "hardware.activeSafety",
    "hardware.activeSafety.aebStandard",
    "hardware.activeSafety.l2Standard",
    "hardware.activeSafety.blindSpotWarning",
    "hardware.batterySafety",
    "hardware.batterySafety.chemistry",
    "hardware.batterySafety.packProtection",
    "hardware.batterySafety.cellSupplier",
    "hardware.batterySafety.note",
    "groupAdvice",
    "groupAdvice.oneLiner",
    "groupAdvice.recommendedTrim",
    "groupAdvice.highlights",
    "groupAdvice.pitfalls",
})

SENSITIVE_QUERY_KEYS = frozenset({
    "token", "access_token", "auth", "auth_token", "apikey", "api_key", "key",
    "secret", "password", "passwd", "pwd", "sig", "signature", "session",
    "sessionid", "cookie", "jwt", "credential", "credentials", "x-amz-signature",
    "x-amz-credential", "x-amz-security-token",
})
DISALLOWED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".lan", ".home.arpa")
DISALLOWED_EXACT_HOSTS = frozenset({"localhost", "localhost.localdomain", "metadata.google.internal"})


@dataclass(frozen=True)
class SanitizedImage:
    webp_bytes: bytes
    sha256: str
    size: int
    width: int
    height: int
    canonical_url: str
    repo_rel_path: str
    staging_key: str


def _minimal_worker_env() -> dict[str, str]:
    keep = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "PROGRAMDATA", "WINDIR", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE")
    return {k: os.environ[k] for k in keep if k in os.environ}


class ImageDecodeLimiter:
    """R2-07: Isolated killable-subprocess image decoder with bounded concurrency AND bounded waiting queue.
    Concurrency slot is NEVER released until the child subprocess has fully exited and been reaped."""

    def __init__(self, max_concurrent: int = 2, max_waiting: int = 4) -> None:
        self.max_concurrent = max(1, int(max_concurrent))
        self.max_waiting = max(0, int(max_waiting))
        self._sem = threading.BoundedSemaphore(self.max_concurrent)
        self._state_lock = threading.Lock()
        self._active_count = 0
        self._waiting_count = 0
        self._peak_active_count = 0
        self._active_procs: set[subprocess.Popen[bytes]] = set()
        self._killed_pids: list[int] = []
        self._closed = False

    @property
    def active_count(self) -> int:
        with self._state_lock:
            return self._active_count

    @property
    def peak_active_count(self) -> int:
        with self._state_lock:
            return self._peak_active_count

    @property
    def killed_pids(self) -> list[int]:
        with self._state_lock:
            return list(self._killed_pids)

    def decode_in_subprocess(
        self,
        *,
        raw_bytes: bytes,
        expected_format: str,
        max_bytes: int,
        max_pixels: int,
        max_dim: int,
        timeout_seconds: float,
        acquire_timeout: float | None = None,
        test_delay_seconds: float = 0.0,
    ) -> tuple[bytes, int, int]:
        wait_acq = timeout_seconds if acquire_timeout is None else acquire_timeout
        with self._state_lock:
            if self._closed:
                raise WorkbenchError(503, "IMAGE_DECODE_BUSY", "Image decoder is shutting down")
            if self._active_count + self._waiting_count >= self.max_concurrent + self.max_waiting:
                raise WorkbenchError(
                    429,
                    "IMAGE_DECODE_BUSY",
                    "Image sanitization queue is full; please retry shortly",
                )
            self._waiting_count += 1

        acquired = False
        try:
            acquired = self._sem.acquire(timeout=wait_acq)
        finally:
            with self._state_lock:
                self._waiting_count -= 1
                if acquired:
                    self._active_count += 1
                    if self._active_count > self._peak_active_count:
                        self._peak_active_count = self._active_count

        if not acquired:
            raise WorkbenchError(
                429,
                "IMAGE_DECODE_BUSY",
                "Image sanitization concurrency limit reached; please retry shortly",
            )

        proc: subprocess.Popen[bytes] | None = None
        try:
            meta = {
                "expectedFormat": expected_format,
                "maxBytes": max_bytes,
                "maxPixels": max_pixels,
                "maxDim": max_dim,
                "testDelaySeconds": float(test_delay_seconds),
            }
            meta_bytes = json.dumps(meta, ensure_ascii=False).encode("utf-8")
            frame = struct.pack(">I", len(meta_bytes)) + meta_bytes + raw_bytes

            proc = subprocess.Popen(
                [sys.executable, "-I", "-B", "-X", "utf8", str(_IMAGE_WORKER_SCRIPT)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=_minimal_worker_env(),
            )
            with self._state_lock:
                self._active_procs.add(proc)

            try:
                stdout_data, _stderr_data = proc.communicate(input=frame, timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                pid = proc.pid
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.communicate(timeout=5)
                except Exception:
                    try:
                        proc.wait(timeout=5)
                    except Exception:
                        pass
                with self._state_lock:
                    self._killed_pids.append(pid)
                raise WorkbenchError(
                    408,
                    "IMAGE_DECODE_TIMEOUT",
                    f"Image decode/sanitization timed out after {timeout_seconds}s and worker subprocess was terminated",
                ) from None

            if proc.returncode != 0 or len(stdout_data) < 4:
                raise WorkbenchError(400, "INVALID_IMAGE", "Isolated image worker failed to decode image")
            (resp_len,) = struct.unpack(">I", stdout_data[:4])
            if resp_len <= 0 or 4 + resp_len > len(stdout_data):
                raise WorkbenchError(500, "SANITIZE_VERIFY_FAILED", "Malformed response from isolated image worker")
            resp_meta = json.loads(stdout_data[4 : 4 + resp_len].decode("utf-8"))
            if not resp_meta.get("ok"):
                raise WorkbenchError(
                    int(resp_meta.get("status", 400)),
                    str(resp_meta.get("code", "INVALID_IMAGE")),
                    str(resp_meta.get("message", "Image sanitization failed")),
                )
            webp_bytes = stdout_data[4 + resp_len :]
            return webp_bytes, int(resp_meta["width"]), int(resp_meta["height"])
        finally:
            if proc is not None:
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except OSError:
                        pass
                    try:
                        proc.wait(timeout=5)
                    except Exception:
                        pass
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream is not None:
                        try:
                            stream.close()
                        except OSError:
                            pass
                with self._state_lock:
                    self._active_procs.discard(proc)
            with self._state_lock:
                self._active_count -= 1
            # Slot is released STRICTLY after child process has exited and been reaped!
            self._sem.release()

    def shutdown(self) -> None:
        with self._state_lock:
            self._closed = True
            procs = list(self._active_procs)
        for proc in procs:
            if proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=5)
                except Exception:
                    pass


def _detect_image_magic(raw: bytes) -> str:
    if len(raw) < 12:
        raise WorkbenchError(400, "INVALID_IMAGE", "Image payload is too small or truncated")
    if raw.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "WEBP"
    raise WorkbenchError(
        400,
        "INVALID_IMAGE",
        "Unsupported or forged image header; only genuine JPEG, PNG, or WebP images are accepted",
    )


def _validate_filename_hint_safe(hint: str | None) -> None:
    """Reject path-traversal tokens in optional client filenameHint, while NEVER using it in public filenames."""
    if hint is None:
        return
    if not isinstance(hint, str):
        raise WorkbenchError(400, "INVALID_FILENAME", "filenameHint must be a string")
    if any(tok in hint for tok in ("..", "/", "\\", "\x00", ":", "~")):
        raise WorkbenchError(400, "PATH_TRAVERSAL", "filenameHint contains forbidden path characters")


def validate_bound_field_path(bound_field_path: str | None) -> str:
    if bound_field_path is None or bound_field_path == "":
        return "evidenceImages"
    if not isinstance(bound_field_path, str) or bound_field_path not in ALLOWED_SEMANTIC_FIELD_PATHS:
        raise WorkbenchError(
            400,
            "INVALID_FIELD_PATH",
            f"Unsupported semantic boundFieldPath '{bound_field_path}'; must be a known CarModel evidence field",
        )
    return bound_field_path


def validate_car_id(car_id: str) -> str:
    if not isinstance(car_id, str) or not CAR_ID_RE.fullmatch(car_id):
        raise WorkbenchError(400, "VALIDATION_ERROR", "Invalid carId format")
    return car_id


def sanitize_and_reencode_image(
    raw: bytes,
    *,
    car_id: str,
    filename_hint: str | None = None,
    max_bytes: int = 5 * 1024 * 1024,
    max_pixels: int = 16_000_000,
    max_dim: int = 4096,
    max_decode_seconds: float = 5.0,
    limiter: ImageDecodeLimiter | None = None,
    test_delay_seconds: float = 0.0,
) -> SanitizedImage:
    """Validate magic header, enforce bounded killable-subprocess decoding, strip EXIF/metadata,
    re-encode as WebP, verify second-pass decode, and generate a 100% server-owned opaque filename."""
    validate_car_id(car_id)
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise WorkbenchError(400, "INVALID_IMAGE", "Empty image payload")
    raw_bytes = bytes(raw)
    if len(raw_bytes) > max_bytes:
        raise WorkbenchError(400, "IMAGE_TOO_LARGE", f"Image exceeds {max_bytes} byte limit")

    expected_format = _detect_image_magic(raw_bytes)
    # R2-10: Reject traversal tokens if provided, but NEVER inherit any client filename text into public names.
    _validate_filename_hint_safe(filename_hint)

    if limiter is not None:
        webp_bytes, vw, vh = limiter.decode_in_subprocess(
            raw_bytes=raw_bytes,
            expected_format=expected_format,
            max_bytes=max_bytes,
            max_pixels=max_pixels,
            max_dim=max_dim,
            timeout_seconds=max_decode_seconds,
            test_delay_seconds=test_delay_seconds,
        )
    else:
        local_limiter = ImageDecodeLimiter(max_concurrent=1, max_waiting=0)
        try:
            webp_bytes, vw, vh = local_limiter.decode_in_subprocess(
                raw_bytes=raw_bytes,
                expected_format=expected_format,
                max_bytes=max_bytes,
                max_pixels=max_pixels,
                max_dim=max_dim,
                timeout_seconds=max_decode_seconds,
                test_delay_seconds=test_delay_seconds,
            )
        finally:
            local_limiter.shutdown()

    digest_hex = hashlib.sha256(webp_bytes).hexdigest()
    # R2-10: Public evidence image name is 100% server-generated (ev-<sha256[:16]>.webp), stripping all client filename info.
    canonical_name = f"ev-{digest_hex[:16]}.webp"
    canonical_url = f"/images/evidence/{car_id}/{canonical_name}"
    if not CANONICAL_EVIDENCE_URL_RE.fullmatch(canonical_url):
        raise WorkbenchError(400, "INVALID_FILENAME", "Generated canonical evidence URL failed policy check")
    repo_rel_path = "public" + canonical_url
    staging_key = f"{secrets.token_hex(16)}.webp"
    return SanitizedImage(
        webp_bytes=webp_bytes,
        sha256=digest_hex,
        size=len(webp_bytes),
        width=vw,
        height=vh,
        canonical_url=canonical_url,
        repo_rel_path=repo_rel_path,
        staging_key=staging_key,
    )


def _host_matches_allowlist(host_lower: str, allowed_domains: tuple[str, ...]) -> bool:
    for entry in allowed_domains:
        d = entry.lower().strip().rstrip(".")
        if not d:
            continue
        if host_lower == d or host_lower.endswith("." + d):
            return True
    return False


def official_spec_url(url: str) -> bool:
    """Read only shared JSON here. The workbench never imports mutable rule scripts."""
    host, _, path = url.removeprefix("https://").partition("/")
    if not url.startswith("https://") or host not in OFFICIAL_SPEC_ROUTES:
        return False
    match = re.fullmatch(OFFICIAL_SPEC_ROUTES[host], "/" + path)
    if not match:
        return False
    if not match.lastindex:
        return True
    try:
        model = unquote(match[1], errors="strict")
    except UnicodeDecodeError:
        return False
    return model == model.strip() and bool(OFFICIAL_SPEC_MODEL_RE.fullmatch(model))


def validate_external_reference_url(
    url: object,
    *,
    field_name: str = "referenceLinks[].url",
    official_spec: bool = False,
    allowed_domains: tuple[str, ...] = DEFAULT_ALLOWED_REFERENCE_DOMAINS,
) -> str:
    """Strictly validate external source URL against SSRF rules AND positive HTTPS domain allowlist.
    Never performs any network I/O or outbound HTTP fetch."""
    if not isinstance(url, str) or not url.strip():
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} must be a non-empty string")
    if url != url.strip() or len(url) > 2048:
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} has leading/trailing whitespace or exceeds length limit")
    if any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() or ch == "\\" for ch in url):
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} contains forbidden control or whitespace characters")

    try:
        parsed = urlsplit(url)
    except ValueError:
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} has an invalid URL") from None
    scheme = parsed.scheme.lower()
    if scheme != "https":
        raise WorkbenchError(
            400,
            "INVALID_URL",
            f"{field_name} must use https:// (got {scheme or 'missing scheme'})",
        )
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} must not contain embedded credentials")

    host = parsed.hostname
    if not host:
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} missing hostname")
    host_lower = host.lower().rstrip(".")
    if not host_lower or host_lower in DISALLOWED_EXACT_HOSTS or any(
        host_lower.endswith(suffix) for suffix in DISALLOWED_HOST_SUFFIXES
    ):
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} references disallowed local/internal host")

    try:
        ipaddress.ip_address(host_lower)
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} must use a public domain name, not an IP literal")
    except ValueError:
        pass

    if "." not in host_lower or any(not label for label in host_lower.split(".")):
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} hostname must be a valid FQDN")

    if host_lower in OFFICIAL_SPEC_ROUTES:
        if official_spec and official_spec_url(url):
            return url
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} must point to an official configuration table")
    if not _host_matches_allowlist(host_lower, allowed_domains):
        raise WorkbenchError(
            400,
            "UNTRUSTED_DOMAIN",
            f"{field_name} host '{host_lower}' is not in the trusted HTTPS reference domain allowlist",
        )

    try:
        port = parsed.port
    except ValueError:
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} contains invalid port") from None
    if port is not None and port != 443:
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} must use default HTTPS port 443")

    if parsed.path in ("", "/"):
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} must point to a specific page, not a site homepage")
    if any(seg in (".", "..") for seg in parsed.path.split("/")):
        raise WorkbenchError(400, "INVALID_URL", f"{field_name} contains path traversal segments")

    if parsed.query:
        for qk, _qv in parse_qsl(parsed.query, keep_blank_values=True):
            if qk.lower() in SENSITIVE_QUERY_KEYS:
                raise WorkbenchError(
                    400,
                    "INVALID_URL",
                    f"{field_name} contains disallowed sensitive query parameter: {qk}",
                )
    return url
