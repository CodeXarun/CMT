import csv
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import DEFAULT_OUTPUT_DIR, ReviewStore, create_server


class TestWebApp(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.input_dir = os.path.join(self.test_dir, "input")
        self.output_dir = os.path.join(self.test_dir, "output")
        os.makedirs(self.input_dir, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)

        self.apps_path = os.path.join(self.input_dir, "applications.jsonl")
        self.drafts_path = os.path.join(self.output_dir, "drafts.jsonl")
        self.rules_path = os.path.join(self.output_dir, "rule_checks.csv")

        apps = [
            {
                "application_id": "APP-101",
                "submitted_at": "2026-11-06T10:00:00+05:30",
                "applicant": {"name": "Sofia Mehta", "email": "sofia@example.com"},
                "requested_areas": ["METAL"],
                "experience": "MIG welding",
                "project_idea": "Bench frame",
            },
            {
                "application_id": "APP-102",
                "submitted_at": "2026-11-07T10:00:00+05:30",
                "applicant": {"name": "Ravi Kumar", "phone": "+917000000001"},
                "requested_areas": ["WOOD"],
                "experience": "",
                "project_idea": "",
            },
        ]
        with open(self.apps_path, "w", encoding="utf-8") as f:
            for a in apps:
                f.write(json.dumps(a) + "\n")

        with open(self.rules_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["application_id", "area_id", "check", "result", "detail"],
            )
            writer.writeheader()
            for check in ("area_open", "age", "induction", "availability"):
                writer.writerow({
                    "application_id": "APP-101",
                    "area_id": "METAL",
                    "check": check,
                    "result": "pass",
                    "detail": "Fixture check for {}".format(check),
                })

        with open(self.drafts_path, "w", encoding="utf-8") as f:
            f.write(json.dumps({
                "application_id": "APP-101",
                "tags": ["metalwork"],
                "summary": "Welding summary",
                "suggested_areas": [{"area_id": "METAL", "reason": "Requested"}],
                "evidence": [{"field": "experience", "quote": "MIG welding"}],
                "questions_for_staff": [],
                "needs_review": False,
                "review_reasons": [],
                "drafted_by": "offline",
                "model": "",
            }) + "\n")

        self.server = create_server(
            host="127.0.0.1",
            port=0,
            input_dir=self.input_dir,
            output_dir=self.output_dir,
            frontend_dist=os.path.join(self.test_dir, "no_dist"),
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as resp:
            return resp.status, resp.read().decode("utf-8")

    def _post(self, path, payload):
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_health_cors_and_application_list_filters(self):
        status, health = self._get("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(health)["status"], "ok")

        status, raw = self._get("/api/applications")
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertEqual(data["counts"]["total"], 2)
        self.assertEqual(data["counts"]["pending"], 2)

        # Search by name
        _, raw_q = self._get("/api/applications?q=Sofia")
        self.assertEqual(len(json.loads(raw_q)["applications"]), 1)

        # Filter by area
        _, raw_area = self._get("/api/applications?area=WOOD")
        self.assertEqual(json.loads(raw_area)["applications"][0]["application_id"], "APP-102")

    def test_application_details_and_missing_draft_handled(self):
        status, raw = self._get("/api/applications/APP-101")
        self.assertEqual(status, 200)
        detail = json.loads(raw)
        self.assertEqual(detail["draft"]["summary"], "Welding summary")
        self.assertEqual(len(detail["rule_checks"]), 1)

        # APP-102 has no draft or rule checks in fixture -> handled safely
        status2, raw2 = self._get("/api/applications/APP-102")
        self.assertEqual(status2, 200)
        detail2 = json.loads(raw2)
        self.assertIsNone(detail2["draft"])
        self.assertEqual(detail2["rule_checks"], [])

    def test_decisions_validation_history_persistence_and_csv_export(self):
        # Empty CSV export works cleanly
        status, empty_csv = self._get("/api/decisions/export")
        self.assertEqual(status, 200)
        self.assertEqual(len(list(csv.DictReader(io.StringIO(empty_csv)))), 0)

        # Decline without reason -> 400
        code, err = self._post("/api/decisions", {
            "application_id": "APP-101",
            "decision": "decline",
            "reason": "",
        })
        self.assertEqual(code, 400)
        self.assertIn("reason", err["error"].lower())

        # Invalid decision -> 400
        code, _ = self._post("/api/decisions", {
            "application_id": "APP-101",
            "decision": "auto_approve",
            "reason": "nope",
        })
        self.assertEqual(code, 400)

        # Unknown application -> 404
        code, _ = self._post("/api/decisions", {
            "application_id": "APP-MISSING",
            "decision": "book_induction",
        })
        self.assertEqual(code, 404)

        with open(self.apps_path, encoding="utf-8") as f:
            apps_before = f.read()
        with open(self.drafts_path, encoding="utf-8") as f:
            drafts_before = f.read()

        # Request more info, then book induction -> both preserved in history
        code1, _ = self._post("/api/decisions", {
            "application_id": "APP-101",
            "decision": "request_info",
            "reason": "Please confirm PPE size.",
            "staff_id": "alice",
        })
        self.assertEqual(code1, 201)

        code2, _ = self._post("/api/decisions", {
            "application_id": "APP-101",
            "decision": "book_induction",
            "induction_datetime": "2026-12-10T14:00",
            "staff_id": "bob",
        })
        self.assertEqual(code2, 201)

        # Verify history and latest status
        _, detail_raw = self._get("/api/applications/APP-101")
        detail = json.loads(detail_raw)
        self.assertEqual(detail["status"], "booked")
        self.assertEqual(len(detail["decision_history"]), 2)
        self.assertEqual(detail["decision_history"][0]["decision"], "request_info")
        self.assertEqual(detail["decision_history"][1]["decision"], "book_induction")

        # Verify CSV export has both decisions
        _, csv_text = self._get("/api/decisions/export")
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["applicant_name"], "Sofia Mehta")
        self.assertEqual(rows[1]["staff_id"], "bob")

        # Original applications and AI drafts untouched
        with open(self.apps_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), apps_before)
        with open(self.drafts_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), drafts_before)

        # Restart server against same output_dir -> decisions persist
        self.server.shutdown()
        self.server.server_close()
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            input_dir=self.input_dir,
            output_dir=self.output_dir,
            frontend_dist=os.path.join(self.test_dir, "no_dist"),
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        _, raw_after = self._get("/api/applications/APP-101")
        detail_after = json.loads(raw_after)
        self.assertEqual(detail_after["status"], "booked")
        self.assertEqual(len(detail_after["decision_history"]), 2)

    def test_database_created_on_startup_with_absolute_path(self):
        import sqlite3

        db_path = os.path.join(self.output_dir, "decisions.db")
        self.assertTrue(os.path.isabs(db_path))
        self.assertTrue(os.path.exists(db_path))

        conn = sqlite3.connect(db_path)
        try:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
        finally:
            conn.close()
        self.assertIn("staff_decisions", tables)

        # Verify the default path resolves to <repo>/output/decisions.db
        expected_default = os.path.abspath(os.path.join(DEFAULT_OUTPUT_DIR, "decisions.db"))
        store = ReviewStore()
        self.assertTrue(os.path.isabs(store.decisions_db_path))
        self.assertEqual(store.decisions_db_path, expected_default)

    def test_all_decision_types_special_chars_csv_and_concurrency(self):
        import sqlite3

        # Malformed JSON -> 400
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/decisions",
            data=b"{bad json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 400)

        # Missing reason for request_info -> 400
        code, _ = self._post("/api/decisions", {
            "application_id": "APP-101",
            "decision": "request_info",
            "reason": "",
        })
        self.assertEqual(code, 400)

        # All 3 decision types for APP-101, including commas & quotes in reason
        c1, _ = self._post("/api/decisions", {
            "application_id": "APP-101",
            "decision": "request_info",
            "reason": 'Need safety gear, goggles, and "gloves"',
            "staff_id": "alice",
        })
        c2, _ = self._post("/api/decisions", {
            "application_id": "APP-101",
            "decision": "book_induction",
            "induction_datetime": "2026-12-15T10:30",
            "reason": "Booked slot",
            "staff_id": "bob",
        })
        c3, _ = self._post("/api/decisions", {
            "application_id": "APP-101",
            "decision": "decline",
            "reason": "Age requirement not met, please reapply later",
            "staff_id": "carol",
        })
        self.assertEqual((c1, c2, c3), (201, 201, 201))

        # Concurrent submissions on APP-102
        errors = []

        def worker(idx):
            code, _ = self._post("/api/decisions", {
                "application_id": "APP-102",
                "decision": "request_info",
                "reason": f"Concurrent note {idx}",
                "staff_id": f"staff-{idx}",
            })
            if code != 201:
                errors.append(code)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])

        # Verify chronological order & unique IDs in detail API
        _, raw = self._get("/api/applications/APP-101")
        detail = json.loads(raw)
        history = detail["decision_history"]
        self.assertEqual(len(history), 3)
        ids = [h["id"] for h in history]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(history[1]["induction_datetime"], "2026-12-15T10:30")
        self.assertEqual(detail["draft"]["summary"], "Welding summary")

        # Verify CSV export matches SQLite records and handles special chars
        _, csv_text = self._get("/api/decisions/export")
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0]["reason"], 'Need safety gear, goggles, and "gloves"')

        conn = sqlite3.connect(os.path.join(self.output_dir, "decisions.db"))
        try:
            db_count = conn.execute("SELECT COUNT(*) FROM staff_decisions").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(db_count, 8)


if __name__ == "__main__":
    unittest.main()
