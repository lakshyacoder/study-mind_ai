import os
import time
from pathlib import Path

import psycopg
import redis
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pypdf import PdfReader
from ocr import extract_scanned_page

load_dotenv()
client = genai.Client()
queue = redis.from_url(os.environ["REDIS_URL"], decode_responses=True)


def chunk(text, size=800, overlap=100):
    for start in range(0, len(text), size - overlap):
        yield text[start:start + size]


def embed(text):
    for attempt in range(5):
        try:
            result = client.models.embed_content(
                model="gemini-embedding-2",
                contents=f"title: none | text: {text}",
                config=types.EmbedContentConfig(output_dimensionality=768),
            )
            return str(result.embeddings[0].values)
        except Exception:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt * 5)  # back off on rate limits


def set_status(doc_id, status):
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("UPDATE documents SET status = %s WHERE id = %s", (status, doc_id))


def process(doc_id):
    set_status(doc_id, "processing")
    rows = []
    upload_path = Path(os.getenv("UPLOAD_DIR", "uploads")) / f"{doc_id}.pdf"
    for page_number, page in enumerate(PdfReader(upload_path).pages, 1):
        text = (page.extract_text() or "").strip()
        if not text and os.getenv("OCR_ENABLED", "false").lower() == "true":
            text = extract_scanned_page(client, page, os.getenv("OCR_MODEL", "gemini-3.5-flash-lite"))
        for piece in chunk(text):
            rows.append((doc_id, page_number, piece, embed(piece)))
    if not rows:
        raise ValueError("No extractable text (scanned PDF?)")

    # One transaction: all chunks are saved, or none
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("DELETE FROM chunks WHERE document_id = %s", (doc_id,))
        conn.cursor().executemany(
            "INSERT INTO chunks (document_id, page_number, content, embedding) "
            "VALUES (%s, %s, %s, %s::vector)",
            rows,
        )
        conn.execute("UPDATE documents SET status = 'done' WHERE id = %s", (doc_id,))
    print(f"Document {doc_id}: {len(rows)} chunks saved")


def run_worker():
    # Requeue jobs left over from a crash (assumes one worker).
    while queue.lmove("processing", "jobs", "RIGHT", "RIGHT"):
        pass

    print("Worker waiting for jobs...")
    while True:
        doc_id = queue.blmove("jobs", "processing", 2, "RIGHT", "LEFT")
        if not doc_id:
            continue
        try:
            process(int(doc_id))
        except Exception as error:
            set_status(int(doc_id), "failed")
            print(f"Document {doc_id} failed: {error}")
        queue.lrem("processing", 1, doc_id)


if __name__ == "__main__":
    run_worker()
