CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE documents (
    id          SERIAL PRIMARY KEY,
    filename    TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'queued',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE chunks (
    id           SERIAL PRIMARY KEY,
    document_id  INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number  INTEGER NOT NULL,
    content      TEXT NOT NULL,
    embedding    VECTOR(768) NOT NULL
);

CREATE INDEX ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE TABLE IF NOT EXISTS requests (
    id             SERIAL PRIMARY KEY,
    request_id     UUID,
    question       TEXT NOT NULL,
    model          TEXT,
    status         TEXT NOT NULL,
    input_tokens   INTEGER,
    output_tokens  INTEGER,
    first_text_ms  INTEGER,
    total_ms       INTEGER NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Safe to run against a database created before request-level telemetry.
ALTER TABLE requests ADD COLUMN IF NOT EXISTS request_id UUID;
