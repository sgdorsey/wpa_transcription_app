"""Column extraction with source tags for WPA church archive entries (step 5)."""
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Filled in from the page list, not extracted from the text.
SKIP_COLUMNS = {"source_image"}

EXTRACTION_PROMPT = """You are extracting information from one transcribed WPA church archive record.
The transcription may contain [illegible] and [?word] markers and "=== PAGE n ===" headers.

Fill in each field listed below using ONLY information in the transcription.

For each field, return:
- "value": the information for that field, or null if the record does not contain it.
- "source_quote": the exact words in the transcription that the value comes from, copied character for character. Keep it to a short phrase. Use null if there is no value.
- "page": the page number from the nearest preceding "=== PAGE n ===" header, or null.
- "confidence": "high", "medium", or "low". Use "low" if the relevant text is marked [illegible] or [?word], or if the value is ambiguous. Use "high" only when the wording is clear.
- "note": a short reason when confidence is not "high", otherwise an empty string.

Do not guess and do not invent values. Return only JSON in this form:
{"fields": {"<field name>": {"value": ..., "source_quote": ..., "page": ..., "confidence": ..., "note": ...}}}

Fields:
FIELD_LIST

Transcription:
<<<
TRANSCRIPTION
>>>"""


def extract_fields(text: str, columns: list[str]) -> dict:
    """Ask Gemini for each column's value and the phrase it came from."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set. Add it to your .env file.")

    prompt = (
        EXTRACTION_PROMPT
        .replace("FIELD_LIST", "\n".join(f"- {c}" for c in columns))
        .replace("TRANSCRIPTION", text)
    )

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0,
            response_mime_type="application/json",
        ),
    )
    if not response.text:
        raise RuntimeError("Gemini returned no extraction data.")

    returned = json.loads(response.text).get("fields", {})

    result = {}
    for column in columns:
        info = returned.get(column)
        if not isinstance(info, dict):
            info = {
                "value": None,
                "source_quote": None,
                "page": None,
                "confidence": "low",
                "note": "Model did not return this field.",
            }
        result[column] = info
    return result


def locate_sources(text: str, fields: dict) -> dict:
    """Find each source phrase in the transcription and record where it sits.

    Adds start, end and status to each field. Status is one of:
    ok, no_value, quote_not_found.
    """
    located = {}
    for column, info in fields.items():
        info = dict(info)
        quote = info.get("source_quote")
        if info.get("value") in (None, "") or not quote:
            info.update(start=None, end=None, status="no_value")
        else:
            start = text.find(quote)
            if start == -1:
                info.update(start=None, end=None, status="quote_not_found")
            else:
                info.update(start=start, end=start + len(quote), status="ok")
        located[column] = info
    return located
