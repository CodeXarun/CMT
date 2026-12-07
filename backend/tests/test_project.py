import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from openai import BadRequestError, RateLimitError

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from evaluate import (
    compute_needs_review_metrics,
    compute_run_variation,
    compute_tag_metrics,
    evaluate_dataset,
)
from src.ai.drafter import generate_ai_draft, generate_offline_draft
from src.ai.llm_client import (
    extract_failed_generation,
    generate_llm_response,
    get_retry_delay,
    reset_rate_limiter,
)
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

    @patch.dict(
        os.environ,
        {
            "LLM_API_KEY": "gsk_secret_test_key",
            "LLM_BASE_URL": "https://api.groq.com/openai/v1",
            "LLM_MODEL": "openai/gpt-oss-120b",
        },
    )
    @patch("src.ai.llm_client.OpenAI")
    def test_llm_client_successful_groq_request(self, mock_openai_cls):
        reset_rate_limiter()
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))]
        )
        mock_openai_cls.return_value = mock_client

        result = generate_llm_response([{"role": "user", "content": "hi"}])
        self.assertEqual(result, '{"ok": true}')

    def test_retry_after_header_message_and_backoff(self):
        # Retry-After header in seconds
        resp_sec = MagicMock(headers={"Retry-After": "6.5"})
        err_sec = RateLimitError("rate limit", response=resp_sec, body=None)
        self.assertAlmostEqual(get_retry_delay(err_sec, attempt=1), 6.5)

        # retry-after-ms header in milliseconds
        resp_ms = MagicMock(headers={"retry-after-ms": "4500"})
        err_ms = RateLimitError("rate limit", response=resp_ms, body=None)
        self.assertAlmostEqual(get_retry_delay(err_ms, attempt=1), 4.5)

        # Parsed from Groq error message when no headers exist
        err_msg = RuntimeError("Please try again in 7.25s.")
        self.assertAlmostEqual(get_retry_delay(err_msg, attempt=1), 7.25)

        # Exponential backoff fallback
        err_plain = RuntimeError("generic rate limit")
        self.assertAlmostEqual(get_retry_delay(err_plain, attempt=1, base_delay=2.0), 2.0)
        self.assertAlmostEqual(get_retry_delay(err_plain, attempt=2, base_delay=2.0), 4.0)

    @patch.dict(
        os.environ,
        {
            "LLM_API_KEY": "gsk_secret_test_key",
            "LLM_BASE_URL": "https://api.groq.com/openai/v1",
            "LLM_MODEL": "openai/gpt-oss-120b",
        },
    )
    @patch("src.ai.llm_client.time.sleep")
    @patch("src.ai.llm_client.OpenAI")
    def test_llm_client_429_retries_then_succeeds_and_bounds(self, mock_openai_cls, mock_sleep):
        reset_rate_limiter()
        mock_resp = MagicMock(headers={"Retry-After": "3"})
        rate_err = RateLimitError(
            "429 rate limit with gsk_secret_test_key",
            response=mock_resp,
            body=None,
        )
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            rate_err,
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))]),
        ]
        mock_openai_cls.return_value = mock_client

        result = generate_llm_response([{"role": "user", "content": "hi"}], max_attempts=3)
        self.assertEqual(result, "ok")
        # The retry waits for the Retry-After window (3s) plus bounded jitter.
        wait_calls = [call.args[0] for call in mock_sleep.call_args_list]
        self.assertEqual(len(wait_calls), 1)
        self.assertGreaterEqual(wait_calls[0], 3.0)
        self.assertLessEqual(wait_calls[0], 3.0 * 1.25 + 0.01)

        # Bounded failure masks API key
        mock_client.chat.completions.create.side_effect = rate_err
        with self.assertRaises(RuntimeError) as ctx:
            generate_llm_response([{"role": "user", "content": "hi"}], max_attempts=2)
        self.assertNotIn("gsk_secret_test_key", str(ctx.exception))

    @patch("src.pipeline.processor.time.sleep")
    @patch("src.pipeline.processor.time.perf_counter")
    @patch("src.pipeline.processor.generate_ai_draft")
    def test_pipeline_request_pacing_online_vs_offline(self, mock_ai, mock_perf, mock_sleep):
        now = [0.0]
        durations = iter([1.5, 5.5, 1.0])

        def fake_ai(*_args, **_kwargs):
            now[0] += next(durations)
            return {
                "application_id": "APP-X",
                "tags": ["metalwork"],
                "summary": "Summary",
                "suggested_areas": [],
                "evidence": [],
                "questions_for_staff": [],
                "needs_review": False,
                "review_reasons": [],
                "drafted_by": "llm",
                "model": "openai/gpt-oss-120b",
            }

        mock_ai.side_effect = fake_ai
        mock_perf.side_effect = lambda: now[0]

        with open(os.path.join(self.input_dir, "areas.json"), "w", encoding="utf-8") as f:
            json.dump(self.areas_data, f)

        apps = [
            {
                "application_id": f"APP-{i}",
                "submitted_at": "2026-11-10T10:00:00+05:30",
                "applicant": {"name": f"User {i}", "email": f"u{i}@example.com", "date_of_birth": "2000-01-01"},
                "requested_areas": ["METAL"],
                "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "14:00", "to": "16:00"}]},
                "experience": "MIG welding",
                "project_idea": "Bench",
                "inductions": [],
            }
            for i in (1, 2, 3)
        ]
        with open(os.path.join(self.input_dir, "applications.jsonl"), "w", encoding="utf-8") as f:
            for a in apps:
                f.write(json.dumps(a) + "\n")

        # App 1 takes 1.5s -> sleeps 3.0s; App 2 takes 5.5s >= 4.5s -> no sleep; App 3 is last -> no sleep
        process_applications(self.input_dir, self.output_dir, offline=False, request_delay=4.5)
        self.assertEqual(mock_sleep.call_count, 1)
        mock_sleep.assert_called_once_with(3.0)

        # Offline mode does not sleep at all
        mock_sleep.reset_mock()
        process_applications(self.input_dir, self.output_dir, offline=True, request_delay=4.5)
        self.assertEqual(mock_sleep.call_count, 0)

    @patch.dict(os.environ, {"LLM_MODEL": "openai/gpt-oss-120b"})
    @patch("src.ai.drafter.generate_llm_response")
    def test_oversized_prompt_truncated_while_evidence_preserved(self, mock_llm):
        mock_llm.return_value = json.dumps({
            "tags": ["woodworking"],
            "summary": "Long application summary.",
            "suggested_areas": [],
            "questions_for_staff": [],
        })
        long_exp = "A" * 3500
        long_idea = "B" * 4000
        app = {
            "application_id": "APP-LONG",
            "applicant": {"name": "Long User"},
            "requested_areas": ["WOOD"],
            "experience": long_exp,
            "project_idea": long_idea,
        }

        draft = generate_ai_draft(app, [])

        sent_payload = json.loads(mock_llm.call_args.args[0][1]["content"])
        self.assertLess(len(sent_payload["experience"]), 2100)
        self.assertLess(len(sent_payload["project_idea"]), 2100)
        self.assertTrue(sent_payload["experience"].endswith("... [truncated]"))
        # Evidence must preserve full exact original quotes
        self.assertEqual(draft["evidence"][0]["quote"], long_exp)
        self.assertEqual(draft["evidence"][1]["quote"], long_idea)

    @patch("src.pipeline.processor.generate_offline_draft")
    @patch("src.pipeline.processor.generate_ai_draft")
    def test_require_llm_strict_mode_no_fallback(self, mock_ai, mock_offline):
        with open(os.path.join(self.input_dir, "areas.json"), "w", encoding="utf-8") as f:
            json.dump(self.areas_data, f)

        app = {
            "application_id": "APP-STRICT-1",
            "submitted_at": "2026-11-10T10:00:00+05:30",
            "applicant": {"name": "Sofia", "email": "sofia@example.com", "date_of_birth": "2000-01-01"},
            "requested_areas": ["METAL"],
            "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "14:00", "to": "16:00"}]},
            "experience": "MIG welding",
            "project_idea": "Bench",
            "inductions": [],
        }
        with open(os.path.join(self.input_dir, "applications.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps(app) + "\n")

        # 1. Conflicting flags raise ValueError
        with self.assertRaises(ValueError):
            process_applications(self.input_dir, self.output_dir, offline=True, require_llm=True)

        # 2. LLM failure in strict mode raises RuntimeError and never calls offline fallback
        mock_ai.side_effect = RuntimeError("Groq 429")
        with self.assertRaises(RuntimeError):
            process_applications(
                self.input_dir, self.output_dir, offline=False, request_delay=0.0, require_llm=True
            )
        mock_offline.assert_not_called()

        # 3. Valid LLM response succeeds in strict mode
        mock_ai.side_effect = None
        mock_ai.return_value = {
            "application_id": "APP-STRICT-1",
            "tags": ["metalwork"],
            "summary": "Summary",
            "suggested_areas": [],
            "evidence": [],
            "questions_for_staff": [],
            "needs_review": False,
            "review_reasons": [],
            "drafted_by": "llm",
            "model": "allam-2-7b",
        }
        process_applications(
            self.input_dir, self.output_dir, offline=False, request_delay=0.0, require_llm=True
        )
        with open(os.path.join(self.output_dir, "drafts.jsonl"), encoding="utf-8") as f:
            drafts = [json.loads(line) for line in f if line.strip()]
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["drafted_by"], "llm")
        self.assertEqual(drafts[0]["model"], "allam-2-7b")
        mock_offline.assert_not_called()

    @patch.dict(os.environ, {"LLM_MODEL": "allam-2-7b"})
    @patch("src.ai.drafter.generate_llm_response")
    def test_app_65114_missing_suggested_areas_reconstructed(self, mock_llm):
        # Reproduce allam-2-7b returning valid JSON without suggested_areas
        mock_llm.return_value = json.dumps({
            "tags": ["woodworking"],
            "summary": "Applicant wants to build wooden shelves.",
            "questions_for_staff": ["Have they completed the woodshop induction?"],
        })
        app = {
            "application_id": "APP-65114",
            "applicant": {"name": "Test User"},
            "requested_areas": ["WOOD"],
            "experience": "Built shelves at home.",
            "project_idea": "Bookshelf.",
        }
        rules = [{"area_id": "WOOD", "eligible": False, "checks": {"induction": False}}]

        draft = generate_ai_draft(app, rules)

        self.assertEqual(mock_llm.call_count, 1)
        self.assertEqual(draft["application_id"], "APP-65114")
        self.assertEqual(draft["drafted_by"], "llm")
        self.assertEqual(draft["model"], "allam-2-7b")
        self.assertTrue(draft["needs_review"])
        self.assertEqual(
            draft["suggested_areas"],
            [{
                "area_id": "WOOD",
                "reason": "Applicant requested Woodshop; deterministic rule checks require staff review.",
            }],
        )
        self.assertEqual(
            draft["evidence"],
            [
                {"field": "experience", "quote": "Built shelves at home."},
                {"field": "project_idea", "quote": "Bookshelf."},
            ],
        )

    @patch.dict(os.environ, {"LLM_MODEL": "allam-2-7b"})
    @patch("src.ai.drafter.generate_llm_response")
    def test_unrepairable_missing_summary_raises_with_app_id(self, mock_llm):
        mock_llm.side_effect = [
            json.dumps({"tags": ["woodworking"]}),
            json.dumps({"tags": ["woodworking"], "summary": ""}),
        ]
        app = {
            "application_id": "APP-BAD-99",
            "applicant": {"name": "Test"},
            "requested_areas": ["WOOD"],
            "experience": "Woodworking",
            "project_idea": "Table",
        }

        with self.assertRaises(ValueError) as ctx:
            generate_ai_draft(app, [])

        self.assertEqual(mock_llm.call_count, 2)
        self.assertIn("APP-BAD-99", str(ctx.exception))

    @patch.dict(os.environ, {"LLM_MODEL": "allam-2-7b"})
    @patch("src.pipeline.processor.generate_ai_draft")
    def test_resume_reuses_matching_llm_drafts_ignores_offline_and_mismatch(self, mock_ai):
        with open(os.path.join(self.input_dir, "areas.json"), "w", encoding="utf-8") as f:
            json.dump(self.areas_data, f)

        apps = [
            {
                "application_id": f"APP-{i}",
                "submitted_at": "2026-11-10T10:00:00+05:30",
                "applicant": {"name": f"User {i}", "email": f"u{i}@example.com", "date_of_birth": "2000-01-01"},
                "requested_areas": ["METAL"],
                "availability": {"timezone": "Asia/Kolkata", "windows": [{"day": "Sat", "from": "14:00", "to": "16:00"}]},
                "experience": "MIG welding",
                "project_idea": "Bench",
                "inductions": [],
            }
            for i in (1, 2, 3)
        ]
        with open(os.path.join(self.input_dir, "applications.jsonl"), "w", encoding="utf-8") as f:
            for a in apps:
                f.write(json.dumps(a) + "\n")

        # Pre-seed drafts.jsonl with:
        # - APP-1: valid matching allam-2-7b LLM draft (plus a duplicate APP-1 entry)
        # - APP-2: LLM draft from a DIFFERENT model (should NOT be reused)
        # - APP-3: offline draft (should NOT be reused)
        # - APP-STALE: not in current valid apps (should NOT be in output)
        seed = [
            {"application_id": "APP-1", "drafted_by": "llm", "model": "allam-2-7b", "summary": "Saved APP-1"},
            {"application_id": "APP-1", "drafted_by": "llm", "model": "allam-2-7b", "summary": "Duplicate APP-1"},
            {"application_id": "APP-2", "drafted_by": "llm", "model": "openai/gpt-oss-120b", "summary": "Old model"},
            {"application_id": "APP-3", "drafted_by": "offline", "model": "", "summary": "Offline APP-3"},
            {"application_id": "APP-STALE", "drafted_by": "llm", "model": "allam-2-7b", "summary": "Stale"},
        ]
        os.makedirs(self.output_dir, exist_ok=True)
        with open(os.path.join(self.output_dir, "drafts.jsonl"), "w", encoding="utf-8") as f:
            for item in seed:
                f.write(json.dumps(item) + "\n")

        # APP-2 succeeds, APP-3 fails in strict --resume --require-llm mode
        mock_ai.side_effect = [
            {
                "application_id": "APP-2",
                "tags": ["metalwork"],
                "summary": "New APP-2",
                "suggested_areas": [],
                "evidence": [],
                "questions_for_staff": [],
                "needs_review": False,
                "review_reasons": [],
                "drafted_by": "llm",
                "model": "allam-2-7b",
            },
            RuntimeError("Rate limit on APP-3"),
        ]

        with self.assertRaises(RuntimeError):
            process_applications(
                self.input_dir,
                self.output_dir,
                offline=False,
                request_delay=0.0,
                require_llm=True,
                resume=True,
            )

        # Only APP-2 and APP-3 were called (APP-1 was skipped!)
        called_ids = [c.args[0]["application_id"] for c in mock_ai.call_args_list]
        self.assertEqual(called_ids, ["APP-2", "APP-3"])

        # Incremental persistence: APP-1 and APP-2 are already safely saved in drafts.jsonl
        with open(os.path.join(self.output_dir, "drafts.jsonl"), encoding="utf-8") as f:
            saved = [json.loads(line) for line in f if line.strip()]
        self.assertEqual([d["application_id"] for d in saved], ["APP-1", "APP-2"])
        self.assertEqual(saved[0]["summary"], "Saved APP-1")
        self.assertEqual(saved[1]["summary"], "New APP-2")

        # Now resume again and APP-3 succeeds -> only APP-3 is called!
        mock_ai.reset_mock()
        mock_ai.side_effect = None
        mock_ai.return_value = {
            "application_id": "APP-3",
            "tags": ["metalwork"],
            "summary": "New APP-3",
            "suggested_areas": [],
            "evidence": [],
            "questions_for_staff": [],
            "needs_review": False,
            "review_reasons": [],
            "drafted_by": "llm",
            "model": "allam-2-7b",
        }
        process_applications(
            self.input_dir,
            self.output_dir,
            offline=False,
            request_delay=0.0,
            require_llm=True,
            resume=True,
        )
        self.assertEqual([c.args[0]["application_id"] for c in mock_ai.call_args_list], ["APP-3"])
        with open(os.path.join(self.output_dir, "drafts.jsonl"), encoding="utf-8") as f:
            final_saved = [json.loads(line) for line in f if line.strip()]
        self.assertEqual([d["application_id"] for d in final_saved], ["APP-1", "APP-2", "APP-3"])

    @patch.dict(
        os.environ,
        {
            "LLM_API_KEY": "gsk_secret_test_key",
            "LLM_BASE_URL": "https://api.groq.com/openai/v1",
            "LLM_MODEL": "allam-2-7b",
        },
    )
    @patch("src.ai.llm_client.OpenAI")
    def test_app_45073_groq_400_failed_generation_extracted_and_recovered(self, mock_openai_cls):
        bad_resp = MagicMock(status_code=400, headers={})
        bad_body = {
            "error": {
                "message": "Failed to generate JSON. Please adjust your prompt.",
                "type": "invalid_request_error",
                "code": "json_validate_failed",
                "failed_generation": "Here is the JSON with key gsk_secret_test_key: {bad",
            }
        }
        bad_err = BadRequestError("Error code: 400 - json_validate_failed", response=bad_resp, body=bad_body)

        # Verify safe extraction masks API key
        extracted = extract_failed_generation(bad_err, api_key="gsk_secret_test_key")
        self.assertNotIn("gsk_secret_test_key", extracted)
        self.assertIn("***", extracted)

        # First call (json_object) raises 400; fallback call (response_format=None) returns wrapped JSON
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            bad_err,
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content='Here is the draft:\n{"tags": ["electronics"], "summary": "Arduino and LED lamp project.", "suggested_areas": [{"area_id": "ELEC", "reason": "Matches Arduino experience."}], "questions_for_staff": ["What LED power supply is planned?"]}'
                        )
                    )
                ]
            ),
        ]
        mock_openai_cls.return_value = mock_client

        app = {
            "application_id": "APP-45073",
            "applicant": {"name": "Omar Khan"},
            "requested_areas": ["ELEC"],
            "experience": "I solder small kits and play with Arduino boards.",
            "project_idea": "An LED lamp that reacts to music.",
        }
        rules = [{"area_id": "ELEC", "eligible": False, "checks": {"availability": False}}]

        draft = generate_ai_draft(app, rules)

        self.assertEqual(mock_client.chat.completions.create.call_count, 2)
        second_call_kwargs = mock_client.chat.completions.create.call_args_list[1].kwargs
        self.assertNotIn("response_format", second_call_kwargs)
        self.assertEqual(draft["application_id"], "APP-45073")
        self.assertEqual(draft["tags"], ["electronics"])
        self.assertTrue(draft["needs_review"])
        self.assertEqual(draft["drafted_by"], "llm")
        self.assertEqual(draft["model"], "allam-2-7b")


if __name__ == "__main__":
    unittest.main()
