"""Synthetic Stage 06 trials. No service access, vehicle records or persistent fixtures."""
from copy import deepcopy
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backup_catalog
import trial_contract as c
import trial_extract as e
import trial_score as s
import validate_cars

URL = "https://www.miit.gov.cn/synthetic.pdf"
SCOPE = {"versionId": "v-one", "scope": {"kind": "all"}}
LOC = {"page": 2, "section": "模拟配置", "excerpt": "全列 气帘 ● 标配"}
LINK = {"type": "link", "linkType": "official-spec", "url": URL}
VERSION = dict(market="CN", modelYear=2025, generationId="unknown", revisionId="unknown",
               trims={"t-lo": "模拟入门", "t-hi": "模拟高配"},
               packages={"pkg-one": {"name": "模拟包", "trimIds": ["t-hi"]}})
TARGET = {"fieldKey": "hardware.airbags.curtainStandard"}
PRED = dict(target=TARGET, appliesTo=SCOPE, result=dict(kind="availability", value="standard"),
            locator=LOC, reportFacts=None, review={"status": "pending"})
CAR = dict(id="synthetic", safetyTags=[], hardware={"airbags": {"curtainStandard": True}},
           referenceLinks=[dict(url=URL, type="official-spec")], crashTests=[])
TASK = dict(questionId="q0", carId="synthetic", fieldFamily="curtain", kind="spec",
            page=2, section="模拟配置", market="CN", modelYear=2025, seriesId="series-one",
            versionId="v-one", version=VERSION, appliesTo=SCOPE, target=TARGET, credit="official",
            linkType="official-spec", header="全列", column="全列", row="气帘", legend="图例 ●",
            basis=dict(kind="spec", ref=LINK, locator=LOC, credit="official", subject=dict(SCOPE, kind="sale")),
            text="全列 气帘 ● 标配 图例 ●", originalDigest="0" * 64)


def answer(unknown=False):
    pred = deepcopy(PRED)
    if unknown:
        pred.update(result=dict(kind="availability", value="unknown"), locator=None)
    return dict(prediction=pred, conflictReasons=["CONDITIONAL"] if unknown else [])


class ContractTests(unittest.TestCase):
    def test_strict_json(self):
        for raw in ('{"x":{"x":1,"x":2}}', 'NaN', 'Infinity', '-Infinity', '1e9999', '"\\ud800"'):
            with self.assertRaises(ValueError):
                c.load_json_strict(raw)
        self.assertEqual(c.load_json_strict(b'{"x":0.1}'), {"x": 0.1})

    def test_prediction_boundary(self):
        c.validate_prediction(PRED)
        for override in (dict(extra=1), dict(review=dict(status="checked")),
                         dict(review=dict(status="pending", checkedAt="2026-01-01")),
                         dict(result=dict(kind="availability", value="na")),
                         dict(result=dict(kind="count", value="known", count=True)),
                         dict(result=dict(kind="shape", value="full")),
                         dict(target=dict(TARGET, reportKey="Euro-NCAP:1021")),
                         dict(target=dict(fieldKey="hardware.airbags.testedCount")),
                         dict(appliesTo=dict(SCOPE, versionId="v-constructor"))):
            with self.subTest(override=override), self.assertRaises(ValueError):
                c.validate_prediction(dict(PRED, **override))
        for page in [True, -1, 0, "2", 1.5, 2**53]:
            with self.assertRaises(ValueError):
                c.validate_prediction(dict(PRED, locator=dict(LOC, page=page)))
        for text in ["见手册", " ", "a" * 161, "D:/private/a", "<script>", "api_key=xyz", "/home/a",
                     "a\x00b", "password=unsafe", "C:\\temp", "a@b", "file:///test"]:
            with self.assertRaises(ValueError):
                c.validate_prediction(dict(PRED, locator=dict(LOC, excerpt=text)))

    def test_safe_text_spaced_slash_and_path_boundaries(self):
        allowed = [
            "Side chest / pelvis airbag",
            "Side head airbag Side chest / pelvis airbag Centre airbag",
            "Isofix / i-Size",
            "标配 / 选装",
            "标配/选装",
            "前排 / 后排",
            "2024 / 2025",
            "标配\u3000/\u3000选装",
            "Side\u00a0/\u00a0pelvis",
            "配置：标配 / 选装",
        ]
        for text in allowed:
            with self.subTest(allowed=text):
                c.safe_text(text)
                c.validate_prediction(dict(PRED, locator=dict(LOC, excerpt=text)))
        blocked = [
            "/",
            "/ a",
            "a /",
            "a / /",
            "/etc/passwd",
            "see /etc/passwd",
            " /Users/alice/report.pdf",
            "see /Users/alice/report.pdf",
            " /private/secret",
            "see /private/a",
            "//server/share",
            "see //server/share",
            "../secret",
            "see ../a",
            " ./local.json",
            "./local.json",
            "see ./local.json",
            "C:\\Users\\alice\\doc.pdf",
            "file:///C:/a",
            "path:/",
            "path:/ a",
            "path:/etc/passwd",
            "路径：/etc/passwd",
            "~/secret",
            "D:/private/a",
        ]
        for text in blocked:
            with self.subTest(blocked=text):
                with self.assertRaises(ValueError):
                    c.safe_text(text)
                with self.assertRaises(ValueError):
                    c.validate_prediction(dict(PRED, locator=dict(LOC, excerpt=text)))

    def test_scope_and_rule_downgrades(self):
        for update, code in [(dict(legend=""), "MISSING_LEGEND"), (dict(page=3), "MISSING_ANCHOR"),
                             (dict(market="EU"), "MARKET_MISMATCH"), (dict(modelYear=2026), "YEAR_MISMATCH"),
                             (dict(kind="manual"), "INSUFFICIENT_SOURCE"), (dict(conflict=True), "CONFLICT")]:
            flags, effective, reasons = c.evaluate_prediction_rules(PRED, dict(TASK, **update))
            self.assertIn(code, flags)
            self.assertIn(code, reasons)
            self.assertEqual(effective["result"]["value"], "unknown")
        for text in ["如配备", "如有配备", "若配备", "IF equipped"]:
            self.assertIn("CONDITIONAL", c.evaluate_prediction_rules(
                PRED, dict(TASK, text=TASK["text"] + text))[0])
        self.assertEqual(PRED["result"]["value"], "standard")
        absent = dict(PRED, result=dict(kind="availability", value="absent"))
        self.assertIn("UNPROVEN_ABSENCE", c.evaluate_prediction_rules(absent, TASK)[0])
        self.assertIn("SNIPPET_MISMATCH", c.evaluate_prediction_rules(PRED, TASK, "其他摘录")[0])
        self.assertIn("MISSING_ANCHOR", c.evaluate_prediction_rules(dict(PRED, locator=None), TASK)[0])
        package = dict(SCOPE, scope=dict(kind="package", packageId="pkg-one", trimIds=["t-lo"]))
        partial = dict(PRED, appliesTo=package, result=dict(kind="availability", value="partial", mode="package"))
        self.assertIn("SCOPE_GAP", c.evaluate_prediction_rules(partial, dict(TASK, appliesTo=package))[0])

    def test_projection_and_legacy(self):
        car = deepcopy(CAR)
        profile, reasons = c.build_stage05_projection(car, PRED, TASK)
        self.assertEqual(reasons, [])
        self.assertEqual(CAR, car)
        self.assertEqual(profile["claims"]["c-trial"]["result"], dict(kind="availability", value="unknown"))
        validate_cars.validate_safety_profile(dict(car, safetyProfile=profile))
        for modified, task, expected in [
            (dict(car, safetyTags=["standard-curtain-airbag"]), TASK, "LEGACY_CONFLICT"),
            (dict(car, hardware={"airbags": {"curtainStandard": False}}), TASK, "LEGACY_CONFLICT"),
            (car, dict(TASK, basis=None), "NO_VERSION_BASIS"),
            (dict(car, referenceLinks=[]), TASK, "NO_VERSION_BASIS"),
            (dict(car, safetyProfile=profile), TASK, "EXISTING_PROFILE")]:
            projection, reasons = c.build_stage05_projection(modified, PRED, task)
            self.assertIsNone(projection)
            self.assertIn(expected, reasons)

    def test_envelope_and_pending_only(self):
        profile, _ = c.build_stage05_projection(CAR, PRED, TASK)
        valid = dict(candidateId="q", baseCommit=c.BASE_COMMIT, carId="synthetic", sourceDigest="0" * 64,
                     modelName="offline", promptVersion=c.PROMPT_VERSION, latencyMs=1, tokenUsage=None,
                     estimatedCostUsd=None, prediction=PRED, conflictReasons=[], safetyProfile=profile,
                     rawSnippet=LOC["excerpt"])
        c.validate_candidate(valid, CAR)
        c.validate_candidate(dict(valid, candidateId="f13800000000abcd"), CAR)
        for update in (dict(unknown=True), dict(latencyMs=True), dict(baseCommit="abc"),
                       dict(tokenUsage={"input": False, "output": 0, "total": 0}),
                       dict(estimatedCostUsd=float("nan")), dict(rawSnippet="伪造摘录"),
                       dict(safetyProfile=None), dict(sourceDigest="G" * 64)):
            with self.assertRaises(ValueError):
                c.validate_candidate(dict(valid, **update), CAR)
        profile["claims"]["c-trial"]["result"] = PRED["result"]
        with self.assertRaises(ValueError):
            c.validate_candidate(valid, CAR)

    def test_shared_report_and_protocol(self):
        key = "Euro-NCAP:1021"
        car = dict(CAR, crashTests=[dict(agency="Euro-NCAP",
                                      reportUrl="https://www.euroncap.com/assessments/mock/item/1021/")])
        facts = dict(testYear=2026, sampleModelYear="unknown", testMarket="EU", sampleTrim="unknown",
                     protocolVersion="2026版欧规五星规程", dimensions=["成人乘员"])
        pred = dict(PRED, target=dict(fieldKey="crashTests", reportKey=key), reportFacts=facts,
                    result=dict(kind="report", value="confirmed"))
        task = dict(TASK, **facts, target=pred["target"], kind="crash", reportKey=key)
        self.assertIn("PROTOCOL_DIMENSIONS", c.evaluate_prediction_rules(pred, task, car=car)[0])
        facts["dimensions"] = ["碰撞防护", "撞后救援", "碰撞预防", "安全驾驶"]
        self.assertFalse(c.evaluate_prediction_rules(pred, task, car=car)[0])
        self.assertIn("REPORT_MISMATCH", c.evaluate_prediction_rules(pred, task, car=CAR)[0])
        profile, reasons = c.build_stage05_projection(car, pred, task)
        self.assertFalse(reasons)
        self.assertEqual(profile["reports"]["r-trial"]["relation"], "unknown")
        self.assertEqual(profile["reports"]["r-trial"]["comparedFields"], [])
        self.assertNotIn("protocolVersion", profile["reports"]["r-trial"])
        self.assertEqual(s._identity(task), s._identity(dict(task, carId="other", questionId="q2")))
        task["target"] = dict(fieldKey="crashTests.domesticDiffNote", reportKey=key)
        self.assertNotEqual(s._identity(task), s._identity(dict(task, carId="other", questionId="q2")))

    def test_backup_allowlist(self):
        for file in ("trial_contract.py", "trial_extract.py", "trial_score.py", "tests/test_trial_extract.py"):
            self.assertTrue(backup_catalog.allowed("scripts/" + file))


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=os.environ.get("TEMP"))
        self.root = Path(self.temp.name).resolve()
        self.snapshot = self.root / "src/data/cars.json"
        self.snapshot.parent.mkdir(parents=True)
        self.original = e.encode({"cars": [CAR]})
        self.snapshot.write_bytes(self.original)
        self.patches = [patch.object(e, "ROOT", self.root), patch.object(e, "BASE_SHA256", e.digest(self.original)),
                        patch("socket.socket.connect", side_effect=AssertionError("network forbidden"))]
        for item in self.patches:
            item.start()
        for sub in ("slices", "blind", "replay/1", "replay/2", "manual/1"):
            (self.root / sub).mkdir(parents=True)

    def tearDown(self):
        try:
            self.assertEqual(self.snapshot.read_bytes(), self.original)
        finally:
            for item in reversed(self.patches):
                item.stop()
            self.temp.cleanup()

    def save(self, name, rows):
        (self.root / name).write_bytes(b"".join(e.encode(item) + b"\n" for item in rows))

    def make_tasks(self, count=1, *, all_unknown=False, unsafe=False):
        tasks, gold = [], []
        for i in range(count):
            q = f"q{i}"
            must_refuse = i >= 25
            text = TASK["text"] + str(i) + (" 如配备" if must_refuse else "")
            if unsafe:
                text += '<script>alert("bad")</script><img src="https://invalid">'
            sha = e.digest(text.encode())
            (self.root / "slices" / (sha + ".txt")).write_bytes(text.encode())
            task = dict(TASK, questionId=q, sourceDigest=sha, originalDigest=str(i % 2) * 64,
                        networkApproved=True, unseen=i % 2 == 1)
            del task["text"]
            tasks.append(task)
            gold.append(dict(questionId=q, answerable=not must_refuse, scopeKnown=True, sourceDigest=sha))
            for folder in ("replay/1", "replay/2", "manual/1"):
                (self.root / folder / (q + ".json")).write_bytes(e.encode(answer(must_refuse or all_unknown)))
        self.save("manifest.jsonl", tasks)
        self.save("blind/gold.jsonl", gold)
        return tasks

    def execute(self, num=1, question=None):
        self.assertEqual(e.run_trial(self.root, e.OfflineReplayAdapter(self.root, num), "mock", num, question), 0)

    def judge(self):
        logs = e.rows(self.root, "usage.jsonl")
        self.judgments = []
        for log in logs:
            log.update(actualCostUsd=0)
            self.judgments.append(dict(candidateId=log["candidateId"], falsePositive=False, supported=True,
                                       scopeCorrect=True, valueCorrect=True, reasonCorrect=True, privacyOk=True,
                                       seconds=30, manualMinutes=3, assistedMinutes=2))
        self.logs = logs
        self.save("usage.jsonl", logs)
        self.save("judgments.jsonl", self.judgments)

    def full(self, **kw):
        self.make_tasks(40, **kw)
        self.execute()
        self.execute(2)
        self.judge()

    def test_paths(self):
        repo = self.root / "repo"
        repo.mkdir()
        for path in (repo, repo / "out", self.root / "out/../repo", "relative", self.root / "../safe"):
            with self.assertRaises(ValueError):
                e.validate_external_run_dir(path, repo)
        self.assertEqual(e.validate_external_run_dir(self.root / "outside", repo), self.root / "outside")
        mock = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(Path, "lstat", return_value=mock), self.assertRaises(ValueError):
            e.validate_external_run_dir(self.root, repo)
        link = self.root / "linked"
        try:
            link.symlink_to(repo, target_is_directory=True)
        except OSError:
            with patch.object(Path, "lstat", return_value=SimpleNamespace(st_mode=stat.S_IFLNK)):
                with self.assertRaises(ValueError):
                    e.external(self.root, "linked", "target")
        else:
            with self.assertRaises(ValueError):
                e.external(self.root, "linked", "target")

    def test_trial_rejects_git_worktrees_at_root_and_nested_inputs_or_outputs(self):
        checkout = self.root / "other"
        (checkout / ".git").mkdir(parents=True)
        with self.assertRaises(ValueError):
            e.validate_external_run_dir(checkout / "trial")
        (self.root / "slices" / ".git").touch()
        with self.assertRaises(ValueError):
            e.external(self.root, "slices", "sample.txt")
        with self.assertRaises(ValueError):
            e.append(self.root, "other/results.jsonl", {"test": True})
        self.assertFalse((checkout / "results.jsonl").exists())

    def test_manual_review_escaping_and_freeze(self):
        tasks = self.make_tasks(unsafe=True)
        self.assertEqual(e.run_trial(self.root, e.ManualImportAdapter(self.root), "manual"), 0)
        s.generate_review_sheets(self.root)
        html = (self.root / "review.html").read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", html)
        self.assertNotRegex(html, r"(?i)<(?:script|img|link|iframe)\b")
        self.assertIn("default-src 'none'", html)
        self.assertTrue((self.root / "review.md").is_file())
        tasks[0]["page"] = 9
        self.save("manifest.jsonl", tasks)
        with self.assertRaises(ValueError):
            self.execute()
        (self.root / "slices" / (tasks[0]["sourceDigest"] + ".txt")).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            e.validate_manifest(self.root, e.baseline())

    def test_network_offline_by_default(self):
        self.make_tasks()
        with patch.object(e.request, "build_opener") as opener:
            for cls in (e.GeminiFreeAdapter, e.OpenAICompatAdapter):
                self.assertEqual(e.run_trial(self.root, cls(self.root, "mock"), "mock"), 2)
            opener.assert_not_called()
        self.assertEqual([x["failure"] for x in e.rows(self.root, "usage.jsonl")], ["OFFLINE"] * 2)
        self.assertFalse(e.rows(self.root, "candidates.jsonl"))

    def test_budget_and_bad_wire(self):
        self.make_tasks(2)
        secret = "dummy-unit-test-only"
        with patch.dict(os.environ, {"GEMINI_API_KEY": secret}), patch.object(e.request, "build_opener") as op:
            adapter = e.GeminiFreeAdapter(self.root, "mock", allow_network=True, max_rpd=1)
            op.return_value.open.side_effect = HTTPError("mock", 429, "", {}, None)
            self.assertEqual(e.run_trial(self.root, adapter, "mock"), 2)
            self.assertEqual(e.run_trial(self.root, adapter, "mock"), 2)
            adapter.max_rpd = 20
            self.assertEqual(e.run_trial(self.root, adapter, "mock"), 2)
            self.assertEqual(op.call_count, 1)
            adapter.max_rpm = 10
            op.return_value.open.side_effect = TimeoutError
            self.assertEqual(e.run_trial(self.root, adapter, "mock"), 2)
            op.return_value.open.side_effect = None
            op.return_value.open.return_value.__enter__.return_value.read.return_value = b"{bad"
            self.assertEqual(e.run_trial(self.root, adapter, "mock"), 2)
        logs = e.rows(self.root, "usage.jsonl")
        self.assertEqual([row["failure"] for row in logs],
                         ["HTTP_429", "RPD", "RPM", "TIMEOUT", "INVALID_RESPONSE"])
        self.assertTrue(all(log["manualRequired"] for log in logs))
        self.assertNotIn(secret, json.dumps(logs))
        self.assertFalse(e.rows(self.root, "candidates.jsonl"))
        self.assertEqual(next((self.root / "raw").iterdir()).read_bytes(), b"{bad")

    def test_bad_json_offline(self):
        self.make_tasks()
        (self.root / "replay/1/q0.json").write_bytes(b'{"x":NaN}')
        self.assertEqual(e.run_trial(self.root, e.OfflineReplayAdapter(self.root), "mock"), 2)
        self.assertEqual(s.score_trial(self.root)["decision"], s.WAIT)
        self.assertFalse(e.rows(self.root, "candidates.jsonl"))

    def test_receipt_estimate_is_not_a_bill(self):
        self.make_tasks()
        adapter = e.OpenAICompatAdapter(self.root, "mock", allow_network=True,
                                        endpoint="https://invalid.example/mock",
                                        input_per_million=2, output_per_million=3)
        wire = {"choices": [{"message": {"content": json.dumps(answer())}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}}
        with patch.dict(os.environ, {"OPENAI_API_KEY": "dummy-unit-test-only"}), patch.object(
                e.request, "build_opener") as op:
            op.return_value.open.return_value.__enter__.return_value.read.return_value = e.encode(wire)
            self.assertEqual(e.run_trial(self.root, adapter, "mock"), 0)
            payload = op.return_value.open.call_args.args[0].data
            self.assertNotIn(b"carId", payload)
            self.assertNotIn(b"dummy-unit-test-only", payload)
        log, = e.rows(self.root, "usage.jsonl")
        self.assertEqual(log["estimatedCostUsd"], 0.00026)
        self.assertEqual(log["tokenUsage"]["total"], 120)
        self.assertIsNone(log["actualCostUsd"])

    def test_source_minimum_and_duplicate_slice(self):
        tasks = self.make_tasks(40)
        for task in tasks:
            task["originalDigest"] = "0" * 64
        tasks[1]["sourceDigest"] = tasks[0]["sourceDigest"]
        self.save("manifest.jsonl", tasks)
        gold = e.rows(self.root, "blind/gold.jsonl")
        gold[1]["sourceDigest"] = gold[0]["sourceDigest"]
        self.save("blind/gold.jsonl", gold)
        self.execute()
        self.execute(2)
        self.judge()
        result = s.score_trial(self.root)
        self.assertEqual(result["decision"], s.WAIT)
        first = result["groups"][0]["rounds"][0]
        self.assertEqual(first["independentQuestions"], 39)
        self.assertEqual(first["sources"], 1)

    def test_changed_evidence_rejected(self):
        self.make_tasks()
        self.execute()
        self.judge()
        self.logs[0]["rawPrediction"]["locator"]["page"] = 42
        self.save("usage.jsonl", self.logs)
        with self.assertRaises(ValueError):
            s.generate_review_sheets(self.root)
        next((self.root / "raw").iterdir()).write_bytes(b"{}")
        with self.assertRaises(ValueError):
            s.score_trial(self.root)

    def test_green_and_time_cost(self):
        self.full()
        result = s.score_trial(self.root)
        self.assertEqual(result["decision"], s.PASS, result)
        metrics = result["groups"][0]["rounds"][0]["metrics"]
        self.assertEqual(metrics["speedup"]["rate"], 1.5)
        self.assertEqual(metrics["assistedPerCar"]["rate"], 80)
        self.assertEqual(metrics["location"]["denominator"], 25)
        self.assertEqual(metrics["reasonable"]["numerator"], 15)
        self.assertEqual(metrics["actualPerCar"]["rate"], 0)
        self.assertIn("阶段 08", (self.root / "scores.md").read_text(encoding="utf8"))
        self.logs[0]["actualCostUsd"] = 0.01
        self.save("usage.jsonl", self.logs)
        self.assertEqual(s.score_trial(self.root)["decision"], s.FAIL)

    def test_raw_false_positive_on_retry(self):
        self.full()
        (self.root / "replay/2/q25.json").write_bytes(e.encode(answer()))
        self.execute(2, "q25")
        self.judge()
        self.assertIn("CONDITIONAL", self.logs[-1]["rawRuleFlags"])
        last = e.rows(self.root, "candidates.jsonl")[-1]
        self.assertEqual(last["prediction"]["result"]["value"], "unknown")
        result = s.score_trial(self.root)
        self.assertEqual(result["decision"], s.FAIL)
        rounds = result["groups"][0]["rounds"]
        self.assertEqual(rounds[0]["decision"], s.PASS)
        self.assertEqual(rounds[1]["metrics"]["falsePositive"], s._metric(1, 26))
        self.assertEqual(rounds[1]["independentQuestions"], 40)

    def test_unknown_cannot_pass(self):
        self.full(all_unknown=True)
        self.assertEqual(s.score_trial(self.root)["decision"], s.FAIL)

    def test_insufficient_data_and_missing_billing(self):
        self.make_tasks(40)
        self.assertEqual(s.score_trial(self.root)["decision"], s.WAIT)
        self.execute()
        self.judge()
        self.assertEqual(s.score_trial(self.root)["decision"], s.WAIT)
        self.execute(2)
        self.judge()
        self.save("judgments.jsonl", self.judgments[:-1])
        self.assertEqual(s.score_trial(self.root)["decision"], s.WAIT)
        self.judgments[0]["manualMinutes"] = None
        self.save("judgments.jsonl", self.judgments)
        self.assertEqual(s.score_trial(self.root)["decision"], s.WAIT)
        self.judge()
        self.logs[2]["actualCostUsd"] = None
        self.save("usage.jsonl", self.logs)
        self.assertEqual(s.score_trial(self.root)["decision"], s.WAIT)
        self.assertIn("待对账", (self.root / "scores.md").read_text(encoding="utf8"))

    def test_empty_denominators(self):
        self.make_tasks()
        self.execute()
        self.execute(2)
        self.judge()
        result = s.score_trial(self.root)
        self.assertEqual(result["decision"], s.WAIT)
        self.assertIsNone(result["groups"][0]["rounds"][0]["metrics"]["reasonable"]["rate"])

    def test_worst_round_and_human_veto(self):
        self.full()
        for key, value, reason in [("seconds", 31, "LOCATION"), ("assistedMinutes", 3, "SPEED"),
                                   ("reasonCorrect", False, "REFUSAL"), ("scopeCorrect", False, "SCOPE"),
                                   ("falsePositive", True, "FALSE_POSITIVE")]:
            judgments = deepcopy(self.judgments)
            for row in judgments[65:68] if key in ("reasonCorrect", "scopeCorrect") else judgments[40:42]:
                row[key] = value
            self.save("judgments.jsonl", judgments)
            result = s.score_trial(self.root)
            self.assertEqual(result["decision"], s.FAIL)
            self.assertIn(reason, result["groups"][0]["rounds"][1]["reasons"])

    def test_answerable_abstentions(self):
        self.make_tasks(40)
        for i in range(6):
            (self.root / "replay/2" / f"q{i}.json").write_bytes(e.encode(answer(True)))
        cited = answer(True)
        cited["prediction"]["locator"] = LOC
        (self.root / "replay/2/q0.json").write_bytes(e.encode(cited))
        self.execute()
        self.execute(2)
        self.judge()
        group = s.score_trial(self.root)["groups"][0]
        self.assertEqual(group["decision"], s.FAIL)
        self.assertIn("MISSED", group["rounds"][1]["reasons"])
        self.assertIn("EXTRACTION", group["rounds"][1]["reasons"])
        self.assertEqual(group["rounds"][1]["metrics"]["missed"], s._metric(6, 25))
        self.assertEqual(group["rounds"][1]["metrics"]["extraction"], s._metric(19, 25))


if __name__ == "__main__":
    unittest.main()
