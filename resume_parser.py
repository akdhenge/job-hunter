from pathlib import Path
import pdfplumber

UPLOAD_DIR = Path(__file__).parent / "uploads"
RESUME_PATH = UPLOAD_DIR / "resume.pdf"


def extract_text(pdf_path: Path = RESUME_PATH) -> str:
    """Extract all text from a PDF file."""
    text_parts = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    return "\n".join(text_parts).strip()
