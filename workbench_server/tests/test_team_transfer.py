"""Exercise the same loopback, strict JSON, pinned Git and guard paths used by the workbench."""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from workbench_server.tests import test_versions as tests
from workbench_server.db import read_conn


class TeamReview(unittest.TestCase):
    setUp = tests.VersionWorkflow.setUp
    tearDown = tests.VersionWorkflow.tearDown
    _client = tests.VersionWorkflow._client
    catalog = tests.VersionWorkflow.catalog
    change = tests.VersionWorkflow.change
    approve = tests.VersionWorkflow.approve
    car = tests.VersionWorkflow.car
    path = tests.VersionWorkflow.path
    url = "/api/workbench/team-review"

    def packet(self, **more):
        snap = self.service.rules.read_base_snapshot()[0]
        data = dict(schema="SafeCarTeamReviewV1", catalogSha256=snap["rawSha256"], kind="edit_car",
                    target=self.car, fields={"price.note": "合成资料"})
        return json.dumps({**data, **more}, ensure_ascii=False, separators=(",", ":"))

    def post(self, raw, expected=200, **more):
        status, value, _ = self.author.json("POST", self.url,
            json_body={"baseCommit": self.base_commit, "raw": raw, **more})
        self.assertEqual(status, expected, value)
        return value

    def test_preview_is_repeatable_read_only_and_uses_trusted_comparison(self):
        raw = self.packet(fields={"price.note": "合成资料", "price.msrpMin": 12, "price.msrpMax": 13.8,
            "keywords": ["测试", "新词"], "dataSourceNote": "公开资料说明",
            "referenceLinks": [{"type": "official-spec", "label": "来源", "url": "https://www.example.com/spec"}]})
        with patch.object(self.service.rules, "evaluate_candidate", wraps=self.service.rules.evaluate_candidate) as call:
            value = self.post(raw)
            self.assertEqual(value, self.post(raw))
            self.assertEqual(call.call_count, 2)
        self.assertEqual(value["fields"], json.loads(raw)["fields"])
        self.assertEqual(value["sha256"], hashlib.sha256(raw.encode("utf-8")).hexdigest())
        self.assertEqual(value["target"], self.car)
        self.assertEqual(self.catalog(), self.initial)
        with read_conn(self.service.config.db_path) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM submissions").fetchone()[0], 0)

    def test_only_manual_submission_after_preview_can_reach_review_and_external_export(self):
        value = self.post(self.packet())
        original = next(row for row in self.initial["cars"] if row["id"] == self.car)
        car = {**original, "price": {**original["price"], "note": value["fields"]["price.note"]}}
        path = "/api/workbench/submissions"
        status, draft, _ = self.author.json("POST", path, idempotency_key="manual-save",
            json_body=dict(kind="edit_car", targetCarId=self.car, title="本机手动复核", carPayload=car))
        self.assertEqual(status, 201, draft)
        path += "/" + draft["id"]
        status, submitted, _ = self.author.json("POST", path + "/submit", idempotency_key="manual-submit",
            json_body={"expectedVersion": draft["version"]})
        self.assertEqual(status, 200, submitted)
        status, approved, _ = self.admin.json("POST", path + "/review", idempotency_key="manual-review",
            json_body=dict(action="approve_human", expectedVersion=submitted["version"], reason="隔离复核",
                           expectedCandidateSha256=submitted["frozenCandidateJsonSha256"]))
        self.assertEqual(status, 200, approved)
        status, output, _ = self.admin.json("POST", path + "/export", idempotency_key="manual-export",
            json_body={"expectedVersion": approved["version"]})
        self.assertEqual(status, 200, output)
        self.assertEqual(output["submission"]["status"], "exported_for_manual_pr")
        self.assertTrue(output["manualPrSummary"]["syntheticDemoOnly"])
        exported = json.loads((Path(output["exportPath"]) / "src/data/cars.json").read_bytes())
        self.assertEqual(next(row for row in exported["cars"] if row["id"] == self.car), car)
        self.assertEqual(self.catalog(), self.initial)

    def test_reject_wrong_catalog_identity_or_version_and_recheck_head(self):
        raw = self.packet()
        self.post(raw, 409, baseCommit="f"*40)
        self.post(self.packet(catalogSha256="a"*64), 409)
        self.post(self.packet(target="synth-verified-sedan-2026"), 400)
        self.post(self.packet(target="missing"), 400)
        with patch.object(self.service.rules, "current_head_commit", return_value="f"*40):
            self.post(raw, 409)
        self.approve()
        self.post(raw, 409)

    def test_only_exact_changes_no_mixing_or_partial_fallback(self):
        raw = self.packet()
        self.post(raw, 400, accepted=True)
        for bad in (raw[:-1], 'x' * 65537, [], self.packet(approved=True), self.packet(kind="new_car"),
                    raw.replace('{"schema"', '{"target":"other","schema"'), self.packet(fields={}),
                    raw.replace('"合成资料"', 'NaN'), raw.replace('"合成资料"', '1e999')):
            self.post(bad, 400)
        for more in ({"price.msrpMin": False}, {"price.msrpMax": -1}, {"price.msrpMin": 11},
                     {"price.msrpMin": 15}, {"keywords": [False]}, {"referenceLinks": [{}]},
                     {"verificationStatus": "community-verified"}, {"safetyProfile": {}},
                     {"hardware.airbags.baseCount": 5}, {"contributors": []}, {"crashTests": []},
                     {"energyType": "ev"}, {"groupAdvice.oneLiner": "测试"}, {"__proto__": {}},
                     {"referenceLinks": [{"label": "测试", "type": "other", "url": "https://invalid.example/manual"}]}):
            self.post(self.packet(fields={"price.note": "合成资料", **more}), 400)

    def test_official_specs_roundtrip_in_an_ordinary_review_only(self):
        target = "synth-unverified-suv-2026"
        original = next(row for row in self.initial["cars"] if row["id"] == target)
        old = original["referenceLinks"]
        self.assertTrue(old)
        prefix = "https://www.gac-toyota.com.cn/specs"
        urls = [prefix + suffix for suffix in ("/4", "?car=威兰达", "?car=%E5%A8%81%E5%85%B0%E8%BE%BE")]
        urls.extend([
            "https://m.svw-volkswagen.com/carconfig/newsummary?customSeriesCode=4f8d6618005ec93a&customSubCode=2027_0",
            "https://vw.faw-vw.com/#/CarParamDetails?vsid=27",
            "https://operate-static.ftms.com.cn/operate/fae9230d-a028-42bc-9255-1c0340d570db.pdf",
        ])
        links = [*old, *[dict(type="official-spec", label="配置表", url=url) for url in urls]]
        raw = self.packet(target=target, fields={
            "price.note": "第一行\n第二行", "keywords": ["🚘" * 40], "referenceLinks": links,
        })
        receipt = self.post(raw)
        self.assertEqual(receipt["fields"], json.loads(raw)["fields"])
        self.assertEqual(receipt["sha256"], hashlib.sha256(raw.encode("utf-8")).hexdigest())
        self.assertEqual(self.post(raw), receipt)
        with patch("workbench_server.team_transfer.versions.source_policy", return_value=None):
            self.assertEqual(self.post(raw, 409)["error"]["code"], "BASE_RECHECK_FAILED")
        for url in urls:
            self.post(self.version_packet(sourceUrl=url), 400)
            self.post(self.packet(fields={"referenceLinks": [
                dict(type="official-spec", label="来源", url=url + "&token=invalid")]}), 400)
            for kind in ("other", "ciasi"):
                self.post(self.packet(fields={"referenceLinks": [dict(type=kind, label="来源", url=url)]}), 400)
        for url in (prefix + "?car=威兰达&a=1", prefix + "/4?car=威兰达", prefix + "?car=%E5%A8",
                    prefix + "/4#part", prefix + "/0", "https://www.example.com/specs?car=A",
                    "https://sub.www.example.com/specs/4", "https://www.example.com/info#part"):
            self.post(self.packet(fields={"referenceLinks": [
                dict(type="official-spec", label="配置表", url=url)]}), 400)
        self.post(self.packet(target=target, fields={"referenceLinks": links[len(old):]}), 400)
        self.assertEqual(self.catalog(), self.initial)
        with read_conn(self.config.db_path) as conn:
            for table in ("submissions", "version_requests", "review_events"):
                self.assertEqual(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_ordinary_text_controls_and_utf16_limits_match_the_sender(self):
        for bad in ("A\tB", "A\rB", "A\x7fB", "A\x00B"):
            for fields in ({"keywords": [bad]}, {"dataSourceNote": bad}, {"price.note": bad}):
                self.post(self.packet(fields=fields), 400)
        for fields in ({"keywords": ["🚘" * 41]}, {"price.note": "🚘" * 251}):
            self.post(self.packet(fields=fields), 400)

    def test_existing_references_preserved_and_policy_cannot_be_overridden(self):
        self.post(self.packet(target="synth-unverified-suv-2026", fields={"referenceLinks": []}), 400)
        with patch.object(self.service.rules, "classify_risk", return_value=("v1_paused", [], [])):
            self.post(self.packet(), 409)

    def version_packet(self, target=None, **changes):
        fields = dict(generation=1, modelYear=2025, power="REEV", trim="标准版",
                      sourceUrl="https://www.example.com/manual")
        return self.packet(kind="version", target=target or self.car, fields={**fields, **changes})

    def test_version_suggestion_only_reads_identity_even_for_a_verified_base_car(self):
        for car in (self.car, "synth-verified-sedan-2026"):
            raw = self.version_packet(target=car, generation="unknown", trim=None)
            preview = self.post(raw)
            self.assertEqual(preview, self.post(raw))
            self.assertEqual(preview["kind"], "version")
            self.assertEqual(preview["mappingRevision"], 0)
            self.assertEqual(preview["fields"], json.loads(raw)["fields"])
            self.assertNotIn("warnings", preview)
            self.assertEqual(preview["sha256"], hashlib.sha256(raw.encode("utf-8")).hexdigest())
        with read_conn(self.service.config.db_path) as conn:
            for name in ("version_requests", "submissions", "approved_versions"):
                self.assertEqual(conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0], 0)
        self.assertEqual(self.catalog(), self.initial)

    def test_version_rejects_mixed_unsupported_and_unbound_identity(self):
        for changes in (dict(generation=True), dict(generation=0), dict(generation=2**53), dict(modelYear=False),
                        dict(modelYear=2026.5), dict(modelYear="2026"), dict(modelYear=999), dict(power="EREV"),
                        dict(trim=""), dict(trim=" 豪华"), dict(trim="a\nb"), dict(trim="🚘"*61),
                        dict(trim=None, modelYear="unknown", generation="unknown", power="unknown"),
                        dict(sourceUrl="https://www.example.com/"), dict(sourceUrl="https://example.invalid/a"),
                        dict(sourceUrl="https://www.example.com/a?b"), dict(sourceUrl=False), dict(note="私有说明"),
                        dict(versionId="old"), dict(seriesId=self.car), dict(market="CN"), dict(kind="initial"),
                        dict(verificationStatus="community-verified"), dict(crashTests=[]), {"price.note": "价格"}):
            with self.subTest(changes=changes):
                self.post(self.version_packet(**changes), 400)
        raw = self.version_packet()
        self.post(raw.replace('"trim":"标准版",', ''), 400)
        self.post(raw.replace('"version"', '"edit_car"'), 400)
        self.post(self.version_packet(target="missing"), 400)
        self.post(raw, 409, baseCommit="f"*40)
        self.post(self.packet(kind="version", catalogSha256="a"*64), 409)

    def test_version_review_checks_busy_requests_and_current_revision_without_replacing(self):
        row = self.change("create", client=self.other)
        self.assertEqual(self.post(self.version_packet(), 409)["error"]["code"], "APPLICATION_BUSY")
        self.change("cancel", row, client=self.other)
        self.proposal.update(trim="ＡＢＣ 标准版")
        self.approve()
        self.assertEqual(self.post(self.version_packet(trim="abc  标准版"), 409)["error"]["code"],
                         "VERSION_ALREADY_MAPPED")
        second = self.version_packet(modelYear=2026)
        self.assertEqual(self.post(second)["mappingRevision"], 1)
        self.proposal.update(kind="year", modelYear=2027)
        self.approve()
        self.assertEqual(self.post(second)["mappingRevision"], 2)
        self.change("create", expected=409, mappingRevision=1)

    def test_manual_version_registration_needs_series_and_independent_review(self):
        suggestion = self.post(self.version_packet())
        fields = suggestion["fields"]
        self.change("create", expected=400, proposal=fields)
        self.change("create", expected=400, proposal={**self.proposal, **fields, "note": ""})
        self.proposal.update(fields)
        self.assertEqual(self.approve()[0]["sourceIds"], [fields["sourceUrl"]])
        self.assertEqual(self.catalog()["cars"], self.initial["cars"])
        self.assertEqual(self.post(self.version_packet(), 409)["error"]["code"], "VERSION_ALREADY_MAPPED")
