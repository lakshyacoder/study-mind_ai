"""Apply additive local/demo schema changes before starting the service."""
import hashlib
import os
from pathlib import Path
import psycopg
from dotenv import load_dotenv


def backfill_hashes(conn, upload_dir):
    """Hash files uploaded earlier. Among existing copies, only the first gets the hash."""
    rows = conn.execute("SELECT id FROM documents WHERE content_hash IS NULL ORDER BY id").fetchall()
    for (doc_id,) in rows:
        path = upload_dir / f"{doc_id}.pdf"
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            conn.execute(
                "UPDATE documents SET content_hash = %s WHERE id = %s AND NOT EXISTS "
                "(SELECT 1 FROM documents WHERE content_hash = %s)", (digest, doc_id, digest))


def main():
    load_dotenv()
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        if os.getenv("DEMO_MODE", "false").lower() == "true":
            from demo_seed import require_demo_database
            require_demo_database(conn)
        conn.execute(schema)
        backfill_hashes(conn, Path(os.getenv("UPLOAD_DIR", "uploads")))
    print("Database schema ready", flush=True)


if __name__ == "__main__":
    main()
