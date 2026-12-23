"""기획서 Markdown 초안 → A4 docx (쪽수 검사용). '## 2.' '## 3.' 앞에서 쪽을 넘겨 1·2·3쪽 구성을 맞춘다.

지원: #, ##, ###, 문단, '- ' 목록, '1. ' 번호 목록, '> ' 강조 상자, | 표 |, **굵게**.
사용법: python md2docx.py <in.md> <out.docx> [--font-size 9.5]
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

FONT = "맑은 고딕"
BOLD = re.compile(r"\*\*(.+?)\*\*")


def set_font(run, size, bold=None, color=None):
    run.font.name = FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def add_inline(par, text, size, bold=False, color=None):
    pos = 0
    for m in BOLD.finditer(text):
        if m.start() > pos:
            set_font(par.add_run(text[pos:m.start()]), size, bold, color)
        set_font(par.add_run(m.group(1)), size, True, color)
        pos = m.end()
    if pos < len(text):
        set_font(par.add_run(text[pos:]), size, bold, color)


def tight(par, before=0, after=1.5, line=1.15):
    pf = par.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(before), Pt(after), line


def shade(cell, hex_):
    tcPr = cell._element.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), hex_)
    tcPr.append(sh)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--font-size", type=float, default=9.5)
    a = ap.parse_args()
    fs = a.font_size
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(16)
    sec.top_margin = sec.bottom_margin = Mm(14)

    lines = Path(a.src).read_text(encoding="utf-8").splitlines()
    i = 0
    first_h2 = True
    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln:
            i += 1
            continue
        if ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            t = doc.add_table(rows=len(rows), cols=len(rows[0]))
            t.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, txt in enumerate(row):
                    cell = t.cell(r, c)
                    p = cell.paragraphs[0]
                    tight(p, 0, 0, 1.05)
                    add_inline(p, txt, fs - 1.5, bold=(r == 0))
                    if r == 0:
                        shade(cell, "E1F5EE")
            sp = doc.add_paragraph()
            tight(sp, 0, 0, 0.6)
            continue
        if ln.startswith("# "):
            p = doc.add_paragraph()
            tight(p, 0, 2)
            add_inline(p, ln[2:], fs + 4.5, bold=True, color="0F6E56")
        elif ln.startswith("## "):
            p = doc.add_paragraph()
            if not first_h2:
                p.add_run().add_break(WD_BREAK.PAGE)
            first_h2 = False
            tight(p, 2, 2)
            add_inline(p, ln[3:], fs + 2.5, bold=True, color="0F6E56")
        elif ln.startswith("### "):
            p = doc.add_paragraph()
            tight(p, 4, 1.5)
            add_inline(p, ln[4:], fs + 1, bold=True)
        elif ln.startswith("> "):
            p = doc.add_paragraph()
            tight(p, 2, 3)
            p.paragraph_format.left_indent = Mm(3)
            pPr = p._element.get_or_add_pPr()
            bd = OxmlElement("w:pBdr")
            left = OxmlElement("w:left")
            for k, v in (("w:val", "single"), ("w:sz", "18"), ("w:space", "6"), ("w:color", "0F6E56")):
                left.set(qn(k), v)
            bd.append(left)
            pPr.append(bd)
            add_inline(p, ln[2:], fs)
        elif ln.startswith("^^ "):          # 작은 글씨 문단 (AI 활용·참고자료)
            p = doc.add_paragraph()
            tight(p, 0, 1.5, 1.05)
            add_inline(p, ln[3:], fs - 2)
        elif ln.startswith("- "):
            p = doc.add_paragraph(style="List Bullet")
            tight(p, 0, 1)
            add_inline(p, ln[2:], fs)
        elif re.match(r"^\d+\. ", ln):
            p = doc.add_paragraph()
            tight(p, 0, 1)
            p.paragraph_format.left_indent = Mm(4)
            p.paragraph_format.first_line_indent = Mm(-4)
            add_inline(p, ln, fs)
        else:
            p = doc.add_paragraph()
            tight(p, 0, 2)
            add_inline(p, ln, fs)
        i += 1
    doc.save(a.dst)
    print("saved", a.dst)


if __name__ == "__main__":
    main()
