"""Turn the written content into a one-page CV PDF and a cover letter PDF.

Layout follows Gunjan's own CV: name and contacts centred, then Summary, Experience,
Projects, Education and Skills, with dates and places right-aligned. The CV text size is
chosen automatically so the page is filled without spilling onto a second page.
"""
from __future__ import annotations

import html
import io
import re
from datetime import date
from pathlib import Path

FONTS = Path(__file__).resolve().parent / "fonts"
_ready = False


def available() -> bool:
    try:
        import reportlab  # noqa: F401
        return True
    except Exception:
        return False


def _fonts():
    global _ready
    if _ready:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfbase.pdfmetrics import registerFontFamily
    pdfmetrics.registerFont(TTFont("Pop", str(FONTS / "Poppins-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("PopB", str(FONTS / "Poppins-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("PopM", str(FONTS / "Poppins-Medium.ttf")))
    pdfmetrics.registerFont(TTFont("PopI", str(FONTS / "Poppins-Italic.ttf")))
    registerFontFamily("Pop", normal="Pop", bold="PopB", italic="PopI", boldItalic="PopB")
    _ready = True


def rich(text: str) -> str:
    """Plain text with **bold** marks -> safe ReportLab markup."""
    t = html.escape(str(text or ""), quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return t.replace("*", "")


def plain(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"\1", str(text or ""))


def _build(story_fn, out, page_kw):
    """Build into memory, return (pdf_bytes, pages)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate
    W, H = A4
    buf = io.BytesIO()
    lm, rm, tm, bm = page_kw["margins"]
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=lm, rightMargin=rm, topMargin=tm, bottomMargin=bm,
                          title=page_kw.get("title", ""), author=page_kw.get("author", ""))
    doc.addPageTemplates([PageTemplate(frames=[Frame(lm, bm, W - lm - rm, H - tm - bm, 0, 0, 0, 0)])])
    doc.build(story_fn(W - lm - rm))
    return buf.getvalue(), doc.page


def cv_pdf(content: dict, person: dict, out: Path) -> dict:
    """content: summary, bullets[], projects[{title, bullet}], skills[] ("Label: items").
    Returns {'pages': n, 'font': size}."""
    _fonts()
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Flowable, Paragraph, Spacer, Table, TableStyle

    class Rule(Flowable):
        def __init__(self, w):
            super().__init__()
            self.w = w

        def wrap(self, *a):
            return self.w, 3

        def draw(self):
            self.canv.setLineWidth(0.8)
            self.canv.setStrokeColor(colors.black)
            self.canv.line(0, 1.5, self.w, 1.5)

    job = person["job"]

    def story(fs):
        def inner(cw):
            lead = fs * 1.32
            body = ParagraphStyle("b", fontName="Pop", fontSize=fs, leading=lead, alignment=TA_JUSTIFY)
            bul = ParagraphStyle("bl", parent=body, leftIndent=11, bulletIndent=2)
            head = ParagraphStyle("h", fontName="PopM", fontSize=fs + 3, leading=fs + 5, spaceBefore=4)
            name = ParagraphStyle("n", fontName="PopB", fontSize=20, leading=22, alignment=TA_CENTER)
            contact = ParagraphStyle("c", fontName="Pop", fontSize=fs - 1.2, leading=fs + 2, alignment=TA_CENTER)
            left = ParagraphStyle("l", fontName="Pop", fontSize=fs, leading=lead)
            right = ParagraphStyle("r", parent=left, alignment=TA_RIGHT)
            leftb = ParagraphStyle("lb", parent=left, fontName="PopM")
            rightb = ParagraphStyle("rb", parent=right, fontName="PopM")

            def row(a, b, sa=left, sb=right):
                t = Table([[Paragraph(a, sa), Paragraph(b, sb)]], colWidths=[cw * 0.68, cw * 0.32])
                t.setStyle(TableStyle([(k, (0, 0), (-1, -1), 0) for k in
                                       ("LEFTPADDING", "RIGHTPADDING", "TOPPADDING", "BOTTOMPADDING")]))
                return t

            def section(t):
                return [Paragraph(t, head), Rule(cw), Spacer(1, 2)]

            links = [person["email"], person["phone_cv"]]
            if person.get("linkedin"):
                links.append(f'<a href="{person["linkedin"]}">LinkedIn</a>')
            if person.get("github"):
                links.append(f'<a href="{person["github"]}">GitHub</a>')
            links.append(person["location"])
            s = [Paragraph(html.escape(person["name"]), name), Paragraph(" | ".join(links), contact)]
            s += section("Summary") + [Paragraph(rich(content["summary"]), body)]
            s += section("Experience")
            s += [row(job["title"], job["dates"], leftb, rightb), row(job["org"], job["loc"]), Spacer(1, 1)]
            s += [Paragraph(rich(b), bul, bulletText="•") for b in content["bullets"]]
            s += [Spacer(1, 3)]
            if content.get("projects"):
                s += section("Projects")
                for p in content["projects"]:
                    s += [Paragraph(rich(p["title"]), leftb), Paragraph(rich(p["bullet"]), bul, bulletText="•")]
            s += section("Education")
            for i, e in enumerate(person["education"]):
                if i:
                    s.append(Spacer(1, 3))
                s += [row(e["degree"], e["year"], leftb, rightb), row(e["school"], e["place"])]
            s += section("Skills")
            for line in content["skills"]:
                lab, _, rest = plain(line).partition(":")
                s.append(Paragraph(f"<b>{html.escape(lab.strip())}:</b> {html.escape(rest.strip())}" if rest
                                   else rich(line), left))
            return s
        return inner

    kw = {"margins": (36, 36, 26, 22), "title": f"{person['name']} CV", "author": person["name"]}
    best = None
    fs = 10.8
    while fs >= 8.6:
        pdf, pages = _build(story(fs), out, kw)
        if pages == 1:
            best = (pdf, fs)
            break
        fs = round(fs - 0.1, 2)
    if best is None:                      # too long even at the smallest size: keep it readable, flag it
        pdf, pages = _build(story(8.6), out, kw)
        out.write_bytes(pdf)
        return {"pages": pages, "font": 8.6}
    out.write_bytes(best[0])
    return {"pages": 1, "font": best[1]}


def letter_pdf(content: dict, person: dict, out: Path) -> dict:
    """content: re, paras[]."""
    _fonts()
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph

    def story(fs):
        def inner(cw):
            body = ParagraphStyle("b", fontName="Pop", fontSize=fs, leading=fs * 1.45, alignment=TA_LEFT, spaceAfter=9)
            name = ParagraphStyle("n", fontName="PopB", fontSize=18, leading=21, alignment=TA_CENTER)
            contact = ParagraphStyle("c", fontName="Pop", fontSize=fs - 1, leading=fs + 3, alignment=TA_CENTER,
                                     spaceAfter=18)
            s = [Paragraph(html.escape(person["name"]), name),
                 Paragraph(f'{person["email"]} | {person["phone_letter"]} | {person["location"]}', contact),
                 Paragraph(f"{date.today().day} {date.today():%B %Y}", body),
                 Paragraph(f"<b>Re: {html.escape(plain(content['re']))}</b>", body),
                 Paragraph(html.escape(content.get("greeting") or "Dear Hiring Manager,"), body)]
            s += [Paragraph(html.escape(plain(p)), body) for p in content["paras"]]
            s += [Paragraph(html.escape(content.get("signoff") or "Yours faithfully,"), body),
                  Paragraph(html.escape(person["name"]), body)]
            return s
        return inner

    kw = {"margins": (60, 60, 50, 40), "title": f"{person['name']} Cover Letter", "author": person["name"]}
    for fs in (10.5, 10.2, 9.9, 9.6):
        pdf, pages = _build(story(fs), out, kw)
        if pages == 1:
            break
    out.write_bytes(pdf)
    return {"pages": pages, "font": fs}


def role_file_name(person: dict, kind: str, title: str, company: str) -> str:
    """e.g. Gunjan_M_Rao_CV_Data_Product_Business_Analyst.pdf. Never contains the company name."""
    t = title
    for word in re.split(r"\s+", company or ""):
        w = re.sub(r"[^A-Za-z]", "", word)
        if len(w) > 2 and w.lower() not in {"ltd", "limited", "plc", "group", "the", "and", "uk"}:
            t = re.sub(rf"\b{re.escape(w)}\b", " ", t, flags=re.I)
    t = re.sub(r"\(.*?\)|-\s*£.*|£\S+|\d+k\b", " ", t)
    t = re.sub(r"[^A-Za-z0-9 ]+", " ", t)
    t = "_".join(t.split()[:7]) or "Role"
    who = "_".join(re.sub(r"[^A-Za-z ]", "", person["name"]).split())
    return f"{who}_{kind}_{t}.pdf"
