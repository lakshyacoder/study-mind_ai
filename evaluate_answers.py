"""Run answer checks. Term and citation matches are screening aids, not judges."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import statistics
import time
import urllib.request

from citation_verification import REFUSAL, parse_citations, strip_citations, verify_citations


def has_term(text, term):
    # Avoid counting a digit within a larger number or C within C++.
    return bool(re.search(r"(?<![\w+])" + re.escape(term) + r"(?![\w+])", text, re.I))


def evaluate_case(case, answer, error=None, sources=None):
    citations = [{"file": name.strip(), "page": int(page), **({"document_id": int(doc_id)} if doc_id else {})}
                 for name, page, doc_id in parse_citations(answer)]
    refused = bool(REFUSAL.search(answer))
    answerable = case.get("file") is not None
    expected = case.get("expected_terms")
    # Citation text itself must not satisfy an answer expectation.
    content = strip_citations(answer)
    terms_match = (all(any(has_term(content, term) for term in group) for group in expected)
                   if expected and not refused and not error else None)
    expected_citation = (any(case["file"].casefold() in c["file"].casefold()
                             and case["page"] == c["page"] for c in citations)
                         if answerable and not error and not refused else None)
    other_citations = ([c for c in citations if case["file"].casefold() not in c["file"].casefold()
                        or case["page"] != c["page"]] if answerable else citations)
    review_terms = ([term for term in case.get("review_terms", []) if has_term(content, term)]
                    if not error and not refused else [])
    return {"question": case["q"], "answer": answer, "error": error,
            "answerable": answerable, "refused": refused if not error else None,
            "terms_match": terms_match, "expected_citation": expected_citation,
            "citations": citations, "other_citations_to_review": other_citations,
            "sources": sources, "citation_provenance": verify_citations(answer, sources),
            "review_terms_found": review_terms, "expected_file": case.get("file"),
            "expected_page": case.get("page")}


def run(cases_path, output_path, url, delay):
    cases = json.loads(Path(cases_path).read_text(encoding="utf-8"))
    results, latencies = [], []
    for index, case in enumerate(cases):
        request = urllib.request.Request(url, data=json.dumps({"question": case["q"], "include_sources": True}).encode(),
                                         headers={"Content-Type": "application/json"})
        answer, first, error, sources, start = "", None, None, None, time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                for line in response:
                    if line.startswith(b"data: "):
                        event = json.loads(line[6:])
                        text = event["text"]
                        if "sources" in event:
                            sources = event["sources"]
                        if text and first is None:
                            first = time.perf_counter() - start
                        answer += text
            if not answer or "service is busy" in answer.lower():
                error = "Empty response or AI service failure"
        except Exception as exc:
            error = str(exc)
        result = evaluate_case(case, answer, error, sources)
        result["first_text_ms"] = round(first * 1000) if first is not None else None
        if first is not None and not error:
            latencies.append(first * 1000)
        results.append(result)
        print(f"{index + 1}/{len(cases)}", flush=True)
        if delay and index + 1 < len(cases):
            time.sleep(delay)
    summary = {
        "cases": len(results), "errors": sum(bool(r["error"]) for r in results),
        "false_refusals": sum(r["answerable"] and r["refused"] is True for r in results),
        "false_answers": sum(not r["answerable"] and r["refused"] is False for r in results),
        "term_matches": sum(r["terms_match"] is True for r in results),
        "term_checks": sum(r["terms_match"] is not None for r in results),
        "expected_citations": sum(r["expected_citation"] is True for r in results),
        "citation_checks": sum(r["expected_citation"] is not None for r in results),
        "cases_with_other_citations": sum(bool(r["other_citations_to_review"]) for r in results),
        "cases_with_review_terms": sum(bool(r["review_terms_found"]) for r in results),
        "provenance_retrieved": sum(r["citation_provenance"]["status"] == "retrieved" for r in results),
        "provenance_review": sum(r["citation_provenance"]["status"] in ("review", "no_citations", "incomplete") for r in results),
        "provenance_unavailable": sum(r["citation_provenance"]["status"] == "unavailable" for r in results),
        "median_first_text_ms": round(statistics.median(latencies)) if latencies else None,
    }
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "summary": summary, "cases": results}
    Path(output_path).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Saved {output_path}; manually review answers and citation support.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", default="evals.json")
    parser.add_argument("--output", default="answer_results.json")
    parser.add_argument("--url", default="http://127.0.0.1:8000/ask")
    parser.add_argument("--delay", type=float, default=5)
    args = parser.parse_args()
    if args.delay < 0:
        parser.error("--delay must be nonnegative")
    run(args.cases, args.output, args.url, args.delay)
