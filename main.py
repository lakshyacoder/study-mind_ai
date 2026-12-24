import json
import os
from pathlib import Path
import time
from uuid import uuid4
from typing import Literal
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
    include_sources: bool = False
    language: Literal["English", "Hindi"] = "English"


def sse(data):
    return f"data: {json.dumps(data)}\n\n"


def log_request(request_id, question, model, status, usage, first_ms, total_ms):
    tokens_in = tokens_out = None
    if usage:
        tokens_in = usage.prompt_token_count
        tokens_out = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO requests (request_id, question, model, status, input_tokens, "
                "output_tokens, first_text_ms, total_ms) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (request_id, question, model, status, tokens_in, tokens_out, first_ms, total_ms),
            )
    except Exception as error:
        print(f"Logging failed: {error}")  # never break an answer over logging


@app.post("/ask")
def ask(q: Question):
    started = time.perf_counter()
    request_id = uuid4()

    def elapsed():
        return int((time.perf_counter() - started) * 1000)

    vector = str(ai.models.embed_content(
        model="gemini-embedding-2",
        contents=f"task: question answering | query: {q.question}",
        config=types.EmbedContentConfig(output_dimensionality=768),
    ).embeddings[0].values)

    with db() as conn:
        rows = conn.execute(
            """
            SELECT d.filename, c.page_number, c.content,
                   1 - (c.embedding <=> %s::vector) AS similarity, d.id, c.id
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
        if q.include_sources:
            yield sse({"text": "", "sources": [
                {"filename": r[0], "page": r[1], "content": r[2],
                 "similarity": r[3], "document_id": r[4], "chunk_id": r[5]}
                for r in rows
            ]})
        if not rows:
            yield sse({"text": "Not found in your documents."})
            log_request(request_id, q.question, None, "no_match", None, None, elapsed())
            return
        context = "\n\n".join(f"[{r[0]}, p. {r[1]}, doc {r[4]}]\n{r[2]}" for r in rows)
        prompt = (
            "Answer only from the context. Interpret paraphrases and straightforward implications: "
            "for example, a required prior course can answer a question about what to study first. "
            "Use evidence across the supplied excerpts when relevant, but do not invent facts. "
            "Answer the question directly and omit unnecessary details. Do not combine or attribute "
            "separate figures to a specific item unless the context establishes that relationship. "
            "Treat adjacent table rows and course-wide totals as separate unless the source explicitly links them. "
            "When the context explicitly gives all relevant values and their relationship, "
            "perform simple arithmetic needed to answer the question. "
            "Cite each factual claim by copying the complete bracketed source label from its supporting "
            "excerpt, including filename, page, and document ID, in the format [filename, p. N, doc ID]. "
            "Never cite a source that does not support the claim. "
            f"Write the answer in {q.language}, preserving source labels exactly. "
            "If the context does not support the answer, reply exactly: Not found in your documents.\n\n"
            f"Context:\n{context}\n\nQuestion: {q.question}"
        )
        for model in [MODEL, "gemini-3.5-flash-lite"]:
            first_ms, usage = None, None
            try:
                for part in ai.models.generate_content_stream(model=model, contents=prompt):
                    usage = part.usage_metadata or usage
                    if part.text:
                        first_ms = first_ms or elapsed()
                        yield sse({"text": part.text})
                log_request(request_id, q.question, model, "ok", usage, first_ms, elapsed())
                return
            except Exception as error:
                print(f"{model} failed: {error}")
                log_request(request_id, q.question, model, "error", usage, first_ms, elapsed())
                if first_ms:
                    break  # don't restart a half-finished answer
        yield sse({"text": "The AI service is busy. Please try again shortly."})

    return StreamingResponse(stream(), media_type="text/event-stream")



@app.get("/documents")
def list_documents():
    with db() as conn:
        rows = conn.execute("SELECT id, filename, status FROM documents ORDER BY id").fetchall()
    return [{"id": r[0], "filename": r[1], "status": r[2]} for r in rows]


@app.get("/stats")
def stats():
    with db() as conn:
        s = conn.execute(
            "SELECT count(DISTINCT COALESCE(request_id::text, id::text)), "
            "count(*) FILTER (WHERE status = 'error'), "
            "percentile_cont(0.5) WITHIN GROUP (ORDER BY first_text_ms), "
            "coalesce(sum(input_tokens), 0), coalesce(sum(output_tokens), 0) FROM requests"
        ).fetchone()
        rows = conn.execute(
            "SELECT question, model, status, first_text_ms, total_ms "
            "FROM requests ORDER BY id DESC LIMIT 20"
        ).fetchall()
        models = conn.execute(
            "SELECT model, count(*), count(*) FILTER (WHERE input_tokens IS NULL OR output_tokens IS NULL), "
            "coalesce(sum(input_tokens), 0), coalesce(sum(output_tokens), 0) "
            "FROM requests WHERE model IS NOT NULL GROUP BY model ORDER BY model"
        ).fetchall()
    keys = ["question", "model", "status", "first_text_ms", "total_ms"]
    return {"requests": s[0], "errors": s[1], "median_first_ms": s[2],
            "input_tokens": s[3], "output_tokens": s[4],
            "recent": [dict(zip(keys, r)) for r in rows],
            "models": [dict(zip(["model", "attempts", "missing_usage", "input_tokens", "output_tokens"], r)) for r in models]}
