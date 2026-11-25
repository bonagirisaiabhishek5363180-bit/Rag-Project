import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def main():
    load_dotenv(PROJECT_ROOT / ".env")

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing from .env or the process environment."
        )

    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents="Reply with one word: OK",
        config=types.GenerateContentConfig(
            max_output_tokens=16,
            temperature=0,
        ),
    )

    if not response.text or not response.text.strip():
        raise RuntimeError(
            f"Gemini model {model!r} returned an empty completion."
        )

    print(f"PASS: Gemini API key and model {model!r} are working.")


if __name__ == "__main__":
    main()
