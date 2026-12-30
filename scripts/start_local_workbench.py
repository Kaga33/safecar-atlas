"""One-click loopback-only local launcher for SafeCar Atlas workbench (backend + Vite frontend).

Pure Python standard library (Windows & POSIX). Never writes tokens to disk, never passes tokens
via CLI arguments, and never exposes SAFECAR_LOCAL_WORKBENCH_TOKEN to the Vite frontend process.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import errno
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from typing import Any, Mapping
import urllib.error
import urllib.request

REPO_ROOT_DEFAULT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT_DEFAULT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT_DEFAULT))

from workbench_server.config import (  # noqa: E402
    LAUNCH_ID_ENV_VAR,
    LAUNCH_ID_HEADER,
    LOCAL_TOKEN_ENV_VAR,
    LOOPBACK_HOSTS,
    WorkbenchConfig,
    check_no_links_in_path,
    format_http_origin,
    format_url_host,
    inspect_runtime_database,
    validate_local_auth_token,
    validate_outside_repo_no_links,
)
from workbench_server.errors import WorkbenchError  # noqa: E402
from workbench_server.rules_engine import TrustedRulesEngine  # noqa: E402

DEFAULT_HOST = "127.0.0.1"
DEFAULT_BACKEND_PORT = 8787
DEFAULT_VITE_PORT = 5173
DEFAULT_RUNTIME_DIRNAME = ".safecar-atlas-workbench-runtime"


@dataclass(frozen=True)
class LaunchConfig:
    repo_root: Path
    runtime_dir: Path
    host: str
    port: int
    vite_port: int
    runtime_base: str | None = None

    @property
    def url_host(self) -> str:
        return format_url_host(self.host)

    @property
    def backend_base_url(self) -> str:
        return format_http_origin(self.host, self.port)

    @property
    def health_url(self) -> str:
        return f"{self.backend_base_url}/api/workbench/health"

    @property
    def workbench_origin(self) -> str:
        return format_http_origin(self.host, self.vite_port)

    @property
    def workbench_url(self) -> str:
        return f"{self.workbench_origin}/workbench"


def resolve_default_runtime_dir(repo_root: Path) -> Path:
    """Resolve the default out-of-repo runtime directory next to repo_root."""
    check_no_links_in_path(repo_root, allow_missing_leaf=False)
    resolved_repo = repo_root.resolve()
    return resolved_repo.parent / DEFAULT_RUNTIME_DIRNAME


def runtime_for_commit(parent: Path, commit: str) -> Path:
    # The short suffix is a directory name only. The database binding uses the full SHA.
    return parent / f"{DEFAULT_RUNTIME_DIRNAME}-{commit[:12]}"


def validate_port(port: int, *, label: str) -> int:
    if not isinstance(port, int) or isinstance(port, bool) or port < 1 or port > 65535:
        raise ValueError(f"{label} must be an integer between 1 and 65535")
    return port


def validate_launch_options(
    *,
    repo_root: Path,
    runtime_dir: Path | None,
    host: str,
    port: int,
    vite_port: int,
    per_commit: bool = False,
) -> LaunchConfig:
    """Validate all local launch parameters fail-closed without creating any files or directories."""
    if not isinstance(host, str) or host not in LOOPBACK_HOSTS:
        raise ValueError(
            f"Refused non-loopback host {host!r}: local workbench may only bind to {sorted(LOOPBACK_HOSTS)}"
        )
    valid_port = validate_port(port, label="port")
    valid_vite_port = validate_port(vite_port, label="vite_port")
    if valid_port == valid_vite_port:
        raise ValueError("Backend --port and frontend --vite-port must be different")

    check_no_links_in_path(repo_root, allow_missing_leaf=False)
    resolved_repo = repo_root.resolve()
    if not (resolved_repo / "src" / "data" / "cars.json").is_file():
        raise ValueError(f"Repository missing src/data/cars.json: {resolved_repo}")
    if not (resolved_repo / "package.json").is_file():
        raise ValueError(f"Repository missing package.json: {resolved_repo}")

    if not isinstance(per_commit, bool) or (per_commit and runtime_dir is not None):
        raise ValueError("Use either --per-commit or --runtime-dir, never both")
    runtime_base = resolve_git_head(resolved_repo) if per_commit else None
    raw_runtime = runtime_dir if runtime_dir is not None else resolve_default_runtime_dir(repo_root)
    if runtime_base is not None:
        raw_runtime = runtime_for_commit(raw_runtime.parent, runtime_base)
    resolved_runtime = validate_outside_repo_no_links(raw_runtime, repo_root, label="runtime_dir")
    return LaunchConfig(
        repo_root=resolved_repo,
        runtime_dir=resolved_runtime,
        host=host,
        port=valid_port,
        vite_port=valid_vite_port,
        runtime_base=runtime_base,
    )


def generate_one_time_token() -> str:
    """Generate an in-memory 256-bit URL-safe random one-time login token."""
    return secrets.token_urlsafe(32)


def _extra_allowed_origins(cfg: LaunchConfig) -> list[str]:
    defaults = set(WorkbenchConfig.__dataclass_fields__["allowed_origins"].default)
    candidates = [format_http_origin(cfg.host, cfg.vite_port)]
    if cfg.host in ("127.0.0.1", "localhost"):
        candidates.append(format_http_origin("127.0.0.1", cfg.vite_port))
        candidates.append(format_http_origin("localhost", cfg.vite_port))
    extra: list[str] = []
    for origin in candidates:
        if origin not in defaults and origin not in extra:
            extra.append(origin)
    return extra


def build_backend_command(cfg: LaunchConfig, *, python_executable: str | None = None) -> list[str]:
    """Build backend subprocess argv. NEVER includes the login token in CLI arguments."""
    py_exe = python_executable or sys.executable
    cmd = [
        py_exe,
        "-B",
        "-X",
        "utf8",
        "-m",
        "workbench_server.http_server",
        "--repo-root",
        str(cfg.repo_root),
        "--runtime-dir",
        str(cfg.runtime_dir),
        "--host",
        cfg.host,
        "--port",
        str(cfg.port),
        "--enable",
        "--local-token-mode",
    ]
    if cfg.runtime_base is not None:
        cmd.extend(["--base-commit", cfg.runtime_base])
    for origin in _extra_allowed_origins(cfg):
        cmd.extend(["--allowed-origin", origin])
    return cmd


def build_backend_env(token: str, base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Build private environment dict for backend subprocess containing the one-time token."""
    valid_token = validate_local_auth_token(token)
    env = dict(os.environ if base_env is None else base_env)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env[LAUNCH_ID_ENV_VAR] = secrets.token_hex(16)
    env[LOCAL_TOKEN_ENV_VAR] = valid_token
    return env


def npm_executable(*, is_windows: bool | None = None) -> str:
    win = (os.name == "nt") if is_windows is None else is_windows
    return "npm.cmd" if win else "npm"


def build_vite_command(
    cfg: LaunchConfig, *, is_windows: bool | None = None, open_browser: bool = False,
) -> list[str]:
    """Build Vite dev server subprocess argv."""
    command = [
        npm_executable(is_windows=is_windows),
        "run",
        "dev",
        "--",
        "--host",
        cfg.host,
        "--port",
        str(cfg.vite_port),
        "--strictPort",
    ]
    # Vite opens this fixed page only after it has bound the requested port.
    if open_browser:
        command.extend(["--open", "/workbench"])
    return command


def build_vite_env(cfg: LaunchConfig, base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Build environment dict for Vite frontend subprocess. NEVER exposes SAFECAR_LOCAL_WORKBENCH_TOKEN."""
    env = dict(os.environ if base_env is None else base_env)
    env.pop(LOCAL_TOKEN_ENV_VAR, None)
    env.pop(LAUNCH_ID_ENV_VAR, None)
    env["VITE_WORKBENCH_ENABLED"] = "true"
    env["VITE_WORKBENCH_API_BASE"] = cfg.backend_base_url
    return env


def resolve_git_head(repo_root: Path) -> str:
    """Read HEAD commit SHA from repo_root without modifying repository state."""
    env = dict(os.environ)
    env.pop(LOCAL_TOKEN_ENV_VAR, None)
    env["GIT_TERMINAL_PROMPT"] = "0"
    out = subprocess.check_output(
        ["git", "--no-replace-objects", "rev-parse", "--verify", "HEAD^{commit}"],
        cwd=str(repo_root),
        stdin=subprocess.DEVNULL,
        timeout=30,
        env=env,
    )
    sha = out.decode("ascii").strip()
    if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
        raise ValueError("Unable to resolve valid 40-char HEAD commit SHA")
    return sha


def checked_head(cfg: LaunchConfig) -> str:
    current = resolve_git_head(cfg.repo_root)
    if cfg.runtime_base is not None and current != cfg.runtime_base:
        raise RuntimeError("启动过程中仓库 HEAD 已变化，请重新执行 --per-commit --check")
    return current


def check_existing_runtime_db(
    runtime_dir: Path, expected_base_commit: str, *, starting: bool = False,
) -> dict[str, Any]:
    """Check the existing runtime binding before starting a server or issuing a token."""
    db_path = runtime_dir / "workbench.sqlite3"
    before = inspect_runtime_database(db_path)
    if not before:
        return {"exists": False, "baseCommit": None, "workspaceMode": None}

    # mode=ro alone can create or change -wal and -shm. An immutable read skips
    # the transaction log, so only use it on a quiescent main file, and recheck.
    has_log = any(suffix in before and before[suffix][0] for suffix in ("-wal", "-journal"))
    if has_log and not starting:
        raise RuntimeError(
            "检测到非空 WAL 或回滚日志，只读自检无法确认最新基线。请先确认工作台已停止，"
            "保留完整运行目录和日志，核对原提交后用原启动命令恢复。切勿单独删除日志。"
        )
    db_uri = f"{db_path.resolve().as_uri()}?mode=ro"
    if not has_log:
        db_uri += "&immutable=1"
    try:
        conn = sqlite3.connect(db_uri, uri=True, timeout=5.0)
        try:
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA temp_store=MEMORY")
            rows = dict(
                conn.execute(
                    "SELECT key, value FROM workbench_settings WHERE key IN ('ACTIVE_BASE_COMMIT', 'WORKSPACE_MODE')"
                ).fetchall()
            )
        finally:
            conn.close()
    except sqlite3.DatabaseError as exc:
        raise RuntimeError(
            f"无法以只读模式读取已有运行库 {db_path}（旧数据未被修改）：{exc}"
        ) from exc

    if not has_log and inspect_runtime_database(db_path) != before:
        raise RuntimeError("核对期间运行库发生变化。请先停止工作台，再重新自检。")

    bound_commit = str(rows.get("ACTIVE_BASE_COMMIT") or "")
    bound_mode = str(rows.get("WORKSPACE_MODE") or "")
    suggested_dir = runtime_for_commit(runtime_dir.parent, expected_base_commit)
    if suggested_dir == runtime_dir:
        suggested_dir = runtime_dir.parent / f"{DEFAULT_RUNTIME_DIRNAME}-{expected_base_commit}"
    suggestion = f'py -3 -I -B -X utf8 scripts/start_local_workbench.py --runtime-dir "{suggested_dir}"'
    if runtime_dir.name == DEFAULT_RUNTIME_DIRNAME:
        suggestion += "\n  - 也可使用 --per-commit 按当前提交选择工作区。旧稿件留在原目录。"

    if bound_mode != "external":
        raise RuntimeError(
            f"已有运行库模式不匹配（绑定模式: {bound_mode}，路径: {db_path}，原文件已完好保留）。"
            f"请改用独立仓外目录启动，运行 {suggestion}"
        )

    if bound_commit != expected_base_commit:
        raise RuntimeError(
            "检测到已有本地运行库绑定的 Git 基线与当前仓库 HEAD 不一致，已中止以避免损坏旧草稿：\n"
            f"  - 旧运行库路径（原样保留，未修改）: {db_path}\n"
            f"  - 旧运行库绑定基线提交            : {bound_commit or '<缺失>'}\n"
            f"  - 当前仓库 HEAD 新基线提交        : {expected_base_commit}\n"
            "  - 推荐为新基线使用独立仓外运行目录启动：\n"
            f"      {suggestion}"
        )

    return {"exists": True, "baseCommit": bound_commit, "workspaceMode": bound_mode}


def report_rule_changes(cfg: LaunchConfig, base_commit: str) -> list[str]:
    changes = TrustedRulesEngine.working_rule_changes(cfg.repo_root, base_commit)
    if changes:
        print(
            f"[RULES_BASELINE_MISMATCH] 下列规则与提交 {base_commit[:12]} 不一致，"
            f"送审和导出会被拦截：{'、'.join(changes)}。"
            "请保留原稿和当前改动，在规则与提交一致的工作区核对。--per-commit 仅隔离运行目录。",
            file=sys.stderr,
        )
    return changes


def run_self_check(cfg: LaunchConfig) -> dict[str, Any]:
    """Read-only self-check verifying prerequisites and isolation invariants without starting processes."""
    base_commit = checked_head(cfg)
    db_status = check_existing_runtime_db(cfg.runtime_dir, base_commit)
    npm_bin = npm_executable()
    npm_path = shutil.which(npm_bin)
    if not npm_path:
        raise RuntimeError(f"Required frontend launcher executable not found on PATH: {npm_bin}")

    # Verify backend module importability & config construction (read-only, no DB/dirs created).
    probe_token = generate_one_time_token()
    _ = WorkbenchConfig(
        repo_root=cfg.repo_root,
        runtime_dir=cfg.runtime_dir,
        base_commit=base_commit,
        default_enabled=True,
        bind_host=cfg.host,
        local_token_mode=True,
        local_auth_token=probe_token,
    )
    backend_cmd = build_backend_command(cfg)
    vite_env = build_vite_env(cfg, base_env={LOCAL_TOKEN_ENV_VAR: probe_token})
    if any(probe_token in arg for arg in backend_cmd):
        raise RuntimeError("Internal invariant failure: token must never appear in backend CLI args")
    if LOCAL_TOKEN_ENV_VAR in vite_env:
        raise RuntimeError("Internal invariant failure: token env var must never be passed to Vite")

    changes = report_rule_changes(cfg, base_commit)
    return {
        "repoRoot": str(cfg.repo_root),
        "runtimeDir": str(cfg.runtime_dir),
        "baseCommit": base_commit,
        "existingRuntimeDb": db_status["exists"],
        "changedRules": changes,
        "host": cfg.host,
        "port": cfg.port,
        "vitePort": cfg.vite_port,
        "workbenchOrigin": cfg.workbench_origin,
        "workbenchUrl": cfg.workbench_url,
        "backendUrl": cfg.backend_base_url,
        "npmExecutable": npm_bin,
    }


def check_browser_ports(cfg: LaunchConfig) -> None:
    """Do not start a second desktop session against an already listening service."""
    family = socket.AF_INET6 if cfg.host == "::1" else socket.AF_INET
    for port in (cfg.port, cfg.vite_port):
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            if os.name != "nt":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((cfg.host, port))
            except OSError as exc:
                if exc.errno != errno.EADDRINUSE:
                    raise
                raise RuntimeError(
                    f"端口 {port} 已被占用。若工作台已启动，请回到原窗口。"
                    "需要重新登录时，在原窗口按 Ctrl+C 停止服务后再启动。"
                ) from exc


class _LocalHealthOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("后端自检地址发生跳转，已停止启动。")


def wait_for_backend_health(
    health_url: str,
    backend_proc: subprocess.Popen[Any],
    *,
    launch_id: str,
    timeout_seconds: float = 20.0,
    poll_interval: float = 0.2,
) -> dict[str, Any]:
    """Poll backend /api/workbench/health bypassing system proxies until ready."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _LocalHealthOnly())
    deadline = time.monotonic() + timeout_seconds
    last_error: str | None = None
    while time.monotonic() < deadline:
        rc = backend_proc.poll()
        if rc is not None:
            raise RuntimeError(f"Workbench backend exited prematurely with code {rc}")
        try:
            with opener.open(health_url, timeout=2.0) as resp:
                if resp.status == 200:
                    if resp.headers.get(LAUNCH_ID_HEADER) != launch_id:
                        raise RuntimeError("端口响应与本次启动的后端不符，请检查是否已有工作台在运行。")
                    body = resp.read(65537)
                    if len(body) > 65536:
                        raise RuntimeError("后端自检响应超限，已停止启动。")
                    payload = json.loads(body.decode("utf-8"))
                    if isinstance(payload, dict) and payload.get("localTokenAuthEnabled") is True:
                        if backend_proc.poll() is not None:
                            raise RuntimeError("后端在自检期间退出，已停止启动。")
                        return payload
                    last_error = "Backend health response did not confirm localTokenAuthEnabled=true"
        except (urllib.error.URLError, OSError, ValueError) as exc:
            last_error = str(exc)
        time.sleep(poll_interval)
    raise RuntimeError(f"Timed out waiting for workbench backend at {health_url} ({last_error or 'no response'})")


def terminate_process_tree(proc: subprocess.Popen[Any] | None) -> None:
    """Cleanly terminate a subprocess and its entire child process tree without leaving orphans."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
        except Exception:
            pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=3)
                except Exception:
                    pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            try:
                proc.wait(timeout=3)
            except Exception:
                pass


def print_usage_banner(cfg: LaunchConfig, token: str, health: Mapping[str, Any]) -> None:
    """Print clear local-only Chinese usage instructions including the one-time token."""
    base_short = str(health.get("baseCommit", ""))[:12]
    car_count = health.get("carCount", "?")
    verified_count = health.get("verifiedCount", "?")
    lines = [
        "",
        "=" * 76,
        "SafeCar Atlas 本地工作台已启动（仅限本机回环地址，零公网暴露）",
        "-" * 76,
        f"  浏览器打开:  {cfg.workbench_url}",
        f"  后端接口:    {cfg.backend_base_url}  (基线 {base_short} · {car_count} 台车 / 已核验 {verified_count} 台)",
        f"  仓外运行目录: {cfg.runtime_dir}",
        "-" * 76,
        "  本次一次性随机登录令牌（仅存内存、单次登录成功后立即作废、不落盘）:",
        f"  >>>  {token}  <<<",
        "  提示：登录一次后该令牌即失效；如需切换账号或重新登录，请按 Ctrl+C 重启本脚本获取新令牌。",
        "-" * 76,
        "  本机账号说明（保留双人防自审红线）：",
        "    - local_contributor（本机贡献者 · contributor）：创建/编辑草稿、上传证据图、导入/采纳 AI 候选、提交审核",
        "    - local_maintainer （本机维护者 · admin）      ：审核他人提交、导出仓外候选包、控制写开关、查看全局审计",
        "  提示：请直接使用上方 URL 访问，确保浏览器与后端同源同站以正常携带 HttpOnly 会话 Cookie。",
        "-" * 76,
        "  按 Ctrl+C 一键安全停止前后端全部服务。",
        "=" * 76,
        "",
    ]
    print("\n".join(lines), flush=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="One-click loopback launcher for SafeCar Atlas local workbench (backend + Vite frontend)."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT_DEFAULT,
        help="Path to the SafeCar Atlas git repository root (default: auto-detected).",
    )
    parser.add_argument(
        "--runtime-dir",
        type=Path,
        default=None,
        help="Out-of-repo directory for SQLite/staging/exports (default: <repo_parent>/.safecar-atlas-workbench-runtime).",
    )
    parser.add_argument(
        "--per-commit",
        action="store_true",
        help="Use a separate external workspace for the current Git commit. Does not migrate previous drafts.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help="Loopback bind host only: 127.0.0.1, localhost, or ::1 (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_BACKEND_PORT,
        help="Backend HTTP server port (default: 8787).",
    )
    parser.add_argument(
        "--vite-port",
        type=int,
        default=DEFAULT_VITE_PORT,
        help="Vite frontend dev server port (default: 5173).",
    )
    parser.add_argument(
        "--open-browser",
        action="store_true",
        help="Open /workbench in the default browser once Vite is listening. Ignored with --check.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Read-only self-check mode: validate paths, git baseline, and launcher invariants without starting servers.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        cfg = validate_launch_options(
            repo_root=args.repo_root,
            runtime_dir=args.runtime_dir,
            host=args.host,
            port=args.port,
            vite_port=args.vite_port,
            per_commit=args.per_commit,
        )
    except (ValueError, WorkbenchError, OSError, subprocess.SubprocessError) as exc:
        print(f"[start_local_workbench] Configuration rejected: {exc}", file=sys.stderr)
        return 2

    if args.check:
        try:
            summary = run_self_check(cfg)
        except Exception as exc:
            print(f"[start_local_workbench] Self-check failed: {exc}", file=sys.stderr)
            return 1
        state = "modified" if summary["changedRules"] else "match"
        print(
            f"LOCAL_WORKBENCH_CHECK_PASS base={summary['baseCommit'][:12]} "
            f"working_rules={state} "
            f"host={summary['host']} port={summary['port']} vite_port={summary['vitePort']} "
            f"runtime_dir={summary['runtimeDir']}",
            flush=True,
        )
        return 0

    try:
        base_commit = checked_head(cfg)
        check_existing_runtime_db(cfg.runtime_dir, base_commit, starting=True)
        if args.open_browser:
            check_browser_ports(cfg)
        report_rule_changes(cfg, base_commit)
    except Exception as exc:
        print(f"[start_local_workbench] 启动前检查未通过:\n{exc}", file=sys.stderr)
        return 1

    npm_bin = npm_executable()
    if not shutil.which(npm_bin):
        print(f"[start_local_workbench] Required executable not found on PATH: {npm_bin}", file=sys.stderr)
        return 1

    token = generate_one_time_token()
    backend_cmd = build_backend_command(cfg)
    backend_env = build_backend_env(token)
    vite_cmd = build_vite_command(cfg, open_browser=args.open_browser)
    vite_env = build_vite_env(cfg)
    if args.open_browser:
        # Vite can otherwise run a BROWSER script or inherit extra arguments.
        vite_env["BROWSER"] = ""
        vite_env["BROWSER_ARGS"] = ""

    popen_kwargs: dict[str, Any] = {
        "cwd": str(cfg.repo_root),
        "stdin": subprocess.DEVNULL,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen_kwargs["start_new_session"] = True

    backend_proc: subprocess.Popen[Any] | None = None
    vite_proc: subprocess.Popen[Any] | None = None
    stop_requested = False

    def _handle_stop_signal(signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    prev_sigint = signal.getsignal(signal.SIGINT)
    prev_sigterm = signal.getsignal(signal.SIGTERM) if hasattr(signal, "SIGTERM") else None
    signal.signal(signal.SIGINT, _handle_stop_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_stop_signal)

    try:
        print(f"[start_local_workbench] 正在启动本地工作台后端 ({cfg.backend_base_url})...", flush=True)
        backend_proc = subprocess.Popen(backend_cmd, env=backend_env, **popen_kwargs)
        health = wait_for_backend_health(cfg.health_url, backend_proc, launch_id=backend_env[LAUNCH_ID_ENV_VAR])
        if cfg.runtime_base is not None and health.get("baseCommit") != checked_head(cfg):
            raise RuntimeError("后端返回的运行库基线与当前提交不一致，已停止启动")

        print(f"[start_local_workbench] 后端已就绪，正在启动 Vite 前端 ({cfg.workbench_url})...", flush=True)
        vite_proc = subprocess.Popen(vite_cmd, env=vite_env, **popen_kwargs)

        print_usage_banner(cfg, token, health)

        while not stop_requested:
            backend_rc = backend_proc.poll()
            if backend_rc is not None:
                print(f"[start_local_workbench] 后端进程已退出 (code={backend_rc})，正在停止前端...", file=sys.stderr)
                return backend_rc if backend_rc != 0 else 1
            vite_rc = vite_proc.poll()
            if vite_rc is not None:
                print(f"[start_local_workbench] Vite 前端进程已退出 (code={vite_rc})，正在停止后端...", file=sys.stderr)
                return vite_rc if vite_rc != 0 else 1
            time.sleep(0.3)

        print("\n[start_local_workbench] 收到停止信号，正在安全关闭前后端服务...", flush=True)
        return 0
    except KeyboardInterrupt:
        print("\n[start_local_workbench] 收到中断信号，正在安全关闭前后端服务...", flush=True)
        return 0
    except Exception as exc:
        print(f"[start_local_workbench] 启动失败: {exc}", file=sys.stderr)
        return 1
    finally:
        terminate_process_tree(vite_proc)
        terminate_process_tree(backend_proc)
        signal.signal(signal.SIGINT, prev_sigint)
        if prev_sigterm is not None and hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, prev_sigterm)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
