# StudyMind AI

Ask questions about your PDFs and get streamed answers with page citations.

## Features
- PDF upload with type and size validation
- Background processing through a Redis queue, with job recovery
- Vector search with PostgreSQL and pgvector
- Streaming answers with page citations
- Model fallback and request timeouts

## Stack
Python, FastAPI, PostgreSQL (pgvector), Redis, Gemini API, Docker Compose

## Run locally
1. `docker compose up -d`
2. `docker compose exec -T db psql -U postgres -d studymind < schema.sql`
3. `python3 -m venv .venv && source .venv/bin/activate`
4. `pip install -r requirements.txt`
5. Create `.env` with `DATABASE_URL`, `REDIS_URL` and `GEMINI_API_KEY`
6. `uvicorn main:app --reload`
7. In a second terminal (with `.venv` active): `python worker.py`
8. In a third terminal (with `.venv` active): `streamlit run app.py`

The local Streamlit interface is at `http://localhost:8501`. It supports uploading and selecting PDFs, streamed document chat, and request telemetry. The API is expected at `http://127.0.0.1:8000`.

Run `python evaluate.py` against the PDFs referenced in `evals.json` to save the latest retrieval report for the Evaluation tab. It uses live embedding calls. The report measures expected-page retrieval before filtering, not answer or citation correctness. The Stats tab provides per-model generation estimates when you enter USD prices per million tokens. Estimates omit embeddings, unreported usage, tiers, and other charges.

Run `python evaluate_answers.py` with the API running to save an answer report for the Evaluation tab. It makes live model calls and overwrites `answer_results.json` (use `--output` to select another path). It screens for false refusals, unsupported answers, expected answer terms, and the expected file/page citation. Case-specific review terms flag known risks, and citations to other pages are flagged for review, not assumed wrong. Term matching can miss correct paraphrases or accept incorrect answers; citing the expected page does not prove the citation supports the claim. Manually review answers and sources. Results include document-derived text and are ignored by Git.

### Existing databases

For an existing local database, apply the `requests` table block and its `ALTER TABLE` statement in `schema.sql` before using the Stats tab. The rest of `schema.sql` is for a fresh database.

Local database URL: `postgresql://postgres:devpass@localhost:5432/studymind`  
Redis URL: `redis://localhost:6379/0`
