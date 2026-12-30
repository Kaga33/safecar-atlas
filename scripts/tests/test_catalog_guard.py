from collections import Counter
import contextlib
import copy
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.append(str(Path(__file__).resolve().parents[1]))
sys.path.append(str(Path(__file__).resolve().parent))
import backup_catalog as backup
import catalog_guard as guard


class WorkflowGate(unittest.TestCase):
    """Run the workflow's embedded gate with synthetic Git events, without commits or network."""
    base = "1" * 40
    head = "2" * 40
    pr_head = "3" * 40
    policy = "scripts/catalog_guard.py"
    workflow = ".github/workflows/ci.yml"

    def setUp(self):
        code = Path(self.workflow).read_text(encoding="utf8").split("<<'PY'\n", 1)[1]
        code = textwrap.dedent(code.split("\n          PY\n", 1)[0])
        namespace = {}
        exec(code.split('\ntry:\n    gate(os.environ', 1)[0], namespace)
        self.ns = namespace
        self.gate = namespace["gate"]
        self.evaluate_label = namespace["evaluate_pr_manual_review_label"]
        self.paths = []
        self.base_source = b"trusted base program --allow-manual-review --summary-file"
        self.run = Mock()
        namespace["subprocess"] = Mock(run=self.run)
        namespace["git"] = self.git

    def _pr_env(self, **overrides):
        env = {
            "EVENT_NAME": "pull_request",
            "EVENT_ACTION": "labeled",
            "PR_NUMBER": "42",
            "PR_HEAD_SHA": self.pr_head,
            "PR_LABELS": json.dumps([guard.HIGH_RISK_REVIEW_LABEL]),
            "GITHUB_REPOSITORY": "Kaga33/safecar-atlas",
            "GITHUB_API_URL": "https://api.github.com",
            "GITHUB_TOKEN": "ghs_synthetic_readonly_token",
            "REPO_OWNER": "Kaga33",
            "REPO_OWNER_TYPE": "User",
            "GITHUB_STEP_SUMMARY": "",
        }
        env.update(overrides)
        return env

    def _mock_api(self, *, pr_head=None, pr_labels=None, timeline_pages=None,
                  review_pages=None, review_status=200, perm_status=200, perm_data=None,
                  activity=None, activity_status=200, source="Kaga33/safecar-atlas", on_recheck=None,
                  updated_at="2026-12-25T10:05:00Z"):
        head_sha = self.pr_head if pr_head is None else pr_head
        reads = 0
        labels = [guard.HIGH_RISK_REVIEW_LABEL] if pr_labels is None else pr_labels
        pages = timeline_pages if timeline_pages is not None else [[
            {"event": "committed", "sha": head_sha, "committer": {"date": "2026-12-25T10:00:00Z"}},
            {
                "event": "labeled",
                "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                "actor": {"login": "Kaga33"},
                "created_at": "2026-12-25T10:05:00Z",
            },
        ]]
        permission_payload = {"permission": "admin", "role_name": "admin"} if perm_data is None else perm_data

        def fake_api_get(url, token, api_root):
            nonlocal reads
            self.assertEqual(api_root, "https://api.github.com")
            if url == "https://api.github.com/repos/Kaga33/safecar-atlas/pulls/42":
                head = {"sha": head_sha, "ref": "test/catalog&one", "repo": {"full_name": source}}
                pr = {"head": head, "labels": [{"name": n} for n in labels], "updated_at": updated_at}
                reads += 1
                if reads > 1 and on_recheck:
                    pr.update(on_recheck)
                return 200, pr, {}
            if url == (f"https://api.github.com/repos/{source}/activity?"
                       "ref=refs%2Fheads%2Ftest%2Fcatalog%26one&direction=desc&per_page=1"):
                default = [{"ref": "refs/heads/test/catalog&one", "after": head_sha,
                            "activity_type": "push", "timestamp": "2026-12-25T09:10:00Z"}]
                return activity_status, default if activity is None else activity, {}
            if "/pulls/42/reviews?" in url:
                reviews = [[]] if review_pages is None else review_pages
                index = int(url.rsplit("&page=", 1)[1]) - 1 if "&page=" in url else 0
                headers = {}
                if index + 1 < len(reviews):
                    headers["Link"] = f'<{url.split("&page=")[0]}&page={index + 2}>; rel="next"'
                return review_status, reviews[index], headers
            if "/issues/42/timeline" in url:
                if "&page=" in url:
                    page_idx = int(url.split("&page=")[-1].split("&")[0]) - 1
                else:
                    page_idx = 0
                headers = {}
                if page_idx + 1 < len(pages):
                    headers["Link"] = (
                        f'<https://api.github.com/repos/Kaga33/safecar-atlas/issues/42/timeline'
                        f'?per_page=100&page={page_idx + 2}>; rel="next"'
                    )
                return 200, pages[page_idx], headers
            if "/collaborators/" in url and url.endswith("/permission"):
                return perm_status, permission_payload, {}
            raise AssertionError(f"unexpected api_get url: {url}")

        self.ns["api_get"] = fake_api_get

    def git(self, *args):
        if args[0] == "diff":
            self.assertEqual(args[-2:], (self.base, self.head))
            return "\0".join(self.paths).encode()
        if args[0] == "ls-tree":
            if args[2:] == (self.base, "--", guard.VERSIONS):
                return b""
            if args[2:] == (self.base, "--", "scripts/shared_rules.py", "scripts/shared_rules.json"):
                return b""
            return b"".join(f"100644 blob {'a' * 40}\t{name}\0".encode() for name in args[4:])
        if args[0] == "show":
            if args[1] == self.base + ":" + self.policy:
                return self.base_source
            raise AssertionError(f"unexpected git show: {args[1]!r}")
        self.assertIn(args[0], ("cat-file", "merge-base"))

    def test_workflow_uses_no_secrets_and_no_rigid_test_counts(self):
        text = Path(self.workflow).read_text(encoding="utf8")
        self.assertNotIn("CATALOG_APPROVAL_BUNDLE", text)
        self.assertNotRegex(text, r"(?i)\bsecrets\b")
        self.assertNotIn("SCRIPTS_MIN_TESTS", text)
        self.assertNotIn("ssh-keygen", text)
        self.assertEqual(text.count("scripts/tests"), 1)
        self.assertIn("labeled", text)
        self.assertIn("unlabeled", text)
        self.assertIn("issues: read", text)
        self.assertIn("pull-requests: read", text)
        self.assertIn("${{ github.token }}", text)
        self.assertNotIn(": write", text)

    def test_data_pr_allows_handoff_and_blocks_code_or_ci_mixing(self):
        self.paths = [
            guard.CATALOG,
            "public/images/cars/new-car-2026.webp",
            "public/images/evidence/new-car-2026/01-biw.webp",
            "docs/HANDOFF.md",
        ]
        with patch.dict(os.environ, {"EVENT_NAME": "pull_request", "PR_LABELS": "[]", "GITHUB_STEP_SUMMARY": ""}):
            self.gate(self.base, self.head)
        self.run.assert_called_once()
        cmd = self.run.call_args.args[0]
        self.assertEqual(cmd[1:], ["-I", "-B", "-X", "utf8", "-", "compare", self.base, self.head])

        for bad in (
            [guard.CATALOG, "src/App.tsx"],
            [guard.CATALOG, ".github/workflows/ci.yml"],
            [guard.CATALOG, "scripts/catalog_guard.py"],
            [guard.CATALOG, "AGENTS.md"],
            [guard.CATALOG, "docs/development/approvals.md"],
            ["public/images/evidence/tests/a.webp"],
            ["public/images/cars/Upper.webp"],
            ["public/images/cars/vw-id.4.webp"],
            ["public/images/evidence/car/detail.v2.webp"],
            ["src/data/extra.json"],
        ):
            self.paths = bad
            self.run.reset_mock()
            with self.subTest(bad=bad), self.assertRaisesRegex(SystemExit, "Separate policy and catalog changes"):
                self.gate(self.base, self.head)
            self.run.assert_not_called()

    def test_label_and_push_pass_allow_manual_review_and_summary_file(self):
        self.paths = [guard.CATALOG, "docs/HANDOFF.md"]
        self._mock_api()
        with tempfile.TemporaryDirectory() as tmp:
            summary_path = str(Path(tmp) / "summary.md")
            with patch.dict(os.environ, self._pr_env(GITHUB_STEP_SUMMARY=summary_path)), patch("builtins.print"):
                self.gate(self.base, self.head)
            cmd = self.run.call_args.args[0]
            self.assertIn("--allow-manual-review", cmd)
            self.assertIn("--summary-file", cmd)
            self.assertIn(summary_path, cmd)
            self.assertIn(self.pr_head[:12], Path(summary_path).read_text(encoding="utf-8"))

        self.run.reset_mock()
        with patch.dict(os.environ, self._pr_env(PR_LABELS=json.dumps(["other-label"]))):
            self.gate(self.base, self.head)
        self.assertNotIn("--allow-manual-review", self.run.call_args.args[0])

        self.run.reset_mock()
        with patch.dict(os.environ, {"EVENT_NAME": "push", "PR_LABELS": "", "GITHUB_STEP_SUMMARY": ""}):
            self.gate(self.base, self.head)
        self.assertIn("--allow-manual-review", self.run.call_args.args[0])

    def test_pr_label_binding_blocks_synchronize_and_post_label_mutations(self):
        # 1. synchronize event MUST always block even when label already exists on PR.
        self._mock_api()
        ok, notice = self.evaluate_label(self._pr_env(EVENT_ACTION="synchronize"))
        self.assertFalse(ok)
        self.assertIn("synchronize", notice)
        self.assertIn("重新添加", notice)

        # 2. New commit pushed AFTER labeled event MUST block.
        self._mock_api(timeline_pages=[[
            {"event": "committed", "sha": "9" * 40, "committer": {"date": "2026-12-25T10:00:00Z"}},
            {
                "event": "labeled",
                "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                "actor": {"login": "Kaga33"},
                "created_at": "2026-12-25T10:05:00Z",
            },
            {"event": "committed", "sha": self.pr_head, "committer": {"date": "2026-12-25T10:06:00Z"}},
        ]])
        ok, notice = self.evaluate_label(self._pr_env())
        self.assertFalse(ok)
        self.assertIn("committed", notice)

        # 3. Force push / base_ref_changed / reopened AFTER labeled event MUST block.
        for kind in ("head_ref_force_pushed", "base_ref_changed", "base_ref_force_pushed", "reopened"):
            with self.subTest(kind=kind):
                self._mock_api(timeline_pages=[[
                    {"event": "committed", "sha": self.pr_head, "committer": {"date": "2026-12-25T10:00:00Z"}},
                    {
                        "event": "labeled",
                        "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                        "actor": {"login": "Kaga33"},
                        "created_at": "2026-12-25T10:05:00Z",
                    },
                    {"event": kind, "created_at": "2026-12-25T10:06:00Z", "after": self.pr_head},
                ]])
                ok, notice = self.evaluate_label(self._pr_env())
                self.assertFalse(ok)
                self.assertIn(kind, notice)

        # 4. Label removed after last labeled MUST block.
        self._mock_api(timeline_pages=[[
            {"event": "committed", "sha": self.pr_head, "committer": {"date": "2026-12-25T10:00:00Z"}},
            {
                "event": "labeled",
                "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                "actor": {"login": "Kaga33"},
                "created_at": "2026-12-25T10:05:00Z",
            },
            {
                "event": "unlabeled",
                "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                "created_at": "2026-12-25T10:06:00Z",
            },
        ]])
        ok, _ = self.evaluate_label(self._pr_env())
        self.assertFalse(ok)

        # 5. Re-applying label AFTER a new commit / force-push succeeds across paginated timeline.
        self._mock_api(timeline_pages=[
            [
                {"event": "committed", "sha": "8" * 40, "committer": {"date": "2026-12-25T09:00:00Z"}},
                {
                    "event": "labeled",
                    "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                    "actor": {"login": "Kaga33"},
                    "created_at": "2026-12-25T09:05:00Z",
                },
                {"event": "head_ref_force_pushed", "created_at": "2026-12-25T09:10:00Z", "after": self.pr_head},
            ],
            [
                {
                    "event": "unlabeled",
                    "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                    "created_at": "2026-12-25T09:11:00Z",
                },
                {
                    "event": "labeled",
                    "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                    "actor": {"login": "Kaga33"},
                    "created_at": "2026-12-25T09:15:00Z",
                },
            ],
        ])
        ok, _ = self.evaluate_label(self._pr_env())
        self.assertTrue(ok)

        # 6. Live PR head mismatch or missing head.sha before label MUST block.
        self._mock_api(pr_head="4" * 40)
        self.assertFalse(self.evaluate_label(self._pr_env())[0])

        self._mock_api(timeline_pages=[[
            {"event": "committed", "sha": "7" * 40, "committer": {"date": "2026-12-25T10:00:00Z"}},
            {
                "event": "labeled",
                "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                "actor": {"login": "Kaga33"},
                "created_at": "2026-12-25T10:05:00Z",
            },
        ]])
        self.assertFalse(self.evaluate_label(self._pr_env())[0])

        # A fast local clock has no bearing on a push that GitHub recorded before the label.
        self._mock_api(timeline_pages=[[
            {"event": "committed", "sha": self.pr_head, "committer": {"date": "2026-12-25T10:09:00Z"}},
            {
                "event": "labeled",
                "label": {"name": guard.HIGH_RISK_REVIEW_LABEL},
                "actor": {"login": "Kaga33"},
                "created_at": "2026-12-25T10:05:00Z",
            },
        ]])
        self.assertTrue(self.evaluate_label(self._pr_env())[0])

    def test_label_needs_server_activity_for_exact_source_and_head_even_on_review(self):
        env = self._pr_env(EVENT_NAME="pull_request_review", EVENT_ACTION="submitted")
        event = {"ref": "refs/heads/test/catalog&one", "after": self.pr_head,
                 "timestamp": "2026-12-25T10:04:59Z", "activity_type": "branch_creation"}
        for kind in ("push", "force_push", "branch_creation", "pr_merge", "merge_queue_merge"):
            with self.subTest(kind=kind):
                self._mock_api(activity=[dict(event, activity_type=kind)], source="OtherOwner/fork")
                self.assertTrue(self.evaluate_label(env)[0])
        for activity in ([], {}, [None], [event, event], [dict(event, ref="refs/heads/main")],
                         [dict(event, after="8" * 40)], [dict(event, activity_type="branch_deletion")],
                         [dict(event, timestamp=None)], [dict(event, timestamp="2026-12-25T10:05:00Z")],
                         [dict(event, timestamp="2026-12-25T10:05:01Z")]):
            with self.subTest(activity=activity):
                self._mock_api(activity=activity)
                self.assertFalse(self.evaluate_label(env)[0])
        for changes in ({"labels": []}, {"updated_at": "2026-12-25T10:05:03Z"}, {"head": None}):
            with self.subTest(changes=changes):
                self._mock_api(on_recheck=changes)
                self.assertFalse(self.evaluate_label(env)[0])
        for source in (None, "Owner/..", "missing", "not/a/repo"):
            self._mock_api(source=source)
            self.assertFalse(self.evaluate_label(env)[0])
        for time in (None, "invalid", "2026-12-25T10:05:00"):
            self._mock_api(updated_at=time)
            self.assertFalse(self.evaluate_label(env)[0])
        self._mock_api(activity_status=403)
        self.assertFalse(self.evaluate_label(env)[0])
        self.ns["api_get"] = Mock(side_effect=IncompleteRead(b"private"))
        allowed, notice = self.evaluate_label(env)
        self.assertFalse(allowed)
        self.assertNotIn("private", notice)

    def test_missing_activity_cannot_skip_the_guard_or_block_unrelated_changes(self):
        self._mock_api(activity_status=403)
        self.paths = ["docs/development/project.md"]
        with patch.dict(os.environ, self._pr_env()), patch("builtins.print"):
            self.gate(self.base, self.head)
        self.run.assert_called_once()
        self.assertNotIn("--allow-manual-review", self.run.call_args.args[0])

    def test_pr_label_actor_permissions_and_fail_closed_boundaries(self):
        # admin and maintain pass; write/triage/read/none fail.
        for perm, role, expected in (
            ("admin", "admin", True),
            ("write", "maintain", True),
            ("write", "write", False),
            ("read", "triage", False),
            ("read", "read", False),
            ("none", "none", False),
        ):
            with self.subTest(perm=perm, role=role):
                self._mock_api(perm_data={"permission": perm, "role_name": role})
                ok, _ = self.evaluate_label(self._pr_env())
                self.assertEqual(ok, expected)

        # Restricted fork token (HTTP 403): personal repo owner passes; non-owner or org fails.
        self._mock_api(perm_status=403, perm_data={"message": "Resource not accessible by integration"})
        self.assertTrue(self.evaluate_label(self._pr_env(REPO_OWNER="Kaga33", REPO_OWNER_TYPE="User"))[0])
        self.assertFalse(self.evaluate_label(self._pr_env(REPO_OWNER="Kaga33", REPO_OWNER_TYPE="Organization"))[0])
        self.assertFalse(self.evaluate_label(self._pr_env(REPO_OWNER="OtherOwner", REPO_OWNER_TYPE="User"))[0])

        # Missing token, non-HTTPS API URL, cross-origin Link pagination, or API error fail closed.
        self._mock_api()
        self.assertFalse(self.evaluate_label(self._pr_env(GITHUB_TOKEN=""))[0])
        self.assertFalse(self.evaluate_label(self._pr_env(GITHUB_API_URL="http://api.github.com"))[0])

        def evil_link_api(url, token, api_root):
            if "/pulls/42" in url:
                head = {"sha": self.pr_head, "ref": "main", "repo": {"full_name": "Kaga33/safecar-atlas"}}
                return 200, {"head": head, "labels": [{"name": guard.HIGH_RISK_REVIEW_LABEL}],
                             "updated_at": "2026-12-25T10:05:00Z"}, {}
            return 200, [], {"Link": '<https://evil.example/timeline?page=2>; rel="next"'}

        self.ns["api_get"] = evil_link_api
        self.assertFalse(self.evaluate_label(self._pr_env())[0])

    def test_outstanding_changes_block_manual_review_without_requiring_self_approval(self):
        def review(uid, state):
            return {"user": {"id": uid}, "state": state}

        request = review(1, "changes_requested")
        cases = [
            ([[]], True),
            ([[request]], False),
            ([[request], [review(1, "COMMENTED"), review(1, "PENDING")]], False),
            ([[request, review(2, "APPROVED")]], False),
            ([[request, review(2, "CHANGES_REQUESTED")], [review(1, "APPROVED")]], False),
            ([[request], [review(1, "APPROVED")]], True),
            ([[review(1, "APPROVED"), request]], False),
            ([[review(1, "DISMISSED")]], True),
            ([[{"state": "CHANGES_REQUESTED", "user": None}]], False),
            ([[review(1, "UNKNOWN")]], False),
        ]
        for pages, expected in cases:
            with self.subTest(reviews=pages):
                self._mock_api(review_pages=pages)
                self.assertEqual(self.evaluate_label(self._pr_env())[0], expected)
        self._mock_api(review_status=403)
        self.assertFalse(self.evaluate_label(self._pr_env())[0])

    def test_review_events_refresh_the_gate_after_labeling(self):
        self.assertIn("pull_request_review:", Path(self.workflow).read_text(encoding="utf-8"))
        self.paths = [guard.CATALOG]
        for action, state, allowed in (
            ("submitted", "CHANGES_REQUESTED", False),
            ("edited", "CHANGES_REQUESTED", False),
            ("dismissed", "DISMISSED", True),
        ):
            self._mock_api(review_pages=[[{"user": {"id": 1}, "state": state}]])
            env = self._pr_env(EVENT_NAME="pull_request_review", EVENT_ACTION=action)
            with self.subTest(action=action), patch.dict(os.environ, env), patch("builtins.print"):
                self.gate(self.base, self.head)
                self.assertEqual("--allow-manual-review" in self.run.call_args.args[0], allowed)

    def test_transition_safe_when_base_guard_predates_new_flags(self):
        self.paths = [self.workflow, self.policy]
        self.base_source = b"legacy guard without new flags"
        self._mock_api()
        with patch.dict(os.environ, self._pr_env(GITHUB_STEP_SUMMARY="")), patch("builtins.print"):
            self.gate(self.base, self.head)
        cmd = self.run.call_args.args[0]
        self.assertNotIn("--allow-manual-review", cmd)
        self.assertNotIn("--summary-file", cmd)


class IsolatedGitGate(unittest.TestCase):
    def test_real_base_merge_handoff_manual_review_and_redline(self):
        """Unreferenced fixture objects only, in a disposable bare object store."""
        code = Path(WorkflowGate.workflow).read_text(encoding="utf8").split("<<'PY'\n", 1)[1]
        program = textwrap.dedent(code.split("\n          PY\n", 1)[0]).encode()
        data = json.loads(guard.git_files(guard.INITIAL, guard.CATALOG)[guard.CATALOG])
        with tempfile.TemporaryDirectory() as folder:
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            def git(*args, body=b""):
                return subprocess.check_output(["git", *args], cwd=folder, env=dict(env, GIT_TERMINAL_PROMPT="0"),
                                               input=body, timeout=60).decode().strip()

            git("init", "--bare", "--quiet")
            def tree(content):
                lines = []
                for name, value in content.items():
                    if isinstance(value, dict):
                        oid = tree(value)
                        entry = "040000 tree"
                    else:
                        oid = git("hash-object", "-w", "--stdin", body=value)
                        entry = "100644 blob"
                    lines.append(f"{entry} {oid}\t{name}\n")
                return git("mktree", body="".join(lines).encode())

            def fixture(label, parents=(), policy=Path(guard.__file__).read_bytes(), extra=None, catalog_obj=None):
                scripts_dir = Path(guard.__file__).resolve().parent
                content = {
                    "scripts": {
                        "catalog_guard.py": policy,
                        "shared_rules.py": (scripts_dir / "shared_rules.py").read_bytes(),
                        "shared_rules.json": (scripts_dir / "shared_rules.json").read_bytes(),
                    },
                    "src": {"data": {"cars.json": guard.encoded(data if catalog_obj is None else catalog_obj)}},
                }
                for path, blob in (extra or {}).items():
                    *dirs, name = path.split("/")
                    dest = content
                    for part in dirs:
                        dest = dest.setdefault(part, {})
                    dest[name] = blob
                root = tree(content)
                who = "Fixture <fixture@example.invalid> 1700000000 +0000"
                header = f"tree {root}\n" + "".join(f"parent {p}\n" for p in parents)
                body = f"{header}author {who}\ncommitter {who}\n\n{label}\n".encode()
                return git("hash-object", "-t", "commit", "-w", "--stdin", body=body)

            def gate(base, head, *, event="pull_request", action="labeled", labels=(), summary_path=""):
                run_env = dict(
                    env,
                    BASE_SHA=base,
                    TARGET_SHA=head,
                    EVENT_NAME=event,
                    EVENT_ACTION=action,
                    PR_NUMBER="42",
                    PR_HEAD_SHA=head,
                    PR_LABELS=json.dumps(list(labels)),
                    GITHUB_REPOSITORY="Kaga33/safecar-atlas",
                    GITHUB_API_URL="https://api.github.com",
                    GITHUB_TOKEN="",
                    GITHUB_STEP_SUMMARY=summary_path,
                )
                return subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-"], cwd=folder,
                                      env=run_env, input=program, capture_output=True, timeout=360)

            base = fixture("base")
            head = fixture("head", [base])
            good = gate(base, fixture("merge", [base, head]))
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertIn(b"PASS", good.stdout)
            policy_pr = gate(base, fixture("policy", [base], b"raise SystemExit(99)"))
            self.assertEqual(policy_pr.returncode, 0, policy_pr.stderr)
            self.assertNotEqual(gate("1" * 40, head).returncode, 0)
            self.assertNotEqual(gate(head, base).returncode, 0)

            # Ordinary unverified edit + image + docs/HANDOFF.md passes in one PR.
            ordinary_data = copy.deepcopy(data)
            car = next(c for c in ordinary_data["cars"] if c["verificationStatus"] == "unverified")
            car["keywords"].append("fixture")
            image = "public/images/cars/fixture.webp"
            sample = "public/images/cars/aito-m7-2022.webp"
            blob = guard.git_files(guard.INITIAL, sample)[sample]
            ordinary = gate(base, fixture("ordinary", [base], catalog_obj=ordinary_data,
                                          extra={image: blob, "docs/HANDOFF.md": b"# handoff\n"}))
            self.assertEqual(ordinary.returncode, 0, ordinary.stderr)
            self.assertIn(b"IMAGE_ADDED", ordinary.stdout)

            # Mixing data with business code or scripts is still blocked.
            mixed = gate(base, fixture("mixed", [base], catalog_obj=ordinary_data, extra={"src/App.tsx": b"// x"}))
            self.assertNotEqual(mixed.returncode, 0)
            self.assertIn(b"Separate policy", mixed.stderr)

            # Verified car field edit: blocked without label, and ALSO fails closed on PR if label lacks API proof or is synchronize.
            verified_data = copy.deepcopy(data)
            vcar = next(c for c in verified_data["cars"] if c["verificationStatus"] == "community-verified")
            vcar["groupAdvice"]["oneLiner"] = "人工核验修订测试文案"
            v_head = fixture("verified-edit", [base], catalog_obj=verified_data,
                             extra={"docs/HANDOFF.md": b"# verified edit\n"})
            summary_file = Path(folder) / "job-summary.md"
            blocked = gate(base, v_head, summary_path=str(summary_file))
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn(b"BLOCKED_REVIEW_REQUIRED", blocked.stdout)
            md_text = summary_file.read_text(encoding="utf-8")
            self.assertIn("VERIFIED_FIELD", md_text)
            self.assertIn(guard.HIGH_RISK_REVIEW_LABEL, md_text)

            unverified_label = gate(base, v_head, labels=[guard.HIGH_RISK_REVIEW_LABEL])
            self.assertNotEqual(unverified_label.returncode, 0)
            self.assertIn(b"BLOCKED_REVIEW_REQUIRED", unverified_label.stdout)

            sync_with_label = gate(base, v_head, action="synchronize", labels=[guard.HIGH_RISK_REVIEW_LABEL])
            self.assertNotEqual(sync_with_label.returncode, 0)
            self.assertIn(b"BLOCKED_REVIEW_REQUIRED", sync_with_label.stdout)

            # Post-merge push to protected main passes manual review item.
            pushed = gate(base, v_head, event="push")
            self.assertEqual(pushed.returncode, 0, pushed.stderr)
            self.assertIn(b"PASS_MANUAL_REVIEW", pushed.stdout)

            # Hard redline (report removal / car removal): STILL blocked even WITH label or on push!
            redline_data = copy.deepcopy(data)
            redline_data["cars"][0]["crashTests"].pop()
            r_head = fixture("report-removed", [base], catalog_obj=redline_data)
            for evt, lbls in (("pull_request", [guard.HIGH_RISK_REVIEW_LABEL]), ("push", [])):
                res = gate(base, r_head, event=evt, labels=lbls)
                self.assertNotEqual(res.returncode, 0)
                self.assertIn(b"BLOCKED_HARD_REDLINE", res.stdout)
                self.assertIn(b"REPORT_REMOVED", res.stdout)


class OptionAManualReviewGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = guard.git_files(guard.INITIAL, guard.CATALOG, guard.IMAGES)
        cls.old = guard.snapshot(cls.files, guard.INITIAL)
        cls.base_data = json.loads(cls.files[guard.CATALOG])

    def _snap(self, data):
        files = dict(self.files)
        files[guard.CATALOG] = guard.encoded(data)
        return guard.snapshot(files, None)

    def test_unknown_blocking_code_fails_closed_as_hard_redline(self):
        fake = [{"code": "FUTURE_UNKNOWN_CODE", "target": "x", "path": "y", "block": True}]
        hard, manual = guard.classify_blocking_changes(fake)
        self.assertEqual(len(hard), 1)
        self.assertEqual(manual, [])

    def test_car_removal_is_hard_redline_even_with_allow_manual_review(self):
        data = copy.deepcopy(self.base_data)
        data["cars"].pop()
        new = self._snap(data)
        changes = guard.compare(self.old, new)
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            with patch("builtins.print"):
                rc = guard.display(self.old, new, changes, False, allow_manual_review=True, summary_file=summary)
            self.assertEqual(rc, 1)
            md = summary.read_text(encoding="utf-8")
            self.assertIn("BLOCKED_HARD_REDLINE", md)
            self.assertIn("CAR_REMOVED_OR_RENAMED", md)

    def test_bulk_clear_five_cars_is_hard_redline_even_with_allow_manual_review(self):
        data = copy.deepcopy(self.base_data)
        unverified = [c for c in data["cars"] if c["verificationStatus"] == "unverified"
                      and c["hardware"]["airbags"].get("note")]
        for c in unverified[:5]:
            c["hardware"]["airbags"]["note"] = ""
        new = self._snap(data)
        changes = guard.compare(self.old, new)
        hard, _ = guard.classify_blocking_changes(changes)
        self.assertIn("BULK_CLEAR", [row["code"] for row in hard])
        with patch("builtins.print"):
            self.assertEqual(guard.display(self.old, new, changes, False, allow_manual_review=True), 1)

    def test_verified_single_field_edit_blocks_by_default_and_passes_with_manual_review(self):
        data = copy.deepcopy(self.base_data)
        vcar = next(c for c in data["cars"] if c["verificationStatus"] == "community-verified")
        vcar["hardware"]["airbags"]["note"] = "经官网配置表核对修订"
        new = self._snap(data)
        changes = guard.compare(self.old, new)
        hard, manual = guard.classify_blocking_changes(changes)
        self.assertEqual(hard, [])
        self.assertEqual([row["code"] for row in manual], ["VERIFIED_FIELD"])
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            with patch("builtins.print"):
                self.assertEqual(guard.display(self.old, new, changes, False, summary_file=summary), 1)
                self.assertEqual(guard.display(self.old, new, changes, False, allow_manual_review=True), 0)
            md = summary.read_text(encoding="utf-8")
            self.assertIn("BLOCKED_REVIEW_REQUIRED", md)
            self.assertIn(vcar["id"], md)
            self.assertIn("经官网配置表核对修订", md)
            self.assertNotIn("长字段值已按摘要长度截断", md)
            self.assertNotIn("未在摘要表展开", md)

    def test_summary_overflow_separates_manual_reviews_and_notes_truncation(self):
        # 85 manual review items + 2 hard redlines + 5 info items => 92 total, 80 shown, 12 omitted (7 manual + 5 info).
        hard_rows = [
            {"code": "REPORT_REMOVED", "target": f"hard-car-{i}", "path": "crashTests", "before": f"r-{i}", "block": True}
            for i in range(2)
        ]
        long_text = "长说明" * 60
        manual_rows = [
            {
                "code": "VERIFIED_FIELD",
                "target": f"verified-car-{i:03d}",
                "path": "groupAdvice.oneLiner",
                "before": "旧说明",
                "after": long_text if i == 0 else f"新说明-{i:03d}",
                "block": True,
            }
            for i in range(85)
        ]
        info_rows = [
            {"code": "FIELD", "target": f"info-car-{i}", "path": "price.note", "before": "a", "after": "b", "block": False}
            for i in range(5)
        ]
        md = guard.render_markdown_summary(
            self.old,
            self.old,
            [*info_rows, *manual_rows, *hard_rows],
            result="BLOCKED_HARD_REDLINE",
            allow_manual_review=False,
        )
        # Priority order: hard redlines before manual reviews, never mislabeling overflow as "常规差异未展开".
        self.assertLess(md.index("hard-car-0"), md.index("verified-car-000"))
        self.assertIn("硬红线 `2` 项 · 人工复核 `85` 项 · 常规变更 `5` 项", md)
        self.assertIn("另有 12 条差异未在摘要表展开（含 人工复核 `7` 项、常规变更 `5` 项）", md)
        self.assertNotIn("12 条常规差异未展开", md)
        self.assertIn("长字段值已按摘要长度截断", md)
        self.assertIn("catalog_guard.py compare origin/main --json", md)

        # >80 manual review items ONLY (zero hard redlines, zero normal items): must NOT say "常规".
        md_manual_only = guard.render_markdown_summary(
            self.old,
            self.old,
            manual_rows,
            result="BLOCKED_REVIEW_REQUIRED",
            allow_manual_review=False,
        )
        self.assertIn("另有 5 条差异未在摘要表展开（含 人工复核 `5` 项）", md_manual_only)
        self.assertNotIn("常规差异", md_manual_only)
        self.assertNotIn("常规变更 `5` 项", md_manual_only)

        # Overflow consisting strictly of normal INFO items labels them as 常规变更.
        many_infos = [
            {"code": "FIELD", "target": f"info-{i:03d}", "path": "price.note", "before": "a", "after": "b", "block": False}
            for i in range(85)
        ]
        md_info_only = guard.render_markdown_summary(
            self.old,
            self.old,
            many_infos,
            result="PASS",
            allow_manual_review=False,
        )
        self.assertIn("另有 5 条常规变更未在摘要表展开", md_info_only)


class Differences(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = guard.git_files(guard.INITIAL, guard.CATALOG, guard.IMAGES)
        cls.old = guard.snapshot(cls.files, guard.INITIAL)

    def setUp(self):
        self.new = self.files.copy()
        self.data = json.loads(self.files[guard.CATALOG])
        self.cars = self.data["cars"]
        self.verified = self.cars[0]
        self.unverified = [c for c in self.cars if c["verificationStatus"] == "unverified"]

    def changes(self):
        self.new[guard.CATALOG] = guard.encoded(self.data)
        return guard.compare(self.old, guard.snapshot(self.new, None))

    def blocked(self, code):
        found = [x for x in self.changes() if x["block"] and x["code"] == code]
        self.assertTrue(found, code)
        return found

    def test_snapshot_summary_requires_a_catalog_version(self):
        for metadata in ({}, {"version": True}, {"version": " "}):
            with self.subTest(metadata=metadata), self.assertRaisesRegex(ValueError, "catalog version"):
                guard.summary({**self.old, "metadata": metadata})
        self.assertEqual(guard.summary(self.old)["version"], self.data["version"])

    def test_85_reports_from_audit(self):
        mapped = {"li-auto-l6-2024", "xiaomi-su7-2024", "aito-m9-2024", "vw-passat-2024",
                  "zeekr-001-2024", "leapmotor-c16-2024", "tesla-model-y-2024",
                  "honda-civic-2023", "nissan-sylphy-2024"}
        for car in self.cars:
            if car["id"] not in mapped:
                car["crashTests"] = [t for t in car["crashTests"] if t["agency"] != "C-IASI"]
                car["referenceLinks"] = [r for r in car["referenceLinks"] if r["type"] != "ciasi"]
        lost = self.blocked("REPORT_REMOVED")
        self.assertEqual(len(lost), 85)
        self.assertEqual(len({item["target"] for item in lost}), 84)
        self.assertEqual(len(self.blocked("LINK_REMOVED")), 85)
        self.check_rejected_cli("REPORT_REMOVED", 85)

    def check_rejected_cli(self, code, number):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name, blob in self.new.items():
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(blob)
            # Resolve only the reference via Git. Read the candidate from the temporary copy.
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", guard.__file__, "compare",
                                     guard.INITIAL, "--json"], cwd=root, capture_output=True,
                                    stdin=subprocess.DEVNULL, timeout=300,
                                    env={**os.environ, "GIT_DIR": guard.git("rev-parse", "--absolute-git-dir").decode().strip()})
            self.assertEqual(result.returncode, 1, result.stderr)
            report = json.loads(result.stdout)
            self.assertTrue(report["result"].startswith("BLOCKED_"), report["result"])
            self.assertEqual(sum(i["code"] == code for i in report["changes"]), number)

    def test_one_report_each_agency(self):
        for agency in self.old["agencyCounts"]:
            car = next(c for c in self.unverified if any(t["agency"] == agency for t in c["crashTests"]))
            record = next(t for t in car["crashTests"] if t["agency"] == agency)
            car["crashTests"].remove(record)
            self.assertEqual([i["before"] for i in self.blocked("REPORT_REMOVED")], [guard.report_key(record)])
            if agency == "C-IASI":
                self.check_rejected_cli("REPORT_REMOVED", 1)
            car["crashTests"].append(record)

    def test_candidate_approval_flag_cannot_authorize(self):
        self.data["approved"] = True
        self.verified["hardware"]["airbags"]["baseCount"] += 1
        self.blocked("VERIFIED_FIELD")
        self.verified["hardware"]["airbags"]["baseCount"] += 1
        self.blocked("VERIFIED_FIELD")

    def test_missing_url(self):
        self.verified["crashTests"][0].pop("reportUrl")
        self.blocked("REPORT_URL_MISSING")

    def test_link_only(self):
        self.verified["referenceLinks"].pop()
        self.blocked("LINK_REMOVED")

    def test_reassigned_equal_counts(self):
        a, b = [c for c in self.unverified if len(c["crashTests"]) == 1][:2]
        a["crashTests"], b["crashTests"] = b["crashTests"], a["crashTests"]
        self.assertEqual(len(self.blocked("REPORT_REASSIGNED")), 2)

    def test_shared(self):
        self.assertFalse(any(row["block"] for row in self.changes()))
        record = next(t for c in self.cars for t in c["crashTests"] if guard.report_key(t) == "Euro-NCAP:1021")
        self.unverified[0]["crashTests"].append(record)
        self.blocked("REPORT_REASSIGNED")

    def test_duplicate_identity(self):
        self.verified["crashTests"] *= 2
        with self.assertRaisesRegex(ValueError, "duplicate report"):
            self.changes()

    def test_report_revision(self):
        self.verified["crashTests"][0]["protocolVersion"] = "fixture"
        self.blocked("REPORT_CHANGED")

    def test_rename_and_removal(self):
        self.unverified[0]["id"] = "new-fixture-id"
        self.blocked("CAR_REMOVED_OR_RENAMED")
        self.cars.pop()
        self.assertEqual(len(self.blocked("CAR_REMOVED_OR_RENAMED")), 2)

    def test_image_content_and_removal(self):
        path = "public" + self.verified["evidenceImages"][0]["url"].split("?")[0]
        self.new[path] = b"other"
        self.blocked("IMAGE_REPLACED")
        self.new.pop(path)
        self.blocked("IMAGE_REMOVED")
        self.verified["evidenceImages"].pop(0)
        self.blocked("EVIDENCE_REMOVED")
        self.blocked("IMAGE_REMOVED")

    def test_verified(self):
        self.verified["hardware"]["airbags"]["baseCount"] += 1
        self.blocked("VERIFIED_FIELD")
        for key in ("verifiedAt", "verificationSource", "verificationStatus", "contributors"):
            value = self.verified.pop(key)
            self.blocked("VERIFICATION")
            self.verified[key] = value

    def test_low_volume_safety_change_reported(self):
        car = self.unverified[0]
        car["hardware"]["airbags"]["baseCount"] += 1
        changes = self.changes()
        self.assertFalse(any(i["block"] for i in changes))
        self.assertEqual([(i["code"], i["path"]) for i in changes],
                         [("SAFETY", "hardware.airbags.baseCount")])
        self.assertEqual(car["verificationStatus"], "unverified")

    def test_ordinary_addition(self):
        added = copy.deepcopy(next(c for c in self.unverified if not c["crashTests"]))
        added["id"] = "fixture-new"
        self.cars.append(added)
        result = self.changes()
        self.assertFalse(any(i["block"] for i in result))
        self.assertIn("NEW_SAFETY", [i["code"] for i in result])

    def test_bulk_and_clear(self):
        for car in self.unverified[:5]:
            car["hardware"]["airbags"]["baseCount"] = 0
        self.blocked("BULK_CLEAR")
        for car in self.unverified[5:9]:
            car["hardware"]["airbags"]["baseCount"] += 1
        self.blocked("BULK_SAFETY")

    def test_formatting_only(self):
        self.assertEqual([i["code"] for i in self.changes()], ["FORMATTING"])

    def test_reorder(self):
        self.cars.reverse()
        self.assertEqual([i["code"] for i in self.changes()], ["ORDER"])

    def test_report_container_and_elements(self):
        car = next(c for c in self.cars if not c["crashTests"] and c["id"] in self.old["verified"])
        for invalid in ({}, "", None, [None], [42], [{}]):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                car["crashTests"] = invalid
                self.changes()

    def test_other_containers(self):
        for key in ("hardware", "price", "referenceLinks", "groupAdvice", "safetyTags",
                    "keywords", "contributors", "evidenceImages"):
            with self.subTest(key=key), patch.dict(self.verified, {key: ""}), self.assertRaises(ValueError):
                self.changes()

    def test_required_report_scores(self):
        for key in ("summary", "iihsSummary", "ncapScores"):
            report = next(t for c in self.cars for t in c["crashTests"] if key in t)
            for invalid in ([], {}, None):
                with self.subTest(key=key, value=invalid), patch.dict(report, {key: invalid}), self.assertRaises(ValueError):
                    self.changes()

    def test_unexplained_digest_change_is_not_formatting(self):
        other = dict(self.old, rawSha256="a" * 64, jsonSha256="b" * 64)
        changes = guard.compare(self.old, other)
        self.assertTrue(any(i["block"] for i in changes))
        self.assertNotIn("FORMATTING", [i["code"] for i in changes])

    def test_verified_report_reorder(self):
        car = next(c for c in self.cars if len(c["crashTests"]) > 1 and c["id"] in self.old["verified"])
        car["crashTests"].reverse()
        self.blocked("REPORT_ORDER_OR_SET")

    def test_history_reorder(self):
        car = next(c for c in self.unverified if sum(t["agency"] == "C-IASI" for t in c["crashTests"]) > 1)
        car["crashTests"].reverse()
        self.blocked("REPORT_ORDER_OR_SET")

    def test_bulk_report_reorder(self):
        for car in self.unverified:
            car["crashTests"].reverse()
        self.assertEqual(len(self.blocked("BULK_SAFETY")[0]["after"]), 59)

    def test_iihs_equivalence_and_duplicate(self):
        car, record = next((c, t) for c in self.unverified for t in c["crashTests"]
                           if t["agency"] == "IIHS" and "/volvo/" in t["reportUrl"])
        alias = dict(record, reportUrl=record["reportUrl"].replace("/volvo/", "/%76olvo/") + "/")
        self.assertEqual(guard.report_key(alias), guard.report_key(record))
        next(c for c in self.unverified if not c["crashTests"])["crashTests"].append(alias)
        self.assertEqual(self.blocked("REPORT_REASSIGNED")[0]["after"]["reportUrl"], alias["reportUrl"])
        car["crashTests"].append(alias)
        with self.assertRaisesRegex(ValueError, "duplicate report"):
            self.changes()

    def test_iihs_bad_url(self):
        url = "https://www.iihs.org/ratings/vehicle/volvo/xc60-4-door-suv/2024"
        for invalid in [url.replace("volvo", slug) for slug in ("", ".", "%2e.", "a%2Fb", "a%3Fb", "a%b", "a+b")] + [
                url + "//", url + "?other", url + "#other", url.replace("org/", "org.example/"),
                url.replace("https", "http"), url.replace("volvo", "vo\nlvo")]:
            with self.subTest(url=invalid):
                self.assertIn(":url:", guard.report_key({"agency": "IIHS", "reportUrl": invalid}))

    def test_iihs_path_case_requires_review(self):
        record = next(t for c in self.cars for t in c["crashTests"]
                      if t["agency"] == "IIHS" and "/volvo/" in t["reportUrl"])
        dest = next(c for c in self.unverified if not c["crashTests"])
        url = record["reportUrl"]
        host_case = dict(record, reportUrl=url.replace("www.iihs.org", "WWW.IIHS.ORG"))
        self.assertEqual(guard.report_key(host_case), guard.report_key(record))
        for original, variant in (("volvo", "Volvo"), ("volvo", "%56olvo"), ("xc60", "XC60")):
            with self.subTest(variant=variant):
                dest["crashTests"] = [dict(record, reportUrl=url.replace(original, variant))]
                self.blocked("UNRECOGNIZED_REPORT_URL")

    def test_historical_report_insert_affecting_comparison(self):
        tests = next(c["crashTests"] for c in self.unverified if len(c["crashTests"]) == 1
                     and c["crashTests"][0]["agency"] == "C-IASI")
        prior = tests[0]
        extra = dict(prior, testYear=prior["testYear"] - 1,
                     reportUrl="https://www.ciasi.org.cn/products/show-99999999.html")
        tests.append(extra)
        self.assertFalse(any(i["block"] for i in self.changes()))
        tests.reverse()
        self.assertIn("comparison", [i["path"] for i in self.blocked("PREFERRED_REPORT_CHANGED")])
        tests.reverse()
        extra["testYear"] = prior["testYear"] + 1
        self.assertIn("primary", [i["path"] for i in self.blocked("PREFERRED_REPORT_CHANGED")])

    def test_primary_report_tie_priority_and_first_addition(self):
        tests = next(c["crashTests"] for c in self.unverified if len(c["crashTests"]) == 1
                     and c["crashTests"][0]["agency"] == "C-NCAP")
        extra = dict(tests[0], reportUrl="https://www.c-ncap.org.cn/evaluation/fixture")
        tests.append(extra)
        self.assertFalse(any(i["block"] for i in self.changes()))
        tests.reverse()
        self.blocked("PREFERRED_REPORT_CHANGED")
        tests.remove(extra)
        empty = next(c for c in self.unverified if not c["crashTests"])
        empty["crashTests"].append(extra)
        self.assertFalse(any(i["block"] for i in self.changes()))
        ciasi = next(t for c in self.cars for t in c["crashTests"] if t["agency"] == "C-IASI")
        tests.append(dict(ciasi, reportUrl="https://www.ciasi.org.cn/products/show-99999999.html"))
        self.blocked("PREFERRED_REPORT_CHANGED")

    def test_mixed_zero_and_categories(self):
        bodies = [c["hardware"]["bodyStructure"] for c in self.unverified
                  if c["hardware"]["bodyStructure"]["highStrengthSteelRatio"]]
        for body, zero in zip(bodies, (0, 0.0, -0.0, 0, 0)):
            body["highStrengthSteelRatio"] = zero
        self.blocked("BULK_CLEAR")
        categories = {guard.clear_kind(x) for x in (guard.ABSENT, False, 0, None, "", [], {})}
        self.assertEqual(len(categories), 7)
        self.assertNotIn(None, categories)
        self.assertIsNone(guard.clear_kind(True))

    def test_safety_parent_and_leaf_types(self):
        hw = next(c["hardware"] for c in self.unverified if c["hardware"]["batterySafety"])
        for obj, key, invalid in ((hw, "batterySafety", []), (hw, "airbags", False),
                                  (hw["seatbelts"], "rear", []), (hw["airbags"], "baseCount", False),
                                  (hw["activeSafety"], "aebStandard", 0)):
            with self.subTest(key=key), patch.dict(obj, {key: invalid}), self.assertRaises(ValueError):
                self.changes()
        with patch.dict(hw, {"batterySafety": None}):
            self.blocked("SAFETY_FIELD_REMOVED")
        with patch.dict(hw["bodyStructure"], {"hotFormedSteelRatio": None}):
            self.assertFalse(any(i["block"] for i in self.changes()))
        with patch.dict(hw["batterySafety"]):
            del hw["batterySafety"]["chemistry"]
            with self.assertRaisesRegex(ValueError, "chemistry"):
                self.changes()
        del hw["batterySafety"]["cellSupplier"]
        self.blocked("SAFETY_FIELD_REMOVED")

    def test_battery_required_fields_and_nullable_structure(self):
        hw = next(c["hardware"] for c in self.unverified if c["hardware"]["batterySafety"] is None)
        spec = next(c["hardware"]["batterySafety"] for c in self.unverified if c["hardware"]["batterySafety"])
        required = {k: spec[k] for k in ("chemistry", "packProtection")}
        for invalid in ({}, {"chemistry": spec["chemistry"]}, {"packProtection": spec["packProtection"]},
                        dict(required, chemistry=False), dict(required, packProtection=[]),
                        dict(required, cellSupplier=0), dict(required, note=None)):
            with self.subTest(value=invalid), patch.dict(hw, batterySafety=invalid), self.assertRaises(ValueError):
                self.changes()
        with patch.dict(hw, batterySafety=required):
            self.assertFalse(any(i["block"] for i in self.changes()))



class Baseline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = guard.git_files(guard.INITIAL, guard.CATALOG, guard.IMAGES)
        cls.old = guard.snapshot(cls.files, guard.INITIAL)

    def test_original_inventory(self):
        s = self.old
        self.assertEqual((len(s["cars"]), len(s["verified"]), len(s["images"]),
                          sum(map(len, s["links"].values()))), (161, 14, 211, 248))
        self.assertEqual(s["agencyCounts"], {"C-IASI": 95, "C-NCAP": 80, "IIHS": 27, "Euro-NCAP": 34})
        self.assertEqual(len(s["reports"]), 235)
        self.assertFalse([k for k in s["reports"] if ":url:" in k])
        self.assertEqual(set(s["reports"]["Euro-NCAP:1021"]), {"vw-passat-2024", "vw-magotan-2024"})
        for cid, car in s["cars"].items():
            self.assertEqual(car["url"], "https://www.safecar.dpdns.org/?car=" + cid)
        self.assertEqual(s, guard.read_snapshot(guard.INITIAL))

    def test_newlines(self):
        files = self.files.copy()
        files[guard.CATALOG] = files[guard.CATALOG].replace(b"\n", b"\r\n")
        other = guard.snapshot(files, guard.INITIAL)
        self.assertNotEqual(other["rawSha256"], self.old["rawSha256"])
        self.assertEqual(other["jsonSha256"], self.old["jsonSha256"])

    def test_private_and_unsafe_names(self):
        self.assertTrue(backup.allowed("scripts/shared_rules.json"))
        self.assertTrue(backup.allowed("scripts/shared_rules.py"))
        self.assertTrue(backup.allowed("scripts/requirements-test.txt"))
        for name in ("inbox/1.csv", ".env", ".git/config", "private.key", ".edgeone/token",
                     "public/images/cars/a.csv", "src/data/private.json", "scripts/private.zip",
                     "requirements.txt", "scripts/requirements-extra.txt", "scripts/approver.key"):
            self.assertFalse(backup.allowed(name))
        for name in ("../README.md", "/README.md", "C:/README.md", "src/../README.md",
                     "src\\..\\README.md", "NUL", "public/images/cars/a.webp:extra"):
            with self.assertRaises(ValueError):
                backup.allowed(name)

    def test_private_output_rejects_other_worktrees_before_writing(self):
        repo_root = Path(__file__).resolve().parents[2].resolve()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for kind in ("checkout", "linked"):
                other = root / kind
                nested = other / "nested"
                nested.mkdir(parents=True)
                marker = other / ".git"
                marker.mkdir() if kind == "checkout" else marker.touch()
                with self.subTest(kind=kind), self.assertRaises(ValueError):
                    guard.check_output_location(nested / "synthetic.json", repo_root)
                self.assertEqual(list(nested.iterdir()), [])
            ordinary = root / "outside.json"
            self.assertEqual(guard.check_output_location(ordinary, repo_root), ordinary)

    def test_reserved_names_on_windows_and_posix_even_without_313_ntpath(self):
        for implementation in (guard.ntpath, object()):
            with patch.object(guard, "ntpath", implementation):
                for part in ("Nul", "conin$.log", "CONOUT$", "pRn .png", "AUX", "COM¹", "lpt².bin",
                             "com9.log", "LPT3", "name.", "name ", "bad?", "bad*", "bad|", "bad\x01"):
                    with self.subTest(part=part), self.assertRaises(ValueError):
                        guard.check_path(f"public/images/{part}/a.webp")
                for part in ("content", "lpt20", "auxiliary", "com0", "index", ".gitignore"):
                    guard.check_path(f"docs/{part}")

    def test_workbench_allowlist_and_private_runtime_rejection(self):
        for good in (
            "src/workbench/WorkbenchApp.tsx",
            "src/workbench/api.ts",
            "src/workbench/stateHelpers.ts",
            "src/workbench/components/StructuredDiffView.tsx",
            "src/workbench/__tests__/workbench.test.ts",
            "workbench_server/__init__.py",
            "workbench_server/service.py",
            "workbench_server/tests/__init__.py",
            "workbench_server/tests/test_workbench_e2e.py",
        ):
            self.assertTrue(backup.allowed(good), f"expected allowlist to permit {good}")

        for bad in (
            "workbench_server/workbench.sqlite3",
            "workbench_server/workbench.sqlite3-wal",
            "workbench_server/workbench.sqlite3-shm",
            "workbench_server/workbench.db",
            "workbench_server/audit_anchor.json",
            "workbench_server/release_ledger.json",
            "workbench_server/staging/abc.webp",
            "workbench_server/exports/export-sub_1-v1/src/data/cars.json",
            "workbench_server/exports/bundle.zip",
            "workbench_server/runtime/state.sqlite3",
            "workbench_server/server.lock",
            "workbench_server/audit_anchor.lock",
            "workbench_server/release_ledger.lock",
            "workbench_server/.workbench_hmac.key",
            "workbench_server/trusted_rules/catalog_guard.py",
            "workbench_server/temp.tmp",
            "workbench_server/.env",
            "workbench_server/.hidden.py",
            "workbench_server/__pycache__/service.cpython-314.pyc",
            "src/workbench/.env.ts",
            "src/workbench/private.json",
            "src/workbench/staging/a.webp",
            "src/workbench/workbench.sqlite3",
            "src/workbench/nested/deep/file.ts",
        ):
            self.assertFalse(backup.allowed(bad), f"expected allowlist to reject {bad}")

    def test_backup_and_restore_includes_workbench_dirs_and_rejects_runtime_db(self):
        base_files = backup.source(guard.INITIAL)
        wb_tracked = {
            "src/workbench/WorkbenchApp.tsx": Path("src/workbench/WorkbenchApp.tsx").read_bytes(),
            "src/workbench/components/SessionBar.tsx": Path("src/workbench/components/SessionBar.tsx").read_bytes(),
            "src/workbench/__tests__/workbench.test.ts": Path("src/workbench/__tests__/workbench.test.ts").read_bytes(),
            "workbench_server/__init__.py": Path("workbench_server/__init__.py").read_bytes(),
            "workbench_server/service.py": Path("workbench_server/service.py").read_bytes(),
            "workbench_server/tests/test_workbench_e2e.py": Path("workbench_server/tests/test_workbench_e2e.py").read_bytes(),
        }
        base_files.update(wb_tracked)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            repo = root / "bare.git"
            out = root / "backups"
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env["GIT_DIR"] = str(repo)
            env["GIT_TERMINAL_PROMPT"] = "0"
            repo.mkdir()
            subprocess.check_output(["git", "init", "--bare", "--quiet"], cwd=repo, env=env,
                                    stdin=subprocess.DEVNULL, timeout=60)

            def git_cmd(*args, body=b""):
                return subprocess.check_output(["git", *args], cwd=repo, env=dict(env, GIT_TERMINAL_PROMPT="0"),
                                               input=body, timeout=60).decode().strip()

            def build_tree(node):
                rows = []
                for name, val in sorted(node.items()):
                    if isinstance(val, dict):
                        oid = build_tree(val)
                        rows.append(f"040000 tree {oid}\t{name}\n")
                    else:
                        oid = git_cmd("hash-object", "-w", "--stdin", body=val)
                        rows.append(f"100644 blob {oid}\t{name}\n")
                return git_cmd("mktree", body="".join(rows).encode())

            def commit_files(files_map, msg):
                nested = {}
                for path_str, content in files_map.items():
                    *dirs, leaf = path_str.split("/")
                    cur = nested
                    for part in dirs:
                        cur = cur.setdefault(part, {})
                    cur[leaf] = content
                tree_oid = build_tree(nested)
                who = "Fixture <fixture@example.invalid> 1700000000 +0000"
                return git_cmd(
                    "hash-object", "-t", "commit", "-w", "--stdin",
                    body=f"tree {tree_oid}\nauthor {who}\ncommitter {who}\n\n{msg}\n".encode(),
                )

            good_rev = commit_files(base_files, "with workbench source dirs")
            worker = (
                "import sys, zipfile; from pathlib import Path; "
                "sys.path.insert(0, 'scripts'); "
                "import backup_catalog as b; "
                "rev, out = sys.argv[1], Path(sys.argv[2]); "
                "arc = b.create(out, rev); "
                "zf = zipfile.ZipFile(arc / 'source.zip'); "
                "names = set(zf.namelist()); "
                "assert 'src/workbench/WorkbenchApp.tsx' in names; "
                "assert 'workbench_server/service.py' in names; "
                "assert 'workbench_server/tests/test_workbench_e2e.py' in names; "
                "zf.close(); b.rehearse(arc, rev)"
            )
            res = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", "-c", worker, good_rev, str(out)],
                env=env, capture_output=True, check=True, stdin=subprocess.DEVNULL, timeout=300,
            )
            self.assertIn(b"RESTORE_PASS", res.stdout)

            # Adding a private runtime SQLite file into a commit MUST cause backup.create() to fail closed!
            bad_files = dict(base_files)
            bad_files["workbench_server/workbench.sqlite3"] = b"SQLite format 3\x00"
            bad_rev = commit_files(bad_files, "polluted with private sqlite")
            bad_worker = (
                "import sys; from pathlib import Path; "
                "sys.path.insert(0, 'scripts'); "
                "import backup_catalog as b; "
                "b.create(Path(sys.argv[2]), sys.argv[1])"
            )
            bad_res = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", "-c", bad_worker, bad_rev, str(out)],
                env=env, capture_output=True, check=False, stdin=subprocess.DEVNULL, timeout=120,
            )
            self.assertNotEqual(bad_res.returncode, 0)
            self.assertIn(b"allowlist", bad_res.stderr)

    @contextlib.contextmanager
    def _lockfile_repo(self):
        lock_path = "scripts/requirements-test.txt"
        lock_bytes = Path(lock_path).read_bytes()
        base_files = backup.source(guard.INITIAL)
        base_files[lock_path] = lock_bytes
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            repo = root / "bare.git"
            out = root / "backups"
            env = dict(os.environ, GIT_DIR=str(repo))

            def git_cmd(*args, body=b""):
                return subprocess.check_output(["git", *args], cwd=repo, env=dict(env, GIT_TERMINAL_PROMPT="0"),
                                               input=body, timeout=60).decode().strip()

            repo.mkdir()
            git_cmd("init", "--bare", "--quiet")

            def build_tree(node):
                rows = []
                for name, val in sorted(node.items()):
                    if isinstance(val, dict):
                        oid = build_tree(val)
                        rows.append(f"040000 tree {oid}\t{name}\n")
                    else:
                        oid = git_cmd("hash-object", "-w", "--stdin", body=val)
                        rows.append(f"100644 blob {oid}\t{name}\n")
                return git_cmd("mktree", body="".join(rows).encode())

            nested = {}
            for path_str, content in base_files.items():
                *dirs, leaf = path_str.split("/")
                cur = nested
                for part in dirs:
                    cur = cur.setdefault(part, {})
                cur[leaf] = content
            tree_oid = build_tree(nested)
            who = "Fixture <fixture@example.invalid> 1700000000 +0000"
            rev = git_cmd(
                "hash-object", "-t", "commit", "-w", "--stdin",
                body=f"tree {tree_oid}\nauthor {who}\ncommitter {who}\n\nwith lockfile\n".encode(),
            )
            yield repo, rev, out

    def _verify_lockfile_backup(self, rev, out):
        lock_path = "scripts/requirements-test.txt"
        lock_bytes = Path(lock_path).read_bytes()
        archive_dir = backup.create(Path(out), rev)
        with zipfile.ZipFile(archive_dir / "source.zip") as zf:
            self.assertIn(lock_path, zf.namelist())
            self.assertEqual(zf.read(lock_path), lock_bytes)
        hashes = (archive_dir / "files.sha256").read_text(encoding="utf8").splitlines()
        self.assertIn(f"{guard.digest(lock_bytes)}  {lock_path}", hashes)
        backup.rehearse(archive_dir, rev)

    @staticmethod
    def _run_lockfile_backup(repo, rev, out):
        # Only the worker receives the temporary repository. Never rewrite the caller's environment.
        worker = ("import sys; sys.path.insert(0, 'scripts/tests'); "
                  "from test_catalog_guard import Baseline; "
                  "Baseline()._verify_lockfile_backup(*sys.argv[1:])")
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c", worker, rev, str(out)],
            env=dict(os.environ, GIT_DIR=str(repo)), capture_output=True, check=True,
            stdin=subprocess.DEVNULL, timeout=300,
        )
        return result.stdout

    def test_backup_and_restore_includes_requirements_lockfile(self):
        with self._lockfile_repo() as (repo, rev, out):
            self.assertIn(b"RESTORE_PASS", self._run_lockfile_backup(repo, rev, out))

    def _check_git_inheritance(self, repo, rev, out):
        # Inherit the native environment without passing Python's cached mapping back to the probe.
        probe = ("import json, os; print(json.dumps([os.getenv(k) for k in "
                 "('GIT_DIR', 'GIT_CONFIG_COUNT', 'GIT_CONFIG_KEY_0', 'GIT_CONFIG_VALUE_0')]))")

        def observe():
            inherited = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8", "-c", probe],
                                                stdin=subprocess.DEVNULL, timeout=60)
            git = subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True,
                                 env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), stdin=subprocess.DEVNULL, timeout=60)
            return json.loads(inherited), git.returncode, git.stdout, git.stderr

        original = os.environ.get("GIT_DIR")
        before = observe()
        self.assertEqual(before[0], [original, "1", "safecar.testMarker", ""])
        if original != "":
            self.assertEqual(before[1], 0, before[3])
        self.assertIn(b"RESTORE_PASS", self._run_lockfile_backup(repo, rev, out))
        self.assertEqual(observe(), before)
        # A missing fixture revision must fail in the worker and propagate to its caller.
        with self.assertRaises(subprocess.CalledProcessError) as failed:
            self._run_lockfile_backup(repo, "0" * 40, out)
        self.assertNotEqual(failed.exception.returncode, 0)
        self.assertEqual(observe(), before)
        if original != "":
            suite = unittest.TestSuite([Baseline("test_original_inventory")])
            result = suite.run(unittest.TestResult())
            self.assertEqual(result.testsRun, 1)
            self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
        print("GIT_ENV_SUBPROCESS_OK", repr(original), before[1])

    def test_backup_lockfile_preserves_git_env_in_subprocess(self):
        script = ("import sys; sys.path.insert(0, 'scripts/tests'); "
                  "from test_catalog_guard import Baseline; "
                  "Baseline()._check_git_inheritance(*sys.argv[1:])")
        project_git = guard.git("rev-parse", "--absolute-git-dir").decode().strip()
        with self._lockfile_repo() as (repo, rev, out):
            for original in (None, "", project_git):
                with self.subTest(git_dir=original):
                    env = dict(os.environ, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safecar.testMarker",
                               GIT_CONFIG_VALUE_0="")
                    if original is None:
                        env.pop("GIT_DIR", None)
                    else:
                        env["GIT_DIR"] = original
                    res = subprocess.run(
                        [sys.executable, "-I", "-B", "-X", "utf8", "-c", script, str(repo), rev, str(out)],
                        env=env, capture_output=True, encoding="utf8", stdin=subprocess.DEVNULL, timeout=420,
                    )
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertIn(f"GIT_ENV_SUBPROCESS_OK {original!r} ", res.stdout)

    def test_exclusive_backups_and_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            first = backup.create(base, guard.INITIAL)
            original = (first / "source.zip").read_bytes()
            second = backup.create(base, guard.INITIAL)
            self.assertNotEqual(first, second)
            self.assertEqual(original, (first / "source.zip").read_bytes())
            with (second / "source.zip").open("ab") as stream:
                stream.write(b"changed")
            with self.assertRaisesRegex(ValueError, "archive digest"):
                backup.rehearse(second, guard.INITIAL)

    def test_missing_restore_dependencies(self):
        names = guard.git("ls-tree", "-rz", "--name-only", guard.INITIAL).split(b"\0")
        for name in (b"scripts/validate_cars.py", b"scripts/discontinued_blacklist.json", b"src/data/cars.json"):
            listing = b"\0".join(n for n in names if n != name)
            with self.subTest(name=name), patch.object(backup, "git", return_value=listing), \
                 patch.object(backup, "git_files") as read, self.assertRaisesRegex(ValueError, "missing"):
                backup.source(guard.INITIAL)
            read.assert_not_called()

    def test_full_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            backup.rehearse(backup.create(Path(folder), guard.INITIAL), guard.INITIAL)

    def test_backup_missing_referenced_assets(self):
        for prefix in ("public/images/cars/", "public/images/evidence/"):
            files = self.files.copy()
            del files[next(n for n in files if n.startswith(prefix))]
            with tempfile.TemporaryDirectory() as folder, patch.object(backup, "source", return_value=files):
                with self.subTest(prefix=prefix), self.assertRaisesRegex(ValueError, "missing restore image"):
                    backup.create(Path(folder), guard.INITIAL)
                self.assertEqual(list(Path(folder).iterdir()), [])

    def test_reject_link_and_replaced_file(self):
        with tempfile.TemporaryDirectory() as folder:
            for kind in (stat.S_IFLNK, stat.S_IFREG):
                archive = Path(folder, str(kind) + ".zip")
                info = zipfile.ZipInfo("README.md")
                info.external_attr = (kind | 0o644) << 16
                with zipfile.ZipFile(archive, "x") as stream:
                    stream.writestr(info, b"evil")
                with self.assertRaises(ValueError):
                    backup.extract(archive, Path(folder), {"README.md": b"good"})



class ProfileGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_validate_cars import profile_car, add_photo, add_sample
        cls.photo = staticmethod(add_photo)
        cls.sample = staticmethod(add_sample)
        cls.template = profile_car()
        cls.template.update({
            "brand": "合成品牌", "model": "合成样车", "code": "SYN-01",
            "keywords": [], "price": {}, "imageUrl": None, "groupAdvice": {"highlights": [], "pitfalls": []},
        })
        cls.template["hardware"]["airbags"].update(knee=False, rearSide=False)
        row = {"type": "待核实", "dlt": "unknown"}
        cls.template["hardware"].update(
            activeSafety={"aebStandard": False, "l2Standard": False}, seatbelts={"front": row, "rear": row},
            bodyStructure={"highStrengthSteelRatio": None, "hotFormedSteelRatio": None}, batterySafety=None)

    def setUp(self):
        self.car = copy.deepcopy(self.template)
        self.p = self.car["safetyProfile"]
        self.images = {}

    def snap(self, cars=None):
        data = {"cars": cars if cars is not None else [self.car], "version": "2.0.0", "updatedAt": "2026-01-01"}
        return guard.snapshot({guard.CATALOG: guard.encoded(data), **self.images}, None)

    def protected(self, old):
        changes = guard.compare(old, self.snap())
        self.assertIn("PROFILE_PROTECTED_CHANGE", [c["code"] for c in changes if c["block"]])
        return changes

    def test_existing_format_identity_and_stdin(self):
        snap = guard.read_snapshot("HEAD")
        self.assertEqual(snap["format"], 1)
        head_raw = guard.git("show", "HEAD:" + guard.CATALOG)
        self.assertEqual(snap["jsonSha256"], hashlib.sha256(guard.encoded(json.loads(head_raw))).hexdigest())
        self.assertEqual(snap["rawSha256"], hashlib.sha256(head_raw).hexdigest())
        self.assertEqual(guard.read_snapshot(guard.INITIAL)["jsonSha256"],
                         "0234d3ff7ea1e957d54bc013681f7a6d76f4ef12e17898ce82b1e25f32b6a0d6")
        for item in snap["cars"].values():
            self.assertEqual(item["sha256"], hashlib.sha256(guard.encoded(item["record"])).hexdigest())
        # Running from <stdin> without materialized shared rules fails closed.
        stdin_res = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-", "verify"],
                                   input=Path(guard.__file__).read_bytes(), capture_output=True)
        self.assertNotEqual(stdin_res.returncode, 0)
        # Running materialized files in isolated -I mode succeeds cleanly.
        scripts_dir = Path(guard.__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for fname in ("catalog_guard.py", "shared_rules.py", "shared_rules.json"):
                (tmp_dir / fname).write_bytes((scripts_dir / fname).read_bytes())
            for args in (["verify"], ["compare", "HEAD"]):
                result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                                         str(tmp_dir / "catalog_guard.py"), *args], capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
        for path in ["src/utils/fieldEvidence.ts", "src/components/FieldEvidenceDetails.tsx",
                     "scripts/tests/test_validate_cars.py", "src/utils/__tests__/fieldEvidence.test.ts",
                     "scripts/shared_rules.json", "scripts/shared_rules.py",
                     "scripts/tests/public_text_vectors.json"]:
            self.assertTrue(backup.allowed(path))

        # Verify single source of truth across Python modules and absence of cross-language \b word boundaries.
        import shared_rules as shared_mod
        import validate_cars as validator_mod
        import version_catalog as version_mod
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from workbench_server import config as wb_config
        self.assertEqual(guard.REPORT_PATHS, validator_mod.REPORT_PATHS)
        self.assertEqual(guard.PROFILE_HOSTS, validator_mod.PROFILE_HOSTS)
        self.assertEqual(version_mod.SOURCE_HOSTS, frozenset(wb_config.DEFAULT_ALLOWED_REFERENCE_DOMAINS))
        self.assertNotIn(r"\b", shared_mod.SHARED_RULES["publicTextForbiddenPattern"])

    def test_pending_increment_and_bulk_edges(self):
        # Frozen safetyProfile (Q4=4a): adding safetyProfile even to unverified cars is always blocked.
        for size, limit in [(161, 9), (300, 10)]:
            cars = [dict(self.car, id=f"car-{i}") for i in range(size)]
            for car in cars:
                del car["safetyProfile"]
            old = self.snap(cars)
            for i in range(limit):
                cars[i]["safetyProfile"] = self.p
                if i + 1 in (1, limit - 1, limit):
                    diff = guard.compare(old, self.snap(cars))
                    blocked_codes = [x["code"] for x in diff if x["block"]]
                    expected = ["PROFILE_PROTECTED_CHANGE"] * (i + 1) + ([] if i + 1 < limit else ["BULK_SAFETY"])
                    self.assertEqual(blocked_codes, expected)
                    self.assertEqual(sum(x["code"] == "SAFETY" for x in diff), i + 1)

    def test_new_car_verified_and_conclusions(self):
        new = self.protected(self.snap([]))
        self.assertIn("NEW_SAFETY", [x["code"] for x in new if x["path"] == "safetyProfile"])
        base = dict(self.car)
        del base["safetyProfile"]
        self.car["verificationStatus"] = base["verificationStatus"] = "community-verified"
        self.assertIn("VERIFIED_FIELD", [x["code"] for x in self.protected(self.snap([base]))])
        self.car["verificationStatus"] = base["verificationStatus"] = "unverified"
        old = self.snap([base])
        for entity in [self.p["claims"]["c-a"], self.p["sources"]["s-a"]]:
            with patch.dict(entity, review={"status": "checked", "checkedAt": "2026-02-01"}):
                self.protected(old)
        self.p["claims"]["c-a"]["result"]["value"] = "standard"
        changes = self.protected(old)
        hard_redlines, manual_reviews = guard.classify_blocking_changes(changes)
        self.assertIn("PROFILE_PROTECTED_CHANGE", [x["code"] for x in hard_redlines])
        self.assertEqual(manual_reviews, [])
        with patch("builtins.print"):
            self.assertEqual(guard.display(old, self.snap(), changes, False, allow_manual_review=True), 1)

    def test_old_entities_and_new_nested_assertions(self):
        old = self.snap()
        p = self.p
        for obj, change in [(p, {"seriesId": "series-z"}),
                            (p["versions"]["v-1"], {"modelYear": 2027}),
                            (p["sources"]["s-a"], {"locator": {"page": 8}}),
                            (p["claims"]["c-a"], {"target": {"fieldKey": "hardware.airbags.knee"}}),
                            (self.car["referenceLinks"][0], {"label": "更改图注"}),
                            (self.car["hardware"]["airbags"], {"center": False}),
                            (self.car, {"safetyTags": ["standard-center-airbag"]})]:
            with patch.dict(obj, change):
                self.protected(old)
        p["sources"]["s-b"] = copy.deepcopy(p["sources"]["s-a"])
        p["sources"]["s-b"]["subject"]["versionId"] = "v-2"
        p["versions"]["v-2"] = dict(p["versions"]["v-1"], basisSourceIds=["s-b"])
        self.protected(old)
        with patch.dict(p, currentVersionId="v-2"):
            self.protected(old)
        with patch.dict(p["sources"]["s-b"], review={"status": "checked", "checkedAt": "2026-02-01"}):
            self.protected(old)
        p["claims"]["c-new"] = p["claims"].pop("c-a")
        self.protected(old)
        del self.car["safetyProfile"]
        self.protected(old)

    def test_reference_boundaries_and_same_url_replacement(self):
        url = self.photo(self.car, b"photo")
        self.images["public" + url] = b"photo"
        self.sample(self.car)
        old = self.snap()
        for row, change in [(self.car["evidenceImages"][0], {"caption": "不同描述"}),
                            (self.car["crashTests"][0], {"testedTrim": "换版"}),
                            (self.p["reports"]["r-a"], {"sampleTrim": "重新绑定"})]:
            with patch.dict(row, change):
                self.protected(old)
        self.images["public" + url] = b"other"
        self.protected(old)
        for key in ["evidenceImages", "referenceLinks", "crashTests"]:
            with patch.dict(self.car, {key: []}), self.assertRaisesRegex(ValueError, "PROFILE_PROTECTED_CHANGE"):
                self.snap()
        for change in [{"schemaVersion": True}, {"extra": 1}, {"claims": {"constructor": {}}}]:
            with patch.dict(self.p, change), self.assertRaisesRegex(ValueError, "PROFILE_PROTECTED_CHANGE"):
                self.snap()

    def test_clear_aggregates_different_ids_by_field(self):
        cars = [dict(copy.deepcopy(self.car), id=f"car-{i}") for i in range(161)]
        for i, car in enumerate(cars[:5]):
            claims = car["safetyProfile"]["claims"]
            claims[f"c-{i}"] = dict(claims["c-a"], target={"fieldKey": "hardware.airbags.knee"})
        old = self.snap(cars)
        for i in range(5):
            del cars[i]["safetyProfile"]["claims"][f"c-{i}"]
            rows = [r for r in guard.compare(old, self.snap(cars)) if r["code"] == "BULK_CLEAR"]
            self.assertEqual(bool(rows), i == 4)
        self.assertTrue(any(r["path"] == "safetyProfile.claims.hardware.airbags.knee" for r in rows))

    def test_public_text_spaced_slash_and_path_boundaries(self):
        vectors = json.loads(
            (Path(__file__).resolve().parent / "public_text_vectors.json").read_text(encoding="utf-8")
        )
        allowed = vectors["allowed"]
        blocked = vectors["blocked"]
        for must_block in ("token信息", "preview版", "assetId编号"):
            self.assertIn(must_block, blocked)
        for text in allowed:
            with self.subTest(allowed=text):
                guard._public_text(text)
                with patch.dict(self.p["sources"]["s-a"]["locator"], {"excerpt": text}):
                    self.snap()
        for text in blocked:
            with self.subTest(blocked=text):
                with self.assertRaises(ValueError):
                    guard._public_text(text)
                with patch.dict(self.p["sources"]["s-a"]["locator"], {"excerpt": text}), \
                        self.assertRaisesRegex(ValueError, "PROFILE_PROTECTED_CHANGE"):
                    self.snap()

    def test_decoupled_curtain_standard_and_type_guarded(self):
        base = copy.deepcopy(self.car)
        del base["safetyProfile"]
        base["hardware"]["airbags"]["curtainStandard"] = True
        for shape in (None, "full", "short", "unknown"):
            car = copy.deepcopy(base)
            if shape is None:
                car["hardware"]["airbags"].pop("curtainType", None)
            else:
                car["hardware"]["airbags"]["curtainType"] = shape
            snap = self.snap([car])
            self.assertIn("test-car", snap["cars"])

        # safetyProfile with decoupled standard + short claims is structurally valid and still protected
        self.car["hardware"]["airbags"]["curtainStandard"] = True
        self.car["hardware"]["airbags"]["curtainType"] = "short"
        self.p["claims"]["c-a"]["target"]["fieldKey"] = "hardware.airbags.curtainStandard"
        self.p["claims"]["c-a"]["result"] = {"kind": "availability", "value": "standard"}
        self.p["claims"]["c-b"] = {
            "target": {"fieldKey": "hardware.airbags.curtainType"},
            "appliesTo": {"versionId": "v-1", "scope": {"kind": "all"}},
            "sourceIds": ["s-a"],
            "review": {"status": "pending"},
            "result": {"kind": "shape", "value": "short"},
        }
        old = self.snap([base])
        self.protected(old)



class NumericEquivalenceTests(unittest.TestCase):
    @staticmethod
    def _synthetic_float_catalog() -> dict:
        """Self-contained minimal valid catalog with explicit baseline floats (decoupled from src/data/cars.json)."""
        return {
            "version": "2.0.0",
            "updatedAt": "2026-12-08",
            "disclaimer": "Synthetic numeric equivalence fixture.",
            "cars": [
                {
                    "id": "synth-float-suv-2026",
                    "brand": "合成品牌",
                    "model": "浮点基线车",
                    "code": "SYN-FLT-26",
                    "imageUrl": None,
                    "energyType": "hybrid",
                    "bodyType": "suv",
                    "dataSourceType": "community-untested",
                    "verificationStatus": "unverified",
                    "price": {
                        "msrpMin": 15.58,
                        "msrpMax": 18.58,
                        "referenceOtdMin": 15.9,
                        "referenceOtdMax": 19.0,
                        "note": "原始价格说明",
                    },
                    "safetyTags": [],
                    "keywords": ["浮点测试"],
                    "crashTests": [],
                    "hardware": {
                        "airbags": {
                            "baseCount": 6,
                            "testedCount": 6,
                            "curtainStandard": True,
                            "curtainType": "full",
                            "knee": False,
                            "center": False,
                            "rearSide": False,
                        },
                        "seatbelts": {
                            "front": {"type": "火药预紧限力", "dlt": "unknown"},
                            "rear": {"type": "火药预紧限力", "dlt": "unknown"},
                        },
                        "bodyStructure": {
                            "highStrengthSteelRatio": 75.0,
                            "hotFormedSteelRatio": 16.0,
                            "frontBumperMaterial": "铝合金前防撞梁",
                        },
                        "activeSafety": {
                            "aebStandard": True,
                            "l2Standard": True,
                            "blindSpotWarning": True,
                        },
                        "batterySafety": {
                            "chemistry": "磷酸铁锂",
                            "packProtection": "高强钢护板",
                        },
                    },
                    "groupAdvice": {
                        "oneLiner": "合成测试样本",
                        "consensusLevel": "pending-review",
                        "recommendedTrim": "标准版",
                        "highlights": [],
                        "pitfalls": [],
                    },
                    "referenceLinks": [],
                }
            ],
        }

    @staticmethod
    def _snap(catalog: dict) -> dict:
        raw = (json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        return guard.snapshot({guard.CATALOG: raw}, None)

    def test_version_binding_preserves_json_types(self):
        catalog = self._synthetic_float_catalog()
        car = catalog["cars"][0]
        versions = {"catalog": {"mappings": [{"carId": car["id"]}]}}
        before = dict(self._snap(catalog), versions=versions)
        after = copy.deepcopy(before)
        # New snapshots reject both non-string codes. Also keep the independent
        # binding check for historical records already loaded by older parsers.
        for value, snapshot in ((1, before), (True, after)):
            with self.subTest(value=value), patch.dict(car, code=value), self.assertRaisesRegex(ValueError, "code"):
                self._snap(catalog)
            snapshot["cars"][car["id"]]["record"]["code"] = value
        self.assertIn("VERSION_BINDING_CHANGED", {c["code"] for c in guard.compare(before, after) if c["block"]})

    def test_finite_float_int_equivalence_produces_zero_diff(self):
        base_catalog = self._synthetic_float_catalog()
        old = self._snap(base_catalog)
        target = base_catalog["cars"][0]
        cid = target["id"]
        self.assertIs(type(target["price"]["referenceOtdMax"]), float)
        self.assertIs(type(target["hardware"]["bodyStructure"]["highStrengthSteelRatio"]), float)
        self.assertIs(type(target["hardware"]["bodyStructure"]["hotFormedSteelRatio"]), float)

        # Case 1: Only float -> mathematically equal int (simulating browser JSON roundtrip).
        only_repr = copy.deepcopy(base_catalog)
        car1 = only_repr["cars"][0]
        car1["price"]["referenceOtdMax"] = 19
        car1["hardware"]["bodyStructure"]["highStrengthSteelRatio"] = 75
        car1["hardware"]["bodyStructure"]["hotFormedSteelRatio"] = 16
        self.assertEqual(list(guard.fields(target, car1)), [])
        self.assertEqual(list(guard._walk_struct_diff(target, car1)), [])
        self.assertTrue(guard._json_values_equal(-0.0, 0))
        self.assertTrue(guard._json_values_equal(0.0, 0))

        snap1 = self._snap(only_repr)
        changes1 = guard.compare(old, snap1)
        self.assertFalse(any(c["block"] for c in changes1), changes1)
        self.assertEqual([c for c in changes1 if c["code"] != "FORMATTING"], [])
        self.assertEqual(guard.structural_business_diffs(old, snap1, {}, {}), [])

        # Case 2: Float -> equal int PLUS a real low-risk edit on price.note -> only price.note diff, zero SAFETY!
        with_edit = copy.deepcopy(only_repr)
        with_edit["cars"][0]["price"]["note"] = "补充终端优惠说明"
        snap2 = self._snap(with_edit)
        changes2 = guard.compare(old, snap2)
        self.assertEqual(
            [(c["code"], c["target"], c["path"]) for c in changes2],
            [("FIELD", cid, "price.note")],
        )
        struct2 = guard.structural_business_diffs(old, snap2, {}, {})
        self.assertEqual(
            [(d["kind"], d["target"], d["path"]) for d in struct2],
            [("car_field", cid, ["price", "note"])],
        )

    def test_strict_type_and_value_distinctions_preserved(self):
        pairs = [
            (0, False),
            (0.0, False),
            (1, True),
            (1.0, True),
            (75, "75"),
            (75.0, "75"),
            (75, None),
            (75.0, None),
            (75, 75.5),
            (75.0, 75.5),
            (75, 76),
            (75.0, 76),
            (float("nan"), float("nan")),
            (float("inf"), float("inf")),
            (float("-inf"), float("-inf")),
            (10 ** 400, 10 ** 400),
            (0, -(10 ** 400)),
            (2**53 + 1, float(2**53 + 1)),
        ]
        for before, after in pairs:
            with self.subTest(before=before, after=after):
                self.assertFalse(guard._json_values_equal(before, after))
                self.assertEqual(len(list(guard.fields({"v": before}, {"v": after}))), 1)
                self.assertEqual(len(list(guard._walk_struct_diff({"v": before}, {"v": after}))), 1)

        # Non-finite JSON tokens remain strictly rejected by loads_strict.
        for bad_json in ('{"x": NaN}', '{"x": Infinity}', '{"x": -Infinity}', '{"x": 1e999}',
                         '{"x": -1e999}', json.dumps({"x": 10 ** 400})):
            with self.subTest(bad_json=bad_json), self.assertRaises(ValueError):
                guard.loads_strict(bad_json)

        # Real numeric changes (75.0 -> 75.5 / 76 / None, 19.0 -> 19.5) still emit expected diffs on synthetic fixture.
        base_catalog = self._synthetic_float_catalog()
        old = self._snap(base_catalog)
        cid = base_catalog["cars"][0]["id"]
        for new_val in (75.5, 76, None):
            with self.subTest(new_val=new_val):
                mod = copy.deepcopy(base_catalog)
                mod["cars"][0]["hardware"]["bodyStructure"]["highStrengthSteelRatio"] = new_val
                changes = guard.compare(old, self._snap(mod))
                self.assertIn(
                    ("SAFETY", cid, "hardware.bodyStructure.highStrengthSteelRatio"),
                    [(c["code"], c["target"], c["path"]) for c in changes],
                )
        mod_price = copy.deepcopy(base_catalog)
        mod_price["cars"][0]["price"]["referenceOtdMax"] = 19.5
        self.assertIn(
            ("FIELD", cid, "price.referenceOtdMax"),
            [(c["code"], c["target"], c["path"]) for c in guard.compare(old, self._snap(mod_price))],
        )
