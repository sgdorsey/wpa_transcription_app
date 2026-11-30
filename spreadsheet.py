"""Reading and updating the church spreadsheet (the CSV)."""
import csv
import io
import os

from storage import BACKUP_DIR, CSV_PATH, new_timestamp

ENCODING = "utf-8-sig"       # the file starts with a byte-order mark
KEY_COLUMN = "source_image"  # holds the entry ID, set by the app


def _read_rows():
    with CSV_PATH.open(encoding=ENCODING, newline="") as f:
        return list(csv.reader(f))


def header():
    return [c.strip() for c in _read_rows()[0]]


def extract_columns():
    """The columns the model fills in: the header minus the entry ID column."""
    return [c for c in header() if c and c != KEY_COLUMN]


def church_rows():
    """All column names, and every row as a dict keyed by column name."""
    rows = _read_rows()
    head = [c.strip() for c in rows[0]]
    records = []
    for raw in rows[1:]:
        if not any(cell.strip() for cell in raw):
            continue
        padded = raw + [""] * (len(head) - len(raw))
        records.append(dict(zip(head, padded)))
    return head, records


def upsert_row(key, values):
    """Replace the row whose source_image equals key, or add a new row. Backs up the file first.

    Returns the path of the backup.
    """
    rows = _read_rows()
    head = [c.strip() for c in rows[0]]
    key_index = head.index(KEY_COLUMN)
    new_row = [str(values.get(name, "")) for name in head]

    BACKUP_DIR.mkdir(exist_ok=True)
    backup = BACKUP_DIR / f"wpa_transcription_app_{new_timestamp()}.csv"
    backup.write_bytes(CSV_PATH.read_bytes())

    for i in range(1, len(rows)):
        if len(rows[i]) > key_index and rows[i][key_index].strip() == key:
            rows[i] = new_row
            break
    else:
        rows.append(new_row)

    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    temp = CSV_PATH.with_name(CSV_PATH.name + ".tmp")
    temp.write_bytes(("﻿" + buffer.getvalue()).encode("utf-8"))
    os.replace(temp, CSV_PATH)
    return backup
