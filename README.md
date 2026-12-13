# ScanIQ

A free, open-source-style document scanning and intelligence MVP built with FastAPI, Tesseract OCR, PyMuPDF, SQLite and vanilla HTML/CSS/JavaScript.

## Features

- Upload PDF, PNG, JPG, WEBP and TIFF files (15 MB limit).
- Extract embedded PDF text; OCR scanned PDF pages and images with Tesseract.
- Offline extractive summary and basic detection of emails, dates and amounts.
- Search document filenames and extracted text.
- Keyword-matching document Q&A (not generative AI).
- Document history, delete and TXT export.

## Run locally

Requires Python 3.10+ and Tesseract OCR installed.

### Install Tesseract
- Windows: install the Tesseract OCR Windows package and ensure `tesseract.exe` is on PATH.
- macOS: `brew install tesseract`
- Ubuntu/Debian: `sudo apt-get install tesseract-ocr`

### Install and start
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```
Open http://127.0.0.1:8000

## Free deployment with Render

1. Create a GitHub account at https://github.com/join.
2. Create a new GitHub repository named `scaniq`.
3. Upload the project files and folders from this ZIP to the repository (do not upload your `data` folder).
4. Create a free account at https://render.com and connect GitHub.
5. In Render, choose **New → Blueprint**, select the `scaniq` repository and deploy using `render.yaml`.
6. Wait for the Docker build to finish. Render provides a public `onrender.com` URL.

The included Dockerfile installs Tesseract and the English OCR language data.

## Important free-tier limitations

- Free Render services can sleep when idle and take time to wake up.
- The local SQLite database and uploaded files are on the service's ephemeral filesystem. They may be lost when the service restarts, redeploys or is replaced.
- This starter project does not include accounts, authentication, encryption-at-rest, backups, malware scanning, or persistent object storage. Do not upload sensitive personal, identity, medical or financial documents.
- No paid AI API is used. Summaries are extractive and document Q&A uses keyword matching, not a generative AI model.
- OCR quality depends on image clarity, orientation, handwriting and language. The default OCR language is English.

## Environment variables

- `PORT`: supplied by the hosting platform.
- `SCANIQ_DATA_DIR`: optional directory for SQLite and uploads. Defaults to `./data`.

## License

Use, modify and extend this project. Check third-party dependency licenses before commercial distribution.
