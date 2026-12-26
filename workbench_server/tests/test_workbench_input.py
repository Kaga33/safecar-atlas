"""Loopback JSON and workspace boundary checks using only synthetic inputs."""
import base64
from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from workbench_server.config import SYNTHETIC_WORKSPACE_MARKER, WorkbenchConfig, check_no_links_in_path
from workbench_server.db import read_conn
from workbench_server.errors import WorkbenchError
from workbench_server.rules_engine import validate_candidate_data_contract, validate_car_payload_strict
from workbench_server.tests import fixtures, test_workbench_e2e as suite


class CarPayloadInput(unittest.TestCase):
    def check(self, car, *, base=None, kind="edit_car"):
        return validate_car_payload_strict(
            car, kind=kind, target_car_id=car["id"], base_car=base, staged_evidence_urls=set(),
            allowed_reference_domains=("www.example.com",),
        )

    def test_cover_requires_explicit_null_or_an_allowed_path(self):
        car = fixtures.build_new_unverified_car_payload()
        self.assertIsNone(self.check(car, kind="new_car")["imageUrl"])
        missing = dict(car)
        del missing["imageUrl"]
        for kind, base in (("new_car", None), ("edit_car", car)):
            with self.subTest(kind=kind):
                with self.assertRaises(WorkbenchError) as ctx:
                    self.check(missing, base=base, kind=kind)
                self.assertEqual(ctx.exception.code, "VALIDATION_ERROR")
        self.assertTrue(any("imageUrl" in e for e in validate_candidate_data_contract(missing)))

    def test_credit_text_contract_applies_even_with_older_pinned_rules(self):
        car = fixtures.build_new_unverified_car_payload()
        credit = {"name": "合成署名", "items": ["配置"]}
        car["contributors"] = [credit]
        self.assertEqual(validate_candidate_data_contract(car), [])
        for key, value in (("name", {"text": "内容"}), ("items", [True]), ("items", [" "])):
            with self.subTest(key=key), patch.dict(credit, {key: value}):
                self.assertTrue(any("contributors[0]." + key in e for e in validate_candidate_data_contract(car)))

    def test_invalid_silhouette_is_a_contract_error_for_all_json_types(self):
        car = fixtures.build_new_unverified_car_payload()
        for value in ({}, [], True, None, "invalid"):
            with self.subTest(value=value), patch.dict(car, silhouette=value):
                self.assertTrue(any("silhouette" in e for e in validate_candidate_data_contract(car)))

    def test_only_an_unchanged_same_car_versioned_cover_is_preserved(self):
        car = fixtures.build_new_unverified_car_payload()
        path = f"/images/cars/{car['id']}.webp"
        versioned = dict(car, imageUrl=path + "?v=12")
        self.assertEqual(self.check(dict(versioned), base=versioned)["imageUrl"], versioned["imageUrl"])
        self.check(dict(car, imageUrl=path), kind="new_car")
        for candidate, base, kind in (
            (versioned, None, "new_car"),
            (versioned, car, "edit_car"),
            (versioned, dict(car, imageUrl=path), "edit_car"),
            (versioned, dict(versioned, id="different-car"), "edit_car"),
            (dict(car, imageUrl=path + "?v=13"), versioned, "edit_car"),
            (dict(car, imageUrl=path), versioned, "edit_car"),
            (car, versioned, "edit_car"),
        ):
            with self.subTest(url=candidate["imageUrl"], kind=kind):
                with self.assertRaises(WorkbenchError) as ctx:
                    self.check(candidate, base=base, kind=kind)
                self.assertEqual(ctx.exception.code, "CROSS_CAR_PATH")
        for bad in ("/images/cars/other.webp?v=12", path + "?v=1&x=2", path + "?v=2#part",
                    path + "?v=２", path + "?v=", path + "?v=2\n", path + "?v=-1"):
            invalid = dict(car, imageUrl=bad)
            with self.subTest(url=bad):
                with self.assertRaises(WorkbenchError) as ctx:
                    self.check(invalid, base=invalid)
                self.assertEqual(ctx.exception.code, "CROSS_CAR_PATH")

    def test_versioned_cover_survives_review_without_changing_export_permissions(self):
        data = fixtures.build_synthetic_catalog()
        verified, unverified = data["cars"][0], data["cars"][2]
        for car in (verified, unverified):
            car["imageUrl"] += "?v=2"
        case = suite.WorkbenchE2ETests()
        with patch.object(fixtures, "build_synthetic_catalog", return_value=data):
            case.setUp()
        self.addCleanup(case.tearDown)
        editor, reviewer = case._client("contrib_a"), case._client("reviewer_a")
        protected = case._get_base_car(editor, verified["id"])
        protected["price"]["note"] = "合成修改"
        case._create_submit_approve_and_verify_blocked(
            kind="edit_car", target_car_id=verified["id"], car_payload=protected,
            expected_status="human_approved_blocked_policy_redline", tag="versioned-verified",
        )
        approved = case._prepare_approved_low_risk_submission(
            editor, reviewer, car_id=unverified["id"], tag="versioned-unverified",
        )
        status, body, _ = reviewer.json(
            "POST", f"/api/workbench/submissions/{approved['id']}/export",
            json_body={"expectedVersion": approved["version"]}, idempotency_key="versioned-export",
        )
        self.assertEqual(status, 200, body)
        exported = json.loads((Path(body["exportPath"]) / "src/data/cars.json").read_bytes())
        covers = {car["id"]: car["imageUrl"] for car in exported["cars"]}
        for car in (verified, unverified):
            self.assertEqual(covers[car["id"]], car["imageUrl"])


class LoopbackInput(unittest.TestCase):
    setUp = suite.WorkbenchE2ETests.setUp
    tearDown = suite.WorkbenchE2ETests.tearDown
    _client = suite.WorkbenchE2ETests._client

    def test_loopback_client_does_not_consult_the_system_proxy(self):
        with patch("urllib.request.getproxies", side_effect=AssertionError("system proxy lookup")):
            client = suite.HttpTestClient(self.base_url)
            self.assertEqual(client.json("GET", "/api/workbench/health")[0], 200)

    def test_limit_replies_before_waiting_for_more_bytes_and_closes(self):
        size = self.config.max_request_body_bytes + 1
        # A complete upload and a client still waiting to send its body both
        # need the same readable error. No draft or session is required.
        for data in (b" " * size, None):
            with self.subTest(sent=bool(data)), closing(
                HTTPConnection(*self.server.server_address, timeout=4)
            ) as conn:
                conn.request("POST", "/api/workbench/auth/login", data, {
                    "Origin": suite.ORIGIN, "Content-Length": str(size),
                })
                reply = conn.getresponse()
                self.assertEqual(reply.status, 413)
                self.assertEqual(json.loads(reply.read())["error"]["code"], "PAYLOAD_TOO_LARGE")
                self.assertEqual(reply.getheader("Connection"), "close")
        with closing(HTTPConnection(*self.server.server_address, timeout=4)) as conn:
            for _ in range(2):
                conn.request("GET", "/api/workbench/health")
                reply = conn.getresponse()
                self.assertEqual(reply.status, 200)
                self.assertFalse(reply.will_close)
                reply.read()

    def test_unsupported_body_framing_fails_before_dispatch(self):
        for extra in (("Content-Length", "0"), ("Transfer-Encoding", "chunked")):
            with self.subTest(field=extra[0]), closing(
                HTTPConnection(*self.server.server_address, timeout=4)
            ) as conn:
                conn.putrequest("POST", "/api/workbench/auth/login")
                conn.putheader("Origin", suite.ORIGIN)
                conn.putheader("Content-Length", "0")
                conn.putheader(*extra)
                conn.endheaders()
                reply = conn.getresponse()
                self.assertEqual(reply.status, 400)
                self.assertEqual(json.loads(reply.read())["error"]["code"], "INVALID_JSON")
                self.assertTrue(reply.will_close)

    def test_strict_json_before_dispatch_for_all_json_routes(self):
        client = self._client("contrib_a")
        headers = {
            "Origin": suite.ORIGIN,
            "Content-Type": "application/json",
            "Cookie": f"{client.cookie_name}={client.session_cookie}",
            "X-CSRF-Token": client.csrf_token,
        }
        submission = "submissions/sub_" + "1" * 16
        posts = [
            "auth/login", "auth/local-token-login", "admin/kill-switch", "team-review",
            "versions", "versions/preview", "versions/package", "versions/rebind", "report-leads",
            "report-leads/lead_" + "2" * 24 + "/receive", "submissions",
            *(submission + "/" + step for step in
              ("open-review", "withdraw", "release-review", "evidence", "submit", "review", "export")),
            submission + "/ai-candidates/aii_" + "3" * 20 + "/dispose",
        ]
        routes = [("POST", path) for path in posts]
        routes.extend([("PUT", submission), ("DELETE", submission + "/evidence/ev_" + "4" * 20)])

        def rejected(method, path, raw):
            with self.subTest(method=method, path=path, raw=raw), closing(
                HTTPConnection(*self.server.server_address, timeout=5)
            ) as conn:
                conn.request(method, "/api/workbench/" + path, raw, headers)
                response = conn.getresponse()
                body = json.loads(response.read())
                self.assertEqual(response.status, 400, body)
                self.assertEqual(body["error"]["code"], "INVALID_JSON")

        for method, path in routes:
            rejected(method, path, b'{"a":{"x":1,"x":2}}')
        for raw in (b'{"x":NaN}', b'{"x":Infinity}', b'{"x":-Infinity}', b'{"x":[1e999]}',
                    b'{"x":"\xff"}', br'{"x":"\ud800"}', b'[]'):
            rejected("POST", "submissions", raw)
        with read_conn(self.config.db_path) as db:
            for table in ("submissions", "review_events"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_bad_reference_and_image_values_return_400_without_changing_drafts(self):
        client = self._client("contrib_a")
        car = fixtures.build_new_unverified_car_payload()
        record = {"kind": "new_car", "title": "合成资料", "targetCarId": car["id"], "carPayload": car}
        url = "/api/workbench/submissions"
        link = car["referenceLinks"][0]
        for field, value, code in (
            ("type", [], "VALIDATION_ERROR"),
            ("url", {}, "INVALID_URL"),
            ("url", "https://[/example", "INVALID_URL"),
        ):
            with self.subTest(field=field, value=value), patch.dict(link, {field: value}):
                status, body, _ = client.json("POST", url, json_body=record, idempotency_key="new-ref")
                self.assertEqual(status, 400, body)
                self.assertEqual(body["error"]["code"], code)
        with read_conn(self.config.db_path) as db:
            for table in ("submissions", "review_events"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

        status, created, _ = client.json("POST", url, json_body=record, idempotency_key="new-ref")
        self.assertEqual(status, 201, created)
        path = url + "/" + created["id"]
        status, asset, _ = client.json("POST", path + "/evidence", idempotency_key="new-image", json_body={
            "imageBase64": base64.b64encode(fixtures.make_webp_bytes()).decode("ascii"),
            "expectedVersion": created["version"], "caption": "合成图", "category": "other",
        })
        self.assertEqual(status, 201, asset)
        status, draft, _ = client.json("GET", path)
        self.assertEqual(status, 200, draft)
        payload = draft["carPayload"]
        image = payload["evidenceImages"][0]
        update = {"expectedVersion": asset["submissionVersion"], "carPayload": payload}
        with patch.dict(image, category={}):
            status, body, _ = client.json("PUT", path, json_body=update, idempotency_key="edit-image")
            self.assertEqual(status, 400, body)
            self.assertEqual(body["error"]["code"], "VALIDATION_ERROR")
        image["category"] = "spec-sheet"
        status, body, _ = client.json("PUT", path, json_body=update, idempotency_key="edit-image")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["version"], asset["submissionVersion"] + 1)

    def test_invalid_non_ascii_csrf_does_not_change_session(self):
        client = self._client("contrib_a")
        for value in ("é", "\xa0" + client.csrf_token):
            status, body, _ = client.json("POST", "/api/workbench/auth/logout", csrf=value)
            self.assertEqual(status, 403, body)
            self.assertEqual(body["error"]["code"], "CSRF_INVALID")
        self.assertEqual(client.json("GET", "/api/workbench/catalog")[0], 200)


class WorkspaceInput(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "example" / "repo"
        self.repo.mkdir(parents=True)
        self.runtime = self.repo.parent / "runtime"
        self.base = "a" * 40

    def test_marker_requires_a_unique_integer_version(self):
        path = self.repo / SYNTHETIC_WORKSPACE_MARKER
        marker = dict(syntheticOnly=True, workspaceId="synthetic", workspaceName=self.repo.name,
                      baseCommit=self.base, catalogCanonicalSha256="b" * 64)
        for fields in ('"schemaVersion":true', '"schemaVersion":1.0', '"schemaVersion":0,"schemaVersion":1',
                       '"schemaVersion":1,"extra":NaN', '"schemaVersion":1,"extra":1e999'):
            path.write_text("{" + fields + "," + json.dumps(marker)[1:], encoding="utf-8")
            with self.subTest(fields=fields), self.assertRaises(WorkbenchError) as ctx:
                WorkbenchConfig(self.repo, self.runtime, self.base, synthetic_demo_mode=True)
            self.assertEqual(ctx.exception.code, "SYNTHETIC_WORKSPACE_REQUIRED")
        path.write_text(json.dumps({**marker, "schemaVersion": 1}), encoding="utf-8")
        WorkbenchConfig(self.repo, self.runtime, self.base, synthetic_demo_mode=True)
        self.assertFalse(self.runtime.exists())

    def test_rejects_overlapping_paths_in_both_directions(self):
        for folder in (self.root, self.repo.parent, self.repo, self.repo / "runtime"):
            with self.subTest(folder=folder), self.assertRaises(WorkbenchError) as ctx:
                WorkbenchConfig(self.repo, folder, self.base)
            self.assertEqual(ctx.exception.code, "UNSAFE_PATH")
        for param in ("staging_dir_override", "export_dir_override", "secret_key_path_override"):
            with self.subTest(param=param), self.assertRaises(WorkbenchError) as ctx:
                WorkbenchConfig(self.repo, self.runtime, self.base, **{param: self.repo.parent})
            self.assertEqual(ctx.exception.code, "UNSAFE_PATH")
        WorkbenchConfig(self.repo, self.runtime, self.base)
        self.assertFalse(self.runtime.exists())

    def test_runtime_and_overrides_must_stay_out_of_other_worktrees(self):
        for name in ("checkout", "worktree"):
            directory = self.root / name
            directory.mkdir()
            marker = directory / ".git"
            marker.mkdir() if name == "checkout" else marker.touch()
            target = directory / "unused"
            for param in ("runtime_dir", "staging_dir_override", "export_dir_override", "secret_key_path_override"):
                with self.subTest(name=name, param=param), self.assertRaises(WorkbenchError) as ctx:
                    options = {"runtime_dir": self.runtime, param: target}
                    WorkbenchConfig(repo_root=self.repo, base_commit=self.base, **options)
                self.assertEqual(ctx.exception.code, "UNSAFE_PATH")
            self.assertFalse(target.exists())

    def test_no_remote_path_lookup_and_no_ambiguous_inspection(self):
        invalid = [r"\\example.invalid\share\run", "//example.invalid/share/run", r"\\?\C:\example"]
        if os.name == "nt":
            invalid.extend([r"C:run", r"C:\folder.\run", r"C:\folder \run", r"C:\folder:extra",
                            r"C:\CON\run", r"C:\folder\aux.txt"])
        for name in invalid:
            with self.subTest(name=name), patch.object(Path, "lstat") as inspect:
                with self.assertRaises(WorkbenchError) as ctx:
                    check_no_links_in_path(Path(name))
                self.assertEqual(ctx.exception.code, "UNSAFE_PATH")
                inspect.assert_not_called()
        for method in ("lstat", "resolve"):
            with self.subTest(method=method), patch.object(Path, method, side_effect=PermissionError()):
                with self.assertRaises(WorkbenchError) as ctx:
                    WorkbenchConfig(self.repo, self.runtime, self.base)
                self.assertEqual(ctx.exception.code, "UNSAFE_PATH")
                self.assertNotIn(str(self.root), ctx.exception.message)

    def test_rejects_hardlinked_file(self):
        source = self.root / "synthetic.txt"
        source.write_text("synthetic", encoding="utf-8")
        target = self.root / "alias.txt"
        os.link(source, target)
        with self.assertRaises(WorkbenchError) as ctx:
            check_no_links_in_path(target)
        self.assertEqual(ctx.exception.code, "UNSAFE_PATH")
