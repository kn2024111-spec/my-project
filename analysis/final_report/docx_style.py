"""pandoc 이 만든 .docx 후처리: 표에 테두리·머리행 음영, 그림 폭 맞춤, 쪽 번호."""
import sys
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

path = sys.argv[1]
d = Document(path)
for t in d.tables:
    tblPr = t._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); e.set(qn("w:color"), "9CA3AF")
        borders.append(e)
    tblPr.append(borders)
    for cell in t.rows[0].cells:
        shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:fill"), "F3F4F6")
        cell._tc.get_or_add_tcPr().append(shd)
        for p in cell.paragraphs:
            for r in p.runs:
                r.bold = True
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(9)
max_w = Mm(160)
for shape in d.inline_shapes:
    if shape.width > max_w:
        ratio = max_w / shape.width
        shape.width = int(shape.width * ratio); shape.height = int(shape.height * ratio)
for p in d.paragraphs:
    if p._p.xpath(".//pic:pic"):
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
# 바닥글 가운데 쪽 번호
footer = d.sections[0].footer
fp = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = fp.add_run()
for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
    if tag:
        el = OxmlElement("w:fldChar"); el.set(qn("w:fldCharType"), tag); run._r.append(el)
    else:
        el = OxmlElement("w:instrText"); el.set(qn("xml:space"), "preserve"); el.text = text; run._r.append(el)
d.save(path)
print("docx 서식 적용 완료")
