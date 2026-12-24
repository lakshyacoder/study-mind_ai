import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from pypdf import PdfWriter

from ocr import extract_scanned_page


class OCRTests(unittest.TestCase):
    def setUp(self):
        self.page = PdfWriter().add_blank_page(width=100, height=100)
        self.client = SimpleNamespace(models=SimpleNamespace(generate_content=Mock()))

    def test_transcription_preserves_text_and_uses_pdf(self):
        self.client.models.generate_content.return_value = SimpleNamespace(text="नमस्ते\nHello")
        self.assertEqual(extract_scanned_page(self.client, self.page, "ocr-model"), "नमस्ते\nHello")
        call = self.client.models.generate_content.call_args.kwargs
        self.assertEqual(call["model"], "ocr-model")
        self.assertEqual(call["contents"][1].inline_data.mime_type, "application/pdf")

    def test_blank_and_failed_responses_are_distinct(self):
        self.client.models.generate_content.return_value = SimpleNamespace(text="[NO READABLE TEXT]")
        self.assertEqual(extract_scanned_page(self.client, self.page, "ocr-model"), "")
        self.client.models.generate_content.return_value = SimpleNamespace(text="")
        with self.assertRaises(ValueError):
            extract_scanned_page(self.client, self.page, "ocr-model")


if __name__ == "__main__":
    unittest.main()
