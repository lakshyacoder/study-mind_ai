import json
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

from study_tools import StudyRequest, generate_study_set, progress_item, score_responses


class StudyToolsTests(unittest.TestCase):
    def setUp(self):
        self.source = {"filename": "notes.pdf", "page": 2, "document_id": 3,
                       "chunk_id": 4, "content": "The answer is blue.", "similarity": 0.8}
        self.item = {"question": "What color?", "answer": "Blue", "explanation": "It is blue.",
                     "options": ["Blue", "Red", "Green", "Gold"], "citations": ["[notes.pdf, p. 2, doc 3]"]}
        self.client = SimpleNamespace(models=SimpleNamespace(generate_content=Mock()))

    def test_mock_exam_validates_answers_and_provenance(self):
        self.client.models.generate_content.return_value = SimpleNamespace(text=json.dumps({"items": [self.item]}))
        req = StudyRequest(mode="mock_exam", topic="colors")
        result = generate_study_set(self.client, ["model"], req, [self.source])
        self.assertEqual(result["items"][0]["citation_provenance"]["status"], "retrieved")
        self.assertEqual(result["items"][0]["answer"], "Blue")

    def test_invalid_options_fall_back(self):
        bad = {**self.item, "answer": "Not an option"}
        self.client.models.generate_content.side_effect = [
            SimpleNamespace(text=json.dumps({"items": [bad]})),
            SimpleNamespace(text=json.dumps({"items": [self.item]}))]
        result = generate_study_set(self.client, ["first", "second"], StudyRequest(mode="mock_exam", topic="colors"), [self.source])
        self.assertEqual(result["model"], "second")

    def test_unbracketed_source_label_is_normalized_only_if_retrieved(self):
        item = {**self.item, "citations": ["notes.pdf, p. 2, doc 3", "made-up.pdf, p. 1, doc 9"]}
        self.client.models.generate_content.return_value = SimpleNamespace(text=json.dumps({"items": [item]}))
        result = generate_study_set(self.client, ["model"], StudyRequest(mode="flashcards", topic="colors"), [self.source])
        self.assertEqual(result["items"][0]["citations"], ["[notes.pdf, p. 2, doc 3]", "made-up.pdf, p. 1, doc 9"])
        self.assertEqual(result["items"][0]["citation_provenance"]["status"], "review")

    def test_attempt_scoring_and_revision_dates(self):
        items = [{"answer": "Blue", "options": ["Blue", "Red"]},
                 {"answer": "Gold", "options": ["Gold", "Red"]}]
        self.assertEqual(score_responses(["Blue", "Red"], items), 1)
        with self.assertRaises(ValueError):
            score_responses(["made up", "Red"], items)
        with self.assertRaises(ValueError):
            score_responses(["Blue"], items)
        last = datetime(2026, 1, 1, tzinfo=timezone.utc)
        weak = progress_item("colors", 1, 2, last)
        self.assertTrue(weak["weak"])
        self.assertTrue(weak["review_due"].startswith("2026-01-02"))
        strong = progress_item("colors", 4, 5, last)
        self.assertFalse(strong["weak"])
        self.assertTrue(strong["review_due"].startswith("2026-01-08"))


if __name__ == "__main__":
    unittest.main()
