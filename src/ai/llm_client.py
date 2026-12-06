import os
import time
from dotenv import load_dotenv
from openai import APIConnectionError, APITimeoutError, OpenAI, RateLimitError

load_dotenv()


def get_llm_client(timeout=30.0):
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


def generate_llm_response(
    messages,
    response_format=None,
    temperature=0.2,
    max_tokens=1200,
    max_attempts=3,
):
    """Call the configured Groq model with bounded retries and safe error messages."""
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

    for attempt in range(1, max_attempts + 1):
        try:
            response = client.chat.completions.create(**kwargs)
            choices = getattr(response, "choices", None) or []
            content = getattr(choices[0].message, "content", "") if choices else ""
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError("LLM returned an empty response.")
            return content

        except (RateLimitError, APITimeoutError, APIConnectionError) as error:
            if attempt < max_attempts:
                time.sleep(min(2 ** (attempt - 1), 10))
                continue
            safe_msg = str(error).replace(api_key, "***") if api_key else str(error)
            raise RuntimeError(f"LLM request failed after {max_attempts} attempts: {safe_msg}") from error

        except Exception as error:
            safe_msg = str(error).replace(api_key, "***") if api_key else str(error)
            raise RuntimeError(f"LLM request failed: {safe_msg}") from error
