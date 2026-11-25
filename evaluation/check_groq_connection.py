import os
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"


def main():
    load_dotenv(PROJECT_ROOT / ".env")

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is missing from .env or the process environment."
        )

    model = os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL)
    client = Groq(api_key=api_key)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": "Reply with one word: OK"}],
        max_completion_tokens=64,
        reasoning_format="hidden",
        temperature=0,
    )

    content = response.choices[0].message.content
    if not content or not content.strip():
        raise RuntimeError(
            f"Groq model {model!r} returned an empty completion."
        )

    print(f"PASS: Groq API key and model {response.model!r} are working.")


if __name__ == "__main__":
    main()
