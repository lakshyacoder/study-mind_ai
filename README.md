# StudyMind AI

Ask questions about your PDFs and get streamed answers with page citations.

Try the [public sample demo](https://studymind-production-d075ef25.up.railway.app/). It uses synthetic documents and a shared daily request limit; uploads are disabled and questions are sent to Gemini. Please don't enter private information.

## Features
- PDF upload with type and size validation
- Background processing through a Redis queue, with job recovery
- Vector search with PostgreSQL and pgvector
- Streaming answers with page citations
- Model fallback and request timeouts
- English/Hindi answer selection and optional OCR for image-only pages
- Document-grounded flashcards, multiple-choice practice, and excerpt-based past-paper analysis
- Quiz progress, basic weak-topic and revision suggestions, and citation review

## Stack
Python, FastAPI, PostgreSQL (pgvector), Redis, Gemini API, React, Streamlit, Docker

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

Chat offers English and Hindi answer options; English remains the API default. To attempt OCR on PDF pages without extractable text, set `OCR_ENABLED=true` in `.env` before starting the worker. The worker sends those individual pages to Gemini; `OCR_MODEL` optionally overrides the model. OCR can add latency and model charges and may misread handwriting. Pages that already contain extractable text do not use OCR.

For the React interface, start the API and worker as above, then run `npm install` and `npm run dev` in `frontend/` and open the displayed local URL. The Streamlit interface remains available. For existing databases, run `.venv/bin/python init_db.py` after configuring `.env` to apply the additive study and telemetry tables.

The Study tools tab can generate flashcards, a multiple-choice mock exam, or analyze retrieved excerpts of a selected past-paper PDF. Exams are graded against an answer key stored by the server. Progress is shared locally and marks topics below 70% as weak; the suggested one-day/seven-day review dates are a simple heuristic, not a personalized learning model. Generated study material, citations, OCR, and inferred answers require review.

Run `python evaluate.py` against the PDFs referenced in `evals.json` to save the latest retrieval report for the Evaluation tab. It uses live embedding calls. The report measures expected-page retrieval before filtering, not answer or citation correctness. The Stats tab provides per-model generation estimates when you enter USD prices per million tokens. Estimates omit embeddings, unreported usage, tiers, and other charges.

Run `python evaluate_answers.py` with the API running to save an answer report for the Evaluation tab. It makes live model calls and overwrites `answer_results.json` (use `--output` to select another path). It screens for false refusals, unsupported answers, expected answer terms, and the expected file/page citation. Case-specific review terms flag known risks, and citations to other pages are flagged for review, not assumed wrong. Term matching can miss correct paraphrases or accept incorrect answers; citing the expected page does not prove the citation supports the claim. Manually review answers and sources. Results include document-derived text and are ignored by Git.

Chat and answer evaluation request the actual retrieved excerpts via the optional `include_sources` field on `/ask`. New citations use `[filename, p. N, doc ID]` to distinguish documents with the same filename. Each citation is checked against the retrieved filename, page, and document ID. Older citations without an ID remain supported but are marked ambiguous if they match more than one retrieved document. The Evaluation tab lets a reviewer assess individual claims against excerpts and download their reviews. A retrieved-source match does not establish that the excerpt supports a claim. Reviews remain in the Streamlit session until downloaded; answer reports and downloaded reviews can contain document text and should be handled accordingly. Older reports without excerpts show provenance as unavailable.

### Existing databases

`init_db.py` applies the idempotent statements in `schema.sql` to create the required tables and add missing columns. Take normal database backups before upgrades.

## Demo deployment

The Docker image serves the React frontend and API together with one worker. [DEPLOYMENT.md](DEPLOYMENT.md) describes the isolated sample-only demo, its request cap, and a possible free-tier hosting setup. The normal application is for a trusted local environment: it has no user accounts or per-user isolation and must not be exposed publicly with private documents.

Local database URL: `postgresql://postgres:devpass@localhost:5432/studymind`  
Redis URL: `redis://localhost:6379/0`
