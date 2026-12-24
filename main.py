import hashlib
import json
import os
from pathlib import Path
import time
from uuid import uuid4
from typing import Literal
import psycopg
from psycopg.types.json import Jsonb
import redis
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi import Request
from fastapi.responses import StreamingResponse
from fastapi.responses import FileResponse
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from google import genai
from google.genai import types
from pydantic import BaseModel
from study_tools import StudyRequest, QuizSubmission, generate_study_set, score_responses, progress_item

load_dotenv()
app = FastAPI(title="StudyMind AI")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","),
    allow_methods=["GET", "POST"], allow_headers=["Content-Type"],
)
queue = redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
ai = genai.Client(http_options=types.HttpOptions(timeout=30_000))
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "uploads"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_SIZE = 20 * 1024 * 1024  # 20 MB
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
MIN_SIMILARITY = float(os.getenv("MIN_SIMILARITY", "0.3"))
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"
DEMO_REQUEST_LIMIT = int(os.getenv("DEMO_REQUEST_LIMIT", "25"))


@app.on_event("startup")
def validate_public_demo():
    if DEMO_MODE:
        from demo_seed import validate_demo_database
        with db() as conn:
            validate_demo_database(conn)


@app.middleware("http")
async def demo_limits(request: Request, call_next):
    if DEMO_MODE:
        if request.url.path == "/documents" and request.method == "POST":
            return JSONResponse({"detail": "Uploads are disabled in the public sample demo."}, status_code=403)
        if request.url.path == "/evaluation/answers":
            return JSONResponse({"detail": "Private evaluation reports are unavailable in the public demo."}, status_code=404)
        if request.method == "POST" and request.url.path in ("/ask", "/study/generate"):
            try:
                allowed = await run_in_threadpool(consume_demo_request)
            except Exception:
                return JSONResponse({"detail": "Demo request limit is unavailable; please try again later."}, status_code=503)
            if not allowed:
                return JSONResponse({"detail": "The demo's daily request limit has been reached."}, status_code=429)
    return await call_next(request)


def db():
    return psycopg.connect(os.environ["DATABASE_URL"])


def consume_demo_request():
    from datetime import datetime, timezone
    if DEMO_REQUEST_LIMIT < 1:
        return False
    day = datetime.now(timezone.utc).date()
    with db() as conn:
        row = conn.execute(
            "INSERT INTO demo_usage (day, requests) VALUES (%s, 1) "
            "ON CONFLICT (day) DO UPDATE SET requests = demo_usage.requests + 1 "
            "WHERE demo_usage.requests < %s RETURNING requests", (day, DEMO_REQUEST_LIMIT)
        ).fetchone()
    return row is not None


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
        digest = hashlib.sha256(data).hexdigest()
        with db() as conn:
            row = conn.execute(
                "INSERT INTO documents (filename, content_hash) VALUES (%s, %s) "
                "ON CONFLICT (content_hash) DO NOTHING RETURNING id",
                (filename, digest),
            ).fetchone()
            if row is None:
                # Same file as before: retry it only if processing had failed
                row = conn.execute(
                    "UPDATE documents SET status = 'queued' "
                    "WHERE content_hash = %s AND status = 'failed' RETURNING id",
                    (digest,),
                ).fetchone()
            if row is None:
                doc_id, name, status = conn.execute(
                    "SELECT id, filename, status FROM documents WHERE content_hash = %s", (digest,)
                ).fetchone()
                results.append({"id": doc_id, "filename": name, "status": status, "duplicate": True})
                continue
            doc_id = row[0]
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
    if DEMO_MODE:
        return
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
    if DEMO_MODE and len(q.question) > 1000:
        raise HTTPException(422, "Demo questions must be at most 1000 characters.")
    started = time.perf_counter()
    request_id = uuid4()

    def elapsed():
        return int((time.perf_counter() - started) * 1000)

    try:
        vector = str(ai.models.embed_content(
            model="gemini-embedding-2",
            contents=f"task: question answering | query: {q.question}",
            config=types.EmbedContentConfig(output_dimensionality=768),
        ).embeddings[0].values)
    except Exception as error:
        print(f"Embedding failed: {error}")
        log_request(request_id, q.question, None, "error", None, None, elapsed())
        busy = sse({"text": "The AI service is busy. Please try again shortly."})
        return StreamingResponse(iter([busy]), media_type="text/event-stream")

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
                generation_config = types.GenerateContentConfig(max_output_tokens=1024) if DEMO_MODE else None
                for part in ai.models.generate_content_stream(model=model, contents=prompt, config=generation_config):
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
    if DEMO_MODE:
        return {"requests": 0, "errors": 0, "median_first_ms": None, "input_tokens": 0,
                "output_tokens": 0, "recent": [], "models": [], "demo": True}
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


@app.post("/study/generate")
def generate_study(request: StudyRequest):
    if request.mode == "paper_analysis" and not request.document_ids:
        raise HTTPException(422, "Select at least one past-paper document to analyze.")
    try:
        vector = str(ai.models.embed_content(
            model="gemini-embedding-2", contents=f"task: question answering | query: {request.topic}",
            config=types.EmbedContentConfig(output_dimensionality=768),
        ).embeddings[0].values)
    except Exception as exc:
        print(f"Embedding failed: {exc}")
        raise HTTPException(503, "The AI service is busy. Please try again.") from exc
    with db() as conn:
        rows = conn.execute(
            "SELECT d.filename, c.page_number, c.content, 1 - (c.embedding <=> %s::vector), d.id, c.id "
            "FROM chunks c JOIN documents d ON d.id = c.document_id "
            "WHERE %s::int[] IS NULL OR d.id = ANY(%s::int[]) "
            "ORDER BY c.embedding <=> %s::vector LIMIT 5",
            (vector, request.document_ids, request.document_ids, vector),
        ).fetchall()
    sources = [{"filename": r[0], "page": r[1], "content": r[2], "similarity": r[3],
                "document_id": r[4], "chunk_id": r[5]} for r in rows if r[3] >= MIN_SIMILARITY]
    if not sources:
        raise HTTPException(404, "No matching document excerpts found for this topic.")
    try:
        material = generate_study_set(ai, [MODEL, "gemini-3.5-flash-lite"], request, sources)
        if request.mode == "mock_exam":
            quiz_id = uuid4()
            if DEMO_MODE:
                queue.setex(f"public_demo:quiz:{quiz_id}", 1800, json.dumps(material))
            else:
                with db() as conn:
                    conn.execute("INSERT INTO study_quizzes (id, topic, payload) VALUES (%s, %s, %s)",
                                 (quiz_id, request.topic, Jsonb(material)))
            material = {**material, "quiz_id": str(quiz_id),
                        "items": [{"question": item["question"], "options": item["options"]}
                                  for item in material["items"]]}
        return material
    except RuntimeError as exc:
        print(str(exc))
        raise HTTPException(503, "Could not generate study material. Please try again.") from exc


@app.post("/study/attempts")
def record_study_attempt(submission: QuizSubmission):
    if DEMO_MODE:
        raw = queue.get(f"public_demo:quiz:{submission.quiz_id}")
        if raw is None:
            raise HTTPException(404, "Demo exam expired; generate a new one.")
        material = json.loads(raw)
        try:
            score = score_responses(submission.responses, material["items"])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        from datetime import datetime, timezone
        key = f"public_demo:result:{submission.quiz_id}"
        result = {"topic": material["topic"], "correct": score, "total": len(submission.responses),
                  "created_at": datetime.now(timezone.utc).isoformat(), "items": material["items"]}
        queue.set(key, json.dumps(result), ex=1800, nx=True)
        return json.loads(queue.get(key))
    with db() as conn:
        quiz = conn.execute("SELECT topic, payload FROM study_quizzes WHERE id = %s", (submission.quiz_id,)).fetchone()
        if quiz is None:
            raise HTTPException(404, "Exam not found.")
        try:
            score = score_responses(submission.responses, quiz[1]["items"])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        row = conn.execute(
            "INSERT INTO study_attempts (submission_id, topic, correct, total) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (submission_id) DO NOTHING RETURNING topic, correct, total, created_at",
            (submission.quiz_id, quiz[0], score, len(submission.responses)),
        ).fetchone()
        if row is None:
            row = conn.execute("SELECT topic, correct, total, created_at FROM study_attempts WHERE submission_id = %s",
                               (submission.quiz_id,)).fetchone()
    return {"topic": row[0], "correct": row[1], "total": row[2], "created_at": row[3].isoformat(),
            "items": quiz[1]["items"]}


@app.get("/study/progress")
def study_progress():
    if DEMO_MODE:
        return []
    with db() as conn:
        rows = conn.execute(
            "SELECT topic, sum(correct), sum(total), max(created_at) FROM study_attempts "
            "GROUP BY topic ORDER BY sum(correct)::float / sum(total), max(created_at) DESC"
        ).fetchall()
    return [progress_item(*row) for row in rows]


@app.get("/evaluation/answers")
def answer_evaluation():
    path = Path("answer_results.json")
    if not path.exists():
        raise HTTPException(404, "No answer evaluation report is available.")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/configuration")
def configuration():
    return {"demo": DEMO_MODE, "daily_request_limit": DEMO_REQUEST_LIMIT if DEMO_MODE else None}


# A built React app is optional; local API-only and Streamlit setups still work.
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", "frontend/dist"))
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")


@app.get("/", include_in_schema=False)
def frontend_index():
    index = FRONTEND_DIST / "index.html"
    if not index.exists():
        raise HTTPException(404, "React frontend has not been built.")
    return FileResponse(index)
