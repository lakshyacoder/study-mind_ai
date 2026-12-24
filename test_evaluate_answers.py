import unittest

from evaluate_answers import evaluate_case, has_term


class AnswerEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.case = {"q": "Prerequisite?", "file": "BTechCSE", "page": 1,
                     "expected_terms": [["data structures"]]}

    def test_expected_answer_and_source(self):
        result = evaluate_case(self.case, "Data Structures [BTechCSE.pdf, p. 1]")
        self.assertTrue(result["terms_match"])
        self.assertTrue(result["expected_citation"])

    def test_wrong_page_and_missing_answer_are_distinct(self):
        result = evaluate_case(self.case, "Algorithms [BTechCSE.pdf, p. 2]")
        self.assertFalse(result["terms_match"])
        self.assertFalse(result["expected_citation"])

    def test_refusal_and_error_are_not_scored_as_wrong_citations(self):
        refused = evaluate_case(self.case, "Not found in your documents.")
        failed = evaluate_case(self.case, "", "connection failed")
        self.assertTrue(refused["refused"])
        self.assertIsNone(refused["terms_match"])
        self.assertIsNone(refused["expected_citation"])
        self.assertIsNone(failed["refused"])

    def test_citation_text_does_not_match_answer_and_term_boundaries(self):
        case = {**self.case, "expected_terms": [["BTechCSE"]]}
        self.assertFalse(evaluate_case(case, "Unknown [BTechCSE.pdf, p. 1]")["terms_match"])
        self.assertFalse(has_term("C++ and 19", "C"))
        self.assertFalse(has_term("19", "9"))
        self.assertTrue(has_term("C, C++", "C"))

    def test_unsupported_answer(self):
        result = evaluate_case({"q": "Unknown?", "file": None, "page": None}, "Invented")
        self.assertFalse(result["refused"])
        self.assertIsNone(result["expected_citation"])

    def test_additional_citation_is_flagged_even_with_expected_citation(self):
        result = evaluate_case(self.case, "Data Structures [BTechCSE.pdf, p. 1] "
                              "and more [Other.pdf, p. 4].")
        self.assertTrue(result["expected_citation"])
        self.assertEqual(result["other_citations_to_review"], [{"file": "Other.pdf", "page": 4}])

    def test_known_extra_claim_is_flagged_for_review(self):
        case = {**self.case, "review_terms": ["18", "eighteen"]}
        result = evaluate_case(case, "Data Structures, total 18 [BTechCSE.pdf, p. 1].")
        self.assertEqual(result["review_terms_found"], ["18"])
        self.assertEqual(evaluate_case(case, "Data Structures [BTechCSE.pdf, p. 1]")["review_terms_found"], [])


if __name__ == "__main__":
    unittest.main()
