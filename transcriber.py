"""Transcription of WPA church archive entries with Google Gemini (step 3)."""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

# Verify this model name against Google's current list before the first run.
MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
THINKING_LEVEL = None

SUPPORTED_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

TRANSCRIPTION_PROMPT = """You are a historical research assistant transcribing Church Records Forms from the 1936 Works Progress Administration's Inventory of Church Archives: a printed form that one WPA worker filled in by hand.
Transcribe all text on the page, including printed and handwritten text. The image that follows is page {number} of {total} of ONE record. Transcribe only this page.

Rules:
- Transcribe verbatim. Do NOT correct spelling, grammar, punctuation, or capitalization.
  Keep misspellings, abbreviations, and archaic spellings exactly as written.
  Do not expand abbreviations.
- Do NOT summarize, paraphrase, translate, or add anything that is not on the page.
- Keep the original line breaks: start a new line wherever the writer did.
- Words that are crossed out: write [crossed out: word]. If the crossed-out
  text cannot be read, write [crossed out].
- Words added above or below the line: put them where they belong in the
  sentence and write [inserted: word].
- If a word cannot be read, write [illegible] in its place. Do not guess.
- If you can partly read a word but are unsure, write your best reading followed by [?].
- Output only the transcription: no introduction, no commentary, no markdown formatting."""


def _mime_for(path: Path) -> str:
    try:
        return SUPPORTED_MIME[path.suffix.lower()]
    except KeyError:
        raise ValueError(f"Unsupported image type: {path.name}. Convert it to JPEG or PNG.")


def _page_number(path: Path) -> int:
    """The page number in a file name such as sc_spartanburg_001-3.jpg, which is 3."""
    m = re.search(r"-(\d+)\.[A-Za-z]+$", path.name)
    return int(m.group(1)) if m else 0


def transcribe_entry(page_paths: list[Path], raw_dir: Path, entry_id: str) -> Path:
    """Transcribe each page of one entry separately and save the joined output to raw_dir.

    Every page gets its own request, so no page is dropped. The pages are joined in
    order, each under a "=== PAGE n ===" header, which the tags and the Editing
    screen use to show the whole record in one text.

    Returns the path of the saved raw .txt file.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set. Add it to your .env file.")

    client = genai.Client(api_key=api_key)

    pages = sorted(page_paths, key=_page_number)
    sections = []
    for page in pages:
        number = _page_number(page)
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=[
                types.Part.from_bytes(data=page.read_bytes(), mime_type=_mime_for(page)),
                TRANSCRIPTION_PROMPT.format(number=number, total=len(pages)),
            ],
            config=types.GenerateContentConfig(temperature=0),
        )
        page_text = response.text
        if not page_text or not page_text.strip():
            raise RuntimeError(f"Gemini returned no text for page {number} of entry {entry_id}.")
        sections.append(f"=== PAGE {number} ===\n{page_text.strip()}")

    text = "\n\n".join(sections) + "\n"

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    stem = f"{entry_id}_{timestamp}"

    raw_path = raw_dir / f"{stem}.txt"
    raw_path.write_text(text, encoding="utf-8")  # every page, in order, as Gemini returned it

    meta_path = raw_dir / f"{stem}.json"
    meta_path.write_text(
        json.dumps(
            {
                "entry_id": entry_id,
                "model": MODEL_NAME,
                "created_utc": timestamp,
                "pages": [p.name for p in page_paths],
                "raw_file": raw_path.name,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return raw_path


if __name__ == "__main__":
    # Usage: python transcriber.py sc_spartanburg_001
    import re
    import sys

    base = Path(__file__).resolve().parent
    entry = sys.argv[1]
    pattern = re.compile(rf"^{re.escape(entry)}-(\d+)\.(jpe?g|png|webp)$", re.IGNORECASE)

    matches = []
    for f in (base / "originals").iterdir():
        m = pattern.match(f.name)
        if m:
            matches.append((int(m.group(1)), f))

    if not matches:
        sys.exit(f"No pages found for {entry} in originals/")

    pages = [f for _, f in sorted(matches)]  # sorted by page number, so 10 comes after 9
    saved = transcribe_entry(pages, base / "raw", entry)
    print(f"Transcribed {len(pages)} pages -> {saved}")
