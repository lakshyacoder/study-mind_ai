import json
import os
from pathlib import Path

import psycopg
import redis
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from google import genai
from google.genai import types
from pydantic import BaseModel

load_dotenv()
app = FastAPI(title="StudyMind AI")
queue = redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
ai = genai.Client(http_options=types.HttpOptions(timeout=30_000))
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)
MAX_SIZE = 20 * 1024 * 1024  # 20 MB
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
MIN_SIMILARITY = float(os.getenv("MIN_SIMILARITY", "0.3"))


def db():
    return psycopg.connect(os.environ["DATABASE_URL"])


@app.post("/documents", status_code=202)
def upload(files: list[UploadFile] = File(...)):
    checked = []
    for file in files:
        data = file.file.read(MAX_SIZE + 1)
        if len(data) > MAX_SIZE:
            raise HTTPException(413, f"{file.filename} is over 20 MB")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(415, f"{file.filename} is not a PDF")
        checked.append((file.filename, data))

    results = []
    for filename, data in checked:
        with db() as conn:
            doc_id = conn.execute(
                "INSERT INTO documents (filename) VALUES (%s) RETURNING id",
                (filename,),
            ).fetchone()[0]
            (UPLOAD_DIR / f"{doc_id}.pdf").write_bytes(data)
        queue.lpush("jobs", doc_id)
        results.append({"id": doc_id, "filename": filename, "status": "queued"})
    return results


@app.get("/documents/{doc_id}")
def get_status(doc_id: int):
    with db() as conn:
        row = conn.execute(
            "SELECT filename, status FROM documents WHERE id = %s", (doc_id,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Document not found")
    return {"id": doc_id, "filename": row[0], "status": row[1]}


class Question(BaseModel):
    question: str
    document_ids: list[int] | None = None


def sse(data):
    return f"data: {json.dumps(data)}\n\n"


@app.post("/ask")
def ask(q: Question):
    vector = str(ai.models.embed_content(
        model="gemini-embedding-2",
        contents=f"task: question answering | query: {q.question}",
        config=types.EmbedContentConfig(output_dimensionality=768),
    ).embeddings[0].values)

    with db() as conn:
        rows = conn.execute(
            """
            SELECT d.filename, c.page_number, c.content,
                   1 - (c.embedding <=> %s::vector) AS similarity
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE %s::int[] IS NULL OR d.id = ANY(%s::int[])
            ORDER BY c.embedding <=> %s::vector
            LIMIT 5
            """,
            (vector, q.document_ids, q.document_ids, vector),
        ).fetchall()

    print("Similarity scores:", [round(r[3], 2) for r in rows])
    rows = [r for r in rows if r[3] >= MIN_SIMILARITY]

    def stream():
        if not rows:
            yield sse({"text": "I couldn't find that in your documents."})
            return
        context = "\n\n".join(f"[{r[0]}, p. {r[1]}]\n{r[2]}" for r in rows)
        prompt = (
            "Answer only from the context. Cite every claim as [filename, p. N]. "
            "If the answer isn't there, reply exactly: Not found in your documents.\n\n"
            f"Context:\n{context}\n\nQuestion: {q.question}"
        )
        for model in [MODEL, "gemini-3.5-flash-lite"]:
            sent = False
            try:
                for part in ai.models.generate_content_stream(model=model, contents=prompt):
                    if part.text:
                        sent = True
                        yield sse({"text": part.text})
                return
            except Exception as error:
                print(f"{model} failed: {error}")
                if sent:
                    break  # don't restart a half-finished answer
        yield sse({"text": "The AI service is busy. Please try again shortly."})

    return StreamingResponse(stream(), media_type="text/event-stream")