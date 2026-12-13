import os
import re
import uuid
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter

import fitz
import pytesseract
from PIL import Image, ImageOps, ImageEnhance
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("SCANIQ_DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "scaniq.db"
MAX_FILE_SIZE = 15 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="ScanIQ", version="1.0.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            stored_name TEXT NOT NULL,
            content_type TEXT,
            size INTEGER NOT NULL,
            extracted_text TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """)

init_db()

def clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

def ocr_image(image: Image.Image) -> str:
    image = ImageOps.exif_transpose(image).convert("L")
    image = ImageEnhance.Contrast(image).enhance(1.5)
    # English OCR. Install additional Tesseract language packs to expand languages.
    return pytesseract.image_to_string(image, config="--oem 3 --psm 3")

def extract_pdf(path: Path) -> str:
    chunks = []
    doc = fitz.open(path)
    try:
        for page in doc:
            text = page.get_text("text").strip()
            if len(text) < 30:
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                text = ocr_image(image)
            chunks.append(text)
    finally:
        doc.close()
    return "\n\n".join(chunks)

def extract_document(path: Path, extension: str) -> str:
    if extension == ".pdf":
        return clean_text(extract_pdf(path))
    with Image.open(path) as image:
        return clean_text(ocr_image(image))

def make_summary(text: str) -> dict:
    """Extractive, offline summary; not a generative AI model."""
    paragraphs = [p.strip() for p in re.split(r"[\n.!?]+", text) if len(p.strip()) > 25]
    words = re.findall(r"[A-Za-z]{3,}", text.lower())
    stop = set("""the and for that with this from have are was were has had you your our their they them then than into onto about after before where when what which who will would could should can may might not but all any some such also document invoice date total amount name address phone email""".split())
    freq = Counter(w for w in words if w not in stop)
    scored = []
    for i, paragraph in enumerate(paragraphs):
        terms = re.findall(r"[A-Za-z]{3,}", paragraph.lower())
        score = sum(freq[t] for t in terms) / max(len(terms), 1)
        scored.append((score, i, paragraph))
    best = [p for _, _, p in sorted(scored, reverse=True)[:3]]
    summary = ". ".join(best)
    if summary and summary[-1] not in ".!?":
        summary += "."
    if not summary:
        summary = "Text was extracted, but there is not enough readable content to create a useful summary."
    emails = sorted(set(re.findall(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", text)))
    dates = sorted(set(re.findall(r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})\b", text)))
    money = sorted(set(re.findall(r"(?:[$£€]\s?\d[\d,]*(?:\.\d{2})?|\b\d[\d,]*(?:\.\d{2})?\s?(?:USD|GBP|EUR|PKR)\b)", text, re.I)))
    return {"summary": summary, "emails": emails[:10], "dates": dates[:10], "amounts": money[:10]}

@app.get("/", response_class=HTMLResponse)
def home():
    return (BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/api/health")
def health():
    return {"status": "ok", "product": "ScanIQ"}

@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)):
    original = Path(file.filename or "document").name
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Unsupported file. Upload PDF, PNG, JPG, WEBP or TIFF.")
    content = await file.read(MAX_FILE_SIZE + 1)
    if not content:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(413, "File is too large. Maximum size is 15 MB.")
    doc_id = str(uuid.uuid4())
    stored_name = doc_id + ext
    path = UPLOAD_DIR / stored_name
    path.write_bytes(content)
    try:
        if ext == ".pdf":
            # Validate PDF structure before parsing.
            with fitz.open(path) as pdf:
                if pdf.page_count > 40:
                    raise HTTPException(400, "PDF is too long. Maximum is 40 pages.")
        text = extract_document(path, ext)
    except HTTPException:
        path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        path.unlink(missing_ok=True)
        message = "Could not read this file. Check that it is a valid, clear document."
        if "tesseract" in str(exc).lower():
            message = "OCR engine is unavailable. Check the deployment setup."
        raise HTTPException(422, message)
    if not text:
        text = "No readable text was detected. Try a clearer image or a higher-quality scan."
    created = datetime.now(timezone.utc).isoformat()
    with db() as conn:
        conn.execute(
            "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?)",
            (doc_id, original, stored_name, file.content_type, len(content), text, created)
        )
    return {"id": doc_id, "filename": original, "size": len(content),
            "created_at": created, "text": text, "analysis": make_summary(text)}

@app.get("/api/documents")
def list_documents(q: str = ""):
    with db() as conn:
        rows = conn.execute(
            "SELECT id, filename, size, created_at, extracted_text FROM documents ORDER BY created_at DESC"
        ).fetchall()
    result = []
    query = q.strip().lower()
    for row in rows:
        if query and query not in row["filename"].lower() and query not in row["extracted_text"].lower():
            continue
        result.append({"id": row["id"], "filename": row["filename"], "size": row["size"],
                       "created_at": row["created_at"], "preview": row["extracted_text"][:180]})
    return result

@app.get("/api/documents/{doc_id}")
def get_document(doc_id: str):
    with db() as conn:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Document not found.")
    return {"id": row["id"], "filename": row["filename"], "text": row["extracted_text"],
            "analysis": make_summary(row["extracted_text"]), "created_at": row["created_at"]}

class AskRequest(BaseModel):
    question: str

@app.post("/api/documents/{doc_id}/ask")
def ask_document(doc_id: str, body: AskRequest):
    with db() as conn:
        row = conn.execute("SELECT extracted_text FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Document not found.")
    question_words = set(re.findall(r"[A-Za-z]{3,}", body.question.lower()))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", row["extracted_text"]) if s.strip()]
    ranked = sorted(
        ((len(question_words & set(re.findall(r"[A-Za-z]{3,}", s.lower()))), s) for s in sentences),
        reverse=True
    )
    matches = [s for score, s in ranked[:4] if score > 0]
    answer = "\n".join(matches) if matches else "I couldn't find a matching passage in this document. Try using words that appear in the document."
    return {"answer": answer, "mode": "keyword-based document search"}

@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str):
    with db() as conn:
        row = conn.execute("SELECT stored_name FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Document not found.")
        conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    (UPLOAD_DIR / row["stored_name"]).unlink(missing_ok=True)
    return {"deleted": True}

@app.get("/api/documents/{doc_id}/export")
def export_document(doc_id: str):
    with db() as conn:
        row = conn.execute("SELECT filename, extracted_text FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Document not found.")
    return JSONResponse({"filename": row["filename"], "text": row["extracted_text"]})
