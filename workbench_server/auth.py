"""Pluggable session authentication, loopback demo restriction, CSRF/Origin enforcement, RBAC, and anti-self-review."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hmac
import secrets
from typing import Any

from .config import WorkbenchConfig
from .db import read_conn, write_tx
from .errors import WorkbenchError


@dataclass(frozen=True)
class AuthenticatedSession:
    session_id: str
    user_id: str
    display_name: str
    role: str
    auth_provider: str
    external_subject: str
    csrf_token: str
    expires_at: str


class AuthManager:
    def __init__(self, config: WorkbenchConfig) -> None:
        self.config = config

    def list_local_accounts(self) -> list[dict[str, str]]:
        if not self.config.demo_auth_allowed:
            return []
        with read_conn(self.config.db_path) as conn:
            rows = conn.execute(
                """
                SELECT user_id, display_name, role, auth_provider
                FROM users
                WHERE active = 1 AND auth_provider = 'demo_local'
                ORDER BY role DESC, user_id ASC
                """
            ).fetchall()
        return [
            {
                "userId": str(r["user_id"]),
                "displayName": str(r["display_name"]),
                "role": str(r["role"]),
                "authProvider": str(r["auth_provider"]),
            }
            for r in rows
        ]

    def login_local(self, user_id: str, *, previous_session_id: str | None = None) -> AuthenticatedSession:
        """Authenticate a local demo_local account (STRICTLY restricted to loopback + synthetic_demo_mode).
        ALWAYS rotates session ID and immediately revokes any previous session."""
        if not self.config.demo_auth_allowed:
            raise WorkbenchError(
                403,
                "DEMO_AUTH_DISABLED",
                "Local demo_local login is strictly disabled outside loopback synthetic_demo_mode",
            )
        if not isinstance(user_id, str) or not user_id.strip():
            raise WorkbenchError(400, "VALIDATION_ERROR", "userId is required")
        return self._create_session_for_user(
            user_id.strip(),
            expected_provider="demo_local",
            previous_session_id=previous_session_id,
        )

    def create_external_session(
        self,
        user_id: str,
        *,
        previous_session_id: str | None = None,
    ) -> AuthenticatedSession:
        """Create a rotated session for a non-demo externally authenticated user (for future OAuth/OIDC & tests)."""
        return self._create_session_for_user(
            user_id.strip(),
            expected_provider=None,
            previous_session_id=previous_session_id,
        )

    def _create_session_for_user(
        self,
        user_id: str,
        *,
        expected_provider: str | None,
        previous_session_id: str | None,
    ) -> AuthenticatedSession:
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=self.config.session_ttl_seconds)
        now_str = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        exp_str = expires.strftime("%Y-%m-%dT%H:%M:%SZ")

        with write_tx(self.config.db_path) as conn:
            user = conn.execute(
                "SELECT user_id, display_name, role, auth_provider, external_subject, active FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if user is None or int(user["active"]) != 1:
                raise WorkbenchError(401, "INVALID_ACCOUNT", "Unknown or inactive account")
            if expected_provider is not None and str(user["auth_provider"]) != expected_provider:
                raise WorkbenchError(403, "INVALID_AUTH_PROVIDER", "Account cannot log in through demo_local endpoint")
            if previous_session_id:
                conn.execute("UPDATE sessions SET revoked = 1 WHERE session_id = ?", (previous_session_id,))
            new_sid = secrets.token_urlsafe(32)
            new_csrf = secrets.token_urlsafe(32)
            conn.execute(
                """
                INSERT INTO sessions (session_id, user_id, csrf_token, created_at, expires_at, revoked)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (new_sid, str(user["user_id"]), new_csrf, now_str, exp_str),
            )
            return AuthenticatedSession(
                session_id=new_sid,
                user_id=str(user["user_id"]),
                display_name=str(user["display_name"]),
                role=str(user["role"]),
                auth_provider=str(user["auth_provider"]),
                external_subject=str(user["external_subject"]),
                csrf_token=new_csrf,
                expires_at=exp_str,
            )

    def revoke_session(self, session_id: str) -> None:
        if not session_id:
            return
        with write_tx(self.config.db_path) as conn:
            conn.execute("UPDATE sessions SET revoked = 1 WHERE session_id = ?", (session_id,))

    def get_session(self, session_id: str | None) -> AuthenticatedSession | None:
        if not session_id:
            return None
        with read_conn(self.config.db_path) as conn:
            row = conn.execute(
                """
                SELECT s.session_id, s.csrf_token, s.expires_at, s.revoked,
                       u.user_id, u.display_name, u.role, u.auth_provider, u.external_subject, u.active
                FROM sessions s
                JOIN users u ON u.user_id = s.user_id
                WHERE s.session_id = ?
                """,
                (session_id,),
            ).fetchone()
        if row is None or int(row["revoked"]) != 0 or int(row["active"]) != 1:
            return None
        if str(row["auth_provider"]) == "demo_local" and not self.config.demo_auth_allowed:
            return None
        expires = datetime.strptime(str(row["expires_at"]), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) >= expires:
            self.revoke_session(session_id)
            return None
        return AuthenticatedSession(
            session_id=str(row["session_id"]),
            user_id=str(row["user_id"]),
            display_name=str(row["display_name"]),
            role=str(row["role"]),
            auth_provider=str(row["auth_provider"]),
            external_subject=str(row["external_subject"]),
            csrf_token=str(row["csrf_token"]),
            expires_at=str(row["expires_at"]),
        )

    def require_session(self, session_id: str | None) -> AuthenticatedSession:
        sess = self.get_session(session_id)
        if sess is None:
            raise WorkbenchError(401, "UNAUTHENTICATED", "Authentication required")
        return sess

    def verify_origin(self, origin: str | None) -> None:
        if not origin or origin.strip() not in self.config.allowed_origins:
            raise WorkbenchError(403, "ORIGIN_INVALID", "Missing or disallowed Origin header")

    def verify_csrf(self, session: AuthenticatedSession, csrf_header: str | None) -> None:
        if not csrf_header or not hmac.compare_digest(csrf_header.strip(), session.csrf_token):
            raise WorkbenchError(403, "CSRF_INVALID", "Missing or invalid X-CSRF-Token")

    def build_set_cookie_header(self, session_id: str, *, clear: bool = False) -> str:
        name = self.config.session_cookie_name
        attrs = [f"{name}={'deleted' if clear else session_id}", "Path=/", "HttpOnly", "SameSite=Strict"]
        if clear:
            attrs.append("Max-Age=0")
        else:
            attrs.append(f"Max-Age={self.config.session_ttl_seconds}")
        if self.config.production_cookies:
            attrs.append("Secure")
        return "; ".join(attrs)


def require_admin(session: AuthenticatedSession) -> None:
    if session.role != "admin":
        raise WorkbenchError(403, "FORBIDDEN", "Administrator reviewer role required")


def enforce_no_self_review(
    reviewer: AuthenticatedSession,
    author_id: str,
    participant_user_ids: list[str] | set[str],
) -> None:
    """Strict two-person review: forbid author AND any editing participant from reviewing."""
    require_admin(reviewer)
    forbidden = set(participant_user_ids) | {author_id}
    if reviewer.user_id in forbidden:
        raise WorkbenchError(
            403,
            "SELF_REVIEW_FORBIDDEN",
            "Authors and any editing participants are strictly forbidden from reviewing their own submission",
            {"reviewerId": reviewer.user_id},
        )


def enforce_export_identity_policy(
    config: WorkbenchConfig,
    *,
    exporter: AuthenticatedSession,
    approver_provider: str,
) -> bool:
    """P1-3: Forbid demo_local identities from exporting real candidate bundles outside synthetic_demo_mode.
    Returns synthetic_demo_only flag."""
    uses_demo_identity = exporter.auth_provider == "demo_local" or approver_provider == "demo_local"
    if uses_demo_identity and not config.demo_auth_allowed:
        raise WorkbenchError(
            403,
            "DEMO_IDENTITY_EXPORT_FORBIDDEN",
            "demo_local accounts are strictly forbidden from exporting real candidate packages outside loopback synthetic_demo_mode",
        )
    return uses_demo_identity


def session_public_dict(session: AuthenticatedSession) -> dict[str, Any]:
    return {
        "authenticated": True,
        "user": {
            "userId": session.user_id,
            "displayName": session.display_name,
            "role": session.role,
            "authProvider": session.auth_provider,
            "externalSubject": session.external_subject,
        },
        "csrfToken": session.csrf_token,
        "expiresAt": session.expires_at,
    }
