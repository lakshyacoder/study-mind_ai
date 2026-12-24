import unittest

from citation_verification import verify_citations
from evaluate_answers import evaluate_case


class CitationProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.source = {"filename": "syllabus.pdf", "page": 2, "document_id": 3,
                       "chunk_id": 7, "content": "Module V: 9 contact hours. Self Study: 9 hours."}

    def test_retrieved_and_fabricated_citations(self):
        result = verify_citations("9 hours [syllabus.pdf, p. 2].", [self.source])
        self.assertEqual(result["status"], "retrieved")
        self.assertEqual(result["citations"][0]["document_ids"], [3])
        result = verify_citations("9 [syllabus.pdf, p. 2], 18 [other.pdf, p. 5]", [self.source])
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["citations"][1]["status"], "not_retrieved")

    def test_duplicate_names_are_ambiguous_but_multiple_chunks_are_not(self):
        same_document = {**self.source, "chunk_id": 8}
        other_document = {**self.source, "document_id": 4}
        answer = "9 [syllabus.pdf, p. 2]"
        self.assertEqual(verify_citations(answer, [self.source, same_document])["status"], "retrieved")
        self.assertEqual(verify_citations(answer, [self.source, other_document])["citations"][0]["status"], "ambiguous")

    def test_document_id_resolves_duplicates_and_rejects_wrong_id(self):
        sources = [self.source, {**self.source, "document_id": 4}]
        result = verify_citations("9 [syllabus.pdf, p. 2, doc 4]", sources)
        self.assertEqual(result["status"], "retrieved")
        self.assertEqual(result["citations"][0]["cited_document_id"], 4)
        self.assertEqual(result["citations"][0]["document_ids"], [4])
        for answer in ("9 [syllabus.pdf, p. 2, doc 5]", "9 [other.pdf, p. 2, doc 4]",
                       "9 [syllabus.pdf, p. 3, doc 4]"):
            self.assertEqual(verify_citations(answer, sources)["citations"][0]["status"], "not_retrieved")
        self.assertEqual(verify_citations("9 [syllabus.pdf, p. 2]", sources)["status"], "review")

    def test_evaluation_recognizes_document_id_citation(self):
        case = {"q": "hours?", "file": "syllabus", "page": 2, "expected_terms": [["9"]]}
        result = evaluate_case(case, "9 [syllabus.pdf, p. 2, doc 3]", sources=[self.source])
        self.assertTrue(result["expected_citation"])
        self.assertTrue(result["terms_match"])
        self.assertEqual(result["citations"][0]["document_id"], 3)

    def test_grouped_citations_checked_individually(self):
        sources = [self.source, {**self.source, "document_id": 4}]
        answer = "9 [syllabus.pdf, p. 2, doc 3; syllabus.pdf, p. 2, doc 4]"
        result = verify_citations(answer, sources)
        self.assertEqual(result["status"], "retrieved")
        self.assertEqual([c["cited_document_id"] for c in result["citations"]], [3, 4])
        wrong = verify_citations(answer.replace("doc 4", "doc 9"), sources)
        self.assertEqual(wrong["status"], "review")
        self.assertEqual(wrong["citations"][1]["status"], "not_retrieved")

    def test_semicolon_in_filename(self):
        source = {**self.source, "filename": "notes; final.pdf"}
        result = verify_citations("9 [notes; final.pdf, p. 2, doc 3]", [source])
        self.assertEqual(result["status"], "retrieved")

    def test_unavailable_no_citation_and_refusal_are_distinct(self):
        self.assertEqual(verify_citations("9 [syllabus.pdf, p. 2]", None)["status"], "unavailable")
        self.assertEqual(verify_citations("9", [self.source])["status"], "no_citations")
        self.assertEqual(verify_citations("Not found in your documents.", [])["status"], "not_applicable")
        self.assertEqual(verify_citations("The AI service is busy. Please try again shortly.", [self.source])["status"], "incomplete")

    def test_module_v_wrong_claim_needs_human_review_despite_matching_page(self):
        case = {"q": "Module V hours?", "file": "syllabus", "page": 2,
                "expected_terms": [["9"]], "review_terms": ["18"]}
        result = evaluate_case(case, "9 contact hours and 18 total [syllabus.pdf, p. 2].", sources=[self.source])
        self.assertEqual(result["citation_provenance"]["status"], "retrieved")
        self.assertEqual(result["review_terms_found"], ["18"])
        self.assertEqual(result["sources"][0]["content"], self.source["content"])


if __name__ == "__main__":
    unittest.main()
