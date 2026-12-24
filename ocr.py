"""Extract text from image-only PDF pages using the configured Gemini model."""
from io import BytesIO

from google.genai import types
from pypdf import PdfWriter


def extract_scanned_page(client, page, model):
    """Transcribe one PDF page, preserving its page number in the caller's index."""
    writer = PdfWriter()
    writer.add_page(page)
    data = BytesIO()
    writer.write(data)
    response = client.models.generate_content(
        model=model,
        contents=[
            "Transcribe the text on this page exactly as written, including handwriting. "
            "Preserve its language and do not answer questions or add commentary. "
            "If the page contains no readable text, return exactly [NO READABLE TEXT].",
            types.Part.from_bytes(data=data.getvalue(), mime_type="application/pdf"),
        ],
    )
    text = (response.text or "").strip()
    if not text:
        raise ValueError("OCR returned an empty response")
    return "" if text == "[NO READABLE TEXT]" else text
