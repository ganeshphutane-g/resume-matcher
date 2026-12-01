"""Builds docs/DESIGN.html from docs/DESIGN.md with the SVG diagrams inlined.
Run: uv run --with markdown python docs/diagrams/build_html.py"""
import os, re, markdown
D = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
body = markdown.markdown(open(f"{D}/DESIGN.md").read(), extensions=["tables", "fenced_code"])
def inline(m):
    svg = open(f"{D}/{m.group(1)}").read()
    svg = re.sub(r' width="\d+" height="\d+"', "", svg, count=1)
    return f'<figure class="dg">{svg}</figure>'
body, n = re.subn(r'<p><img alt="[^"]*" src="(diagrams/[^"]+\.svg)"\s*/?></p>', inline, body)
css = """
:root{color-scheme:light}
body{font:16px/1.6 -apple-system,'Segoe UI',Helvetica,Arial,sans-serif;max-width:1200px;margin:0 auto;padding:24px 16px 80px;background:#fff;color:#111827}
h1{font-size:30px;margin:8px 0 16px}h2{font-size:23px;margin:48px 0 12px;padding-bottom:6px;border-bottom:2px solid #E5E7EB}
h3{font-size:18px;margin:32px 0 8px}h4{font-size:16px;margin:24px 0 6px}
.tw{overflow-x:auto}table{border-collapse:collapse;margin:12px 0;font-size:14.5px}
td,th{border:1px solid #D1D5DB;padding:7px 10px;vertical-align:top;text-align:left}th{background:#F3F4F6}
pre{background:#F6F8FA;border:1px solid #E5E7EB;border-radius:8px;padding:12px;overflow:auto;font-size:13px;line-height:1.45}
code{font-size:13px;background:#F3F4F6;padding:1px 4px;border-radius:4px}pre code{background:none;padding:0}
figure.dg{margin:18px 0;padding:8px;border:1px solid #E5E7EB;border-radius:12px;overflow-x:auto;background:#fff}
figure.dg svg{display:block;width:100%;min-width:900px;height:auto}
hr{border:0;border-top:1px solid #E5E7EB;margin:32px 0}a{color:#2F5FC4}
"""
body = body.replace("<table>", '<div class="tw"><table>').replace("</table>", "</table></div>")
html = f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Resume Matcher Design</title><style>{css}</style></head><body>{body}</body></html>'
open(f"{D}/DESIGN.html", "w").write(html)
print("diagrams inlined:", n, "bytes:", len(html))
