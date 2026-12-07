import csv
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.request
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import create_server
from src.pipeline.deduplicator import deduplicate_applications
from src.pipeline.processor import process_applications
from src.pipeline.reader import read_applications
from src.pipeline.validator import validate_application
from src.rules.rule_engine import check_application_rules


class TestPhase8IntegrationE2E(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.input_dir = os.path.join(self.test_dir, "input")
        self.output_dir = os.path.join(self.test_dir, "output")
        os.makedirs(self.input_dir, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)

        self.areas_data = {
            "as_of": "2026-12-01",
            "slot_timezone": "Asia/Kolkata",
            "areas": [
                {
                    "area_id": "METAL",
                    "name": "Metal shop",
                    "min_age": 18,
                    "guardian_below": 18,
                    "induction": "IND-METAL",
                    "open_slots": [["Sat", "14:00", "18:00"]],
                    "capacity": 4,
                    "status": "open",
                },
                {
                    "area_id": "WOOD",
                    "name": "Woodshop",
                    "min_age": 16,
                    "guardian_below": 18,
                    "induction": "IND-WOOD",
                    "open_slots": [["Tue", "18:00", "21:00"]],
                    "capacity": 8,
                    "status": "open",
                },
                {
                    "area_id": "LASER",
                    "name": "Laser cutter",
                    "min_age": 16,
                    "guardian_below": 18,
                    "induction": "IND-LASER",
                    "open_slots": [["Fri", "17:00", "20:00"]],
                    "capacity": 4,
                    "status": "closed",
                },
            ],
        }

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_validation_and_reader_edge_cases(self):
        empty_file = os.path.join(self.input_dir, "empty.jsonl")
        with open(empty_file, "w", encoding="utf-8") as f:
            f.write("\n   \n")
        apps, errs = read_applications(empty_file)
        self.assertEqual(apps, [])
        self.assertEqual(errs, [])

        mixed_file = os.path.join(self.input_dir, "mixed.jsonl")
        with open(mixed_file, "w", encoding="utf-8") as f:
            f.write("{bad json\n")
            f.write("123\n")  # non-dict JSON
            f.write(json.dumps({"application_id": "OK-1", "applicant": {"name": "A", "email": "a@b.com"}, "requested_areas": ["WOOD"]}) + "\n")
        apps, errs = read_applications(mixed_file)
        self.assertEqual(len(apps), 1)
        self.assertEqual(len(errs), 2)

        # Invalid types and missing fields
        for bad in [
            {"application_id": 123, "applicant": "not-dict", "requested_areas": "WOOD"},
            {"application_id": "X", "applicant": {"name": ""}, "requested_areas": []},
        ]:
            ok, errors = validate_application(bad)
            self.assertFalse(ok)
            self.assertTrue(len(errors) >= 2)

    def test_deduplication_invalid_dates_and_phone_matching(self):
        records = [
            {
                "line_number": 1,
                "data": {
                    "application_id": "A-OLD",
                    "submitted_at": "not-a-date",
                    "applicant": {"name": "Ravi", "phone": "+91 70001-23456"},
                },
            },
            {
                "line_number": 2,
                "data": {
                    "application_id": "A-NEW",
                    "submitted_at": "2026-11-15T10:00:00+05:30",
                    "applicant": {"name": "Ravi", "phone": "917000123456"},
                },
            },
        ]
        current, superseded = deduplicate_applications(records)
        self.assertEqual([r["data"]["application_id"] for r in current], ["A-NEW"])
        self.assertEqual([r["data"]["application_id"] for r in superseded], ["A-OLD"])

    def test_rule_engine_comprehensive_cases(self):
        # 1. Exact 60-min overlap & exact 12-month induction boundary -> eligible
        app_pass = {
            "application_id": "R-PASS",
            "applicant": {"date_of_birth": "2008-12-01"},  # exactly 18 on 2026-12-01
            "requested_areas": ["METAL"],
            "inductions": [{"induction": "IND-METAL", "completed_on": "2025-12-01"}],
            "availability": {
                "timezone": "Asia/Kolkata",
                "windows": [{"day": "Sat", "from": "14:00", "to": "15:00"}],
            },
        }
        res = check_application_rules(app_pass, self.areas_data)
        self.assertTrue(res[0]["eligible"])

        # 2. Multiple failures: minor without guardian, expired induction, closed area, <60m overlap, unknown area
        app_fail = {
            "application_id": "R-FAIL",
            "applicant": {"date_of_birth": "2010-01-01"},  # 16 on 2026-12-01
            "guardian": None,
            "requested_areas": ["WOOD", "LASER", "UNKNOWN"],
            "inductions": [{"induction": "IND-WOOD", "completed_on": "2025-11-30"}],  # >12m expired
            "availability": {
                "timezone": "Asia/Kolkata",
                "windows": [{"day": "Tue", "from": "18:00", "to": "18:45"}],  # 45m < 60m
            },
        }
        res_fail = {r["area_id"]: r for r in check_application_rules(app_fail, self.areas_data)}
        self.assertFalse(res_fail["WOOD"]["checks"]["guardian"])
        self.assertFalse(res_fail["WOOD"]["checks"]["induction"])
        self.assertFalse(res_fail["WOOD"]["checks"]["availability"])
        self.assertFalse(res_fail["LASER"]["checks"]["status"])
        self.assertFalse(res_fail["UNKNOWN"]["checks"]["area_exists"])

    @patch.dict(os.environ, {"LLM_API_KEY": "", "LLM_BASE_URL": "", "LLM_MODEL": ""})
    @patch("src.ai.drafter.generate_llm_response", side_effect=AssertionError("Must not call LLM in offline mode"))
    def test_end_to_end_offline_pipeline_to_api_restart_and_csv_export(self, _mock_llm):
        with open(os.path.join(self.input_dir, "areas.json"), "w", encoding="utf-8") as f:
            json.dump(self.areas_data, f)

        lines = [
            "{malformed json",
            json.dumps({"application_id": "BAD-1", "applicant": {"name": "No Contact"}, "requested_areas": ["WOOD"]}),
            json.dumps({
                "application_id": "APP-OLD",
                "submitted_at": "2026-11-01T10:00:00+05:30",
                "applicant": {"name": "Sofia Mehta", "email": "sofia@example.com", "date_of_birth": "2000-01-01"},
                "requested_areas": ["METAL"],
                "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "14:00", "to": "16:00"}]},
                "experience": "Old exp",
                "project_idea": "Old idea",
                "inductions": [],
            }),
            json.dumps({
                "application_id": "APP-CURR",
                "submitted_at": "2026-11-10T10:00:00+05:30",
                "applicant": {"name": "Sofia Mehta", "email": "sofia@example.com", "date_of_birth": "2000-01-01"},
                "requested_areas": ["METAL"],
                "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "14:00", "to": "16:00"}]},
                "experience": "MIG welding",
                "project_idea": "Garden bench",
                "inductions": [],
            }),
        ]
        with open(os.path.join(self.input_dir, "applications.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

        # 1. Run complete offline pipeline
        process_applications(self.input_dir, self.output_dir, offline=True)

        # 2. Start API server, verify dashboard & detail
        server = create_server(port=0, input_dir=self.input_dir, output_dir=self.output_dir, frontend_dist=os.path.join(self.test_dir, "no_dist"))
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{port}"
            dash = json.loads(urllib.request.urlopen(f"{base}/api/applications").read().decode())
            self.assertEqual(dash["counts"]["total"], 1)
            self.assertEqual(dash["counts"]["pending"], 1)

            det = json.loads(urllib.request.urlopen(f"{base}/api/applications/APP-CURR").read().decode())
            self.assertEqual(det["draft"]["drafted_by"], "offline")
            self.assertEqual(det["rule_checks"][0]["area_id"], "METAL")

            # 3. Record decisions including newline & quotes in reason
            for payload in [
                {"application_id": "APP-CURR", "decision": "request_info", "reason": 'Line 1\nLine 2, "quoted"', "staff_id": "alice"},
                {"application_id": "APP-CURR", "decision": "book_induction", "induction_datetime": "2026-12-20T14:00", "reason": "Booked", "staff_id": "bob"},
            ]:
                req = urllib.request.Request(
                    f"{base}/api/decisions",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 201)
        finally:
            server.shutdown()
            server.server_close()

        # 4. Restart server and verify SQLite persistence + CSV export does not mutate DB
        server2 = create_server(port=0, input_dir=self.input_dir, output_dir=self.output_dir, frontend_dist=os.path.join(self.test_dir, "no_dist"))
        port2 = server2.server_address[1]
        t2 = threading.Thread(target=server2.serve_forever, daemon=True)
        t2.start()
        try:
            base2 = f"http://127.0.0.1:{port2}"
            csv_txt = urllib.request.urlopen(f"{base2}/api/decisions/export").read().decode()
            rows = list(csv.DictReader(io.StringIO(csv_txt)))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["reason"], 'Line 1\nLine 2, "quoted"')
            self.assertEqual(rows[1]["staff_id"], "bob")

            conn = sqlite3.connect(os.path.join(self.output_dir, "decisions.db"))
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM staff_decisions").fetchone()[0], 2)
            finally:
                conn.close()
        finally:
            server2.shutdown()
            server2.server_close()


if __name__ == "__main__":
    unittest.main()
