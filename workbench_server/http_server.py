"""Standard-library ThreadingHTTPServer exposing /api/workbench/* endpoints (zero third-party deps)."""
from __future__ import annotations

import argparse
import base64
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .ai_candidates import MAX_BUNDLE_BYTES
from .auth import session_public_dict
from .config import (
    LOCAL_TOKEN_ENV_VAR,
    LOOPBACK_HOSTS,
    WorkbenchConfig,
    check_no_links_in_path,
    format_http_origin,
    validate_local_auth_token,
    validate_loopback_origin,
)
from .errors import WorkbenchError
from .team_transfer import preview as preview_team_review
from .service import WorkbenchService

SUBMISSION_ID_RE = re.compile(r"^sub_[0-9a-f]{16}$")
ASSET_ID_RE = re.compile(r"^ev_[0-9a-f]{20}$")
AI_ITEM_PK_RE = re.compile(r"^aii_[0-9a-f]{20}$")
READ_CHUNK_BYTES = 64 * 1024
MAX_DISCARD_BYTES = 8 * 1024 * 1024 + READ_CHUNK_BYTES
DISCARD_SECONDS = 0.5
MAX_INT_QUERY_DIGITS = 10


def _parse_int_query_param(
    query: dict[str, list[str]],
    name: str,
    default: int,
    *,
    min_value: int,
    max_value: int,
) -> int:
    """R2-11: Strict integer pagination parameter parsing returning 400 VALIDATION_ERROR on invalid,
    empty, out-of-range, or overlong (>10 digits) values without ever raising 500."""
    vals = query.get(name)
    if vals is None or len(vals) == 0:
        return default
    raw = vals[0].strip()
    if not raw or not re.fullmatch(rf"-?\d{{1,{MAX_INT_QUERY_DIGITS}}}", raw):
        raise WorkbenchError(
            400,
            "VALIDATION_ERROR",
            f"Query parameter '{name}' must be an integer between {min_value} and {max_value}",
        )
    try:
        parsed = int(raw)
    except (ValueError, OverflowError):
        raise WorkbenchError(400, "VALIDATION_ERROR", f"Query parameter '{name}' must be a valid integer") from None
    if parsed < min_value or parsed > max_value:
        raise WorkbenchError(
            400,
            "VALIDATION_ERROR",
            f"Query parameter '{name}' must be between {min_value} and {max_value}",
        )
    return parsed


def create_workbench_server(
    service: WorkbenchService,
    host: str = "127.0.0.1",
    port: int = 0,
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer bound to host:port serving WorkbenchService."""

    class WorkbenchHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 15.0
        _unread_body = 0

        def setup(self) -> None:
            super().setup()
            try:
                self.connection.settimeout(self.timeout)
            except OSError:
                pass

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def handle_one_request(self) -> None:
            # A browser can drop a speculative connection or a keep-alive between requests.
            self.raw_requestline = b""
            try:
                super().handle_one_request()
            except (ConnectionResetError, ConnectionAbortedError):
                if self.raw_requestline:
                    raise
                self.close_connection = True

        def parse_request(self) -> bool:
            if not super().parse_request():
                return False
            lengths = self.headers.get_all("Content-Length", [])
            raw = lengths[0].strip() if lengths else "0"
            self._unread_body = 0
            if ("Transfer-Encoding" in self.headers or len(lengths) > 1
                    or not re.fullmatch(r"[0-9]{1,10}", raw)):
                self.close_connection = True
                self._send_json(400, WorkbenchError(400, "INVALID_JSON", "Invalid request length").to_dict())
                return False
            self._unread_body = int(raw)
            return True

        def _extract_session_id(self) -> str | None:
            raw_cookie = self.headers.get("Cookie")
            if not raw_cookie:
                return None
            cookie: SimpleCookie = SimpleCookie()
            try:
                cookie.load(raw_cookie)
            except Exception:
                return None
            morsel = cookie.get(service.config.session_cookie_name)
            return morsel.value if morsel is not None else None

        def _finish_response(self, body: bytes = b"") -> None:
            try:
                if self._unread_body or self.close_connection:
                    self.close_connection = True
                    self.send_header("Connection", "close")
                self.end_headers()
                if body:
                    self.wfile.write(body)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                # A tab may close while a response is being written. Do not send a second 500.
                self.close_connection = True
                return
            if self._unread_body:
                self._discard_after_response()

        def _discard_after_response(self) -> None:
            # Closing the socket with a body still arriving can reset the peer
            # before it sees the 413. Send the response first, never parse the
            # tail as a keep-alive request, and bound both time and bytes.
            remaining = min(self._unread_body, MAX_DISCARD_BYTES)
            deadline = time.monotonic() + DISCARD_SECONDS
            try:
                self.connection.shutdown(socket.SHUT_WR)
                while remaining:
                    timeout = deadline - time.monotonic()
                    if timeout <= 0:
                        break
                    self.connection.settimeout(timeout)
                    chunk = self.rfile.read1(min(remaining, READ_CHUNK_BYTES))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except OSError:
                pass

        def _send_json(
            self,
            status_code: int,
            payload: dict[str, Any],
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            origin = self.headers.get("Origin")
            if origin and origin.strip() in service.config.allowed_origins:
                self.send_header("Access-Control-Allow-Origin", origin.strip())
                self.send_header("Access-Control-Allow-Credentials", "true")
                self.send_header("Vary", "Origin")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self._finish_response(body)

        def _send_bytes(self, status_code: int, data: bytes, content_type: str) -> None:
            self.send_response(status_code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.send_header("X-Frame-Options", "DENY")
            origin = self.headers.get("Origin")
            if origin and origin.strip() in service.config.allowed_origins:
                self.send_header("Access-Control-Allow-Origin", origin.strip())
                self.send_header("Access-Control-Allow-Credentials", "true")
                self.send_header("Vary", "Origin")
            self._finish_response(data)

        def _read_json_body(self) -> dict[str, Any]:
            raw = self._read_raw_body(max_bytes=service.config.max_request_body_bytes)
            if not raw:
                return {}
            try:
                parsed = service.rules._guard.loads_strict(raw)
                # Older pinned guards reject NaN but can still decode an
                # overflowing exponent. Also reject unpaired surrogates.
                json.dumps(parsed, ensure_ascii=False, allow_nan=False).encode("utf-8")
            except (TypeError, ValueError, RecursionError, OverflowError):
                raise WorkbenchError(400, "INVALID_JSON", "Malformed UTF-8 JSON body") from None
            if not isinstance(parsed, dict):
                raise WorkbenchError(400, "INVALID_JSON", "JSON body must be an object")
            return parsed

        def _read_raw_body(self, *, max_bytes: int) -> bytes:
            if self._unread_body > max_bytes:
                raise WorkbenchError(413, "PAYLOAD_TOO_LARGE", "Request payload exceeds limit")
            chunks: list[bytes] = []
            try:
                while self._unread_body:
                    piece = self.rfile.read(min(self._unread_body, READ_CHUNK_BYTES))
                    if not piece:
                        raise WorkbenchError(400, "INVALID_JSON", "Unexpected EOF while reading request body")
                    chunks.append(piece)
                    self._unread_body -= len(piece)
            except socket.timeout:
                raise WorkbenchError(408, "REQUEST_TIMEOUT", "Request body read timed out") from None
            return b"".join(chunks)

        def _require_mutation_guards(self) -> Any:
            service.auth.verify_origin(self.headers.get("Origin"))
            sess = service.auth.require_session(self._extract_session_id())
            service.auth.verify_csrf(sess, self.headers.get("X-CSRF-Token"))
            return sess

        def do_OPTIONS(self) -> None:  # noqa: N802
            origin = self.headers.get("Origin")
            if not origin or origin.strip() not in service.config.allowed_origins:
                self._send_json(403, WorkbenchError(403, "ORIGIN_INVALID", "Disallowed origin").to_dict())
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", origin.strip())
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-CSRF-Token, Idempotency-Key")
            self.send_header("Content-Length", "0")
            self.send_header("Vary", "Origin")
            self._finish_response()

        def do_GET(self) -> None:  # noqa: N802
            self._dispatch("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._dispatch("POST")

        def do_PUT(self) -> None:  # noqa: N802
            self._dispatch("PUT")

        def do_DELETE(self) -> None:  # noqa: N802
            self._dispatch("DELETE")

        def _dispatch(self, method: str) -> None:
            parsed = urlsplit(self.path)
            path = parsed.path
            query = parse_qs(parsed.query, keep_blank_values=True)
            try:
                self._route(method, path, query)
            except WorkbenchError as exc:
                self._send_json(exc.status_code, exc.to_dict())
            except Exception:
                self._send_json(
                    500,
                    WorkbenchError(500, "INTERNAL_ERROR", "Unexpected internal server error").to_dict(),
                )

        def _route(self, method: str, path: str, query: dict[str, list[str]]) -> None:
            if method == "GET" and path == "/api/workbench/health":
                self._send_json(200, service.get_health())
                return

            if method == "GET" and path == "/api/workbench/session":
                self._send_json(200, service.get_session_state(self._extract_session_id()))
                return

            if method == "POST" and path == "/api/workbench/auth/login":
                service.auth.verify_origin(self.headers.get("Origin"))
                body = self._read_json_body()
                prev_sid = self._extract_session_id()
                sess = service.auth.login_local(str(body.get("userId") or ""), previous_session_id=prev_sid)
                cookie_header = service.auth.build_set_cookie_header(sess.session_id)
                payload = session_public_dict(sess)
                payload["accounts"] = service.auth.list_local_accounts()
                payload["localTokenAuthEnabled"] = service.config.local_token_auth_allowed
                payload["localTokenConsumed"] = (
                    service.auth.local_token_consumed if service.config.local_token_auth_allowed else False
                )
                payload["localTokenAccounts"] = service.auth.list_local_token_accounts()
                self._send_json(200, payload, extra_headers={"Set-Cookie": cookie_header})
                return

            if method == "POST" and path == "/api/workbench/auth/local-token-login":
                service.auth.verify_origin(self.headers.get("Origin"))
                body = self._read_json_body()
                prev_sid = self._extract_session_id()
                sess = service.auth.login_local_token(
                    body.get("userId"),
                    body.get("token"),
                    previous_session_id=prev_sid,
                )
                cookie_header = service.auth.build_set_cookie_header(sess.session_id)
                payload = session_public_dict(sess)
                payload["accounts"] = service.auth.list_local_accounts()
                payload["localTokenAuthEnabled"] = service.config.local_token_auth_allowed
                payload["localTokenConsumed"] = service.auth.local_token_consumed
                payload["localTokenAccounts"] = service.auth.list_local_token_accounts()
                self._send_json(200, payload, extra_headers={"Set-Cookie": cookie_header})
                return

            if method == "POST" and path == "/api/workbench/auth/logout":
                sess = self._require_mutation_guards()
                service.auth.revoke_session(sess.session_id)
                cookie_header = service.auth.build_set_cookie_header("", clear=True)
                self._send_json(200, {"authenticated": False}, extra_headers={"Set-Cookie": cookie_header})
                return

            if method == "POST" and path == "/api/workbench/admin/kill-switch":
                sess = self._require_mutation_guards()
                body = self._read_json_body()
                res = service.set_enabled(sess, body.get("enabled"), body.get("reason", ""))
                self._send_json(200, res)
                return

            if method == "GET" and path == "/api/workbench/catalog":
                sess = service.auth.require_session(self._extract_session_id())
                self._send_json(200, service.list_base_catalog(sess))
                return

            if method == "POST" and path == "/api/workbench/team-review":
                self._require_mutation_guards()
                self._send_json(200, preview_team_review(service, self._read_json_body()))
                return

            exchange = re.fullmatch(r"/api/workbench/versions/(preview|package|rebind)", path)
            if method == "POST" and exchange:
                sess = self._require_mutation_guards()
                self._send_json(200, service.version_exchange(
                    sess, exchange[1], self._read_json_body(), self.headers.get("Idempotency-Key")))
                return

            if path == "/api/workbench/versions":
                if method == "GET":
                    sess = service.auth.require_session(self._extract_session_id())
                    self._send_json(200, service.list_version_requests(sess))
                    return
                if method == "POST":
                    sess = self._require_mutation_guards()
                    self._send_json(200, service.change_version(
                        sess, self._read_json_body(), self.headers.get("Idempotency-Key")))
                    return

            if path == "/api/workbench/report-leads":
                if method == "GET":
                    sess = service.auth.require_session(self._extract_session_id())
                    self._send_json(200, service.list_report_leads(sess, query.get("carId", [""])[0]))
                    return
                if method == "POST":
                    sess = self._require_mutation_guards()
                    self._send_json(201, service.save_report_lead(
                        sess, self._read_json_body(), self.headers.get("Idempotency-Key")))
                    return

            receipt = re.fullmatch(r"/api/workbench/report-leads/(lead_[0-9a-f]{24})/receive", path)
            if method == "POST" and receipt:
                sess = self._require_mutation_guards()
                self._send_json(200, service.save_report_lead(
                    sess, self._read_json_body(), self.headers.get("Idempotency-Key"), receive_id=receipt[1]))
                return

            if method == "GET" and path == "/api/workbench/submissions":
                sess = service.auth.require_session(self._extract_session_id())
                status = query.get("status", [None])[0]
                risk = query.get("risk", [None])[0]
                car_id = query.get("carId", [None])[0]
                page = _parse_int_query_param(query, "page", 1, min_value=1, max_value=10000)
                page_size = _parse_int_query_param(query, "pageSize", 20, min_value=1, max_value=100)
                self._send_json(
                    200,
                    service.list_submissions(sess, status=status, risk=risk, car_id=car_id, page=page, page_size=page_size),
                )
                return

            if method == "POST" and path == "/api/workbench/submissions":
                sess = self._require_mutation_guards()
                body = self._read_json_body()
                res = service.create_submission(
                    sess,
                    kind=body.get("kind", ""),
                    target_car_id=body.get("targetCarId", ""),
                    title=body.get("title", ""),
                    summary_note=body.get("summaryNote", ""),
                    car_payload=body.get("carPayload"),
                    submission_mode=body.get("submissionMode", "standard"),
                    collaborator_user_ids=body.get("collaboratorUserIds"),
                    version_id=body.get("versionId"),
                    mapping_revision=body.get("mappingRevision", 0),
                    idempotency_key=self.headers.get("Idempotency-Key"),
                )
                self._send_json(201, res)
                return

            if method == "GET" and path == "/api/workbench/audit":
                sess = service.auth.require_session(self._extract_session_id())
                limit = _parse_int_query_param(query, "limit", 200, min_value=1, max_value=500)
                offset = _parse_int_query_param(query, "offset", 0, min_value=0, max_value=100000)
                self._send_json(200, service.get_audit_history(sess, limit=limit, offset=offset))
                return

            if method == "GET" and path.startswith("/api/workbench/evidence/"):
                asset_id = path[len("/api/workbench/evidence/"):]
                if not ASSET_ID_RE.fullmatch(asset_id):
                    raise WorkbenchError(404, "NOT_FOUND", "Invalid evidence asset ID")
                sess = service.auth.require_session(self._extract_session_id())
                data, ctype = service.get_evidence_preview_bytes(sess, asset_id)
                self._send_bytes(200, data, ctype)
                return

            prefix = "/api/workbench/submissions/"
            if path.startswith(prefix):
                rest = path[len(prefix):]
                parts = rest.split("/")
                sub_id = parts[0]
                if not SUBMISSION_ID_RE.fullmatch(sub_id):
                    raise WorkbenchError(404, "NOT_FOUND", "Invalid submission ID")

                if len(parts) == 1 and method == "GET":
                    sess = service.auth.require_session(self._extract_session_id())
                    self._send_json(200, service.get_submission(sess, sub_id))
                    return

                if len(parts) == 1 and method == "PUT":
                    sess = self._require_mutation_guards()
                    body = self._read_json_body()
                    res = service.update_draft(
                        sess,
                        submission_id=sub_id,
                        expected_version=body.get("expectedVersion"),
                        title=body.get("title"),
                        summary_note=body.get("summaryNote"),
                        car_payload=body.get("carPayload"),
                        add_collaborator_id=body.get("addCollaboratorId"),
                        idempotency_key=self.headers.get("Idempotency-Key"),
                    )
                    self._send_json(200, res)
                    return

                if len(parts) == 2 and parts[1] == "evidence" and method == "POST":
                    sess = self._require_mutation_guards()
                    body = self._read_json_body()
                    b64 = body.get("imageBase64")
                    if not isinstance(b64, str) or not b64:
                        raise WorkbenchError(400, "INVALID_IMAGE", "imageBase64 is required")
                    try:
                        raw_img = base64.b64decode(b64.encode("ascii"), validate=True)
                    except Exception:
                        raise WorkbenchError(400, "INVALID_IMAGE", "Invalid base64 image payload") from None
                    res = service.upload_evidence(
                        sess,
                        submission_id=sub_id,
                        raw_bytes=raw_img,
                        caption=body.get("caption", ""),
                        category=body.get("category", "other"),
                        expected_version=body.get("expectedVersion"),
                        source_note=body.get("sourceNote", ""),
                        bound_field_path=body.get("boundFieldPath"),
                        filename_hint=body.get("filenameHint"),
                        auto_attach=body.get("autoAttach", True),
                        idempotency_key=self.headers.get("Idempotency-Key"),
                    )
                    self._send_json(201, res)
                    return

                if len(parts) == 3 and parts[1] == "evidence" and method == "DELETE":
                    asset_id = parts[2]
                    if not ASSET_ID_RE.fullmatch(asset_id):
                        raise WorkbenchError(404, "NOT_FOUND", "Invalid evidence asset ID")
                    sess = self._require_mutation_guards()
                    body = self._read_json_body()
                    exp_ver = body.get("expectedVersion")
                    if exp_ver is None and "expectedVersion" in query:
                        exp_ver = _parse_int_query_param(query, "expectedVersion", 0, min_value=1, max_value=1000000)
                    res = service.delete_evidence(
                        sess,
                        submission_id=sub_id,
                        asset_id=asset_id,
                        expected_version=exp_ver,
                        idempotency_key=self.headers.get("Idempotency-Key"),
                    )
                    self._send_json(200, res)
                    return

                if len(parts) == 2 and parts[1] in ("open-review", "withdraw", "release-review") and method == "POST":
                    sess = self._require_mutation_guards()
                    self._send_json(200, service.transition_review(
                        sess, sub_id, parts[1], self._read_json_body(), self.headers.get("Idempotency-Key")))
                    return

                if len(parts) == 2 and parts[1] == "submit" and method == "POST":
                    sess = self._require_mutation_guards()
                    body = self._read_json_body()
                    res = service.submit_submission(
                        sess,
                        submission_id=sub_id,
                        expected_version=body.get("expectedVersion"),
                        idempotency_key=self.headers.get("Idempotency-Key"),
                    )
                    self._send_json(200, res)
                    return

                if len(parts) == 2 and parts[1] == "review" and method == "POST":
                    sess = self._require_mutation_guards()
                    body = self._read_json_body()
                    res = service.review_submission(
                        sess,
                        submission_id=sub_id,
                        action=body.get("action", ""),
                        reason=body.get("reason", ""),
                        expected_version=body.get("expectedVersion"),
                        expected_candidate_sha256=body.get("expectedCandidateSha256"),
                        idempotency_key=self.headers.get("Idempotency-Key"),
                    )
                    self._send_json(200, res)
                    return

                if len(parts) == 2 and parts[1] == "export" and method == "POST":
                    sess = self._require_mutation_guards()
                    body = self._read_json_body()
                    res = service.export_submission(
                        sess,
                        submission_id=sub_id,
                        expected_version=body.get("expectedVersion"),
                        idempotency_key=self.headers.get("Idempotency-Key"),
                    )
                    self._send_json(200, res)
                    return

                if len(parts) == 2 and parts[1] == "audit" and method == "GET":
                    sess = service.auth.require_session(self._extract_session_id())
                    limit = _parse_int_query_param(query, "limit", 200, min_value=1, max_value=500)
                    offset = _parse_int_query_param(query, "offset", 0, min_value=0, max_value=100000)
                    self._send_json(200, service.get_audit_history(sess, submission_id=sub_id, limit=limit, offset=offset))
                    return

                if len(parts) == 2 and parts[1] == "ai-candidates" and method == "GET":
                    sess = service.auth.require_session(self._extract_session_id())
                    self._send_json(200, service.list_ai_candidates(sess, submission_id=sub_id))
                    return

                if len(parts) == 2 and parts[1] == "ai-candidates" and method == "POST":
                    sess = self._require_mutation_guards()
                    raw_body = self._read_raw_body(max_bytes=MAX_BUNDLE_BYTES)
                    res = service.import_ai_candidates(
                        sess,
                        submission_id=sub_id,
                        raw_bytes=raw_body,
                        idempotency_key=self.headers.get("Idempotency-Key"),
                    )
                    self._send_json(201, res)
                    return

                if len(parts) == 4 and parts[1] == "ai-candidates" and parts[3] == "dispose" and method == "POST":
                    item_pk = parts[2]
                    if not AI_ITEM_PK_RE.fullmatch(item_pk):
                        raise WorkbenchError(404, "NOT_FOUND", "Invalid AI candidate item ID")
                    sess = self._require_mutation_guards()
                    body = self._read_json_body()
                    res = service.dispose_ai_candidate(
                        sess,
                        submission_id=sub_id,
                        item_pk=item_pk,
                        disposition=body.get("disposition"),
                        note=body.get("note", ""),
                        idempotency_key=self.headers.get("Idempotency-Key"),
                    )
                    self._send_json(200, res)
                    return

            raise WorkbenchError(404, "NOT_FOUND", f"No route for {method} {path}")

    class _WorkbenchHTTPServer(ThreadingHTTPServer):
        address_family = socket.AF_INET6 if ":" in host else socket.AF_INET

    return _WorkbenchHTTPServer((host, port), WorkbenchHandler)


def build_config_from_cli_args(argv: list[str] | None = None) -> tuple[WorkbenchConfig, argparse.Namespace]:
    """R2-09: Parse CLI args and validate raw paths (checking symlinks/reparse points BEFORE resolving)
    using the exact same security order as direct WorkbenchConfig construction."""
    # Pop the one-time token from process env immediately so no child process (git, image worker, validate_cars)
    # can ever inherit it.
    raw_env_token = os.environ.pop(LOCAL_TOKEN_ENV_VAR, None)

    parser = argparse.ArgumentParser(description="SafeCar Atlas local workbench HTTP server (Phase 2A MVP)")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--runtime-dir", type=Path, required=True, help="Directory strictly outside repo-root for SQLite/staging/exports")
    parser.add_argument("--staging-dir", type=Path, default=None, help="Optional staging directory strictly outside repo-root")
    parser.add_argument("--export-dir", type=Path, default=None, help="Optional export directory strictly outside repo-root")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--base-commit", default=None)
    parser.add_argument("--enable", action="store_true", help="Initialize WORKBENCH_ENABLED=true (default is false fail-closed)")
    parser.add_argument("--synthetic-demo-mode", action="store_true", help="Enable loopback-only demo_local login for synthetic testing")
    parser.add_argument(
        "--local-token-mode",
        action="store_true",
        help="Enable loopback-only one-time token login for local real-repo usage (reads SAFECAR_LOCAL_WORKBENCH_TOKEN or generates in-memory token)",
    )
    parser.add_argument(
        "--allowed-origin",
        action="append",
        default=None,
        help="Additional allowed loopback Origin (http://<loopback>:<port>)",
    )
    args = parser.parse_args(argv)

    # Check raw repo_root BEFORE resolving or invoking git!
    check_no_links_in_path(args.repo_root, allow_missing_leaf=False)
    check_no_links_in_path(args.runtime_dir, allow_missing_leaf=True)
    if args.staging_dir is not None:
        check_no_links_in_path(args.staging_dir, allow_missing_leaf=True)
    if args.export_dir is not None:
        check_no_links_in_path(args.export_dir, allow_missing_leaf=True)

    local_auth_token: str | None = None
    token_auto_generated = False
    if args.local_token_mode:
        if raw_env_token is not None:
            local_auth_token = validate_local_auth_token(raw_env_token)
        else:
            local_auth_token = secrets.token_urlsafe(32)
            token_auto_generated = True

    allowed_origins_list = list(WorkbenchConfig.__dataclass_fields__["allowed_origins"].default)
    if args.host in LOOPBACK_HOSTS and 1 <= args.port <= 65535:
        self_origin = format_http_origin(args.host, args.port)
        if self_origin not in allowed_origins_list:
            allowed_origins_list.append(self_origin)
    if args.allowed_origin:
        for raw_origin in args.allowed_origin:
            validated_origin = validate_loopback_origin(raw_origin)
            if validated_origin not in allowed_origins_list:
                allowed_origins_list.append(validated_origin)

    base_commit = args.base_commit or subprocess.check_output(
        ["git", "--no-replace-objects", "rev-parse", "--verify", "HEAD^{commit}"],
        cwd=str(args.repo_root.resolve()),
        stdin=subprocess.DEVNULL,
        timeout=30,
    ).decode("ascii").strip()

    cfg = WorkbenchConfig(
        repo_root=args.repo_root,
        runtime_dir=args.runtime_dir,
        staging_dir_override=args.staging_dir,
        export_dir_override=args.export_dir,
        base_commit=base_commit,
        default_enabled=bool(args.enable),
        bind_host=args.host,
        synthetic_demo_mode=bool(args.synthetic_demo_mode),
        local_token_mode=bool(args.local_token_mode),
        local_auth_token=local_auth_token,
        allowed_origins=tuple(allowed_origins_list),
    )
    args._local_token_auto_generated = token_auto_generated
    return cfg, args


def main(argv: list[str] | None = None) -> int:
    cfg, args = build_config_from_cli_args(argv)
    service = WorkbenchService(cfg)
    server = create_workbench_server(service, host=args.host, port=args.port)
    base_url = format_http_origin(args.host, args.port)
    print(
        f"[workbench] listening on {base_url} "
        f"(enabled={service.is_enabled()}, base={cfg.base_commit[:12]}, "
        f"demo={cfg.demo_auth_allowed}, local_token={cfg.local_token_auth_allowed})",
        flush=True,
    )
    if cfg.local_token_auth_allowed and getattr(args, "_local_token_auto_generated", False):
        print("=" * 72, flush=True)
        print("[workbench] 本机一次性随机登录令牌（仅内存持有、单次登录即作废、不落盘）:", flush=True)
        print(f"  TOKEN: {cfg.local_auth_token}", flush=True)
        print("  可用本机账号: local_maintainer (维护者/审核员), local_contributor (贡献者)", flush=True)
        print("  提示: 登录后该令牌立即作废；如需切换账号或重新登录，请按 Ctrl+C 重启进程获取新令牌。", flush=True)
        print("=" * 72, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
