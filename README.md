# WPA Church Archive Transcription App

A local Flask app for transcribing WPA church archive records with Google Gemini,
tagging each spreadsheet value back to the phrase it came from, and adding approved entries to the spreadsheet.

## Using the app

- **Entries tab:** upload the page images for an entry, then open it.
- **Entry tabs:** Image (pages, and the Gemini transcription button), Editing (saved edits), Tagged transcription (highlights, add or remove tags), and Extracted fields (review and save to the spreadsheet). "Show side by side" shows any two tabs together.
- **Churches tab:** every row of the spreadsheet, with all columns.

## Folders and files

- `originals/` - page images as uploaded. Never modified.
- `raw/` - transcriptions exactly as Gemini returned them. Never edited.
- `edited/` - your saved edits (one file per save, never overwritten), each entry's tags, extracted fields, and approval records.
- `backups/` - a copy of the spreadsheet made before every change.
- `wpa_transcription_app.csv` - the church spreadsheet. The `source_image` column holds the entry ID.

## Setup

1. Create a virtual environment and install the requirements:

       python3 -m venv .venv
       source .venv/bin/activate
       pip install -r requirements.txt

2. Copy `.env.example` to `.env` and paste your Gemini API key after `GEMINI_API_KEY=`.

3. Start the app:

       python app.py

   Then open http://127.0.0.1:5000 in your browser.

## Command-line transcription

    python transcriber.py sc_spartanburg_001

This transcribes all pages in `originals/` for that entry into `raw/`, the same as the Transcribe button.

## Notes

- Approving an entry adds its row to the spreadsheet. Approving it again updates the same row.
- Editing the spreadsheet directly is fine. The app doesn't read it back except to show it on the Churches tab.
- `templates/edit.html` is no longer used and can be deleted.
