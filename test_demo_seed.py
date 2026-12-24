import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from pypdf import PdfReader
from demo_seed import SAMPLES, check_demo_upload_dir, require_demo_database, sample_pdf, validate_demo_database


class DemoSeedTests(unittest.TestCase):
    def test_sample_pdf_has_only_synthetic_text(self):
        page = PdfReader(BytesIO(sample_pdf(SAMPLES["StudyMind_Demo_Graph_Notes.pdf"]))).pages[0]
        self.assertIn("Kruskal and Prim", page.extract_text())

    def test_wrong_database_fails_closed(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ("studymind",)
        with self.assertRaises(RuntimeError):
            require_demo_database(conn)

    def test_unknown_documents_fail_closed(self):
        conn = Mock()
        conn.execute.side_effect = [Mock(fetchone=Mock(return_value=("studymind_demo",))),
                                    Mock(fetchall=Mock(return_value=[(3, "private.pdf", None)]))]
        with self.assertRaises(RuntimeError):
            validate_demo_database(conn)

    def test_nonempty_unmarked_upload_directory_is_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "1.pdf").write_bytes(b"private")
            with self.assertRaises(RuntimeError):
                check_demo_upload_dir(path)


if __name__ == "__main__":
    unittest.main()
