"""Seed a separate, sample-only database for the constrained public demo."""
from io import BytesIO
import os
from pathlib import Path

import psycopg
import redis
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

SAMPLES = {
    "StudyMind_Demo_Graph_Notes.pdf": [
        "StudyMind Demo: Graph Algorithms",
        "Kruskal and Prim find minimum spanning trees.",
        "Dijkstra finds shortest paths with nonnegative edge weights.",
        "Bellman-Ford supports negative edge weights.",
        "Breadth-first search finds shortest paths in unweighted graphs.",
        "Depth-first search explores one branch before backtracking.",
    ],
    "StudyMind_Demo_Sample_Paper.pdf": [
        "StudyMind Demo: Sample Graph Algorithms Paper",
        "Question 1: Explain breadth-first search. 5 marks.",
        "Question 2: Compare Kruskal and Prim algorithms. 10 marks.",
        "Question 3: When does Dijkstra algorithm apply? 5 marks.",
    ],
}


def require_demo_database(conn):
    if conn.execute("SELECT current_database()").fetchone()[0] != "studymind_demo":
        raise RuntimeError("Public demo requires a separate database named studymind_demo")


def validate_demo_database(conn):
    require_demo_database(conn)
    rows = conn.execute(
        "SELECT d.id, d.filename, m.filename FROM documents d "
        "LEFT JOIN demo_seed_manifest m ON m.document_id = d.id"
    ).fetchall()
    if any(filename not in SAMPLES or marker != filename for _, filename, marker in rows):
        raise RuntimeError("Public demo database contains documents outside the sample manifest")
    if len(rows) != len(SAMPLES) or {r[1] for r in rows} != set(SAMPLES):
        raise RuntimeError("Public demo sample documents are incomplete")


def sample_pdf(lines):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    stream = DecodedStreamObject()
    content = "BT /F1 14 Tf 72 720 Td " + " 0 -28 Td ".join(f"({line}) Tj" for line in lines) + " ET"
    stream.set_data(content.encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    result = BytesIO()
    writer.write(result)
    return result.getvalue()


def check_demo_upload_dir(upload_dir):
    sentinel = upload_dir / ".studymind-public-demo"
    if any(upload_dir.iterdir()) and not sentinel.is_file():
        raise RuntimeError("Refusing to use a nonempty upload directory without the public-demo marker")
    if sentinel.exists() and sentinel.read_text(encoding="utf-8") != "studymind-public-demo-v1\n":
        raise RuntimeError("Invalid public-demo upload directory marker")
    return sentinel


def main():
    upload_dir = Path(os.getenv("UPLOAD_DIR", "uploads"))
    upload_dir.mkdir(parents=True, exist_ok=True)
    sentinel = check_demo_upload_dir(upload_dir)
    queue = redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        require_demo_database(conn)
        conn.execute("CREATE TABLE IF NOT EXISTS demo_seed_manifest (document_id INTEGER PRIMARY KEY REFERENCES documents(id), filename TEXT UNIQUE NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS demo_usage (day DATE PRIMARY KEY, requests INTEGER NOT NULL CHECK (requests >= 0))")
        rows = conn.execute("SELECT d.id, d.filename, m.filename FROM documents d LEFT JOIN demo_seed_manifest m ON m.document_id = d.id").fetchall()
        if any(filename not in SAMPLES or marker != filename for _, filename, marker in rows):
            raise RuntimeError("Refusing to seed a database with non-demo documents")
        sentinel.write_text("studymind-public-demo-v1\n", encoding="utf-8")
        for filename, lines in SAMPLES.items():
            row = conn.execute("SELECT d.id, d.status FROM documents d JOIN demo_seed_manifest m ON m.document_id=d.id WHERE m.filename=%s", (filename,)).fetchone()
            if row is None:
                document_id = conn.execute("INSERT INTO documents (filename) VALUES (%s) RETURNING id", (filename,)).fetchone()[0]
                conn.execute("INSERT INTO demo_seed_manifest (document_id, filename) VALUES (%s, %s)", (document_id, filename))
            else:
                document_id = row[0]
            (upload_dir / f"{document_id}.pdf").write_bytes(sample_pdf(lines))
        validate_demo_database(conn)
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        rows = conn.execute("SELECT id, status FROM documents ORDER BY id").fetchall()
        queued = set(queue.lrange("jobs", 0, -1) + queue.lrange("processing", 0, -1))
        for document_id, status in rows:
            if status in ("queued", "processing") and str(document_id) not in queued:
                conn.execute("UPDATE documents SET status='queued' WHERE id=%s", (document_id,))
                queue.lpush("jobs", document_id)
    print("Public demo sample documents ready", flush=True)


if __name__ == "__main__":
    main()
