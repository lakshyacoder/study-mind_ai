# StudyMind AI handoff

24 December 2026 · lakshyacoder/study-mind_ai · main · baseline 717e8b6

## Start here

Read this file, then run `git status -sb`, `git log -3 --oneline` and `git diff HEAD`. Inspect untracked source files too. Prefer the current working tree over this snapshot. Keep local edits intact. Update this handoff with changes, checks, open issues and the next step before switching assistants.

At inspection, the last commit added retrieval and refusal evaluation. Local work extends that baseline with a Streamlit interface and request telemetry. A clone of that commit alone will miss these features.

| Local file | Change |
| --- | --- |
| app.py (untracked) | Streamlit multi-PDF upload, manual refresh, document selection, streamed chat with session history and guarded Stats tab |
| main.py (modified) | GET /documents, GET /stats, request logging for attempts/no matches, and a shared ID for fallback attempts |
| schema.sql (modified) | New requests table with a safe additive migration for the request ID |
| requirements.txt (modified) | Pins Streamlit 1.69.0 |
| README.md (modified) | Documents running the Streamlit UI and the existing-database telemetry migration |

## Next session

The Evaluation tab reads the latest local `retrieval_results.json` produced by `evaluate.py`. Stats groups generation usage by model and accepts user-supplied input/output rates for an explicitly partial cost estimate. Report files are ignored by Git. The live retrieval evaluation returned 14/14 expected pages in the top five for answerable cases; unsupported cases still had high similarity and this is not an answer accuracy score. Streamlit AppTest displayed the report and successfully selected the syllabus and streamed a cited answer; page 1 was checked and contains the stated prerequisite. The same question with only the resume selected and an unsupported attendance question with the syllabus selected both produced refusals through the API. Stats recorded the requests and usage, and AppTest displayed an estimate using sample rates. Python compilation and `git diff --check` passed. A full answer evaluation, browser interaction and upload workflow remain to be verified.

1. Start the Streamlit UI below. Upload two non-sensitive text PDFs, refresh until both finish, restrict search to one PDF and verify a cited answer and an unsupported question. Check the Stats tab. Confirm that changing the selection changes the retrieved sources.
2. Verify a clean-environment install of `requirements.txt`; Streamlit 1.69.0 was added but not installed or exercised in a fresh environment during this session.
3. Run the retrieval and answer evaluation scripts against the currently indexed document set, then review their output and answer citations.
4. Review the diff, including app.py, backend, schema, dependency and documentation changes together before committing. Keep .env, .venv, uploads and eval_answers.txt out of Git.

## Local setup

Run from the repository root. Docker Compose runs PostgreSQL with pgvector and Redis. Python runs locally. An existing .venv can be reused. For a new checkout create it with `python3 -m venv .venv`. Supply DATABASE_URL, REDIS_URL and GEMINI_API_KEY privately in .env. Optional overrides are GEMINI_MODEL and MIN_SIMILARITY.

```sh
docker compose up -d
source .venv/bin/activate
python -m pip install -r requirements.txt
# Only for an empty database
docker compose exec -T db psql -U postgres -d studymind < schema.sql
```

Use three separate terminals from the repository root.

| Process | Command |
| --- | --- |
| API | `.venv/bin/python -m uvicorn main:app --reload` |
| One worker | `.venv/bin/python worker.py` |
| UI | `.venv/bin/python -m streamlit run app.py` |

The UI calls http://127.0.0.1:8000. Keep this local while uploads and question logs are shared across users. Stats exposes recent question text. Gemini receives text for embedding and generation.

## How it works

- POST /documents validates PDF headers and a 20 MiB per-file limit. It saves uploads by document ID, creates documents rows, queues Redis jobs and returns HTTP 202. GET /documents/{doc_id} reports status.
- worker.py moves jobs to processing. Startup requeues interrupted work assuming a single worker. pypdf extracts each page separately, preserving one-based citations. Chunks are 800 characters with 100 overlap. Gemini embedding calls retry up to five attempts. Chunks and done status are saved atomically. Fully scanned files without text fail.
- POST /ask takes question and optional document_ids. Empty UI selection sends null for all documents. Both ingestion and retrieval use gemini-embedding-2 with 768 dimensions and distinct text/query prefixes. PostgreSQL uses an HNSW cosine index. The API retrieves five chunks and applies a default 0.3 similarity cutoff.
- Answers stream as server-sent events with a text field. The prompt requests [filename, p. N] citations and the refusal “Not found in your documents.” Model fallback is attempted only before text has streamed. History is displayed locally. Only the current question is sent.
- GET /stats aggregates logged rows, errors, median first-text latency, token totals and the latest 20 rows. Token totals do not measure monetary cost. An ok generation can still be a refusal.

## Evaluation and verification

Roadmap work underway: opt-in scanned/handwritten page transcription has been added to the worker behind `OCR_ENABLED=true`, using `OCR_MODEL` (default `gemini-3.5-flash-lite`). Text-extractable pages continue to use pypdf; blank pages and OCR failures are handled separately. Two unit tests pass, and a synthetic image-only PDF page was transcribed correctly through the live model. OCR sends page content to Gemini and may incur charges; real handwriting and the full worker upload path remain unverified.

Chat now accepts an `English` or `Hindi` answer-language choice, defaulting to English for existing clients. A live Hindi question about the syllabus prerequisite produced a Hindi answer with a valid document-ID citation. This is a limited smoke test, not comprehensive bilingual quality evaluation; exact source labels and the existing refusal remain unchanged.

Duplicate-filename citation fix: source labels now include a document ID (`[filename, p. N, doc ID]`), and the provenance checker requires an exact filename, page, and ID match when an ID is provided. Legacy citations without IDs remain readable and are marked ambiguous when they match more than one document. A live duplicate-resume test retrieved both IDs and cited one unambiguously; Module V also returned the correct cited answer. The model sometimes groups citations inside one bracket with semicolons, which the parser now handles and checks individually. A full 20-case run had 14 expected citation matches; the grouped-citation parser fix was then applied to its recorded answers, producing 14 unambiguous provenance matches, zero needing review, and six refusals. Seventeen combined OCR and citation/evaluation unit tests pass.

Citation verification: `/ask` accepts opt-in `include_sources` and sends the exact filtered retrieval excerpts as an SSE event with an empty `text` field. Normal requests retain the original event shape, verified with a live request. Chat and answer evaluation retain those sources and check whether each parsed filename/page citation corresponds to them, marking duplicate filename/page matches across document IDs ambiguous. The Evaluation tab offers human claim review against excerpts with downloadable session reviews; reviews are not saved until downloaded. Provenance does not establish semantic claim support, and unrecognized or uncited claims still need review. The live Module V regression returned 9 contact hours with a retrieved page-2 citation, and a dashboard test recorded an example 18-hour claim as unsupported. Eleven unit tests and a chat AppTest passed.

The full live 20-case run with provenance produced zero service errors, false refusals or unsupported answers; 14/14 term and expected-page matches; 10 provenance matches and four needing review because two indexed resume documents share a filename and page. The other six were refusals, for which a citation was not expected. No provenance data was unavailable. The dashboard AppTest displayed these counts and retained a human review. The report contains document excerpts in ignored `answer_results.json` and must be handled as private data.

The syllabus lists nine contact hours for Module V, separately lists nine self-study/concurrent-assessment hours, and gives a 45-hour course total. It does not establish that the separate nine hours belong to Module V; the generated 18-hour module total was an unsupported attribution. The prompt requests concise answers, distinguishes adjacent rows and course totals, permits arithmetic on explicitly related figures, and asks for an exact supporting citation per claim. The Module V case flags mentions of 18 or self-study/concurrent assessment for manual review; other-than-expected citations are also flagged for review, not automatically treated as incorrect. After an initial rerun falsely refused the pre-final marks question, a subsequent run incorrectly described Module V's contact hours as self-study. The final run with the adjacent-row clarification correctly answered "Module V has 9 contact hours" with the expected citation. Across its 20 cases: zero errors, false refusals or unsupported answers; 14/14 reference term and expected citation matches; zero other-citation or review-term flags; median first text 1.733 s. These are screening checks and do not establish citation entailment or guarantee future behavior. The term checker missed the correct phrase "50 out of 100" in an earlier run; that alternative is now included. Seven unit tests passed and AppTest rendered the final report.

Current investigation: for the prior false refusal about the algorithms prerequisite, live retrieval returned the relevant syllabus chunk in second position with both the course name and `Prerequisites Data Structures`. The cause is therefore consistent with a generation/paraphrase failure, not a missing retrieved chunk. The answer prompt now explicitly permits straightforward paraphrases and supported implications while retaining the grounded refusal instruction. One full live run after the change answered that case correctly, but further runs are needed to measure reliability.

Answer evaluation now records structured per-case answers, errors, refusal outcomes, reference-term matches and expected file/page citation matches in ignored `answer_results.json`, displayed in the Evaluation tab. These deterministic checks are review aids, not semantic correctness or citation-entailment guarantees; refusals and errors are excluded from term/citation denominators. The evaluator no longer overwrites `eval_answers.txt`.

Latest post-change run: 20 cases, zero errors, zero false refusals, zero unsupported answers, 14/14 term checks and 14/14 expected-source checks, median first text 1.902 s. AppTest rendered the report without errors. Manual inspection found that the Module V answer added an 18-hour total even though the cited page does not clearly assign the separate self-study hours to that module. This illustrates that matching expected terms and citation locations does not establish claim-level accuracy or support. Five focused evaluator unit tests, source compilation and `git diff --check` passed.

Latest answer evaluation: all 20 cases completed with zero service errors, no unsupported questions answered, one answerable question incorrectly refused ("Which class should I take first to be ready for the algorithms paper?"), and a 2.5 s median time to first text. The cited syllabus page states the prerequisite is Data Structures. These refusal counts use the script's text heuristic and do not establish full answer accuracy. The log was written to a temporary directory instead of overwriting the existing local `eval_answers.txt`.

Upload verification: a synthetic text PDF was uploaded through the API, processed by the worker to `done`, and answered correctly with a page citation when selected. The synthetic document, its chunks, and its upload file were removed afterwards. This did not test the Streamlit file uploader itself.

evals.json has 20 questions, 14 answerable and six near misses. Restore the matching resume and BTechCSE syllabus PDFs locally before evaluating a fresh database. The scripts use live Gemini calls.

- `.venv/bin/python evaluate.py` checks whether the expected file substring and page appear in the top five before filtering. It requires indexed chunks.
- `.venv/bin/python evaluate_answers.py` calls the running API, writes answer_results.json and reports refusal mistakes, term matches, expected citation matches, errors and median time to first text. Review answer accuracy and citations separately.

At handoff, Python source parsing and `git diff --check` passed, and the local virtual environment reports Streamlit 1.69.0. PostgreSQL and Redis were running; the live `requests` table was migrated to add `request_id UUID`. The running API returned the three indexed documents and a successful Stats response (two logical questions, zero failed attempts, 4.228 s median first text). The request telemetry fix assigns a UUID per `/ask` call, so Stats counts distinct logical questions while separately labelling failed model attempts. The Streamlit UI handles unavailable document and stats endpoints without an uncaught request error. UI behavior, fresh dependency installation, selection-specific retrieval and model evaluation scores remain unverified.

## Remaining product goals

Build one complete study assistant. Extend the working PDF chat with a retrieval quality dashboard and model-specific cost estimates, handwritten/scanned page OCR, tested Hindi and English responses, flashcards, mock exams, past-paper analysis, weak-topic detection and revision scheduling. React and deployment are planned later. Preserve the Streamlit UI until its replacement works. Report only demonstrated features and measured results on the resume.
