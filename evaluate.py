import json
import time

from main import ai, db, types

answerable, unanswerable, hits = [], [], 0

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
    top = rows[0][2]

    if case["file"]:
        hit = any(case["file"] in f and p == case["page"] for f, p, _ in rows)
        hits += hit
        answerable.append(top)
    else:
        hit = None
        unanswerable.append(top)
    print(f"{top:.2f}  hit={hit}  {ms:.0f}ms  {case['q']}")

print(f"\nRight page in top 5: {hits}/{len(answerable)}")
print(f"Lowest answerable score:    {min(answerable):.2f}")
print(f"Highest unanswerable score: {max(unanswerable):.2f}")