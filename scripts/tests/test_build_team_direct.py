"""Offline launch-package tests. DNS and provider examples are synthetic."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_team_direct as direct  # noqa: E402

HOST = "worker-test.example.workers.dev"
URL = "https://" + HOST
IPS = ("104.16.1.2", "172.64.1.2")
RANGES = b"104.16.0.0/13\n172.64.0.0/13\n"


def answer(*ips, **changes):
    return json.dumps({
        "Status": 0, "TC": False, "Question": [{"name": HOST, "type": 1}],
        "Answer": [{"name": HOST + ".", "type": 1, "data": ip} for ip in ips],
        **changes,
    }).encode()


class TeamLaunchers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="team-direct-")
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name).resolve()
        self.output = self.parent / "私有 工具"

    def test_no_aliases_paths_arguments_or_shell_expansions(self):
        self.assertEqual(direct.hostname(URL + "/"), HOST)
        for bad in (URL + "/auth", URL + ":443", URL + "?q=1", URL + "#test", URL + " ",
                    "http://" + HOST, "https://login@" + HOST, "https://other." + HOST,
                    "https://worker.example.com", URL + "\n", URL + '"', "https://-" + HOST,
                    "https://%TEMP%." + HOST, "https://a&b.example.workers.dev",
                    "https://wórker.example.workers.dev", "https://" + "a" * 64 + ".x.workers.dev"):
            with self.subTest(bad=bad), patch.object(direct, "fetch") as get:
                with self.assertRaises(ValueError):
                    direct.build(bad, self.output)
                get.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_requires_strict_public_ipv4_dns_results_and_correct_question(self):
        for value in ("127.0.0.1", "10.0.0.1", "::1", "224.0.0.1", "104.016.1.2",
                      "104.16.1.2 & echo", "104.16.1.2\n", True, 1, None, {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                direct.records(answer(value), HOST)
        for change in ({"Status": False}, {"Status": 3}, {"TC": True}, {"Answer": []},
                       {"Question": []}, {"Question": [{"name": HOST, "type": True}]},
                       {"Answer": [{"name": "other", "type": 1, "data": IPS[0]}]},
                       {"Answer": [{"name": HOST, "type": 5, "data": IPS[0]}]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                direct.records(answer(*IPS, **change), HOST)

    def test_addresses_must_match_both_providers_and_current_ranges(self):
        for other, ranges in ((answer(IPS[0], IPS[0]), RANGES), (answer(*IPS), b"104.16.0.0/13"),
                              (answer(*IPS), b"0.0.0.0/0"), (answer(*IPS), b"invalid")):
            with patch.object(direct, "fetch", side_effect=[answer(*IPS), other, ranges]):
                with self.assertRaises(ValueError):
                    direct.build(URL, self.output)
                self.assertFalse(self.output.exists())

    def test_fails_closed_on_redirect_provider_errors_and_oversized_bodies(self):
        with self.assertRaises(ValueError):
            direct.NoRedirect().redirect_request(None)
        with patch.object(direct.urllib.request, "build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.geturl.return_value = direct.RANGES
            response.read.return_value = b"x" * (direct.LIMIT + 1)
            with self.assertRaises(ValueError):
                direct.fetch(direct.RANGES)
            response.read.assert_called_once_with(direct.LIMIT + 1)
            response.read.return_value = RANGES
            response.status = 503
            with self.assertRaises(ValueError):
                direct.fetch(direct.RANGES)

    def test_does_not_write_in_git_or_overwrite_a_previous_package(self):
        self.output.mkdir()
        sentinel = self.output / "Start.cmd"
        sentinel.write_bytes(b"original")
        (self.parent / ".git").touch()
        with patch.object(direct, "fetch") as get:
            for bad in (self.output, self.parent / "other", direct.ROOT / "accidental",
                        self.parent / ".." / "traversal"):
                with self.assertRaises((ValueError, direct.WorkbenchError)):
                    direct.build(URL, bad)
            get.assert_not_called()
        self.assertEqual(sentinel.read_bytes(), b"original")

    def test_output_must_not_follow_directory_links(self):
        link = self.parent / "link"
        self.output.mkdir()
        try:
            link.symlink_to(self.output, target_is_directory=True)
        except OSError as exc:
            if os.name != "nt" or getattr(exc, "winerror", None) != 1314:
                raise
            # A native junction requires no symlink privilege.
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            "New-Item -ItemType Junction -Path $env:TEST_LINK -Target $env:TEST_DEST -ErrorAction Stop | Out-Null"],
                           env={**os.environ, "TEST_LINK": str(link), "TEST_DEST": str(self.output)}, check=True)
        self.assertTrue(link.samefile(self.output))
        with patch.object(direct, "fetch") as get, self.assertRaises(direct.WorkbenchError):
            direct.build(URL, link / "nested")
        get.assert_not_called()
        self.assertEqual(list(self.output.iterdir()), [])

    def test_two_profile_direct_launchers_keep_origin_and_normal_tls(self):
        replies = [answer(*reversed(IPS), "104.16.1.3"), answer(*IPS), RANGES]
        with patch.object(direct, "fetch", side_effect=replies) as get:
            direct.build(URL + "/", self.output)
        self.assertEqual([c.args[0] for c in get.call_args_list],
                         [*(u + "?name=" + HOST + "&type=A" for u in direct.RESOLVERS), direct.RANGES])
        names = ["Start.cmd", "Backup.cmd"]
        self.assertCountEqual([p.name for p in self.output.iterdir()], names)
        profiles = set()
        for name, ip in zip(names, IPS):
            data = (self.output / name).read_bytes()
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
            lines = data.decode("ascii").splitlines()
            start, = [line for line in lines if line.startswith("start ")]
            profiles.add(start.split('--user-data-dir="')[1].split('"')[0])
            self.assertIn("--no-proxy-server --enable-quic --origin-to-force-quic-on=" + HOST + ":443 ", start)
            self.assertTrue(start.endswith(f'"--host-resolver-rules=MAP {HOST} {ip}" "{URL}/"'))
            for unsafe in ("--ignore", "--disable", "--allow", "--remote-debugging", "%1", "%*", "powershell"):
                self.assertNotIn(unsafe, data.decode("ascii").lower())
        self.assertEqual(len(profiles), 2)

    def test_errors_never_echo_the_private_origin(self):
        with (patch.object(sys, "argv", ["builder", str(self.output)]),
              patch("sys.stdin", io.StringIO(URL + "\n")), patch("sys.stdout", io.StringIO()) as out,
              patch("sys.stderr", io.StringIO()) as err, patch.object(direct, "fetch", side_effect=OSError(URL))):
            self.assertEqual(direct.main(), 1)
        self.assertNotIn(HOST, out.getvalue() + err.getvalue())
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
