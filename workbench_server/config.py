"""Configuration and security boundaries for the local workbench service."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import stat

from .errors import WorkbenchError

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
SYNTHETIC_WORKSPACE_MARKER = ".safecar-synthetic-workspace.json"
LOCAL_TOKEN_ENV_VAR = "SAFECAR_LOCAL_WORKBENCH_TOKEN"
LOCAL_TOKEN_MIN_LEN = 32
LOCAL_TOKEN_MAX_LEN = 256
LOCAL_TOKEN_RE = re.compile(rf"^[A-Za-z0-9_-]{{{LOCAL_TOKEN_MIN_LEN},{LOCAL_TOKEN_MAX_LEN}}}$")
LOOPBACK_ORIGIN_RE = re.compile(r"^http://(127\.0\.0\.1|localhost|\[::1\])(?::([1-9]\d{0,4}))?$")


def format_url_host(host: str) -> str:
    """Wrap IPv6 host literals in brackets for URLs/Origins."""
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def format_http_origin(host: str, port: int) -> str:
    """Format a canonical HTTP Origin/base URL, omitting default port 80 per RFC 6454 / browser behavior."""
    if not isinstance(port, int) or isinstance(port, bool) or port < 1 or port > 65535:
        raise ValueError(f"Invalid HTTP port: {port!r}")
    url_host = format_url_host(host)
    if port == 80:
        return f"http://{url_host}"
    return f"http://{url_host}:{port}"


def validate_loopback_origin(raw: str) -> str:
    """Validate and canonicalize a loopback HTTP Origin (omitting default port :80)."""
    if not isinstance(raw, str):
        raise ValueError("Allowed origin must be a string")
    cleaned = raw.strip()
    match = LOOPBACK_ORIGIN_RE.fullmatch(cleaned)
    if not match:
        raise ValueError(f"Disallowed loopback origin (expected http://<loopback>[:<port>]): {raw!r}")
    host_token = match.group(1)
    port_str = match.group(2)
    port = 80 if port_str is None else int(port_str)
    if port < 1 or port > 65535:
        raise ValueError(f"Invalid port in loopback origin: {raw!r}")
    if port == 80:
        return f"http://{host_token}"
    return f"http://{host_token}:{port}"


def validate_local_auth_token(token: object) -> str:
    """Validate an in-memory one-time local authentication token without ever echoing its value."""
    if not isinstance(token, str):
        raise ValueError("local_auth_token must be a URL-safe ASCII string")
    cleaned = token.strip()
    if not LOCAL_TOKEN_RE.fullmatch(cleaned):
        raise ValueError(
            f"local_auth_token must be {LOCAL_TOKEN_MIN_LEN}..{LOCAL_TOKEN_MAX_LEN} URL-safe ASCII characters"
        )
    return cleaned

DEFAULT_ALLOWED_REFERENCE_DOMAINS: tuple[str, ...] = (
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
)


def check_no_links_in_path(path: Path, *, allow_missing_leaf: bool = True) -> None:
    """Reject any symlink or Windows reparse point/junction along raw path and all existing ancestors.
    Inspects via lstat() BEFORE any path resolution so symlinks and broken junctions are always caught."""
    # Reject UNC and device paths before any filesystem lookup, including on
    # hosts running the cross-platform launcher checks.
    if re.match(r"[\\/]{2}", str(path)):
        raise WorkbenchError(400, "UNSAFE_PATH", "A local filesystem path is required")
    if os.name == "nt" and path.drive and not path.is_absolute():
        raise WorkbenchError(400, "UNSAFE_PATH", "Drive-relative paths are not supported")
    if ".." in path.parts:
        raise WorkbenchError(400, "UNSAFE_PATH", "Parent traversal rejected")
    # Path.absolute() prepends CWD without resolving symlinks or junctions.
    try:
        abs_path = path.absolute()
    except (OSError, ValueError):
        raise WorkbenchError(400, "UNSAFE_PATH", "Unable to determine local path") from None
    if os.name == "nt" and (not re.fullmatch(r"[a-zA-Z]:", abs_path.drive) or any(
        re.search(r'[:<>|?*"\x00-\x1f]|[. ]$', part)
        or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", part.partition(".")[0].rstrip().upper())
        for part in abs_path.parts[1:]
    )):
        raise WorkbenchError(400, "UNSAFE_PATH", "An ordinary local filesystem path is required")
    chain = [*reversed(abs_path.parents), abs_path]
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    for idx, node in enumerate(chain):
        is_leaf = idx == len(chain) - 1
        try:
            st = node.lstat()
        except FileNotFoundError:
            if allow_missing_leaf:
                continue
            raise WorkbenchError(400, "UNSAFE_PATH", "Required path missing") from None
        except (OSError, ValueError):
            raise WorkbenchError(400, "UNSAFE_PATH", "Unable to inspect path safely") from None
        if stat.S_ISLNK(st.st_mode) or (reparse_flag and (getattr(st, "st_file_attributes", 0) & reparse_flag)):
            raise WorkbenchError(400, "UNSAFE_PATH", "Symlink/reparse point rejected")
        if not stat.S_ISDIR(st.st_mode) and not (is_leaf and stat.S_ISREG(st.st_mode) and st.st_nlink == 1):
            raise WorkbenchError(400, "UNSAFE_PATH", "Expected a directory or an independent regular file")


def validate_outside_repo_no_links(path: Path, repo_root: Path, *, label: str) -> Path:
    """Ensure raw path AND raw repo_root (plus all existing ancestors) contain no symlinks/reparse points,
    then resolve both and reject overlap in either direction."""
    check_no_links_in_path(repo_root, allow_missing_leaf=False)
    check_no_links_in_path(path, allow_missing_leaf=True)
    try:
        repo_resolved = repo_root.resolve(strict=True)
        target_resolved = path.resolve()
    except (OSError, RuntimeError, ValueError):
        raise WorkbenchError(400, "UNSAFE_PATH", f"Unable to resolve {label} safely") from None
    if target_resolved.is_relative_to(repo_resolved) or repo_resolved.is_relative_to(target_resolved):
        raise WorkbenchError(400, "UNSAFE_PATH", f"{label} must be outside repo_root and cannot contain it")
    # A linked worktree uses a .git file, an ordinary checkout a directory.
    # Do not put private working copies in either, even when it is a different repo.
    for parent in (*reversed(target_resolved.parents), target_resolved):
        if parent == target_resolved and parent.is_file():
            continue
        try:
            (parent / ".git").lstat()
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            raise WorkbenchError(400, "UNSAFE_PATH", f"Unable to check {label} safely") from None
        raise WorkbenchError(400, "UNSAFE_PATH", f"{label} must be outside Git worktrees")
    return target_resolved


def _require_empty_storage(paths: tuple[Path, ...]) -> None:
    """Only allow empty directories, including the path to a nested storage override."""
    roots = {path.absolute() for path in paths}
    directories = roots.copy()
    for path in roots:
        for parent in path.parents:
            if not any(parent.is_relative_to(root) for root in roots):
                break
            directories.add(parent)

    for path in directories:
        check_no_links_in_path(path, allow_missing_leaf=True)
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise WorkbenchError(400, "UNSAFE_PATH", "无法核对暂存或导出路径。") from None
        if not stat.S_ISDIR(info.st_mode):
            raise WorkbenchError(400, "UNSAFE_PATH", "暂存和导出路径必须是目录。")
        # A single unrecognized entry is enough. Never open it or expose its name.
        try:
            with os.scandir(path) as entries:
                if any(path / entry.name not in directories for entry in entries):
                    raise WorkbenchError(
                        409, "RUNTIME_DB_MISSING",
                        "缺少主库，暂存或导出目录仍有内容。请保留原目录，核对完整备份和原提交。",
                    )
        except OSError:
            raise WorkbenchError(400, "UNSAFE_PATH", "无法核对暂存或导出目录，请检查路径和读取权限。") from None


def inspect_runtime_database(
    db_path: Path, *, extra_storage: tuple[Path, ...] = (),
) -> dict[str, tuple[int, int, int, int]]:
    """Inspect the SQLite file set without asking SQLite to open or recover it."""
    files = {}
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = db_path.with_name(db_path.name + suffix)
        check_no_links_in_path(path, allow_missing_leaf=True)
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode):
            raise WorkbenchError(400, "UNSAFE_PATH", "运行库和日志必须为独立的普通文件")
        files[suffix] = (info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino)
    if "" not in files:
        # Do not create a blank database in a partially restored workspace.
        for name in ("audit_anchor.json", "release_ledger.json"):
            try:
                (db_path.parent / name).lstat()
            except FileNotFoundError:
                continue
            raise WorkbenchError(409, "RUNTIME_DB_MISSING", "缺少主库，仍有审计或导出记录。请保留完整运行目录核对。")
        if files:
            raise WorkbenchError(409, "RUNTIME_DB_MISSING", "缺少主库，仍有数据库旁文件。请保留完整运行目录核对。")
        # Overrides must not hide a partially restored default directory.
        _require_empty_storage((db_path.parent / "staging", db_path.parent / "exports", *extra_storage))
    return files


def _unique_marker_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate workspace marker field")
    return fields


def validate_synthetic_workspace_marker(repo_root: Path, base_commit: str) -> dict[str, object]:
    """P1-R2-04: Require an explicit, unlinked synthetic workspace marker declaring syntheticOnly=true,
    matching workspace identity and trusted baseCommit before allowing synthetic_demo_mode."""
    check_no_links_in_path(repo_root, allow_missing_leaf=False)
    marker_path = repo_root / SYNTHETIC_WORKSPACE_MARKER
    try:
        check_no_links_in_path(marker_path, allow_missing_leaf=False)
    except WorkbenchError as exc:
        raise WorkbenchError(
            403,
            "SYNTHETIC_WORKSPACE_REQUIRED",
            f"synthetic_demo_mode requires a valid non-symlink {SYNTHETIC_WORKSPACE_MARKER} in the synthetic repo ({exc.message})",
        ) from None
    st = marker_path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise WorkbenchError(
            403,
            "SYNTHETIC_WORKSPACE_REQUIRED",
            f"{SYNTHETIC_WORKSPACE_MARKER} must be a regular file",
        )
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"), object_pairs_hook=_unique_marker_fields)
        json.dumps(marker, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (OSError, ValueError, RecursionError, OverflowError):
        raise WorkbenchError(
            403,
            "SYNTHETIC_WORKSPACE_REQUIRED",
            f"{SYNTHETIC_WORKSPACE_MARKER} contains invalid JSON",
        ) from None
    if not isinstance(marker, dict):
        raise WorkbenchError(403, "SYNTHETIC_WORKSPACE_REQUIRED", f"{SYNTHETIC_WORKSPACE_MARKER} must be a JSON object")
    if type(marker.get("schemaVersion")) is not int or marker["schemaVersion"] != 1:
        raise WorkbenchError(403, "SYNTHETIC_WORKSPACE_REQUIRED", "Unsupported synthetic workspace marker schemaVersion")
    if marker.get("syntheticOnly") is not True:
        raise WorkbenchError(
            403,
            "SYNTHETIC_WORKSPACE_REQUIRED",
            "synthetic_demo_mode refused: workspace marker does not explicitly declare syntheticOnly=true",
        )
    workspace_id = marker.get("workspaceId")
    if not isinstance(workspace_id, str) or not workspace_id.strip():
        raise WorkbenchError(403, "SYNTHETIC_WORKSPACE_REQUIRED", "Synthetic workspace marker missing non-empty workspaceId")
    workspace_name = marker.get("workspaceName")
    resolved_name = repo_root.resolve().name
    if not isinstance(workspace_name, str) or workspace_name != resolved_name:
        raise WorkbenchError(
            403,
            "SYNTHETIC_WORKSPACE_REQUIRED",
            f"Synthetic workspace marker identity mismatch: expected workspaceName '{resolved_name}', got {workspace_name!r}",
        )
    marker_base = marker.get("baseCommit")
    if not isinstance(marker_base, str) or marker_base != base_commit:
        raise WorkbenchError(
            403,
            "SYNTHETIC_WORKSPACE_REQUIRED",
            "Synthetic workspace marker baseCommit does not match configured base_commit",
        )
    digest = marker.get("catalogCanonicalSha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise WorkbenchError(403, "SYNTHETIC_WORKSPACE_REQUIRED", "Invalid synthetic catalogCanonicalSha256")
    return marker


@dataclass(frozen=True)
class WorkbenchConfig:
    repo_root: Path
    runtime_dir: Path
    base_commit: str
    default_enabled: bool = False
    production_cookies: bool = False
    bind_host: str = "127.0.0.1"
    synthetic_demo_mode: bool = False
    local_token_mode: bool = False
    local_auth_token: str | None = field(default=None, repr=False)
    staging_dir_override: Path | None = None
    export_dir_override: Path | None = None
    secret_key_path_override: Path | None = None
    allowed_origins: tuple[str, ...] = (
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8787",
        "http://localhost:8787",
    )
    extra_allowed_reference_domains: tuple[str, ...] = ()
    session_ttl_seconds: int = 8 * 3600
    max_upload_bytes: int = 5 * 1024 * 1024
    max_upload_pixels: int = 16_000_000
    max_upload_dim: int = 4096
    max_decode_seconds: float = 5.0
    max_concurrent_image_decodes: int = 2
    max_waiting_image_decodes: int = 4
    max_evidence_per_submission: int = 10
    max_request_body_bytes: int = 8 * 1024 * 1024
    # Cross-submission anti-split caps (strictly below catalog_guard thresholds).
    max_cumulative_exported_cars: int = 8
    max_cumulative_safety_cars: int = 8
    max_cumulative_cleared_per_field: int = 4
    # Optional explicit stable HMAC secret; if None, persisted securely at secret_key_path on first empty-DB init.
    hmac_secret: bytes | None = None

    def __post_init__(self) -> None:
        check_no_links_in_path(self.repo_root, allow_missing_leaf=False)
        validate_outside_repo_no_links(self.runtime_dir, self.repo_root, label="runtime_dir")
        if self.staging_dir_override is not None:
            validate_outside_repo_no_links(self.staging_dir_override, self.repo_root, label="staging_dir")
        if self.export_dir_override is not None:
            validate_outside_repo_no_links(self.export_dir_override, self.repo_root, label="export_dir")
        if self.secret_key_path_override is not None:
            validate_outside_repo_no_links(self.secret_key_path_override, self.repo_root, label="secret_key_path")
        validate_outside_repo_no_links(self.staging_dir, self.repo_root, label="staging_dir")
        validate_outside_repo_no_links(self.export_dir, self.repo_root, label="export_dir")
        validate_outside_repo_no_links(self.secret_key_path, self.repo_root, label="secret_key_path")
        validate_outside_repo_no_links(self.trusted_rules_cache_dir, self.repo_root, label="trusted_rules_cache_dir")
        if len(self.base_commit) != 40 or any(c not in "0123456789abcdef" for c in self.base_commit):
            raise ValueError("base_commit must be a 40-char lowercase hex SHA")
        if self.hmac_secret is not None and len(self.hmac_secret) < 16:
            raise ValueError("hmac_secret must be at least 16 bytes")
        if self.synthetic_demo_mode:
            validate_synthetic_workspace_marker(self.repo_root, self.base_commit)
        if self.local_token_mode:
            if self.bind_host not in LOOPBACK_HOSTS:
                raise ValueError("local_token_mode requires a loopback bind_host (127.0.0.1, localhost, or ::1)")
            if self.production_cookies:
                raise ValueError("local_token_mode cannot be enabled with production_cookies=True")
            if self.synthetic_demo_mode:
                raise ValueError("local_token_mode cannot be combined with synthetic_demo_mode")
            if self.local_auth_token is None:
                raise ValueError("local_token_mode requires a valid local_auth_token")
            cleaned_token = validate_local_auth_token(self.local_auth_token)
            if cleaned_token != self.local_auth_token:
                object.__setattr__(self, "local_auth_token", cleaned_token)
        elif self.local_auth_token is not None:
            raise ValueError("local_auth_token must not be provided when local_token_mode is False")

    @property
    def db_path(self) -> Path:
        return self.runtime_dir / "workbench.sqlite3"

    @property
    def staging_dir(self) -> Path:
        return self.staging_dir_override if self.staging_dir_override is not None else (self.runtime_dir / "staging")

    @property
    def export_dir(self) -> Path:
        return self.export_dir_override if self.export_dir_override is not None else (self.runtime_dir / "exports")

    @property
    def anchor_path(self) -> Path:
        return self.runtime_dir / "audit_anchor.json"

    @property
    def anchor_lock_path(self) -> Path:
        return self.runtime_dir / "audit_anchor.lock"

    @property
    def ledger_path(self) -> Path:
        return self.runtime_dir / "release_ledger.json"

    @property
    def ledger_lock_path(self) -> Path:
        return self.runtime_dir / "release_ledger.lock"

    @property
    def secret_key_path(self) -> Path:
        return (
            self.secret_key_path_override
            if self.secret_key_path_override is not None
            else (self.runtime_dir / ".workbench_hmac.key")
        )

    @property
    def trusted_rules_cache_dir(self) -> Path:
        return self.runtime_dir / "trusted_rules"

    @property
    def allowed_reference_domains(self) -> tuple[str, ...]:
        return DEFAULT_ALLOWED_REFERENCE_DOMAINS + self.extra_allowed_reference_domains

    @property
    def session_cookie_name(self) -> str:
        return "__Host-safecar_wb_sid" if self.production_cookies else "safecar_wb_sid"

    @property
    def demo_auth_allowed(self) -> bool:
        return self.synthetic_demo_mode and self.bind_host in LOOPBACK_HOSTS

    @property
    def local_token_auth_allowed(self) -> bool:
        return (
            self.local_token_mode
            and not self.production_cookies
            and not self.synthetic_demo_mode
            and self.bind_host in LOOPBACK_HOSTS
            and bool(self.local_auth_token)
        )
