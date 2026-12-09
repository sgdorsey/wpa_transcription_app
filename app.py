"""WPA Church Archive Transcription app.

Top tabs: Entries (upload, transcribe, list) and Churches (the spreadsheet).
Each entry has Image, Editing, Tagged transcription and Extracted fields tabs,
and any two of them can be shown side by side.
"""
import re
import shutil
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, send_from_directory, url_for
from markupsafe import Markup, escape

from extractor import MODEL_NAME, extract_fields, locate_sources
from spreadsheet import church_rows, extract_columns, upsert_row
from storage import (
    BASE_DIR,
    CSV_PATH,
    EDITED_DIR,
    ENTRY_ID,
    IMAGE_EXTENSIONS,
    ORIGINALS_DIR,
    RAW_DIR,
    all_entry_ids,
    extraction_path,
    latest_approval,
    latest_edited,
    latest_raw,
    list_pages,
    new_timestamp,
    page_number,
    read_json,
    tags_path,
    write_json,
)
from tags import conflicting_tag, new_tag, page_at, relocate, replace_model_tags, tags_from_fields
from transcriber import transcribe_entry

PANELS = {
    "image": "Image",
    "edit": "Editing",
    "tagged": "Tagged transcription",
    "fields": "Extracted fields",
}

NOTICES = {
    "saved": "Saved a new edited version.",
    "added": "Row saved to the spreadsheet.",
}

app = Flask(__name__)

# Deleted entries are moved here, never erased, so a mistake can be undone by moving the files back.
DELETED_DIR = BASE_DIR / "deleted"


# ---------- helpers ----------

def _known_entry(entry_id):
    return bool(ENTRY_ID.match(entry_id)) and entry_id in all_entry_ids()


def _panel_or(value, default):
    return value if value in PANELS else default


def _as_text(value):
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        return str(value)
    return str(value)


def _natural_key(name):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name)]


def _column_colors(columns):
    """A distinct background color per column, so highlights match the table."""
    count = max(len(columns), 1)
    return {c: f"hsl({int(i * 360 / count)}, 70%, 82%)" for i, c in enumerate(columns)}


def _load_tags(entry_id):
    """Tags for an entry. If none exist yet but the latest edit has extracted fields, create them."""
    data = read_json(tags_path(entry_id))
    if data is not None:
        return data["tags"]
    edited = latest_edited(entry_id)
    if edited is None or not extraction_path(edited).exists():
        return []
    text = edited.read_text(encoding="utf-8")
    tags = tags_from_fields(text, read_json(extraction_path(edited))["fields"])
    _save_tags(entry_id, tags)
    return tags


def _save_tags(entry_id, tags):
    EDITED_DIR.mkdir(exist_ok=True)
    write_json(tags_path(entry_id), {"tags": tags})


def _back_to_entry(entry_id, tab, **params):
    """Send the user back to an entry, keeping the side-by-side layout the form was sent from."""
    query = {"tab": tab}
    if request.form.get("view") == "split":
        query.update(
            view="split",
            left=_panel_or(request.form.get("left"), "image"),
            right=_panel_or(request.form.get("right"), "edit"),
        )
    query.update({k: v for k, v in params.items() if v is not None})
    return redirect(url_for("entry", entry_id=entry_id, **query))


def _render_tagged(text, tags, colors):
    """The transcription with each live tag's phrase highlighted in its column's color."""
    spans = sorted(
        (t["start"], t["end"], t["column"]) for t in tags
        if not t["missing"] and 0 <= t["start"] < t["end"] <= len(text)
    )
    parts, pos = [], 0
    for start, end, column in spans:
        if start < pos:  # overlaps a highlight already drawn; it stays in the tag list
            continue
        color = colors.get(column, "#eeeeee")
        parts.append(escape(text[pos:start]))
        parts.append(Markup(f'<mark style="background: {color}" title="{escape(column)}">'))
        parts.append(escape(text[start:end]))
        parts.append(Markup("</mark>"))
        pos = end
    parts.append(escape(text[pos:]))
    return Markup("").join(parts)


def _tag_rows(tags, text):
    rows = []
    for t in sorted(tags, key=lambda t: t["start"]):
        rows.append({
            "id": t["id"],
            "column": t["column"],
            "text": t["text"],
            "origin": t["origin"],
            "missing": t["missing"],
            "page": None if t["missing"] else page_at(text, t["start"]),
        })
    return rows


def _field_rows(columns, text, fields, tags, approval):
    """One review row per column: the value to save, plus where it came from."""
    approved_row = approval["row"] if approval else {}
    rows = []
    for column in columns:
        info = (fields or {}).get(column, {})
        mine = [t for t in tags if t["column"] == column and not t["missing"]]
        if approval:
            value = approved_row.get(column, "")
        else:
            value = _as_text(info.get("value"))
        if mine:
            page = page_at(text, mine[0]["start"])
        else:
            page = info.get("page")
        rows.append({
            "column": column,
            "value": value,
            "page": page,
            "confidence": info.get("confidence", "") if fields else "",
            "note": info.get("note", "") if fields else "",
            "tags": len(mine),
            "flag": bool(fields) and (not mine or info.get("confidence") != "high"),
        })
    return rows


# ---------- Entries and Churches tabs ----------

@app.route("/")
def index():
    summaries = []
    for entry_id in sorted(all_entry_ids()):
        summaries.append({
            "id": entry_id,
            "pages": len(list_pages(entry_id)),
            "transcribed": latest_raw(entry_id) is not None,
            "edited": latest_edited(entry_id) is not None,
            "in_sheet": latest_approval(entry_id) is not None,
        })
    return render_template(
        "index.html",
        active_top="entries",
        entries=summaries,
        error=request.args.get("error"),
        notice=request.args.get("notice"),
    )


@app.route("/upload", methods=["POST"])
def upload():
    entry_id = request.form.get("entry_id", "").strip()
    if not ENTRY_ID.match(entry_id):
        return redirect(url_for("index", error="Entry IDs can only use letters, numbers, hyphens and underscores."))

    files = [f for f in request.files.getlist("pages") if f and f.filename]
    if not files:
        return redirect(url_for("index", error="Choose at least one page image."))
    for f in files:
        if Path(f.filename).suffix.lower() not in IMAGE_EXTENSIONS:
            return redirect(url_for("index", error=f"{f.filename} is not a JPEG, PNG or WebP image."))

    ORIGINALS_DIR.mkdir(exist_ok=True)
    next_page = max((page_number(n) for n in list_pages(entry_id)), default=0) + 1
    for f in sorted(files, key=lambda f: _natural_key(f.filename)):
        suffix = Path(f.filename).suffix.lower()
        f.save(ORIGINALS_DIR / f"{entry_id}-{next_page}{suffix}")
        next_page += 1
    return redirect(url_for("entry", entry_id=entry_id, tab="image"))


def _entry_files(entry_id):
    """Every file that belongs to one entry: page images, raw and edited text, tags, extractions, approvals."""
    page_file = re.compile(rf"^{re.escape(entry_id)}-\d+\.(jpe?g|png|webp)$", re.IGNORECASE)
    stamped_file = re.compile(rf"^{re.escape(entry_id)}_(\d{{8}}T\d{{6}}Z|tags\.json)")
    found = []
    if ORIGINALS_DIR.exists():
        found += [f for f in ORIGINALS_DIR.iterdir() if f.is_file() and page_file.match(f.name)]
    for folder in (RAW_DIR, EDITED_DIR):
        if folder.exists():
            found += [f for f in folder.iterdir() if f.is_file() and stamped_file.match(f.name)]
    return found


@app.route("/entry/<entry_id>/delete", methods=["POST"])
def delete_entry(entry_id):
    """Move an entry's files into a new folder under deleted/. The spreadsheet row is left alone."""
    if not _known_entry(entry_id):
        abort(404)
    target = DELETED_DIR / f"{entry_id}_{new_timestamp()}"
    target.mkdir(parents=True, exist_ok=True)
    for f in _entry_files(entry_id):
        shutil.move(str(f), str(target / f.name))
    return redirect(url_for("index", notice=f"Moved {entry_id} to the deleted folder."))


@app.route("/churches/download")
def download_churches():
    """The whole spreadsheet as a CSV file, exactly as it is saved on disk."""
    return send_from_directory(BASE_DIR, CSV_PATH.name, as_attachment=True, download_name=CSV_PATH.name)


@app.route("/churches")
def churches():
    headers, rows = church_rows()
    return render_template(
        "churches.html",
        active_top="churches",
        headers=headers,
        rows=rows,
        known_entries=all_entry_ids(),
    )


# ---------- One entry ----------

@app.route("/entry/<entry_id>")
def entry(entry_id):
    if not _known_entry(entry_id):
        abort(404)

    tab = _panel_or(request.args.get("tab"), "image")
    view = request.args.get("view", "")
    left = _panel_or(request.args.get("left"), "image")
    right = _panel_or(request.args.get("right"), "edit")

    raw = latest_raw(entry_id)
    edited = latest_edited(entry_id)
    if edited is not None:
        text = edited.read_text(encoding="utf-8")
    elif raw is not None:
        text = raw.read_text(encoding="utf-8")
    else:
        text = ""

    columns = extract_columns()
    colors = _column_colors(columns)
    tags = _load_tags(entry_id) if edited is not None else []
    fields = None
    if edited is not None and extraction_path(edited).exists():
        fields = read_json(extraction_path(edited))["fields"]
    approval = latest_approval(entry_id)

    notice = None
    for key, message in NOTICES.items():
        if request.args.get(key):
            notice = message

    return render_template(
        "entry.html",
        active_top="entries",
        entry_id=entry_id,
        panels=PANELS,
        tab=tab,
        view=view,
        left=left,
        right=right,
        pages=list_pages(entry_id),
        has_raw=raw is not None,
        edited_name=edited.name if edited is not None else None,
        text=text,
        highlighted=_render_tagged(text, tags, colors) if edited is not None else "",
        tags=_tag_rows(tags, text),
        colors=colors,
        columns=columns,
        field_rows=_field_rows(columns, text, fields, tags, approval) if edited is not None else [],
        approval=approval,
        error=request.args.get("error"),
        notice=notice,
    )


@app.route("/entry/<entry_id>/transcribe", methods=["POST"])
def transcribe(entry_id):
    if not _known_entry(entry_id):
        abort(404)
    pages = list_pages(entry_id)
    if not pages:
        return _back_to_entry(entry_id, "image", error="Upload page images first.")
    try:
        transcribe_entry([ORIGINALS_DIR / p for p in pages], RAW_DIR, entry_id)
    except Exception as exc:  # show the problem on the page instead of a server error
        return _back_to_entry(entry_id, "edit", error=f"Transcription failed: {exc}")
    return _back_to_entry(entry_id, "edit")


@app.route("/entry/<entry_id>/save", methods=["POST"])
def save(entry_id):
    if not _known_entry(entry_id):
        abort(404)
    new_text = request.form.get("text", "")
    stamp = new_timestamp()
    raw = latest_raw(entry_id)

    EDITED_DIR.mkdir(exist_ok=True)
    # Each save is a new file, so earlier edits are never overwritten.
    (EDITED_DIR / f"{entry_id}_{stamp}.txt").write_text(new_text, encoding="utf-8")
    write_json(EDITED_DIR / f"{entry_id}_{stamp}.json", {
        "entry_id": entry_id,
        "edited_utc": stamp,
        "based_on_raw": raw.name if raw is not None else None,
    })

    # Tags follow their phrases into the new text.
    if tags_path(entry_id).exists():
        data = read_json(tags_path(entry_id))
        _save_tags(entry_id, relocate(data["tags"], new_text))

    return _back_to_entry(entry_id, "edit", saved=1)


@app.route("/entry/<entry_id>/extract", methods=["POST"])
def extract(entry_id):
    if not _known_entry(entry_id):
        abort(404)
    edited = latest_edited(entry_id)
    if edited is None:
        return _back_to_entry(entry_id, "edit", error="Save an edited version before extracting.")

    text = edited.read_text(encoding="utf-8")
    try:
        fields = extract_fields(text, extract_columns())
    except Exception as exc:  # show the problem on the page instead of a server error
        return _back_to_entry(entry_id, "fields", error=f"Extraction failed: {exc}")

    located = locate_sources(text, fields)
    write_json(extraction_path(edited), {
        "based_on_edited": edited.name,
        "model": MODEL_NAME,
        "fields": located,
    })

    current = read_json(tags_path(entry_id), {"tags": []})["tags"]
    _save_tags(entry_id, replace_model_tags(current, text, located))
    return _back_to_entry(entry_id, "fields")


@app.route("/entry/<entry_id>/tags/add", methods=["POST"])
def add_tag(entry_id):
    if not _known_entry(entry_id):
        abort(404)
    edited = latest_edited(entry_id)
    if edited is None:
        return _back_to_entry(entry_id, "edit", error="Save an edited version before tagging.")
    text = edited.read_text(encoding="utf-8")

    column = request.form.get("column", "")
    if column not in extract_columns():
        return _back_to_entry(entry_id, "tagged", error="Choose a column for the tag.")

    try:
        start = int(request.form.get("start", ""))
        end = int(request.form.get("end", ""))
    except ValueError:
        # No selection made: use the phrase typed by hand, if it appears in the text.
        typed = request.form.get("phrase", "").strip()
        start = text.find(typed) if typed else -1
        if start == -1:
            return _back_to_entry(entry_id, "tagged",
                                  error="Select the phrase in the transcription, or type it exactly as written.")
        end = start + len(typed)

    if not (0 <= start < end <= len(text)):
        return _back_to_entry(entry_id, "tagged", error="That selection is not valid. Try again.")
    phrase = text[start:end]
    if not phrase.strip():
        return _back_to_entry(entry_id, "tagged", error="Select some text first.")

    tags = _load_tags(entry_id)
    clash = conflicting_tag(tags, start, end)
    if clash is not None:
        return _back_to_entry(entry_id, "tagged",
                              error=f"That overlaps the existing tag for {clash['column']}. Remove that tag first.")

    tags.append(new_tag(column, start, end, phrase, "manual"))
    _save_tags(entry_id, tags)
    return _back_to_entry(entry_id, "tagged")


@app.route("/entry/<entry_id>/tags/<tag_id>/remove", methods=["POST"])
def remove_tag(entry_id, tag_id):
    if not _known_entry(entry_id):
        abort(404)
    tags = [t for t in _load_tags(entry_id) if t["id"] != tag_id]
    _save_tags(entry_id, tags)
    return _back_to_entry(entry_id, "tagged")


@app.route("/entry/<entry_id>/approve", methods=["POST"])
def approve(entry_id):
    if not _known_entry(entry_id):
        abort(404)
    edited = latest_edited(entry_id)
    if edited is None:
        return _back_to_entry(entry_id, "edit", error="Save an edited version before adding it to the spreadsheet.")

    values = {c: request.form.get(c, "").strip() for c in extract_columns()}
    values["source_image"] = entry_id          # the key that identifies this entry's row
    backup = upsert_row(entry_id, values)      # adds the row, or updates it if it is there

    text = edited.read_text(encoding="utf-8")
    stamp = new_timestamp()
    write_json(EDITED_DIR / f"{entry_id}_{stamp}_approved.json", {
        "entry_id": entry_id,
        "approved_utc": stamp,
        "based_on_edited": edited.name,
        "spreadsheet_backup": backup.name,
        "tags": [
            {"column": t["column"], "text": t["text"], "page": page_at(text, t["start"])}
            for t in _load_tags(entry_id) if not t["missing"]
        ],
        "row": values,
    })
    return _back_to_entry(entry_id, "fields", added=1)


@app.route("/originals/<path:filename>")
def original(filename):
    return send_from_directory(ORIGINALS_DIR, filename)


if __name__ == "__main__":
    app.run(debug=True)
