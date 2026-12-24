import json
import time
from datetime import datetime, timezone
from pathlib import Path

from main import ai, db, types

answerable, unanswerable, hits = [], [], 0
results = []

for case in json.load(open("evals.json")):
    start = time.perf_counter()
    vector = str(ai.models.embed_content(
        model="gemini-embedding-2",
        contents=f"task: question answering | query: {case['q']}",
        config=types.EmbedContentConfig(output_dimensionality=768),
    ).embeddings[0].values)
    with db() as conn:
        rows = conn.execute(
            "SELECT d.filename, c.page_number, 1 - (c.embedding <=> %s::vector) "
            "FROM chunks c JOIN documents d ON d.id = c.document_id "
            "ORDER BY c.embedding <=> %s::vector LIMIT 5",
            (vector, vector),
        ).fetchall()
    ms = (time.perf_counter() - start) * 1000
    top = rows[0][2] if rows else None

    if case["file"]:
        hit = any(case["file"] in f and p == case["page"] for f, p, _ in rows)
        hits += hit
        if top is not None:
            answerable.append(top)
    else:
        hit = None
        if top is not None:
            unanswerable.append(top)
    results.append({"question": case["q"], "expected_file": case["file"],
                    "expected_page": case["page"], "hit": hit,
                    "top_similarity": top, "latency_ms": round(ms),
                    "sources": [{"file": f, "page": p, "similarity": score} for f, p, score in rows]})
    print(f"{top if top is not None else 'no results'}  hit={hit}  {ms:.0f}ms  {case['q']}")

total_answerable = sum(bool(case["expected_file"]) for case in results)
print(f"\nRight page in top 5: {hits}/{total_answerable}")
if answerable:
    print(f"Lowest answerable score:    {min(answerable):.2f}")
if unanswerable:
    print(f"Highest unanswerable score: {max(unanswerable):.2f}")
report = {"created_at": datetime.now(timezone.utc).isoformat(), "hits": hits,
          "answerable": total_answerable, "cases": results}
Path("retrieval_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print("Saved retrieval_results.json for the dashboard.")
