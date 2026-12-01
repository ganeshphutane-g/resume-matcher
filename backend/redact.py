"""Take personal details out of the resume text before the AI sees it."""
import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{2,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{4,5}(?!\d)")
LINK = re.compile(r"(?:https?://|www\.)\S+|(?:linkedin|github)\.com/\S+", re.I)
# Whole lines with protected details (a "personal details" block).
PROTECTED_LINE = re.compile(
    r"^\s*(?:personal details|date of birth|dob|d\.o\.b|age|gender|sex|marital status|religion|caste|"
    r"nationality|citizenship|passport|father'?s name|mother'?s name|spouse|blood group|photo)\b.*$", re.I | re.M)
# Words inside sentences that reveal protected attributes.
PROTECTED_WORDS = re.compile(
    r"\b(?:male|female|married|unmarried|divorced|widowed|hindu|muslim|christian|sikh|jain|buddhist|jewish|"
    r"catholic|he|she|him|her|his|hers|himself|herself|mr|mrs|shri|smt)\b\.?|\b\d{1,2}\s*(?:years old|yrs old)\b",
    re.I)


def _guess_name(lines: list[str]) -> str | None:
    """Resumes almost always start with the person's name: 2-4 words, letters only."""
    for line in lines[:3]:
        line = line.strip()
        if 2 <= len(line.split()) <= 4 and re.fullmatch(r"[A-Za-z .'-]+", line):
            return line
    return None


def redact(text: str) -> tuple[str, dict]:
    lines = [l for l in text.splitlines()]
    name = _guess_name([l for l in lines if l.strip()])
    contact = {"name": name, "email": None, "phone": None, "links": []}
    if (m := EMAIL.search(text)):
        contact["email"] = m.group(0)
    if (m := PHONE.search(text)):
        contact["phone"] = m.group(0).strip()
    contact["links"] = LINK.findall(text)

    out = LINK.sub("[link]", text)
    out = EMAIL.sub("[email]", out)
    out = PHONE.sub("[phone]", out)
    out = PROTECTED_LINE.sub("", out)
    if name:
        for part in name.split():
            if len(part) > 1:
                out = re.sub(rf"\b{re.escape(part)}\b", "[name]", out, flags=re.I)
    out = PROTECTED_WORDS.sub("", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip(), contact
