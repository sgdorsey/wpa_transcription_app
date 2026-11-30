"""Source tags: the phrase in a transcription that supports a spreadsheet column."""
import re
import uuid

PAGE_HEADER = re.compile(r"^=== PAGE (\d+) ===", re.MULTILINE)


def page_at(text, position):
    """The page number from the last '=== PAGE n ===' header before a position, or None."""
    page = None
    for m in PAGE_HEADER.finditer(text, 0, position):
        page = int(m.group(1))
    return page


def new_tag(column, start, end, text, origin):
    return {
        "id": uuid.uuid4().hex[:8],
        "column": column,
        "start": start,
        "end": end,
        "text": text,
        "origin": origin,   # "model" when extracted, "manual" when added by hand
        "missing": False,   # True when the phrase no longer appears in the text
    }


def tags_from_fields(text, fields):
    """One model tag per column whose source phrase was found in the text."""
    tags = []
    for column, info in fields.items():
        if info.get("status") == "ok" and info.get("start") is not None:
            start, end = info["start"], info["end"]
            tags.append(new_tag(column, start, end, text[start:end], "model"))
    return tags


def replace_model_tags(tags, text, fields):
    """After a new extraction, keep the manual tags and replace the model tags."""
    manual = [t for t in tags if t["origin"] == "manual"]
    fresh = [t for t in tags_from_fields(text, fields)
             if not conflicting_tag(manual, t["start"], t["end"])]
    return manual + fresh


def relocate(tags, text):
    """After an edit, find each tag's phrase again. A tag whose phrase is gone is marked missing.

    If the phrase appears more than once, the first occurrence is used.
    """
    for tag in tags:
        if text[tag["start"]:tag["end"]] == tag["text"]:
            tag["missing"] = False
            continue
        pos = text.find(tag["text"])
        if pos == -1:
            tag["missing"] = True
        else:
            tag.update(start=pos, end=pos + len(tag["text"]), missing=False)
    return tags


def conflicting_tag(tags, start, end):
    """The first live tag that overlaps start..end, or None."""
    for tag in tags:
        if not tag["missing"] and start < tag["end"] and tag["start"] < end:
            return tag
    return None
