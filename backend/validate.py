"""Checks a file goes through before it becomes a resume (see docs/DESIGN.md section 7)."""
import io
import re
import zipfile

from docx import Document
from pypdf import PdfReader

from backend.config import settings

ALLOWED = {".pdf": "pdf", ".docx": "docx"}
MIN_TEXT = 200
HEADINGS = ["experience", "education", "skills", "projects", "employment", "work history", "summary",
            "certifications", "internship", "objective", "profile"]


class BadFile(Exception):
    """The file can't be read. Retrying won't help."""


def file_type(filename: str) -> str | None:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ALLOWED.get(ext)


def check_file(filename: str, data: bytes) -> str | None:
    """Checks 2 and 3: type, size, and that the bytes really are a PDF / DOCX. Returns the problem, or None."""
    kind = file_type(filename)
    if kind is None:
        return "only PDF or DOCX files are accepted"
    if not data:
        return "the file is empty"
    if len(data) > settings().max_file_mb * 1024 * 1024:
        return f"larger than {settings().max_file_mb} MB"
    if kind == "pdf" and not data.startswith(b"%PDF-"):
        return "not a real PDF (the file contents do not match the name)"
    if kind == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    return "not a real DOCX (the file contents do not match the name)"
        except zipfile.BadZipFile:
            return "not a real DOCX (the file contents do not match the name)"
    return None


def extract_text(kind: str, data: bytes) -> str:
    """Check 5: get the text out. Raises BadFile for corrupt or locked files."""
    try:
        if kind == "pdf":
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise BadFile("the PDF is password protected")
            text = "\n".join(page.extract_text() or "" for page in reader.pages[:20])
        else:
            doc = Document(io.BytesIO(data))
            parts = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
            text = "\n".join(parts)
    except BadFile:
        raise
    except Exception as e:  # pypdf and python-docx raise many kinds of errors for broken files
        raise BadFile(f"the file is corrupt or unreadable ({type(e).__name__})") from e
    return re.sub(r"[ \t]+", " ", text).strip()


def looks_like_resume(text: str) -> tuple[bool, str]:
    """Check 6: at least 2 resume headings, and an email, a phone number or a date range."""
    low = text.lower()
    headings = [h for h in HEADINGS if re.search(rf"(^|\n)\s*{h}\b", low)]
    has_contact = bool(re.search(r"[\w.+-]+@[\w-]+\.\w+", text) or re.search(r"\+?\d[\d\s-]{8,}\d", text))
    has_dates = bool(re.search(r"(19|20)\d\d\s*[-–to]+\s*((19|20)\d\d|present|current)", low)
                     or re.search(r"\b[a-z]{3,9}\.? (19|20)\d\d\s*[-–]", low))
    if len(headings) >= 2 and (has_contact or has_dates):
        return True, ""
    return False, "this does not look like a resume (no resume headings such as Experience, Education, Skills)"


def normalize(text: str) -> str:
    """For the 'same CV in another format' fingerprint: lower case, letters and digits only."""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
