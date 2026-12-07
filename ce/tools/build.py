#!/usr/bin/env python3
"""Build the CE preparation PDFs from the Markdown sources.

Usage: python3 build.py <src_dir> <out_dir>

Each source starts with a metadata block between two lines of '---':
    title: ...
    docid: CE-01
    version: 0.1
    date: 2026-12-07
    status: Draft
The rest is Markdown (tables, attribute lists and raw HTML allowed).
"""
import sys, re, pathlib
import markdown
from weasyprint import HTML

CSS = r"""
@page {
  size: A4; margin: 20mm 16mm 20mm 16mm;
  @top-left { content: "%%LEFT%%"; font: 8pt Inter; color: #6b7280; }
  @top-right { content: "%%RIGHT%%"; font: 8pt Inter; color: #6b7280; }
  @bottom-left { content: "OISK Metal 3D Printer · CE preparation · not a declaration of conformity"; font: 7.5pt Inter; color: #6b7280; }
  @bottom-right { content: "Page " counter(page) " / " counter(pages); font: 8pt Inter; color: #6b7280; }
}
@page landscape { size: A4 landscape; margin: 16mm 14mm 18mm 14mm; }
@page :first { @top-left { content: none } @top-right { content: none } }
html { font-family: Inter, "DejaVu Sans", sans-serif; font-size: 9.6pt; line-height: 1.42; color: #111827; }
.meta-docid { string-set: docid content(); }
.meta-title { string-set: title content(); }
.meta-version { string-set: version content(); }
.meta-date { string-set: date content(); }
.cover { page-break-after: always; padding-top: 38mm; }
.cover .kicker { font-size: 10pt; letter-spacing: .08em; text-transform: uppercase; color: #b45309; font-weight: 600; }
.cover h1 { font-size: 26pt; line-height: 1.15; margin: 6mm 0 4mm; border: none; }
.cover .sub { font-size: 12pt; color: #374151; margin-bottom: 14mm; }
.cover table { width: 100%; font-size: 9.5pt; }
.cover table td:first-child { width: 42mm; color: #6b7280; }
.cover .notice { margin-top: 14mm; border-left: 3px solid #b45309; padding: 3mm 4mm; background: #fffbeb; font-size: 9pt; }
h1 { font-size: 15pt; margin: 0 0 3mm; padding-bottom: 1.5mm; border-bottom: 1.5px solid #111827; page-break-after: avoid; }
h2 { font-size: 12.5pt; margin: 7mm 0 2mm; page-break-after: avoid; color: #111827; }
h3 { font-size: 10.5pt; margin: 5mm 0 1.5mm; page-break-after: avoid; color: #374151; }
p { margin: 0 0 2.2mm; }
ul, ol { margin: 0 0 2.5mm; padding-left: 5mm; }
li { margin-bottom: .8mm; }
table { border-collapse: collapse; width: 100%; margin: 2mm 0 4mm; font-size: 8.1pt; line-height: 1.3; }
thead { display: table-header-group; }
tr { page-break-inside: avoid; }
th { background: #1f2937; color: #fff; text-align: left; font-weight: 600; padding: 1.4mm 1.6mm; vertical-align: bottom; }
td { border-bottom: .5px solid #d1d5db; padding: 1.2mm 1.6mm; vertical-align: top; }
tbody tr:nth-child(even) td { background: #f9fafb; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 8pt; background: #f3f4f6; padding: 0 .6mm; }
.landscape { page: landscape; }
.small table { font-size: 7.4pt; }
.callout { border-left: 3px solid #2563eb; background: #eff6ff; padding: 2.5mm 4mm; margin: 3mm 0 4mm; }
.warn { border-left: 3px solid #b91c1c; background: #fef2f2; padding: 2.5mm 4mm; margin: 3mm 0 4mm; }
.tag { display: inline-block; padding: 0 1.4mm; border-radius: 1mm; font-size: 7.2pt; font-weight: 600; }
.ok { background: #dcfce7; color: #166534; }
.part { background: #fef9c3; color: #854d0e; }
.open { background: #fee2e2; color: #991b1b; }
.na { background: #e5e7eb; color: #374151; }
.hi { background: #fecaca; color: #7f1d1d; font-weight: 700; }
.me { background: #fde68a; color: #78350f; font-weight: 700; }
.lo { background: #bbf7d0; color: #14532d; font-weight: 700; }
.pb { page-break-before: always; }
.toc ol { padding-left: 5mm; }
"""

TAGS = {
    "[OK]": '<span class="tag ok">OK</span>',
    "[PART]": '<span class="tag part">PARTIAL</span>',
    "[OPEN]": '<span class="tag open">OPEN</span>',
    "[NA]": '<span class="tag na">N/A</span>',
    "[H]": '<span class="tag hi">HIGH</span>',
    "[M]": '<span class="tag me">MED</span>',
    "[L]": '<span class="tag lo">LOW</span>',
}


def build(src: pathlib.Path, out_dir: pathlib.Path):
    text = src.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    meta = dict(l.split(":", 1) for l in m.group(1).splitlines() if ":" in l)
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    body = m.group(2)
    for k, v in TAGS.items():
        body = body.replace(k, v)
    html_body = markdown.markdown(body, extensions=["tables", "fenced_code", "attr_list", "md_in_html", "sane_lists"])
    cover = f"""
<div class="cover">
 <span class="meta-docid" style="display:none">{meta['docid']}</span>
 <span class="meta-title" style="display:none">{meta['title']}</span>
 <span class="meta-version" style="display:none">{meta['version']}</span>
 <span class="meta-date" style="display:none">{meta['date']}</span>
 <div class="kicker">{meta['docid']} · CE preparation · dtec.bw Fab City</div>
 <h1>{meta['title']}</h1>
 <div class="sub">{meta.get('subtitle','')}</div>
 <table>
  <tr><td>Machine</td><td>OISK Metal 3D Printer (LPBF), prototype, TRL 5</td></tr>
  <tr><td>Manufacturer</td><td>InMachines Ingrassia GmbH, Röntgenstraße 18A, 21493 Schwarzenbek</td></tr>
  <tr><td>Contract</td><td>Vertragsverlängerung UT7115 HSU/UniBw H – InMachines, Anlage N1, {meta.get('ap','AP 5.1 / AP 5.2')}</td></tr>
  <tr><td>Document</td><td>{meta['docid']}, version {meta['version']}, {meta['date']}</td></tr>
  <tr><td>Status</td><td>{meta['status']}</td></tr>
  <tr><td>Source repository</td><td>github.com/Open-Industrial-Starter-Kit/metal-3d-printer (commit {meta.get('commit','')})</td></tr>
  <tr><td>License</td><td>CC BY-SA 4.0</td></tr>
 </table>
 <div class="notice">This is a preparation document for a future CE conformity assessment. It is not a declaration of conformity, does not
 confirm compliance with any legislation or standard, and was prepared without access to the full text of every standard cited.
 Standard editions and their harmonisation status must be verified against the Official Journal of the EU at the time of the assessment.</div>
</div>"""
    css = CSS.replace("%%LEFT%%", f"{meta['docid']}  ·  {meta['title']}").replace("%%RIGHT%%", f"v{meta['version']} · {meta['date']}")
    html = f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{cover}{html_body}</body></html>"
    out = out_dir / (src.stem + ".pdf")
    HTML(string=html, base_url=str(src.parent)).write_pdf(out)
    print("built", out)


if __name__ == "__main__":
    src_dir, out_dir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    targets = sys.argv[3:] or [p.name for p in sorted(src_dir.glob("CE-*.md"))]
    for name in targets:
        build(src_dir / name, out_dir)
