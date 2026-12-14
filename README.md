# WPA Church Archive Transcription App

A local Flask app for transcribing WPA church archive records with Google Gemini,
tagging each spreadsheet value back to the phrase it came from, and adding approved entries to the spreadsheet.

## Using the app

- **Entries tab:** upload the page images for an entry, then open it.
- **Entry tabs:** Image (pages, and the Gemini transcription button), Editing (saved edits), Tagged transcription (highlights, add or remove tags), and Extracted fields (review and save to the spreadsheet). "Show side by side" shows any two tabs together.
- **Churches tab:** every row of the spreadsheet, with all columns.

## Folders and files

- `originals/` - page images as uploaded. **These are not modified - ever.
- `raw/` - transcriptions exactly as Gemini returned them. **These are not modified - ever.
- `edited/` - your saved edits, each entry's tags, extracted fields, and approval records. These are saved one file at a time. If you make further edits, the saved file is not overwritten. It is saved as a new file (think of it like a new attempt at a test or a new submission on an assignment).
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
   **This app runs LOCALLY. It is not published to the internet.

## How to use the App
1. Create an entry ID. It should match the naming convention of your image (state abbreviation_county_WPA number at top of record).
2. Choose all the images IN THE ORDER they need to be transcribed.
3. Click Upload. This will automatically take you to the editing page and should show the image. Scroll to the bottom of the image and click "Transcribe"
4. Edit the transcription. After editing, click "Save edited transcription." Then, click "Extract fields from saved edit."
5. Ensure the tagged transcription is accurate. To add a tag, highlight the desired text and choose the desired column under "Add a Tag" (found below the text with the tags). To remove a tag, click the Remove button. This will automatically update the extracted fields with the new information.
6. After ensuring accuracy, click "Update spreadsheet row" at the bottom of the "Extracted fields" tab. This will save the entry to the main spreadsheet.
7. To view the spreadsheet, click on the "Churches" tab.
8. To download the spreadsheet, click "Download Spreadsheet." The spreadsheet will be downloaded as a CSV.

## Command-line transcription

    python transcriber.py sc_spartanburg_001

This transcribes all pages in `originals/` for that entry into `raw/`, the same as the Transcribe button.

## Notes

- Approving an entry adds its row to the spreadsheet. Approving it again updates the same row.
- Editing the spreadsheet directly is fine. The app doesn't read it back except to show it on the Churches tab.
- `templates/edit.html` is no longer used and can be deleted.
