import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from workbench_server.tests import test_workbench_e2e as suite
from workbench_server.report_leads import version_targets
from workbench_server.errors import WorkbenchError
from workbench_server.db import read_conn, write_tx
from workbench_server.rules_engine import _lock_reports
from workbench_server.audit import verify_audit_chain


class VersionTests(unittest.TestCase):
    def test_sourced_targets(self):
        car = {"id": "test-car", "energyType": "hybrid"}
        self.assertEqual(version_targets(car)[0]["power"], "unknown")
        row = dict(carId=car["id"], seriesId="s", seriesName="series", versionId="a",
                   modelYear=2025, generation=1, power="EREV", market="CN", trim=None, sourceIds=["manual"])
        sources = frozenset(["manual"])
        targets = version_targets(car, (row, dict(row, versionId="b", power="BEV", modelYear=2026)), sources)
        self.assertEqual([v["power"] for v in targets], ["REEV", "BEV"])
        for patch in [dict(carId="other"), dict(sourceIds=[]), dict(sourceIds=["unknown"]),
                      dict(power="hybrid"), dict(generation=True), dict(modelYear=float("inf")),
                      dict(market="US"), dict(crashTests=[]), dict(seriesId="other"), dict(versionId="a")]:
            with self.subTest(patch=patch), self.assertRaises(WorkbenchError):
                version_targets(car, (row, {**row, "versionId": "b", **patch}), sources)

    def test_numeric_lock(self):
        base = {"crashTests": [{"score": 1.0}, {"score": 0.0}]}
        _lock_reports({"crashTests": [{"score": 1}, {"score": 0}]}, base)
        for reports in [[], None, list(reversed(base["crashTests"])), [{"score": True}, {"score": False}],
                        [{"score": float("nan")}, {"score": 0}]]:
            with self.assertRaises(WorkbenchError):
                _lock_reports({"crashTests": reports}, base)


class ReportTests(unittest.TestCase):
    setUp = suite.WorkbenchE2ETests.setUp
    tearDown = suite.WorkbenchE2ETests.tearDown
    _client = suite.WorkbenchE2ETests._client
    _get_base_car = suite.WorkbenchE2ETests._get_base_car
    path = "/api/workbench/report-leads"
    car_id = "synth-unverified-suv-2026"

    def lead(self):
        return dict(baseCommit=self.base_commit, carId=self.car_id, versionId=self.car_id,
                    agency="C-IASI", kind="historical", note="private lead note",
                    reportUrl="https://www.ciasi.org.cn/products/show-990001.html")

    def test_receipt_is_private_idempotent_and_isolated(self):
        client, other, admin = [self._client(uid) for uid in ("contrib_a", "contrib_b", "reviewer_a")]
        catalog = client.json("GET", "/api/workbench/catalog")[1]
        self.assertEqual(catalog["versionsByCar"][self.car_id][0]["power"], "unknown")
        body = self.lead()
        def send():
            return client.json("POST", self.path, json_body=body, idempotency_key="one")[:2]
        status, saved = send()
        self.assertEqual(status, 201, saved)
        self.assertEqual(send(), (201, saved))
        body["note"] = "changed"
        self.assertEqual(send()[0], 400)
        query = self.path + "?carId=" + self.car_id
        self.assertEqual(other.json("GET", query)[1]["items"], [])
        self.assertEqual(other.json("GET", self.path)[0], 403)
        self.assertEqual(admin.json("GET", self.path)[1]["pending"], [{"carId": self.car_id, "count": 1}])
        self.assertEqual(len(admin.json("GET", query)[1]["items"]), 1)
        receipt = self.path + "/" + saved["id"] + "/receive"
        self.assertEqual(client.json("POST", receipt, json_body={}, idempotency_key="r")[0], 403)
        for _ in range(2):
            self.assertEqual(admin.json("POST", receipt, json_body={}, idempotency_key="r")[0], 200)
        self.assertEqual(admin.json("POST", receipt, json_body={}, idempotency_key="again")[0], 409)
        self.assertTrue(client.json("GET", query)[1]["items"][0]["receivedAt"])
        self.assertEqual(admin.json("GET", self.path)[1]["pending"], [])
        self.assertEqual(client.json("GET", "/api/workbench/catalog")[1], catalog)
        with read_conn(self.config.db_path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM submissions").fetchone()[0], 0)
            events = db.execute("SELECT metadata_json FROM review_events WHERE action LIKE 'report_lead_%'").fetchall()
            self.assertEqual(len(events), 2)
            self.assertNotIn("private lead note", str(events))
        verify_audit_chain(self.config.db_path, self.config.anchor_path, hmac_secret=self.service.hmac_secret)

    def test_validation(self):
        client = self._client("contrib_a")
        for i, patch in enumerate([dict(versionId="other"), dict(versionId=[self.car_id]), dict(note=" "),
                                   dict(kind="approve"), dict(agency="IIHS"), dict(reportUrl="https://example.com"),
                                   dict(summary={}), dict(contributors=[]), dict(carId=None), dict(reportUrl="https://[")]):
            status, data, _ = client.json("POST", self.path, json_body={**self.lead(), **patch},
                                          idempotency_key=str(i))
            self.assertEqual(status, 400, data)
        self.assertEqual(client.json("POST", self.path, json_body=dict(self.lead(), baseCommit="old"),
                                     idempotency_key="old")[0], 409)
        self.assertEqual(client.json("POST", self.path, json_body=self.lead(), use_csrf=False,
                                     idempotency_key="csrf")[0], 403)
        self.assertEqual(client.json("GET", self.path + "?carId=" + self.car_id)[1]["items"], [])

    def test_four_agencies_and_no_self_receipt(self):
        admin = self._client("reviewer_a")
        for agency, url in [("IIHS", "https://www.iihs.org/ratings/vehicle/example/sample/2025"),
                            ("C-NCAP", "https://www.c-ncap.org.cn/evaluation/abc"),
                            ("Euro-NCAP", "https://www.euroncap.com/assessments/example/sample/123/"),
                            ("C-IASI", self.lead()["reportUrl"])]:
            status, data, _ = admin.json("POST", self.path, idempotency_key=agency,
                json_body=dict(self.lead(), agency=agency, reportUrl=url))
            self.assertEqual(status, 201, data)
            self.assertEqual(admin.json("POST", self.path + "/" + data["id"] + "/receive",
                                        json_body={}, idempotency_key=agency)[0], 403)

    def test_draft_update_new_car_and_old_draft_submit(self):
        client = self._client("contrib_a")
        path = "/api/workbench/submissions"
        car = self._get_base_car(client, "synth-verified-sedan-2026")
        new = suite.build_new_unverified_car_payload()
        new["crashTests"] = car["crashTests"]
        for kind, payload, expected in [("new_car", new, 400), ("edit_car", car, 201)]:
            status, data, _ = client.json("POST", path, idempotency_key=kind,
                json_body=dict(kind=kind, targetCarId=payload["id"], title="sample", carPayload=payload))
            self.assertEqual(status, expected, data)
            if expected == 400:
                self.assertEqual(data["error"]["code"], "LOCKED_FIELD")
        path += "/" + data["id"]
        car["crashTests"] = []
        status, error, _ = client.json("PUT", path, idempotency_key="update",
            json_body=dict(expectedVersion=data["version"], carPayload=car))
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "LOCKED_FIELD")
        with write_tx(self.config.db_path) as db:
            db.execute("UPDATE submissions SET payload_json=? WHERE id=?", (json.dumps(car), data["id"]))
        status, error, _ = client.json("POST", path + "/submit", idempotency_key="submit",
            json_body=dict(expectedVersion=data["version"]))
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "LOCKED_FIELD")
