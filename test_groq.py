import os
from dotenv import load_dotenv
from src.ai.llm_client import generate_llm_response

load_dotenv()


def test_groq():
    api_key = os.getenv("LLM_API_KEY")
    base_url = os.getenv("LLM_BASE_URL")
    model = os.getenv("LLM_MODEL")

    if not api_key or not base_url or not model:
        print("ERROR: Check your .env configuration.")
        return

    print("Connecting to Groq...")
    print("Base URL:", base_url)
    print("Selected model:", model)

    try:
        content = generate_llm_response(
            messages=[
                {
                    "role": "user",
                    "content": "Reply with exactly: Groq working!",
                }
            ],
            temperature=0,
            max_tokens=200,
            max_attempts=1,
        )

        print("\nGroq response:")
        print(content)
        print("\nSUCCESS: Groq API is working!")

    except (RuntimeError, ValueError) as error:
        print("\nGroq API connection failed.")
        print("Error type:", type(error).__name__)
        print("Error details:", str(error))


if __name__ == "__main__":
    test_groq()
