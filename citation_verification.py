"""Check citation provenance; support for individual claims needs human review."""
import re

CITATION_BLOCK = re.compile(r"\[([^\[\]]+)\]")
CITATION_ENTRY = re.compile(r"^\s*(.+?),\s*p\.\s*(\d+)(?:,\s*doc\s+(\d+))?\s*$", re.IGNORECASE)
REFUSAL = re.compile(r"\b(?:not found in your documents|couldn['’]t find)\b", re.I)


def citation_entries(block):
    """Parse one or more semicolon-separated citations, or a filename containing a semicolon."""
    pieces = block.split(";")
    matches = [CITATION_ENTRY.fullmatch(piece) for piece in pieces]
    if all(matches):
        return [match.groups() for match in matches]
    match = CITATION_ENTRY.fullmatch(block)
    return [match.groups()] if match else []


def parse_citations(answer):
    return [entry for block in CITATION_BLOCK.findall(answer) for entry in citation_entries(block)]


def strip_citations(answer):
    return CITATION_BLOCK.sub(lambda match: "" if citation_entries(match.group(1)) else match.group(0), answer)


def verify_citations(answer, sources):
    """Compare parsed citations with the exact excerpts supplied for this answer."""
    citations = []
    for filename, page, document_id in parse_citations(answer):
        filename, page = filename.strip(), int(page)
        cited_id = int(document_id) if document_id else None
        matches = [s for s in (sources or []) if s["filename"] == filename and s["page"] == page
                   and (cited_id is None or s["document_id"] == cited_id)]
        ids = {s["document_id"] for s in matches}
        status = "unavailable" if sources is None else (
            "not_retrieved" if not matches else "ambiguous" if len(ids) > 1 else "retrieved")
        citations.append({"filename": filename, "page": page, "status": status,
                          "cited_document_id": cited_id, "document_ids": sorted(ids)})
    if sources is None:
        status = "unavailable"
    elif "service is busy" in answer.lower():
        status = "incomplete"
    elif not citations:
        status = "not_applicable" if REFUSAL.search(answer) else "no_citations"
    elif any(c["status"] != "retrieved" for c in citations):
        status = "review"
    else:
        status = "retrieved"
    return {"status": status, "citations": citations}
