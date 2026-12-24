# StudyMind AI handoff

24 December 2026 · `lakshyacoder/study-mind_ai` · `main`

Read the current working tree and `git status -sb` before continuing. Keep `.env`, `.venv`, uploads, evaluation reports, and private PDFs out of Git. Update this file after significant changes.

## Current capabilities

- PDF upload, Redis worker, text extraction, embeddings, pgvector retrieval, streamed Gemini answers, document selection and source citations. Citation labels include the document ID, so duplicate filenames are distinguishable. Citation provenance only checks retrieved sources; it does not prove a claim is supported. Claim reviews can be downloaded from the evaluation dashboard.
- Optional OCR for pages without extractable text: set `OCR_ENABLED=true`, optionally configure `OCR_MODEL`, and restart the worker. It sends pages to Gemini and may incur charges. Image-only printed text, a handwriting-style English font and printed Hindi passed synthetic tests; a real handwritten document has not been evaluated. Pages with any extracted text do not use OCR.
- English/Hindi answer selection. One Hindi question produced a cited Hindi answer; broader bilingual quality testing remains.
- React and Streamlit frontends. Both support document selection, chat, flashcards, multiple-choice mock exams, limited past-paper analysis, and topic progress. The React interface also shows request metrics, cost inputs and answer evaluation/claim review. The Streamlit interface remains supported.
- Exam answer keys are held on the server until submission. A quiz can be submitted once; retries return the original result. Quiz progress is aggregated by topic. Topics below 70% are marked weak and assigned a next-day review; other topics get a seven-day review. This is a simple heuristic, not a validated learning model.
- Past-paper analysis covers only retrieved excerpts of selected PDFs. A synthetic three-question paper produced the correct displayed mark allocations; real past papers and whole-paper coverage remain unverified. All generated material needs human review.

## Local setup

Public sample demo: https://studymind-production-d075ef25.up.railway.app/ (Railway project `studymind-sample-demo`). On 24 December 2026, the user added a sealed Gemini API key and the deployed app was verified: `/configuration` reported demo mode and a 10-request daily limit; only the two synthetic PDFs were listed; uploads returned 403; private evaluation reports returned 404; and a sample question produced the correct retrieved-source citation. One daily request was used for this check. Railway's free/trial allowance can be exhausted by continuously running services, and Gemini billing is separate; the request cap is not a monetary cap. The normal private app must not be exposed publicly.

See `README.md` for normal local use. `python init_db.py` applies the additive schema, including `study_attempts` and `study_quizzes`. PostgreSQL must support pgvector. `npm install` and `npm run dev` in `frontend/` start React; the API and worker must also run. The existing Streamlit command remains `python -m streamlit run app.py`.

Two separate local container stacks were used for testing:

- `studymind_demo` on `127.0.0.1:8001`: full local mode with a separate database and two synthetic sample PDFs.
- `studymind_public_test` on `127.0.0.1:8002`: sample-only public-demo mode with a two-request test cap. The cap was intentionally exhausted and remains in effect until the next UTC day. Its data and quota survived a restart. The stacks have separate volumes and never use the normal local database.

The public demo mode requires a separate database named `studymind_demo` and a dedicated marked upload directory. It seeds two synthetic PDFs, blocks uploads and private evaluation reports, does not save chat questions or shared quiz progress, expires quiz data from Redis after 30 minutes, and enforces a persistent global daily generation-request cap. Visitors see a notice not to enter private information. A request cap is not a monetary cap; Gemini billing and initial indexing are separate. The normal application has no user authentication or per-user isolation and must not be publicly exposed with private documents. See `DEPLOYMENT.md` for limitations and candidate hosting setup.

## Checks and results

- Citation regression: Module V returned 9 contact hours with a retrieved citation. Duplicate-name documents are resolved by ID; legacy ambiguous citations are flagged. In the latest 20-case answer run, rescored after adding grouped citation parsing, 14/14 answerable cases cited an expected page and had unambiguous retrieved provenance; six cases were refusals. These checks do not prove semantic accuracy.
- Synthetic OCR: live OCR transcribed image-only English/Hindi text, and the OCR-enabled worker indexed a synthetic scanned page with its page number. Temporary tests were removed.
- Study tools: live flashcards, exam generation and synthetic paper analysis returned source labels. Server-side exam grading hid the answer key before submission, scored a synthetic attempt, and handled an idempotent retry. React and Streamlit exam flows passed; temporary attempts were removed.
- Local public-demo safety: sample-only files, disabled uploads, hidden evaluation reports, no shared progress, and a 429 after the configured request count were verified. The cap persisted across restarts. Startup rejected the existing non-demo database.
- React production build, container image build, 25 Python unit tests and `git diff --check` passed at handoff. The React browser test exercised streamed chat, flashcards, and a five-question exam.

## Next steps

1. Push the current verified changes if they are not yet committed. The citation/OCR/language milestone was pushed as `119b03e`; inspect the current status before committing later work.
2. Monitor the Railway sample-only demo's availability and usage. The user prefers a free tier and strict limits; its allowance may not last a full month because the worker polls continuously. Verify provider-side Gemini quotas and billing separately. See `DEPLOYMENT.md`.
3. Test actual handwritten notes, more Hindi/English cases, real past papers, prompt and citation accuracy across repeated runs, fresh installs, and responsive/accessible frontend behavior. Do not claim full production readiness from smoke tests.
4. Add real authentication and per-user data separation before offering public uploads or private study histories. Consider persistent review records, stronger evidence checks, robust quiz lifecycle, background-worker reliability and full-paper analysis.
