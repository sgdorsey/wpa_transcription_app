"""Folders, file names, and JSON helpers shared by the app."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ORIGINALS_DIR = BASE_DIR / "originals"   # page images as uploaded, never modified
RAW_DIR = BASE_DIR / "raw"               # model output exactly as returned, never edited
EDITED_DIR = BASE_DIR / "edited"         # saved edits, tags, extracted fields, approvals
BACKUP_DIR = BASE_DIR / "backups"        # copy of the spreadsheet before each change
CSV_PATH = BASE_DIR / "wpa_transcription_app.csv"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ENTRY_ID = re.compile(r"^[A-Za-z0-9_-]+$")
PAGE_FILE = re.compile(r"^(?P<entry>[A-Za-z0-9_-]+)-(?P<page>\d+)\.(?:jpe?g|png|webp)$", re.IGNORECASE)
STAMPED_TXT = re.compile(r"^(?P<entry>[A-Za-z0-9_-]+)_(?P<ts>\d{8}T\d{6}Z)\.txt$")
APPROVAL_JSON = re.compile(r"^(?P<entry>[A-Za-z0-9_-]+)_(?P<ts>\d{8}T\d{6}Z)_approved\.json$")


def new_timestamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def read_json(path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def page_number(name):
    m = PAGE_FILE.match(name)
    return int(m.group("page")) if m else 0


def list_pages(entry_id):
    """Page image filenames for an entry, in page order."""
    if not ORIGINALS_DIR.exists() or not ENTRY_ID.match(entry_id):
        return []
    names = []
    for f in ORIGINALS_DIR.iterdir():
        m = PAGE_FILE.match(f.name)
        if m and m.group("entry") == entry_id:
            names.append(f.name)
    return sorted(names, key=page_number)


def all_entry_ids():
    """Every entry that has page images or a raw transcription."""
    ids = set()
    if ORIGINALS_DIR.exists():
        for f in ORIGINALS_DIR.iterdir():
            m = PAGE_FILE.match(f.name)
            if m:
                ids.add(m.group("entry"))
    for f in RAW_DIR.glob("*.txt"):
        m = STAMPED_TXT.match(f.name)
        if m:
            ids.add(m.group("entry"))
    return ids


def _stamped_files(folder, entry_id):
    """An entry's timestamped .txt files in a folder, oldest first."""
    found = []
    for f in folder.glob("*.txt"):
        m = STAMPED_TXT.match(f.name)
        if m and m.group("entry") == entry_id:
            found.append((m.group("ts"), f))
    return [f for _, f in sorted(found)]


def latest_raw(entry_id):
    files = _stamped_files(RAW_DIR, entry_id)
    return files[-1] if files else None


def latest_edited(entry_id):
    files = _stamped_files(EDITED_DIR, entry_id)
    return files[-1] if files else None


def extraction_path(text_file):
    """The extracted fields saved alongside one edited version."""
    return text_file.with_name(text_file.stem + "_extraction.json")


def tags_path(entry_id):
    """The entry's source tags. They follow the entry across later edits."""
    return EDITED_DIR / f"{entry_id}_tags.json"


def latest_approval(entry_id):
    """The most recent spreadsheet approval for an entry, or None."""
    found = []
    for f in EDITED_DIR.glob("*_approved.json"):
        m = APPROVAL_JSON.match(f.name)
        if m and m.group("entry") == entry_id:
            found.append((m.group("ts"), f))
    return read_json(sorted(found)[-1][1]) if found else None
