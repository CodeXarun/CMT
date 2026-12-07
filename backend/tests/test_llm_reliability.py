"""Tests for token-aware rate limiting, retries and live-draft protection.

All Groq calls are mocked: no real API quota is consumed by this module.
"""

import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from openai import APIConnectionError, APIStatusError, RateLimitError

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(BACKEND_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from src.ai import llm_client
from src.ai.llm_client import (
    acquire_request_budget,
    generate_llm_response,
    get_rate_limit_wait,
    get_retry_delay,
    parse_reset_duration,
    record_output_tokens,
    reset_rate_limiter,
)
from src.pipeline.processor import display_progress, process_applications, count_llm_drafts

TEST_ENV = {
    "LLM_API_KEY": "gsk_unit_test_key",
    "LLM_BASE_URL": "https://api.groq.com/openai/v1",
    "LLM_MODEL": "qwen/qwen3.8-27b",
}

OK_CONTENT = '{"tags": [], "summary": "ok", "suggested_areas": [], "questions_for_staff": []}'


class FakeClock:
    """Deterministic monotonic clock whose sleeps advance time."""

    def __init__(self, start=1000.0):
        self.now = start
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def ok_response(content=OK_CONTENT, completion_tokens=None):
    usage = SimpleNamespace(completion_tokens=completion_tokens) if completion_tokens else None
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=usage,
    )


def groq_client(create_side_effect):
    """Mock client whose raw-response path is unusable, so .create() is used."""
    client = MagicMock()
    client.chat.completions.with_raw_response.create.return_value.parse.return_value = None
    client.chat.completions.create.side_effect = create_side_effect
    return client


def status_error(status_code, headers=None):
    response = MagicMock()
    response.status_code = status_code
    response.headers = headers or {}
    return APIStatusError("upstream error", response=response, body=None)


def rate_limit_error(headers=None):
    response = MagicMock()
    response.status_code = 429
    response.headers = headers or {}
    return RateLimitError("429 rate limit for key gsk_unit_test_key", response=response, body=None)


class TokenBudgetTest(unittest.TestCase):
    def setUp(self):
        reset_rate_limiter()

    def tearDown(self):
        reset_rate_limiter()

    def test_waits_until_window_has_room(self):
        clock = FakeClock()
        with patch.dict(os.environ, {"LLM_OTPM_BUDGET": "600", "LLM_OUTPUT_TOKEN_ESTIMATE": "200"}):
            with patch.object(llm_client.time, "monotonic", clock.monotonic), \
                 patch.object(llm_client.time, "sleep", clock.sleep):
                for _ in range(3):
                    record_output_tokens(200)

                waited = acquire_request_budget()

        self.assertGreater(waited, 55.0)
        self.assertLessEqual(llm_client.rate_limiter_snapshot()["tokens"], 600)

    def test_no_wait_when_budget_is_available(self):
        clock = FakeClock()
        with patch.dict(os.environ, {"LLM_OTPM_BUDGET": "800"}):
            with patch.object(llm_client.time, "monotonic", clock.monotonic), \
                 patch.object(llm_client.time, "sleep", clock.sleep):
                record_output_tokens(150)
                waited = acquire_request_budget()

        self.assertEqual(waited, 0.0)
        self.assertEqual(clock.sleeps, [])

    def test_budget_of_zero_disables_token_pacing(self):
        clock = FakeClock()
        with patch.dict(os.environ, {"LLM_OTPM_BUDGET": "0"}):
            with patch.object(llm_client.time, "monotonic", clock.monotonic), \
                 patch.object(llm_client.time, "sleep", clock.sleep):
                for _ in range(50):
                    record_output_tokens(500)
                waited = acquire_request_budget()

        self.assertEqual(waited, 0.0)

    def test_tokens_expire_after_the_window(self):
        clock = FakeClock()
        with patch.dict(os.environ, {"LLM_OTPM_BUDGET": "800"}):
            with patch.object(llm_client.time, "monotonic", clock.monotonic), \
                 patch.object(llm_client.time, "sleep", clock.sleep):
                for _ in range(3):
                    record_output_tokens(220)
                clock.now += 61.0
                waited = acquire_request_budget()

        self.assertEqual(waited, 0.0)
        self.assertEqual(llm_client.rate_limiter_snapshot()["tokens"], 0)


class ResetDurationTest(unittest.TestCase):
    def test_parses_groq_duration_formats(self):
        self.assertAlmostEqual(parse_reset_duration("7.66s"), 7.66)
        self.assertAlmostEqual(parse_reset_duration("2m59.56s"), 179.56)
        self.assertAlmostEqual(parse_reset_duration("14h12m"), 51120.0)
        self.assertAlmostEqual(parse_reset_duration("1.5"), 1.5)
        self.assertIsNone(parse_reset_duration(""))
        self.assertIsNone(parse_reset_duration("soon"))

    def test_reset_tokens_header_is_used_when_retry_after_is_missing(self):
        error = rate_limit_error({"x-ratelimit-reset-tokens": "12s"})
        self.assertAlmostEqual(get_retry_delay(error, attempt=1), 12.0)

    def test_rate_limit_wait_never_retries_inside_the_window(self):
        short = rate_limit_error({"retry-after": "0.2"})
        self.assertEqual(get_rate_limit_wait(short, 1), 2.0)

    def test_rate_limit_wait_is_capped(self):
        huge = rate_limit_error({"retry-after": "900"})
        self.assertLessEqual(get_rate_limit_wait(huge, 1), llm_client.MAX_RATE_LIMIT_WAIT)


class RateLimitRetryTest(unittest.TestCase):
    def setUp(self):
        reset_rate_limiter()

    def tearDown(self):
        reset_rate_limiter()

    def _run(self, client, clock, **kwargs):
        with patch.dict(os.environ, {**TEST_ENV, "LLM_OTPM_BUDGET": "0"}):
            with patch.object(llm_client.time, "monotonic", clock.monotonic), \
                 patch.object(llm_client.time, "sleep", clock.sleep), \
                 patch("src.ai.llm_client.OpenAI", return_value=client):
                return generate_llm_response(
                    [{"role": "user", "content": "hi"}], **kwargs
                )

    def test_429_honours_retry_after_and_recovers(self):
        clock = FakeClock()
        client = groq_client([rate_limit_error({"retry-after": "5"}), ok_response()])

        result = self._run(client, clock)

        self.assertEqual(result, OK_CONTENT)
        self.assertEqual(len(clock.sleeps), 1)
        self.assertGreaterEqual(clock.sleeps[0], 5.0)
        self.assertLessEqual(clock.sleeps[0], 5.0 * 1.25 + 0.01)

    def test_429_uses_token_reset_header(self):
        clock = FakeClock()
        client = groq_client([rate_limit_error({"x-ratelimit-reset-tokens": "21s"}), ok_response()])

        result = self._run(client, clock)

        self.assertEqual(result, OK_CONTENT)
        self.assertGreaterEqual(clock.sleeps[0], 21.0)

    def test_repeated_429_stops_after_bounded_attempts_and_masks_key(self):
        clock = FakeClock()
        client = groq_client(rate_limit_error({"retry-after": "3"}))

        with self.assertRaises(RuntimeError) as ctx:
            self._run(client, clock, max_rate_limit_attempts=3)

        message = str(ctx.exception)
        self.assertNotIn("gsk_unit_test_key", message)
        self.assertIn("rate limit", message.lower())
        self.assertEqual(client.chat.completions.create.call_count, 3)

    def test_5xx_is_retried_with_growing_delays(self):
        clock = FakeClock()
        client = groq_client([status_error(503), status_error(500), ok_response()])

        result = self._run(client, clock)

        self.assertEqual(result, OK_CONTENT)
        self.assertEqual(len(clock.sleeps), 2)
        self.assertGreater(clock.sleeps[1], clock.sleeps[0])

    def test_5xx_exhaustion_raises_safe_error(self):
        clock = FakeClock()
        client = groq_client(status_error(500))

        with self.assertRaises(RuntimeError) as ctx:
            self._run(client, clock, max_attempts=2)

        self.assertIn("500", str(ctx.exception))
        self.assertNotIn("gsk_unit_test_key", str(ctx.exception))

    def test_connection_error_is_retried_then_raised(self):
        clock = FakeClock()
        error = APIConnectionError(request=MagicMock())
        client = groq_client([error, error])

        with self.assertRaises(RuntimeError) as ctx:
            self._run(client, clock, max_attempts=2)

        self.assertIn("LLM request failed", str(ctx.exception))
        self.assertNotIn("gsk_unit_test_key", str(ctx.exception))

    def test_actual_completion_tokens_are_recorded(self):
        clock = FakeClock()
        raw = MagicMock()
        raw.headers = {
            "x-ratelimit-remaining-tokens": "500",
            "x-ratelimit-reset-tokens": "10s",
        }
        raw.parse.return_value = ok_response(completion_tokens=187)
        client = MagicMock()
        client.chat.completions.with_raw_response.create.return_value = raw

        with patch.dict(os.environ, TEST_ENV):
            with patch.object(llm_client.time, "monotonic", clock.monotonic), \
                 patch.object(llm_client.time, "sleep", clock.sleep), \
                 patch("src.ai.llm_client.OpenAI", return_value=client):
                result = generate_llm_response([{"role": "user", "content": "hi"}])
                snapshot = llm_client.rate_limiter_snapshot()

        self.assertEqual(result, OK_CONTENT)
        self.assertEqual(snapshot["tokens"], 187)
        client.chat.completions.create.assert_not_called()

    def test_empty_response_is_an_error(self):
        clock = FakeClock()
        client = groq_client([ok_response(content="   ")])

        with self.assertRaises(RuntimeError):
            self._run(client, clock, max_attempts=1)


class ConsoleEncodingTest(unittest.TestCase):
    class _FakeStream:
        def __init__(self, encoding, strict_ascii=False):
            self.encoding = encoding
            self.strict_ascii = strict_ascii
            self.data = []

        def write(self, text):
            if self.strict_ascii:
                text.encode("ascii")
            else:
                text.encode(self.encoding)
            self.data.append(text)
            return len(text)

        def flush(self):
            pass

    def test_glyphs_follow_stdout_encoding(self):
        with patch.object(sys, "stdout", self._FakeStream("cp1252")):
            self.assertEqual(llm_client and __import__(
                "src.pipeline.processor", fromlist=["_progress_glyphs"]
            )._progress_glyphs(), ("#", "-"))

        with patch.object(sys, "stdout", self._FakeStream("utf-8")):
            self.assertEqual(__import__(
                "src.pipeline.processor", fromlist=["_progress_glyphs"]
            )._progress_glyphs(), ("\u2588", "\u2591"))

    def test_progress_bar_renders_on_cp1252(self):
        stream = self._FakeStream("cp1252")
        with patch.object(sys, "stdout", stream):
            display_progress(3, 10, 2, 1, 0, 0.0)

        rendered = "".join(stream.data)
        self.assertIn("Progress:", rendered)
        self.assertIn("3/10", rendered)

    def test_progress_bar_falls_back_to_ascii_when_write_fails(self):
        stream = self._FakeStream("utf-8", strict_ascii=True)
        with patch.object(sys, "stdout", stream):
            display_progress(5, 10, 4, 0, 0, 0.0)

        rendered = "".join(stream.data)
        self.assertIn("Progress:", rendered)
        self.assertIn("#", rendered)


class PipelineDraftSafetyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.input_dir = os.path.join(self.root, "input")
        self.output_dir = os.path.join(self.root, "output")
        os.makedirs(self.input_dir)
        os.makedirs(self.output_dir)

        with open(os.path.join(ROOT_DIR, "information", "areas.json"), encoding="utf-8") as f:
            self.areas_data = json.load(f)
        with open(os.path.join(self.input_dir, "areas.json"), "w", encoding="utf-8") as f:
            json.dump(self.areas_data, f)

        apps = [
            {
                "application_id": f"APP-{i}",
                "submitted_at": "2026-11-10T10:00:00+05:30",
                "applicant": {
                    "name": f"User {i}",
                    "email": f"u{i}@example.com",
                    "date_of_birth": "2000-01-01",
                },
                "requested_areas": ["METAL"],
                "availability": {
                    "timezone": "Asia/Kolkata",
                    "windows": [{"day": "Sat", "from": "14:00", "to": "16:00"}],
                },
                "experience": "MIG welding",
                "project_idea": "Bench",
                "inductions": [],
            }
            for i in (1, 2, 3, 4)
        ]
        with open(os.path.join(self.input_dir, "applications.jsonl"), "w", encoding="utf-8") as f:
            for app in apps:
                f.write(json.dumps(app) + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def _draft(self, app_id, summary=None, drafted_by="llm", model="qwen/qwen3.8-27b"):
        return {
            "application_id": app_id,
            "tags": ["metalwork"],
            "summary": summary or f"Summary {app_id}",
            "suggested_areas": [],
            "evidence": [],
            "questions_for_staff": [],
            "needs_review": False,
            "review_reasons": [],
            "drafted_by": drafted_by,
            "model": model,
        }

    def _seed_drafts(self, records):
        path = os.path.join(self.output_dir, "drafts.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record) + "\n")
        return path

    def _read_jsonl(self, name):
        with open(os.path.join(self.output_dir, name), encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    @patch.dict(os.environ, {"LLM_MODEL": "qwen/qwen3.8-27b"})
    @patch("src.pipeline.processor.generate_ai_draft")
    def test_resume_continues_after_last_saved_application(self, mock_ai):
        self._seed_drafts([self._draft("APP-1"), self._draft("APP-2")])
        mock_ai.side_effect = lambda app, _rules: self._draft(app["application_id"])

        process_applications(
            self.input_dir,
            self.output_dir,
            offline=False,
            request_delay=0.0,
            require_llm=True,
            resume=True,
        )

        called = [call.args[0]["application_id"] for call in mock_ai.call_args_list]
        self.assertEqual(called, ["APP-3", "APP-4"])

        saved = self._read_jsonl("drafts.jsonl")
        self.assertEqual([d["application_id"] for d in saved], ["APP-1", "APP-2", "APP-3", "APP-4"])
        self.assertEqual(saved[0]["summary"], "Summary APP-1")

        archive = self._read_jsonl("drafts_live.jsonl")
        self.assertEqual(len(archive), 4)
        self.assertTrue(all(d["drafted_by"] == "llm" for d in archive))

    @patch.dict(os.environ, {"LLM_MODEL": "qwen/qwen3.8-27b"})
    @patch("src.pipeline.processor.generate_ai_draft")
    def test_duplicate_ids_are_not_duplicated_on_resume(self, mock_ai):
        self._seed_drafts([
            self._draft("APP-1", summary="first"),
            self._draft("APP-1", summary="duplicate"),
        ])
        mock_ai.side_effect = lambda app, _rules: self._draft(app["application_id"])

        process_applications(
            self.input_dir,
            self.output_dir,
            offline=False,
            request_delay=0.0,
            require_llm=True,
            resume=True,
        )

        saved = self._read_jsonl("drafts.jsonl")
        ids = [d["application_id"] for d in saved]
        self.assertEqual(ids, ["APP-1", "APP-2", "APP-3", "APP-4"])
        self.assertEqual(saved[0]["summary"], "first")

    @patch.dict(os.environ, {"LLM_MODEL": "qwen/qwen3.8-27b"})
    def test_offline_run_does_not_overwrite_live_drafts(self):
        path = self._seed_drafts([self._draft("APP-1"), self._draft("APP-2")])
        with open(path, "rb") as f:
            before = f.read()

        process_applications(self.input_dir, self.output_dir, offline=True)

        with open(path, "rb") as f:
            after = f.read()
        self.assertEqual(before, after)

        offline = self._read_jsonl("drafts_offline.jsonl")
        self.assertEqual(len(offline), 4)
        self.assertTrue(all(d["drafted_by"] == "offline" for d in offline))
        self.assertFalse(os.path.exists(os.path.join(self.output_dir, "drafts_live.jsonl")))

    @patch.dict(os.environ, {"LLM_MODEL": "qwen/qwen3.8-27b"})
    def test_offline_run_writes_drafts_when_no_live_drafts_exist(self):
        process_applications(self.input_dir, self.output_dir, offline=True)

        saved = self._read_jsonl("drafts.jsonl")
        self.assertEqual(len(saved), 4)
        self.assertTrue(all(d["drafted_by"] == "offline" for d in saved))

    @patch.dict(os.environ, {"LLM_MODEL": "qwen/qwen3.8-27b"})
    @patch("src.pipeline.processor.generate_ai_draft")
    def test_failed_live_request_keeps_earlier_drafts(self, mock_ai):
        def side_effect(app, _rules):
            if app["application_id"] == "APP-3":
                raise RuntimeError("Groq 429")
            return self._draft(app["application_id"])

        mock_ai.side_effect = side_effect

        with self.assertRaises(RuntimeError):
            process_applications(
                self.input_dir,
                self.output_dir,
                offline=False,
                request_delay=0.0,
                require_llm=True,
            )

        saved = self._read_jsonl("drafts.jsonl")
        self.assertEqual([d["application_id"] for d in saved], ["APP-1", "APP-2"])
        self.assertEqual(count_llm_drafts(os.path.join(self.output_dir, "drafts.jsonl")), 2)


class DrafterSchemaTest(unittest.TestCase):
    @patch.dict(os.environ, {"LLM_MODEL": "qwen/qwen3.8-27b"})
    @patch("src.ai.drafter.generate_llm_response")
    def test_valid_json_is_normalised_to_the_required_schema(self, mock_llm):
        from src.ai.drafter import generate_ai_draft

        mock_llm.return_value = json.dumps({
            "tags": ["metalwork", "woodworking", "not-a-tag", "metalwork"],
            "summary": "Applicant welds steel benches.",
            "suggested_areas": [
                {"area_id": "METAL", "reason": "Requested metal shop access."},
                {"area_id": "WOOD", "reason": "Not requested."},
            ],
            "questions_for_staff": ["Which bench design do you plan?"],
        })
        app = {
            "application_id": "APP-SCHEMA-1",
            "applicant": {"name": "Ravi"},
            "requested_areas": ["METAL"],
            "experience": "MIG welding",
            "project_idea": "Steel bench",
        }

        draft = generate_ai_draft(app, [])

        self.assertEqual(
            set(draft),
            {
                "application_id", "tags", "summary", "suggested_areas", "evidence",
                "questions_for_staff", "needs_review", "review_reasons", "drafted_by", "model",
            },
        )
        self.assertEqual(draft["tags"], ["metalwork", "woodworking"])
        self.assertEqual([a["area_id"] for a in draft["suggested_areas"]], ["METAL"])
        self.assertEqual(draft["evidence"], [
            {"field": "experience", "quote": "MIG welding"},
            {"field": "project_idea", "quote": "Steel bench"},
        ])
        self.assertEqual(draft["drafted_by"], "llm")
        self.assertEqual(draft["model"], "qwen/qwen3.8-27b")
        self.assertIs(draft["needs_review"], False)


if __name__ == "__main__":
    unittest.main()
