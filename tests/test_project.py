import csv
import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from evaluate import (
    compute_needs_review_metrics,
    compute_run_variation,
    compute_tag_metrics,
    evaluate_dataset,
)
from src.ai.drafter import generate_ai_draft, generate_offline_draft
from src.pipeline.deduplicator import deduplicate_applications
from src.pipeline.processor import process_applications
from src.pipeline.validator import validate_application
from src.rules.rule_engine import check_application_rules


class TestCMTProject(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.input_dir = os.path.join(self.test_dir, "input")
        self.output_dir = os.path.join(self.test_dir, "output")
        os.makedirs(self.input_dir, exist_ok=True)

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
                }
            ],
        }

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_application_validation(self):
        valid_app = {
            "application_id": "APP-1",
            "applicant": {"name": "Sofia Mehta", "email": "sofia@example.com"},
            "requested_areas": ["METAL"],
        }
        ok, errors = validate_application(valid_app)
        self.assertTrue(ok)
        self.assertEqual(errors, [])

        bad_app = {
            "application_id": "",
            "applicant": {"name": "No Contact"},
            "requested_areas": [],
        }
        ok, errors = validate_application(bad_app)
        self.assertFalse(ok)
        self.assertTrue(len(errors) >= 2)

    def test_duplicate_handling(self):
        records = [
            {
                "line_number": 1,
                "data": {
                    "application_id": "APP-OLD",
                    "submitted_at": "2026-11-01T10:00:00+05:30",
                    "applicant": {"name": "Sofia Mehta", "email": "sofia@example.com"},
                },
            },
            {
                "line_number": 2,
                "data": {
                    "application_id": "APP-NEW",
                    "submitted_at": "2026-11-10T10:00:00+05:30",
                    "applicant": {"name": "Sofia Mehta", "email": "sofia@example.com"},
                },
            },
        ]
        current, superseded = deduplicate_applications(records)
        self.assertEqual([r["data"]["application_id"] for r in current], ["APP-NEW"])
        self.assertEqual([r["data"]["application_id"] for r in superseded], ["APP-OLD"])

    def test_rule_checking(self):
        app = {
            "application_id": "APP-1",
            "applicant": {"date_of_birth": "2000-01-01"},
            "requested_areas": ["METAL"],
            "inductions": [{"induction": "IND-METAL", "completed_on": "2026-06-01"}],
            "availability": {
                "timezone": "Asia/Kolkata",
                "windows": [{"day": "Sat", "from": "14:00", "to": "16:00"}],
            },
        }
        results = check_application_rules(app, self.areas_data)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["eligible"])

        # Missing induction -> ineligible
        app["inductions"] = []
        results = check_application_rules(app, self.areas_data)
        self.assertFalse(results[0]["eligible"])
        self.assertFalse(results[0]["checks"]["induction"])

    @patch.dict(os.environ, {"LLM_MODEL": "openai/gpt-oss-120b"})
    @patch("src.ai.drafter.generate_llm_response")
    def test_ai_draft_generation_retry_and_validation(self, mock_llm):
        mock_llm.side_effect = [
            "not valid json",
            json.dumps({
                "tags": ["metalwork", "invalid_tag"],
                "summary": "Wants to build a steel bench.",
                "suggested_areas": [
                    {"area_id": "METAL", "reason": "Matches welding experience."},
                    {"area_id": "WOOD", "reason": "Should be filtered out."},
                ],
                "questions_for_staff": ["What steel thickness?"],
            }),
        ]
        app = {
            "application_id": "APP-1",
            "applicant": {"name": "Sofia Mehta", "email": "private@example.com"},
            "requested_areas": ["METAL"],
            "experience": "MIG welding course.",
            "project_idea": "Steel bench frame.",
        }
        rules = [{"area_id": "METAL", "eligible": True, "checks": {}}]
        draft = generate_ai_draft(app, rules)

        self.assertEqual(mock_llm.call_count, 2)
        self.assertEqual(draft["tags"], ["metalwork"])
        self.assertEqual(draft["suggested_areas"], [{"area_id": "METAL", "reason": "Matches welding experience."}])
        self.assertEqual(draft["drafted_by"], "llm")
        self.assertEqual(draft["model"], "openai/gpt-oss-120b")
        self.assertEqual(draft["evidence"][0]["quote"], "MIG welding course.")
        self.assertNotIn("private@example.com", json.dumps(mock_llm.call_args.args[0]))

    def test_offline_draft_and_rule_needs_review(self):
        app = {
            "application_id": "APP-1",
            "applicant": {"name": "Sofia"},
            "requested_areas": ["METAL"],
            "experience": "MIG welding",
            "project_idea": "Bench",
        }
        draft = generate_offline_draft(app, [{"area_id": "METAL", "eligible": False}])
        self.assertEqual(draft["drafted_by"], "offline")
        self.assertEqual(draft["model"], "")
        self.assertTrue(draft["needs_review"])

    @patch("src.pipeline.processor.generate_ai_draft")
    def test_pipeline_outputs_and_offline_fallback(self, mock_ai):
        mock_ai.side_effect = RuntimeError("API unavailable")

        with open(os.path.join(self.input_dir, "areas.json"), "w", encoding="utf-8") as f:
            json.dump(self.areas_data, f)

        lines = [
            "{bad json",
            json.dumps({
                "application_id": "APP-1",
                "submitted_at": "2026-11-10T10:00:00+05:30",
                "applicant": {"name": "Sofia", "email": "sofia@example.com", "date_of_birth": "2000-01-01"},
                "requested_areas": ["METAL"],
                "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "14:00", "to": "16:00"}]},
                "experience": "MIG welding",
                "project_idea": "Bench",
                "inductions": [],
            }),
        ]
        with open(os.path.join(self.input_dir, "applications.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

        process_applications(self.input_dir, self.output_dir, offline=False)

        for fname in ("rejected.csv", "superseded.csv", "rule_checks.csv", "drafts.jsonl"):
            self.assertTrue(os.path.exists(os.path.join(self.output_dir, fname)))

        with open(os.path.join(self.output_dir, "rejected.csv"), encoding="utf-8") as f:
            self.assertEqual(len(list(csv.DictReader(f))), 1)

        with open(os.path.join(self.output_dir, "drafts.jsonl"), encoding="utf-8") as f:
            drafts = [json.loads(line) for line in f if line.strip()]
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["drafted_by"], "offline")

    def test_evaluation_metrics_and_report(self):
        tag_m = compute_tag_metrics([
            {"sample_id": "S01", "expected_tags": ["repair"], "predicted_tags": ["repair"]},
            {"sample_id": "S02", "expected_tags": ["woodworking"], "predicted_tags": ["metalwork"]},
        ])
        self.assertAlmostEqual(tag_m["f1"], 0.5)
        self.assertAlmostEqual(tag_m["exact_match"], 0.5)

        rev_m = compute_needs_review_metrics([
            {"sample_id": "S01", "expected_needs_review": True, "predicted_needs_review": True},
            {"sample_id": "S02", "expected_needs_review": False, "predicted_needs_review": True},
        ])
        self.assertAlmostEqual(rev_m["accuracy"], 0.5)
        self.assertEqual(rev_m["fp"], 1)

        var_m = compute_run_variation([
            {"S01": {"tags": ["repair"], "summary": "A", "needs_review": False}},
            {"S01": {"tags": ["repair", "electronics"], "summary": "A", "needs_review": False}},
        ])
        self.assertAlmostEqual(var_m["changed_pct"], 100.0)

        with open(os.path.join(self.input_dir, "labelled_sample.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"sample_id": "S01", "experience": "Fix radios", "project_idea": "Repair", "expected_tags": ["repair"], "expected_needs_review": False}) + "\n")

        res = evaluate_dataset(self.input_dir, self.output_dir, runs=2, offline=True)
        self.assertTrue(os.path.exists(res["report_path"]))


if __name__ == "__main__":
    unittest.main()
