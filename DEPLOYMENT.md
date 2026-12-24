# StudyMind sample demo

The Docker image runs the React frontend, API, and one Redis worker in one container. It uses PostgreSQL with pgvector and Redis as separate services. This is a single-instance design; do not scale the app or add another worker without redesigning job recovery and upload storage.

## Run the sample-only demo locally

Set `GEMINI_API_KEY` and a URL-safe `DEMO_DB_PASSWORD` in your shell or the ignored `.env` file. Then run:

```sh
docker compose -p studymind_public -f docker-compose.public-demo.yml up -d --build
```

Open `http://127.0.0.1:8002`. This stack uses its own PostgreSQL and upload volumes, not the normal local database. It creates two synthetic graph-algorithm PDFs and indexes them on first startup. Startup can take time while the worker contacts Gemini. Stop services with `docker compose -p studymind_public -f docker-compose.public-demo.yml stop`; the volumes remain intact.

`DEMO_MODE=true` requires a separate database named `studymind_demo` and refuses an unmarked nonempty upload directory or a database containing documents outside its sample manifest. It disables public uploads and private evaluation reports, avoids saving chat questions and shared quiz progress, and keeps demo quizzes in Redis for 30 minutes. The UI warns visitors not to enter private information. The daily generation-request limit is global, stored in PostgreSQL, and defaults to 25 UTC-day requests; configure it with `DEMO_REQUEST_LIMIT`. When the database is unavailable the limiter fails closed.

The cap is a count of requests, **not a dollar limit**: a request may use multiple provider calls, and initial sample indexing also calls Gemini. Configure provider-side quotas and billing alerts separately. The anonymous demo can still be abused to exhaust its daily allowance. It is not a substitute for user authentication, per-user isolation, access controls, backups, or a production security review.

## Candidate free-tier hosting

[Railway's free plan](https://docs.railway.com/pricing/free-plan) is a candidate for a small sample demo: it currently permits up to three services and includes limited monthly usage. Usage can stop when its allowance is exhausted. The continuously polling worker may prevent the app from sleeping, so availability within the free allowance is not guaranteed. Gemini usage is separate from Railway's hosting allowance.

The intended setup is:

1. Create a new Railway project and a **new isolated** PostgreSQL service using a pgvector-compatible image, with a database named `studymind_demo` and persistent storage. Create a separate Redis service. Keep both on private networking.
2. Deploy this repository's Dockerfile as one app service. Configure `DATABASE_URL` and `REDIS_URL` using the services' private connection information. Set `GEMINI_API_KEY` as a secret, `GEMINI_MODEL` to an available model, `DEMO_MODE=true`, `DEMO_REQUEST_LIMIT=25` or lower, and `OCR_ENABLED=false`. Never use your existing local database or upload directory.
3. Keep a single app replica. The sample upload files may be ephemeral because startup recreates them; the database must persist. Generate a public domain for the app only after startup logs show the sample documents are ready and the safety checks below pass.
4. Verify that uploads return 403, private evaluation reports return 404, `/configuration` reports demo mode, `/documents` contains only the sample files, and the request limit returns 429 after the configured count. Check that a restart does not reset the daily count. Set Railway and Gemini usage alerts/limits where available.

The free plan's storage, networking, sleeping, and quota conditions can change. Check Railway's current documentation and account settings before deployment. This repository does not contain hosting credentials or automatically publish a public URL.
