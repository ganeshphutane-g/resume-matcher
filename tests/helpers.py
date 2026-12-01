import io
import random

from docx import Document
from fpdf import FPDF

from backend.make_samples import make_resume


def resume(name="Arjun Mehta", gender="Male", arche="backend_python", years=6.0, city="Bengaluru", seed=1,
           personal=True):
    return make_resume(random.Random(seed), name, gender, arche, years, city, with_personal=personal)


def docx_bytes(text: str) -> bytes:
    d = Document()
    for line in text.splitlines():
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def pdf_bytes(text: str) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for line in text.splitlines():
        pdf.multi_cell(0, 5, line.encode("latin-1", "replace").decode("latin-1") or " ", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


RECIPE = """Grandma's Lemon Cake
Ingredients: 2 cups flour, 1 cup sugar, 3 eggs, zest of 2 lemons, 1 cup butter and baking powder.
Method: preheat the oven to 180C. Cream the butter and sugar, add the eggs one at a time and fold in the flour.
Bake for 45 minutes until golden. Let it cool, then pour the lemon glaze over the top and serve with tea.
Serves eight people and keeps for three days in an airtight tin."""

JD = """Senior Backend Engineer, Bengaluru.
We need 5+ years of experience. Must have: Python, PostgreSQL, Kafka.
Nice to have: Kubernetes, AWS."""
