"""Build two private Windows launchers for the existing team origin, outside Git."""
from __future__ import annotations

import argparse
import hashlib
import http.client
import ipaddress
import json
from pathlib import Path
import re
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from workbench_server.config import validate_outside_repo_no_links  # noqa: E402
from workbench_server.errors import WorkbenchError  # noqa: E402

LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
ORIGIN = re.compile(rf"https://({LABEL}\.{LABEL}\.workers\.dev)/?")
RESOLVERS = ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve")
RANGES = "https://www.cloudflare.com/ips-v4"
LIMIT = 65536


def hostname(origin: str) -> str:
    match = ORIGIN.fullmatch(origin)
    if not match:
        raise ValueError("Expected an HTTPS Workers origin")
    return match[1]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Unexpected redirect")


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={
        "User-Agent": "SafeCarAtlas-Operator/1.0",
        "Accept": "text/plain" if url == RANGES else "application/dns-json",
    })
    with urllib.request.build_opener(NoRedirect).open(request, timeout=10) as response:
        body = response.read(LIMIT + 1)
        if response.status != 200 or response.geturl() != url or not 0 < len(body) <= LIMIT:
            raise ValueError("Invalid provider response")
        return body


def records(raw: bytes, host: str) -> set[ipaddress.IPv4Address]:
    data = json.loads(raw)
    if (not isinstance(data, dict) or type(data.get("Status")) is not int or data["Status"] != 0
            or data.get("TC") is not False):
        raise ValueError("DNS failure or truncated response")
    questions, answers = data.get("Question"), data.get("Answer")
    if not isinstance(questions, list) or len(questions) != 1 or not isinstance(answers, list) or not answers:
        raise ValueError("Missing question or answer")
    for record in questions + answers:
        if (not isinstance(record, dict) or record.get("name") not in (host, host + ".")
                or type(record.get("type")) is not int or record["type"] != 1):
            raise ValueError("Unexpected DNS name or record type")
    result = set()
    for record in answers:
        value = record.get("data")
        if not isinstance(value, str):
            raise ValueError("Invalid IPv4 address")
        address = ipaddress.IPv4Address(value)
        if str(address) != value or not address.is_global or address.is_multicast:
            raise ValueError("Expected a public IPv4 address")
        result.add(address)
    return result


def resolve(origin: str) -> tuple[str, str]:
    host = hostname(origin)
    first, second = (records(fetch(f"{url}?name={host}&type=A"), host) for url in RESOLVERS)
    common = sorted(first & second)
    if len(common) < 2:
        raise ValueError("Two matching addresses required")
    networks = [ipaddress.IPv4Network(line) for line in fetch(RANGES).decode("ascii").splitlines() if line]
    if (not networks or any(net.prefixlen < 8 or not net.is_global for net in networks)
            or any(not any(ip in net for net in networks) for ip in common)):
        raise ValueError("Unconfirmed provider address")
    return str(common[0]), str(common[1])


def launcher(origin: str, address: str) -> bytes:
    host = hostname(origin)
    ip = ipaddress.IPv4Address(address)
    if not ip.is_global or ip.is_multicast or str(ip) != address:
        raise ValueError("Invalid address")
    # Separate profiles keep an existing browser process from swallowing the launch flags.
    profile = hashlib.sha256(f"{host}/{ip}".encode("ascii")).hexdigest()[:16]
    script = rf'''@echo off
setlocal EnableExtensions DisableDelayedExpansion
title SafeCar Atlas - Team
if not defined LOCALAPPDATA goto :failed
set "mode=--inprivate"
set "browser=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if exist "%browser%" goto :open
set "browser=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if exist "%browser%" goto :open
set "mode=--incognito"
set "browser=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if exist "%browser%" goto :open
set "browser=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if exist "%browser%" goto :open
set "browser=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
if not exist "%browser%" goto :failed
:open
start "" "%browser%" %mode% --no-first-run --no-default-browser-check --user-data-dir="%LOCALAPPDATA%\SafeCarAtlas\Team-{profile}" --no-proxy-server --enable-quic --origin-to-force-quic-on={host}:443 "--host-resolver-rules=MAP {host} {ip}" "https://{host}/"
if errorlevel 1 goto :failed
exit /b 0
:failed
echo Cannot open the team workbench. Check your Edge or Chrome installation.
pause
exit /b 1
'''
    return script.replace("\n", "\r\n").encode("ascii")


def build(origin: str, output: Path) -> None:
    target = validate_outside_repo_no_links(output, ROOT, label="team launchers")
    if not target.parent.is_dir() or target.exists() or any((p / ".git").exists() for p in target.parents):
        raise ValueError("Use a new directory outside Git")
    first, second = resolve(origin)
    files = {"Start.cmd": launcher(origin, first), "Backup.cmd": launcher(origin, second)}
    target.mkdir(mode=0o700)
    for name, content in files.items():
        with (target / name).open("xb") as f:
            f.write(content)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New private directory outside any checkout")
    args = parser.parse_args()
    if sys.stdin.isatty():
        print("输入团队 HTTPS 根地址。只向 Cloudflare 和 Google 核对公开解析。")
    try:
        build(input(), args.output)
    except (EOFError, ValueError, OSError, RecursionError, http.client.HTTPException, WorkbenchError):
        # Network exceptions can include the private origin. Never print them here.
        print("生成未完成。请核对原地址、网络及仓外新路径。请勿分发不完整的文件。", file=sys.stderr)
        return 1
    print("已生成 Start.cmd 和 Backup.cmd。仅供受邀成员使用，请先复测两条线路。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
