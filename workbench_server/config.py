"""Configuration and security boundaries for the local workbench service."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import stat

from .errors import WorkbenchError

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
SYNTHETIC_WORKSPACE_MARKER = ".safecar-synthetic-workspace.json"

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
    if ".." in path.parts:
        raise WorkbenchError(400, "UNSAFE_PATH", f"Parent traversal rejected: {path}")
    # Path.absolute() prepends CWD without resolving symlinks or junctions.
    abs_path = path.absolute()
    chain = [*reversed(abs_path.parents), abs_path]
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    for idx, node in enumerate(chain):
        is_leaf = idx == len(chain) - 1
        try:
            st = node.lstat()
        except FileNotFoundError:
            if allow_missing_leaf:
                continue
            raise WorkbenchError(400, "UNSAFE_PATH", f"Required path missing: {node}") from None
        except OSError as exc:
            raise WorkbenchError(400, "UNSAFE_PATH", f"Unable to inspect path safely: {node}") from exc
        if stat.S_ISLNK(st.st_mode) or (reparse_flag and (getattr(st, "st_file_attributes", 0) & reparse_flag)):
            raise WorkbenchError(400, "UNSAFE_PATH", f"Symlink/reparse point rejected: {node}")
        if not is_leaf and not stat.S_ISDIR(st.st_mode):
            raise WorkbenchError(400, "UNSAFE_PATH", f"Non-directory path component rejected: {node}")


def validate_outside_repo_no_links(path: Path, repo_root: Path, *, label: str) -> Path:
    """Ensure raw path AND raw repo_root (plus all existing ancestors) contain no symlinks/reparse points,
    then resolve both and assert target lies strictly outside repo_root."""
    check_no_links_in_path(repo_root, allow_missing_leaf=False)
    check_no_links_in_path(path, allow_missing_leaf=True)
    repo_resolved = repo_root.resolve()
    target_resolved = path.resolve()
    if target_resolved == repo_resolved or target_resolved.is_relative_to(repo_resolved):
        raise WorkbenchError(400, "UNSAFE_PATH", f"{label} must be strictly outside repo_root")
    return target_resolved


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
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except Exception:
        raise WorkbenchError(
            403,
            "SYNTHETIC_WORKSPACE_REQUIRED",
            f"{SYNTHETIC_WORKSPACE_MARKER} contains invalid JSON",
        ) from None
    if not isinstance(marker, dict):
        raise WorkbenchError(403, "SYNTHETIC_WORKSPACE_REQUIRED", f"{SYNTHETIC_WORKSPACE_MARKER} must be a JSON object")
    if marker.get("schemaVersion") != 1:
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
