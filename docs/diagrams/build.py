"""Builds the design diagrams as plain SVG files.  Run: python docs/diagrams/build.py

Rules these diagrams follow: every box sits on a grid, arrows are straight
(horizontal or vertical), no arrow crosses another or a box, steps are
numbered in reading order, and colour means one thing only: who does the step.
"""
import html, os, textwrap

OUT = os.path.dirname(os.path.abspath(__file__))
FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
INK, LINE = "#111827", "#374151"
WHO = {  # fill, stroke, label
    "person":  ("#E8F0FE", "#2F5FC4", "PERSON"),
    "front":   ("#FFF1DF", "#C26A10", "REACT APP"),
    "app":     ("#F3F4F6", "#4B5563", "BACKEND (CODE)"),
    "worker":  ("#FDECEC", "#B42318", "BACKGROUND WORKER"),
    "ai":      ("#F1EAFE", "#6D3FC8", "AI (GEMINI)"),
    "data":    ("#E5F5EA", "#23794A", "DATABASE & FILES"),
}
W = 1160


def esc(s):
    return html.escape(str(s), quote=False)


class Svg:
    def __init__(self, title):
        self.p, self.h = [], 0
        self.text(24, 30, title, size=17, weight=700)

    def rect(self, x, y, w, h, fill, stroke, rx=10, sw=1.5):
        self.p.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
        self.h = max(self.h, y + h)

    def text(self, x, y, s, size=13, weight=400, fill=INK, anchor="start", italic=False):
        st = ' font-style="italic"' if italic else ""
        self.p.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{st}>{esc(s)}</text>')
        self.h = max(self.h, y)

    def lines(self, x, y, s, width, size=12, lh=15, **kw):
        n = 0
        for para in str(s).split("\n"):
            for ln in textwrap.wrap(para, width) or [""]:
                self.text(x, y + n * lh, ln, size=size, **kw)
                n += 1
        return n

    def arrow(self, pts, label=None, lx=0, ly=-7):
        d = " ".join(f"{x},{y}" for x, y in pts)
        self.p.append(f'<polyline points="{d}" fill="none" stroke="{LINE}" stroke-width="2" marker-end="url(#ah)"/>')
        if label:
            (x1, y1), (x2, y2) = pts[-2], pts[-1]
            self.text((x1 + x2) / 2 + lx, (y1 + y2) / 2 + ly, label, size=11.5, fill="#4B5563", anchor="middle", weight=600)

    def line(self, pts):
        d = " ".join(f"{x},{y}" for x, y in pts)
        self.p.append(f'<polyline points="{d}" fill="none" stroke="{LINE}" stroke-width="2"/>')

    def legend(self, kinds, y=58):
        x = 24
        for k in kinds:
            f, s, lab = WHO[k]
            self.rect(x, y - 13, 18, 18, f, s, rx=4)
            self.text(x + 25, y + 1, lab.title().replace("Ai (Gemini)", "AI (Gemini)").replace("React App", "React app"), size=12, fill="#374151")
            x += 40 + len(lab) * 7.4

    def box(self, x, y, w, h, who, title, sub="", wrap=30):
        f, s, _ = WHO[who]
        self.rect(x, y, w, h, f, s)
        self.text(x + 14, y + 26, title, size=14, weight=700)
        self.lines(x + 14, y + 46, sub, wrap, fill="#374151")

    def save(self, name):
        h = int(self.h + 26)
        body = "\n".join(self.p)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" font-family="{FONT}" role="img">\n'
               f'<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
               f'<path d="M0,0 L10,5 L0,10 z" fill="{LINE}"/></marker></defs>\n'
               f'<rect width="{W}" height="{h}" fill="#FFFFFF"/>\n{body}\n</svg>\n')
        open(os.path.join(OUT, name + ".svg"), "w").write(svg)


def flow(name, title, phases):
    """phases: [(label, connect, [(who, title, sub, note)])].  Steps are numbered across phases."""
    s = Svg(title)
    kinds = [k for k in WHO if any(st[0] == k for _, _, steps in phases for st in steps)]
    s.legend(kinds)
    M, RW, CW, GAP = 24, 122, 214, 34
    x0, y, n = M + RW + GAP, 86, 0
    prev_rail = None
    for label, connect, steps in phases:
        def lines_of(st):
            t = len(textwrap.wrap(st[1], 23))
            b = sum(len(textwrap.wrap(p, 30)) or 1 for p in st[2].split("\n")) if st[2] else 0
            nt = len(textwrap.wrap(st[3], 31)) if len(st) > 3 and st[3] else 0
            return t, b, nt
        hs = []
        for st in steps:
            t, b, nt = lines_of(st)
            hs.append(46 + t * 18 + (6 + b * 15 if b else 0) + (10 + nt * 14 if nt else 0) + 12)
        h = max(hs)
        s.rect(M, y, RW, h, "#1F2937", "#1F2937")
        ll = textwrap.wrap(label, 13)
        for i, ln in enumerate(ll):
            s.text(M + RW / 2, y + h / 2 + 5 + (i - (len(ll) - 1) / 2) * 17, ln, size=13.5, weight=700, fill="#FFFFFF", anchor="middle")
        if prev_rail is not None:
            s.arrow([(M + RW / 2, prev_rail), (M + RW / 2, y - 3)])
        prev_rail = y + h
        cy = y + h / 2
        if connect:
            s.arrow([(M + RW, cy), (x0 - 3, cy)])
        for i, st in enumerate(steps):
            who, ttl, sub = st[0], st[1], st[2]
            note = st[3] if len(st) > 3 else ""
            f, sk, lab = WHO[who]
            x = x0 + i * (CW + GAP)
            s.rect(x, y, CW, h, f, sk)
            n += 1
            s.p.append(f'<circle cx="{x + 22}" cy="{y + 22}" r="12.5" fill="{sk}"/>')
            s.text(x + 22, y + 26.5, n, size=12.5, weight=700, fill="#FFFFFF", anchor="middle")
            s.text(x + 42, y + 26, lab, size=10.5, weight=700, fill=sk)
            ty = y + 54
            t = s.lines(x + 14, ty, ttl, 23, size=14, lh=18, weight=700)
            ty += t * 18 + 4
            if sub:
                b = s.lines(x + 14, ty, sub, 30, fill="#374151")
                ty += b * 15
            if note:
                s.lines(x + 14, ty + 8, note, 31, size=11.5, lh=14, fill="#B45309", weight=600)
            if connect and i < len(steps) - 1:
                s.arrow([(x + CW, cy), (x + CW + GAP - 3, cy)])
        y += h + 40
    s.h = y - 40
    s.save(name)


# ---------------------------------------------------------------- 01 architecture
s = Svg("1. Architecture: the parts and who talks to whom")
s.legend(["person", "front", "app", "worker", "ai", "data"])
s.box(24, 110, 170, 80, "person", "Recruiter", "Logs in with the org's key")
s.box(24, 300, 170, 80, "person", "Hiring manager", "Opens a share link")
s.box(254, 150, 190, 190, "front", "React app", "Web pages in the browser:\nLibrary, Roles, Results, Shared view", 24)
s.arrow([(194, 150), (251, 150)])
s.arrow([(194, 340), (251, 340)])
s.rect(514, 96, 300, 330, "#FFFFFF", "#4B5563", sw=2)
s.text(530, 120, "Backend (Python, FastAPI)", size=14, weight=700)
s.text(530, 138, "one program, started with one command", size=12, fill="#4B5563")
s.box(532, 154, 264, 104, "app", "API", "Answers the React app.\nSaves uploads, runs filters and semantic search.", 36)
s.box(532, 300, 264, 108, "worker", "Background worker", "Takes the next waiting job: read a resume, or score a candidate.", 36)
s.arrow([(444, 206), (529, 206)], "HTTP")
s.arrow([(664, 258), (664, 297)], "jobs (status = queued)", lx=-72, ly=6)
s.box(884, 100, 250, 92, "data", "PostgreSQL + pgvector", "All records, the job status, and the resume vectors. org_id on every row.", 34)
s.box(884, 222, 250, 82, "data", "uploads/ folder", "Original files, encrypted. One folder per org.", 34)
s.box(884, 334, 250, 92, "ai", "Gemini API", "Flash-Lite (reads text, returns JSON) + embedding model (text to numbers).", 34)
s.line([(814, 262), (850, 262)])
s.line([(850, 146), (850, 380)])
for y in (146, 263, 380):
    s.arrow([(850, y), (881, y)])
s.save("01-architecture")

# ---------------------------------------------------------------- 02 data model
s = Svg("2. Data model: every table has org_id, so each company only sees its own rows")
tables = [
    ("orgs", ["id", "name", "api_key_hash"]),
    ("resumes", ["id, org_id", "status (the queue pointer)", "file_hash, text_hash", "contact_encrypted", "text_redacted", "profile (JSON)", "embedding (768 numbers)", "total_years, location"]),
    ("roles", ["id, org_id", "title, jd_text", "criteria (JSON)", "criteria_version"]),
    ("runs", ["id, org_id, role_id", "criteria (copy)", "criteria_hash", "top_x, top_y, status"]),
    ("results", ["id, org_id, run_id", "resume_id", "status (the queue pointer)", "score, rank, is_new", "evidence (JSON)"]),
    ("shortlist + overrides", ["org_id, role_id", "resume_id", "override: criterion, score, note"]),
    ("share_links", ["org_id, role_id", "token_hash", "expires_at"]),
    ("audit_log", ["org_id, actor", "action, target", "at (time)"]),
]
cw, gap = 262, 24
for i, (name, cols) in enumerate(tables):
    x = 24 + (i % 4) * (cw + gap)
    y = 70 + (i // 4) * 250
    s.rect(x, y, cw, 36, "#23794A", "#23794A", rx=8)
    s.text(x + 14, y + 24, name, size=14, weight=700, fill="#FFFFFF")
    s.rect(x, y + 36, cw, 24 + len(cols) * 20, "#E5F5EA", "#23794A", rx=8)
    for j, c in enumerate(cols):
        s.text(x + 14, y + 60 + j * 20, c, size=12.5, weight=700 if "org_id" in c or "pointer" in c else 400,
               fill="#B42318" if "pointer" in c else "#111827")
s.text(24, 586, "Bold = org_id (who owns the row). Red = the status column the background worker reads to find the next job.", size=12.5, fill="#374151")
s.save("02-data-model")

# ---------------------------------------------------------------- 03 upload + validation
flow("03-upload-validation", "3. Upload a resume: checks before it is accepted", [
    ("In the browser", True, [
        ("person", "Choose files or a folder", "PDF or DOCX."),
        ("front", "Check 1: type and size", "Only .pdf / .docx, at most 5 MB, not empty.", "Wrong? Shown as rejected. Never sent."),
    ]),
    ("On upload", True, [
        ("app", "Check 2: same checks again", "Never trust the browser alone."),
        ("app", "Check 3: is the file really PDF / DOCX?", "Looks at the first bytes of the file.", "A renamed .exe is rejected."),
        ("app", "Check 4: exact copy?", "Fingerprint (SHA-256) of the bytes.", "Already uploaded? Marked duplicate."),
        ("data", "Save, encrypted", "Status = queued. The page gets an answer at once."),
    ]),
    ("In the background", True, [
        ("worker", "Check 5: can we read text?", "Corrupt or locked file = failed. Under 200 letters = needs OCR (scanned)."),
        ("worker", "Check 6: is it a resume?", "Needs resume headings (Experience, Skills...) and contact or dates.", "A recipe or invoice = not a resume."),
        ("worker", "Check 7: same CV, other format?", "Fingerprint of the text.", "PDF and DOCX of one CV = duplicate."),
        ("data", "Accepted", "Goes on to profile and vector."),
    ]),
])

# ---------------------------------------------------------------- 04 queue + pointer
flow("04-queue-status", "4. The queue: the status column is the pointer to what is left to do", [
    ("Waiting", True, [
        ("data", "queued", "Saved, not processed yet.\nThis is the 'unprocessed' list."),
        ("worker", "Worker picks the oldest", "Takes one row and locks it, so no other worker takes the same row."),
        ("data", "processing", "A worker is on it.\nlocked_at = now"),
    ]),
    ("Finished", True, [
        ("data", "ready / done", "The 'processed' list. Searchable or shown in results."),
        ("data", "duplicate, not_resume, needs_ocr", "Processed, but not used. The reason is shown."),
        ("data", "failed", "Tried 3 times. The recruiter can press Retry."),
    ]),
    ("Safety nets", False, [
        ("worker", "AI busy (too many requests)", "Wait, then try again. Status goes back to queued."),
        ("worker", "Worker crashed", "Rows stuck in processing over 5 minutes go back to queued."),
        ("worker", "Searches go first", "Workers take search jobs before import jobs."),
    ]),
])

# ---------------------------------------------------------------- 05 ingest
flow("05-build-profile", "5. Build the library: what the worker does with one accepted resume", [
    ("Clean", True, [
        ("worker", "Take out personal details", "Name, email, phone, links, gender, age, religion, marital status."),
        ("data", "Store them encrypted", "contact_encrypted. Only shown to the recruiter."),
    ]),
    ("Understand", True, [
        ("ai", "Build the profile", "1 call to Flash-Lite. Returns skills, roles, employers, location, years, company types as JSON."),
        ("worker", "Fix the numbers in code", "Years worked counted from the dates. Skill names made standard."),
        ("ai", "Make the vector", "1 call to the embedding model. Profile summary to 768 numbers."),
        ("data", "Save", "Status = ready. Now searchable."),
    ]),
])

# ---------------------------------------------------------------- 06 criteria
flow("06-understand-job", "6. Understand the job: from a pasted JD to editable criteria", [
    ("Read", True, [
        ("person", "Paste the JD", "Full JD or a short brief."),
        ("ai", "Turn it into criteria", "1 call. Must-haves, nice-to-haves, location, years, company type."),
        ("app", "Clean in code", "At most 8 must-haves and 6 nice-to-haves. Skill names made standard."),
    ]),
    ("Edit", True, [
        ("person", "Recruiter edits", "Add, remove or change anything. See how many resumes match the filters."),
        ("app", "Fairness check", "Gender, age, religion and similar words are refused with a reason."),
        ("data", "Save", "A new version each time it changes."),
    ]),
])

# ---------------------------------------------------------------- 07 semantic search
flow("07-semantic-search", "7. Semantic search: finding resumes by meaning, not by exact words", [
    ("Once per resume", True, [
        ("worker", "Profile summary", "'Backend engineer. Python, FastAPI, Kafka. 6 years.'"),
        ("ai", "Embedding model", "Turns the text into 768 numbers."),
        ("data", "Stored with the resume", "Column: embedding."),
    ]),
    ("Each search", True, [
        ("app", "Criteria as text", "'Senior backend engineer. Python, microservices, Postgres.'"),
        ("ai", "Same embedding model", "768 numbers for the job."),
        ("data", "Closest first", "pgvector compares the job's numbers with every resume's numbers.", "Similar meaning = close numbers, even with different words."),
    ]),
])

# ---------------------------------------------------------------- 08 search flow
flow("08-search", "8. Search: filter, find the closest X, score, show results as they arrive", [
    ("Find", True, [
        ("person", "Run search", "Pick the role, X (how many to check) and Y (how many to highlight)."),
        ("data", "Filter", "Same org, ready, location, years, company type. Plain SQL."),
        ("data", "Closest X", "Semantic search on the filtered resumes. Milliseconds."),
        ("app", "Answer saved before?", "Same resume + same criteria? Copy it. No AI call."),
    ]),
    ("Score", True, [
        ("data", "One job per candidate", "results rows with status = queued."),
        ("worker", "Judge the candidate", "1 AI call: each criterion gets 0, 1 or 2 with a quote and a reason."),
        ("worker", "Check the quotes", "The quote must really be in the resume. No proof, no points."),
        ("worker", "Total score in code", "Must-haves count double. Out of 100. Gaps = must-haves with 0."),
    ]),
    ("Show", True, [
        ("front", "Live updates", "The page checks every 2 seconds. Each finished candidate appears at once."),
        ("front", "Ranked list", "Highest score first. Top Y highlighted. Evidence for every score."),
    ]),
])

# ---------------------------------------------------------------- 09 act + rerun
flow("09-act-rerun", "9. Act, re-run and delete", [
    ("Disagree", True, [
        ("person", "Change a score", "Pick 0, 1 or 2 for a criterion and add a note."),
        ("app", "Re-rank", "Score recalculated. The change is kept for future runs."),
    ]),
    ("Share", True, [
        ("person", "Shortlist", "Star the candidates you like."),
        ("app", "Share link", "Random link, expires in 7 days."),
        ("front", "Hiring manager view", "Read-only. No contact details. Every view is logged."),
    ]),
    ("Re-run", True, [
        ("person", "Run the same role again", "After new resumes arrive, or after editing criteria."),
        ("app", "Reuse saved answers", "Only new resumes or changed criteria cost AI calls."),
        ("front", "What's new", "'New' badge and rank change since the last run."),
    ]),
    ("Delete", True, [
        ("person", "Delete a candidate", "On request (GDPR / DPDP)."),
        ("data", "Remove everything", "Row, results, file. Email fingerprint kept so a re-import is blocked."),
    ]),
])

# ---------------------------------------------------------------- 10 scaling
flow("10-scaling", "10. Scaling: the same code, more copies", [
    ("Today", True, [
        ("app", "1 backend program", "API + 4 worker threads."),
        ("data", "1 Postgres", "Records, vectors, queue."),
    ]),
    ("More searches", True, [
        ("worker", "Start more workers", "On the same or other machines. Each takes the next queued row.", "No two take the same row (row lock)."),
        ("ai", "Paid Gemini tier", "Higher limits. The first thing that runs out."),
    ]),
    ("More users", True, [
        ("app", "Load balancer", "Sends each request to the least busy API copy."),
        ("app", "2+ API copies", "They keep nothing in memory, so any copy can answer."),
        ("data", "Shared file storage", "Move uploads/ to S3 or R2."),
    ]),
    ("Much bigger", False, [
        ("data", "Dedicated queue", "Redis or RabbitMQ when jobs pass about 50 a second."),
        ("data", "Vector index (HNSW)", "When one org passes about 50,000 resumes."),
    ]),
])
