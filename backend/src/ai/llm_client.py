"""Groq (OpenAI-compatible) LLM client with token-aware rate limiting.

Groq enforces a per-model output-tokens-per-minute (OTPM) budget. A fixed
inter-request delay cannot respect a token budget, because drafts differ in
length: 4.5 s pacing at ~190 output tokens per draft works out to ~2,500 OTPM
against a 1,000 OTPM limit. This module therefore:

* paces requests against a rolling 60 s window of *actual* completion tokens
  (read from ``usage.completion_tokens``), keeping a configurable safety margin;
* reads Groq's rate-limit headers (``retry-after``, ``x-ratelimit-reset-tokens``)
  through the SDK's raw-response API when available;
* on HTTP 429, waits for the token window to reset instead of retrying after a
  couple of seconds inside the same exhausted window;
* backs off with jitter for 5xx, timeouts and connection errors;
* never includes the API key in raised messages.

Configuration (all optional, read from the environment / backend/.env):

    LLM_OTPM_BUDGET              output tokens per minute we allow ourselves (default 800)
    LLM_OUTPUT_TOKEN_ESTIMATE    fixed per-request output token estimate (default 0 = learn it)
    LLM_MAX_RATE_LIMIT_ATTEMPTS  attempts allowed for HTTP 429 (default 6)
"""

import os
import random
import re
import threading
import time
from collections import deque

from dotenv import load_dotenv
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    OpenAI,
    RateLimitError,
)

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BACKEND_DIR, ".env"))

# Rolling window Groq uses for per-minute limits.
WINDOW_SECONDS = 60.0

DEFAULT_OTPM_BUDGET = 800.0
DEFAULT_MIN_OUTPUT_ESTIMATE = 220.0
DEFAULT_MAX_OUTPUT_TOKENS = 700
DEFAULT_RATE_LIMIT_ATTEMPTS = 6
DEFAULT_ATTEMPTS = 3
MIN_RATE_LIMIT_WAIT = 2.0
MAX_RATE_LIMIT_WAIT = 120.0
JITTER_RATIO = 0.25
# Guards against a hot loop if a clock source or sleep is interrupted.
MAX_PACING_ITERATIONS = 8

_WINDOW = deque()  # (monotonic timestamp, completion tokens)
_STATE_LOCK = threading.Lock()
_LAST_OUTPUT_TOKENS = 0
_COOLDOWN_UNTIL = 0.0


# --------------------------------------------------------------------------- #
# Configuration helpers
# --------------------------------------------------------------------------- #

def _env_float(name, default):
    raw = os.getenv(name, "").strip()
    if not raw:
        return float(default)
    try:
        return float(raw)
    except ValueError:
        return float(default)


def _env_int(name, default):
    return int(_env_float(name, default))


def otpm_budget():
    """Output-token budget per minute. Values <= 0 disable token pacing."""
    return _env_float("LLM_OTPM_BUDGET", DEFAULT_OTPM_BUDGET)


def output_token_estimate():
    """Per-request output token estimate used to reserve budget up front."""
    configured = _env_float("LLM_OUTPUT_TOKEN_ESTIMATE", 0.0)
    observed = float(_LAST_OUTPUT_TOKENS or 0)
    return max(configured, observed, DEFAULT_MIN_OUTPUT_ESTIMATE)


# --------------------------------------------------------------------------- #
# Token window
# --------------------------------------------------------------------------- #

def reset_rate_limiter():
    """Clear pacing state (used by tests and between independent runs)."""
    global _LAST_OUTPUT_TOKENS, _COOLDOWN_UNTIL
    with _STATE_LOCK:
        _WINDOW.clear()
        _LAST_OUTPUT_TOKENS = 0
        _COOLDOWN_UNTIL = 0.0


def rate_limiter_snapshot():
    """Return the current window state for logging and tests."""
    now = time.monotonic()
    with _STATE_LOCK:
        _purge_locked(now)
        return {
            "entries": len(_WINDOW),
            "tokens": int(sum(tokens for _, tokens in _WINDOW)),
            "budget": otpm_budget(),
            "estimate": int(output_token_estimate()),
            "cooldown": max(_COOLDOWN_UNTIL - now, 0.0),
        }


def _purge_locked(now):
    while _WINDOW and now - _WINDOW[0][0] >= WINDOW_SECONDS:
        _WINDOW.popleft()


def record_output_tokens(tokens):
    """Account for the output tokens a completed request actually consumed."""
    global _LAST_OUTPUT_TOKENS
    if not isinstance(tokens, (int, float)) or isinstance(tokens, bool) or tokens <= 0:
        tokens = output_token_estimate()
    tokens = float(tokens)
    with _STATE_LOCK:
        _WINDOW.append((time.monotonic(), tokens))
        _LAST_OUTPUT_TOKENS = tokens


def _set_cooldown(seconds):
    """Block every subsequent request until the rate-limit window has reopened."""
    global _COOLDOWN_UNTIL
    if seconds <= 0:
        return
    with _STATE_LOCK:
        _COOLDOWN_UNTIL = max(_COOLDOWN_UNTIL, time.monotonic() + seconds)


def acquire_request_budget(estimate=None):
    global _COOLDOWN_UNTIL

    """Block until one more request fits inside the token budget.

    Returns the number of seconds spent waiting (0.0 when no pacing was needed).
    The loop is bounded: if a sleep source does not release time, the request
    proceeds and any resulting HTTP 429 re-arms the cooldown with a real wait.
    """
    waited = 0.0
    for _ in range(MAX_PACING_ITERATIONS):
        now = time.monotonic()
        with _STATE_LOCK:
            cooldown = _COOLDOWN_UNTIL - now
            if cooldown > 0:
                # Consume the cooldown: one sleep per imposed wait, never a spin.
                _COOLDOWN_UNTIL = 0.0

        if cooldown > 0:
            time.sleep(cooldown)
            waited += cooldown
            continue

        budget = otpm_budget()
        if budget <= 0:
            return waited

        requested = estimate if estimate is not None else output_token_estimate()
        requested = min(float(requested), budget * 0.9)

        with _STATE_LOCK:
            _purge_locked(now)
            used = sum(tokens for _, tokens in _WINDOW)
            oldest = _WINDOW[0][0] if _WINDOW else now

        if used + requested <= budget:
            return waited

        delay = max(WINDOW_SECONDS - (now - oldest), 0.25) + 0.05
        time.sleep(delay)
        waited += delay

    return waited


# --------------------------------------------------------------------------- #
# Header / error parsing
# --------------------------------------------------------------------------- #

def _get_headers(response):
    headers = getattr(response, "headers", None)
    if headers is None:
        return {}
    try:
        return {str(key).lower(): value for key, value in headers.items()}
    except AttributeError:
        return {}


def _header(headers, name):
    if not headers:
        return None
    try:
        return headers.get(name.lower())
    except AttributeError:
        return None


def parse_reset_duration(value):
    """Parse Groq's duration format ('7.66s', '2m59.56s', '1h2m') into seconds."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None

    try:
        return max(float(text), 0.0)
    except ValueError:
        pass

    pattern = re.compile(r"(\d+(?:\.\d+)?)\s*(h|m|s)", re.IGNORECASE)
    units = {"h": 3600.0, "m": 60.0, "s": 1.0}
    total = 0.0
    matched = False
    for amount, unit in pattern.findall(text):
        total += float(amount) * units[unit.lower()]
        matched = True
    return total if matched else None


def extract_failed_generation(error, api_key=""):
    """Safely extract Groq's failed_generation field from an HTTP 400 error body."""
    body = getattr(error, "body", None)
    if isinstance(body, dict):
        err_obj = body.get("error")
        if isinstance(err_obj, dict):
            failed = err_obj.get("failed_generation")
            if isinstance(failed, str) and failed.strip():
                return failed.replace(api_key, "***") if api_key else failed
    return ""


def get_retry_delay(error, attempt, base_delay=2.0, max_delay=60.0):
    """Determine how long to wait before retrying a rate-limited or transient error.

    Sources, in order: ``retry-after-ms``, ``retry-after``,
    ``x-ratelimit-reset-tokens``, the message text, then bounded exponential
    backoff. No jitter is applied here so the value stays predictable; callers
    add jitter when they sleep.
    """
    response = getattr(error, "response", None)
    headers = _get_headers(response)

    retry_after_ms = _header(headers, "retry-after-ms")
    if retry_after_ms is not None:
        try:
            return min(max(float(retry_after_ms) / 1000.0, 0.1), max_delay)
        except (TypeError, ValueError):
            pass

    retry_after = _header(headers, "retry-after")
    if retry_after is not None:
        try:
            return min(max(float(retry_after), 0.1), max_delay)
        except (TypeError, ValueError):
            seconds = parse_reset_duration(retry_after)
            if seconds:
                return min(max(seconds, 0.1), max_delay)

    # The error message reports the wait for the limit that was actually hit
    # (e.g. the OTPM window), which is more precise than x-ratelimit-reset-tokens:
    # that header always describes the combined TPM bucket and can read "277ms"
    # while the OTPM budget is still exhausted.
    msg = str(error)
    ms_match = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*ms", msg, re.IGNORECASE)
    if ms_match:
        return min(max(float(ms_match.group(1)) / 1000.0, 0.1), max_delay)

    sec_match = re.search(
        r"(?:try again in|retry after)\s+(\d+(?:\.\d+)?)\s*s(?:ec(?:onds?)?)?",
        msg,
        re.IGNORECASE,
    )
    if sec_match:
        return min(max(float(sec_match.group(1)), 0.1), max_delay)

    # Last resort: the combined TPM bucket reset reported on the response.
    reset_tokens = parse_reset_duration(_header(headers, "x-ratelimit-reset-tokens"))
    if reset_tokens:
        return min(max(reset_tokens, 0.1), max_delay)

    return min(base_delay * (2 ** (attempt - 1)), max_delay)


def get_rate_limit_wait(error, attempt):
    """Wait before retrying a 429: honour the reset window, never retry instantly."""
    delay = get_retry_delay(error, attempt, base_delay=2.0, max_delay=MAX_RATE_LIMIT_WAIT)
    return min(max(delay, MIN_RATE_LIMIT_WAIT), MAX_RATE_LIMIT_WAIT)


def _jitter(delay):
    return delay + random.uniform(0.0, delay * JITTER_RATIO)


def _safe_message(error, api_key):
    text = str(error)
    return text.replace(api_key, "***") if api_key else text


# --------------------------------------------------------------------------- #
# Client and request plumbing
# --------------------------------------------------------------------------- #

def get_llm_client(timeout=60.0):
    """Create an OpenAI-compatible client configured for Groq."""
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip()

    if not api_key:
        raise ValueError("LLM_API_KEY is missing from .env")
    if not base_url:
        raise ValueError("LLM_BASE_URL is missing from .env")

    return OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=timeout,
        max_retries=0,
    )


def _extract_content(response):
    choices = getattr(response, "choices", None) or []
    if not choices:
        return None
    message = getattr(choices[0], "message", None)
    content = getattr(message, "content", None)
    return content if isinstance(content, str) else None


def _usage_tokens(usage):
    value = getattr(usage, "completion_tokens", None)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return 0
    return int(value)


def _call_model(client, kwargs):
    """Send one chat completion request.

    Returns ``(content, headers, usage)``. The raw-response path is preferred
    because it exposes Groq's rate-limit headers; it falls back to the plain
    call when the SDK (or a test double) returns no usable raw response.
    """
    raw_create = getattr(
        getattr(client.chat.completions, "with_raw_response", None), "create", None
    )
    if callable(raw_create):
        raw = raw_create(**kwargs)
        parsed = None
        parse = getattr(raw, "parse", None)
        if callable(parse):
            try:
                parsed = parse()
            except Exception:
                parsed = None
        content = _extract_content(parsed)
        if isinstance(content, str):
            return content, _get_headers(raw), getattr(parsed, "usage", None)

    response = client.chat.completions.create(**kwargs)
    return _extract_content(response), _get_headers(response), getattr(response, "usage", None)


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #

def generate_llm_response(
    messages,
    response_format=None,
    temperature=0.2,
    max_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
    max_attempts=DEFAULT_ATTEMPTS,
    base_delay=2.0,
    max_rate_limit_attempts=None,
):
    """Call the configured Groq model with token-aware pacing and bounded retries."""
    model = os.getenv("LLM_MODEL", "").strip()
    if not model:
        raise ValueError("LLM_MODEL is missing from .env")

    api_key = os.getenv("LLM_API_KEY", "").strip()
    client = get_llm_client()

    kwargs = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if response_format is not None:
        kwargs["response_format"] = response_format

    rate_limit_attempts = (
        max_rate_limit_attempts
        if max_rate_limit_attempts is not None
        else _env_int("LLM_MAX_RATE_LIMIT_ATTEMPTS", DEFAULT_RATE_LIMIT_ATTEMPTS)
    )
    transient_attempts = 0
    rate_limit_count = 0
    attempt = 0

    while True:
        attempt += 1
        estimate = output_token_estimate()
        acquire_request_budget(estimate)

        try:
            content, _headers, usage = _call_model(client, kwargs)
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError("LLM returned an empty response.")
            record_output_tokens(_usage_tokens(usage) or estimate)
            if attempt > 1:
                print("Retry successful.")
            return content

        except RateLimitError as error:
            rate_limit_count += 1
            if rate_limit_count >= rate_limit_attempts:
                raise RuntimeError(
                    "LLM request failed: rate limit still active after "
                    f"{rate_limit_count} attempts: "
                    f"{_safe_message(error, api_key)}"
                ) from error
            wait = _jitter(get_rate_limit_wait(error, rate_limit_count))
            _set_cooldown(wait)
            print(
                f"Groq rate limit (HTTP 429). Waiting {wait:.1f}s for the token "
                f"window to reset ({rate_limit_count}/{rate_limit_attempts})...",
                flush=True,
            )

        except (APITimeoutError, APIConnectionError) as error:
            transient_attempts += 1
            if transient_attempts >= max_attempts:
                raise RuntimeError(
                    f"LLM request failed after {transient_attempts} attempts: "
                    f"{_safe_message(error, api_key)}"
                ) from error
            wait = _jitter(min(base_delay * (2 ** (transient_attempts - 1)), 60.0))
            print(
                f"Connection issue or timeout. Waiting {wait:.1f}s before retry "
                f"({transient_attempts}/{max_attempts})...",
                flush=True,
            )
            time.sleep(wait)

        except APIStatusError as error:
            status_code = getattr(error, "status_code", 0) or 0

            if status_code == 429:
                rate_limit_count += 1
                if rate_limit_count >= rate_limit_attempts:
                    raise RuntimeError(
                        "LLM request failed: rate limit still active after "
                        f"{rate_limit_count} attempts: "
                        f"{_safe_message(error, api_key)}"
                    ) from error
                wait = _jitter(get_rate_limit_wait(error, rate_limit_count))
                _set_cooldown(wait)
                print(
                    f"Groq rate limit (HTTP 429). Waiting {wait:.1f}s for the token "
                    f"window to reset ({rate_limit_count}/{rate_limit_attempts})...",
                    flush=True,
                )
                continue

            if status_code >= 500:
                transient_attempts += 1
                if transient_attempts >= max_attempts:
                    raise RuntimeError(
                        f"LLM request failed (status {status_code}) after "
                        f"{transient_attempts} attempts: "
                        f"{_safe_message(error, api_key)}"
                    ) from error
                wait = _jitter(min(base_delay * (2 ** (transient_attempts - 1)), 60.0))
                print(
                    f"Groq server error (HTTP {status_code}). Waiting {wait:.1f}s "
                    f"before retry ({transient_attempts}/{max_attempts})...",
                    flush=True,
                )
                time.sleep(wait)
                continue

            safe_msg = _safe_message(error, api_key)
            failed_gen = extract_failed_generation(error, api_key=api_key)
            if failed_gen:
                print(f"LLM HTTP {status_code} failed_generation: {failed_gen[:500]}")
            raise RuntimeError(
                f"LLM request failed (status {status_code}): {safe_msg}"
            ) from error

        except Exception as error:
            raise RuntimeError(f"LLM request failed: {_safe_message(error, api_key)}") from error
