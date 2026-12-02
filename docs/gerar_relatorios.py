from __future__ import annotations

import html
import posixpath
import re
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT
OUTPUT = ROOT / "output" / "pdf"

MEMBERS = [
    ("Pedro Araújo Lima", "123492138"),
    ("Dimitri Ramos Vidigal", "122138668"),
    ("Cecilia Nogueira Rosa", "123128323"),
    ("Nicollas Viellas Lee", "123704789"),
    ("Gabriella Lima", "123257839"),
    ("Giulia Cadorin", "122105940"),
]


def register_fonts() -> None:
    candidates = [
        ("Arial", r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\ariali.ttf"),
        ("DejaVuSans", r"C:\Windows\Fonts\DejaVuSans.ttf", r"C:\Windows\Fonts\DejaVuSans-Bold.ttf", r"C:\Windows\Fonts\DejaVuSans-Oblique.ttf"),
    ]
    for name, regular, bold, italic in candidates:
        if Path(regular).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont(name, regular))
            pdfmetrics.registerFont(TTFont(name + "-Bold", bold))
            if Path(italic).exists():
                pdfmetrics.registerFont(TTFont(name + "-Italic", italic))
            pdfmetrics.registerFontFamily(name, normal=name, bold=name + "-Bold", italic=name + "-Italic")
            return
    raise RuntimeError("Nenhuma fonte Unicode adequada foi localizada.")


register_fonts()
FONT = "Arial" if "Arial" in pdfmetrics.getRegisteredFontNames() else "DejaVuSans"
FONT_BOLD = FONT + "-Bold"


def styles():
    ss = getSampleStyleSheet()
    body = ParagraphStyle(
        "Body",
        parent=ss["BodyText"],
        fontName=FONT,
        fontSize=9.6,
        leading=12.6,
        alignment=TA_JUSTIFY,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=4,
        allowWidows=0,
        allowOrphans=0,
    )
    return {
        "body": body,
        "bullet": ParagraphStyle("Bullet", parent=body, leftIndent=0, firstLineIndent=0, alignment=TA_LEFT, spaceAfter=2),
        "h2": ParagraphStyle("H2", parent=body, fontName=FONT_BOLD, fontSize=15, leading=18, textColor=colors.HexColor("#0B3447"), spaceBefore=12, spaceAfter=6, keepWithNext=True),
        "h3": ParagraphStyle("H3", parent=body, fontName=FONT_BOLD, fontSize=11.5, leading=14, textColor=colors.HexColor("#007F79"), spaceBefore=9, spaceAfter=4, keepWithNext=True),
        "caption": ParagraphStyle("Caption", parent=body, fontSize=8.2, leading=10, alignment=TA_CENTER, textColor=colors.HexColor("#52606D"), spaceBefore=3, spaceAfter=8),
        "cover_title": ParagraphStyle("CoverTitle", parent=body, fontName=FONT_BOLD, fontSize=24, leading=29, alignment=TA_CENTER, textColor=colors.HexColor("#0B3447"), spaceAfter=10),
        "cover_subtitle": ParagraphStyle("CoverSubtitle", parent=body, fontName=FONT_BOLD, fontSize=16, leading=20, alignment=TA_CENTER, textColor=colors.HexColor("#007F79"), spaceAfter=10),
        "cover": ParagraphStyle("Cover", parent=body, fontSize=11, leading=16, alignment=TA_CENTER),
        "small": ParagraphStyle("Small", parent=body, fontSize=7.6, leading=9.4, alignment=TA_LEFT),
        "table_header": ParagraphStyle("TableHeader", parent=body, fontName=FONT_BOLD, fontSize=7.6, leading=9, textColor=colors.white, alignment=TA_LEFT),
        "table_cell": ParagraphStyle("TableCell", parent=body, fontSize=7.5, leading=9, alignment=TA_LEFT),
    }


ST = styles()


def inline(text: str) -> str:
    text = text.strip()
    links = []

    def preserve_link(match):
        label, target = match.group(1), match.group(2)
        if re.match(r"https?://", target):
            url = target
        else:
            path, sep, anchor = target.partition("#")
            repo_path = posixpath.normpath(posixpath.join("docs", path))
            # Relative links work offline when the package is fully extracted.
            url = f"../fontes/{repo_path}"
            if sep:
                url += "#" + anchor
        token = f"@@LINK{len(links)}@@"
        links.append(f'<link href="{html.escape(url, quote=True)}" color="#007F79"><u>{html.escape(label)}</u></link>')
        return token

    text = re.sub(r"\[([^\]]+)\]\(([^\)]+)\)", preserve_link, text)
    text = html.escape(text)
    for index, link in enumerate(links):
        text = text.replace(f"@@LINK{index}@@", link)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`([^`]+)`", rf'<font name="{FONT}">\1</font>', text)
    text = text.replace("$", "")
    return text


def cover_flowables(report_label: str):
    items = [
        Spacer(1, 15 * mm),
        Paragraph("UNIVERSIDADE FEDERAL DO RIO DE JANEIRO", ST["cover"]),
        Paragraph("Construção de Banco de Dados - 2026.2", ST["cover"]),
        Spacer(1, 20 * mm),
        Paragraph("Avaliação 2", ST["cover_subtitle"]),
        Paragraph("Indexação e Processamento de Consultas", ST["cover_title"]),
        Spacer(1, 8 * mm),
        Paragraph(report_label, ST["cover_subtitle"]),
        Spacer(1, 10 * mm),
        Paragraph("Grupo 1", ST["cover"]),
        Spacer(1, 5 * mm),
    ]
    member_data = [[Paragraph(name, ST["body"]), Paragraph(f"DRE {dre}", ST["body"])] for name, dre in MEMBERS]
    table = Table(member_data, colWidths=[95 * mm, 42 * mm], hAlign="CENTER")
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#1E293B")),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#D7E2E8")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    items.extend([
        table,
        Spacer(1, 6 * mm),
        Paragraph("Professor Milton R. Ramirez", ST["cover"]),
        Spacer(1, 5 * mm),
        Paragraph("Rio de Janeiro", ST["cover"]),
        Paragraph("2026", ST["cover"]),
    ])
    return items


class ReportDoc(BaseDocTemplate):
    def __init__(self, filename: Path, short_title: str):
        super().__init__(
            str(filename), pagesize=letter,
            leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
            title=short_title, author="Grupo 1 - Construção de Banco de Dados",
        )
        self.short_title = short_title
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="body")
        self.addPageTemplates([PageTemplate(id="all", frames=frame, onPage=self.decorate)])

    def decorate(self, canvas, doc):
        canvas.saveState()
        if doc.page > 1:
            canvas.setStrokeColor(colors.HexColor("#D7E2E8"))
            canvas.setLineWidth(0.5)
            canvas.line(18 * mm, 14 * mm, letter[0] - 18 * mm, 14 * mm)
            canvas.setFont(FONT, 7.5)
            canvas.setFillColor(colors.HexColor("#52606D"))
            canvas.drawString(18 * mm, 9 * mm, self.short_title)
            canvas.drawRightString(letter[0] - 18 * mm, 9 * mm, f"Página {doc.page - 1}")
        canvas.restoreState()


def parse_table(lines, start):
    rows = []
    i = start
    while i < len(lines) and lines[i].lstrip().startswith("|"):
        cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
        rows.append(cells)
        i += 1
    if len(rows) >= 2 and all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in rows[1]):
        rows.pop(1)
    return rows, i


def table_flowable(rows):
    cols = max(len(r) for r in rows)
    rows = [r + [""] * (cols - len(r)) for r in rows]
    rendered = []
    for ri, row in enumerate(rows):
        rendered.append([Paragraph(inline(c), ST["table_header"] if ri == 0 else ST["table_cell"]) for c in row])
    available = letter[0] - 36 * mm
    lengths = [max(7, max(len(re.sub(r"\*|`|\[|\].*", "", row[c])) for row in rows)) for c in range(cols)]
    total = sum(lengths)
    widths = [max(22 * mm, available * n / total) for n in lengths]
    scale = available / sum(widths)
    widths = [w * scale for w in widths]
    t = Table(rendered, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B3447")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5DC")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F7F8")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def markdown_flowables(md_path: Path):
    lines = md_path.read_text(encoding="utf-8").splitlines()
    first_section = next((i for i, line in enumerate(lines) if line.startswith("## ")), 0)
    lines = lines[first_section:]
    result = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("<!--"):
            i += 1
            continue
        if line.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            code_style = ParagraphStyle("Code", fontName="Courier", fontSize=7.8,
                                        leading=10, backColor=colors.HexColor("#F3F7F8"),
                                        borderPadding=5, spaceBefore=5, spaceAfter=7)
            code_block = [Preformatted("\n".join(code), code_style, maxLineLength=104)]
            if result and isinstance(result[-1], Paragraph) and result[-1].style.name == "CodeSource":
                code_block.insert(0, result.pop())
                if result and isinstance(result[-1], Paragraph) and result[-1].style.name == "H3":
                    code_block.insert(0, result.pop())
            result.append(KeepTogether(code_block))
            continue
        if not line:
            i += 1
            continue
        if line.startswith("## "):
            result.append(Paragraph(inline(line[3:]), ST["h2"]))
            i += 1
            continue
        if line.startswith("### "):
            result.append(Paragraph(inline(line[4:]), ST["h3"]))
            i += 1
            continue
        image_match = re.fullmatch(r"!\[([^\]]*)\]\(([^\)]+)\)", line)
        if image_match:
            image_path = (md_path.parent / image_match.group(2)).resolve()
            if image_path.exists():
                img = Image(str(image_path))
                max_w, max_h = letter[0] - 42 * mm, 92 * mm
                factor = min(max_w / img.imageWidth, max_h / img.imageHeight)
                img.drawWidth = img.imageWidth * factor
                img.drawHeight = img.imageHeight * factor
                result.append(KeepTogether([Spacer(1, 3 * mm), img, Paragraph(image_match.group(1), ST["caption"])]))
            else:
                result.append(Paragraph(f"[Figura não localizada: {html.escape(image_match.group(1))}]", ST["caption"]))
            i += 1
            continue
        if line.startswith("|"):
            rows, i = parse_table(lines, i)
            result.extend([table_flowable(rows), Spacer(1, 3 * mm)])
            continue
        if re.match(r"^(?:-|\d+\.)\s+", line):
            ordered = bool(re.match(r"^\d+\.\s+", line))
            items = []
            while i < len(lines) and bool(re.match(r"^(?:-|\d+\.)\s+", lines[i].strip())):
                item = re.sub(r"^(?:-|\d+\.)\s+", "", lines[i].strip())
                items.append(ListItem(Paragraph(inline(item), ST["bullet"]), leftIndent=12))
                i += 1
            listing = ListFlowable(items, bulletType="1" if ordered else "bullet", leftIndent=17, bulletFontName=FONT, bulletFontSize=8.5, spaceAfter=5)
            if result and isinstance(result[-1], Paragraph) and result[-1].style.name in ("H2", "H3"):
                result.append(KeepTogether([result.pop(), listing]))
            else:
                result.append(listing)
            continue
        para = [line]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("#", "|", "![", "```", "<!--")) or re.match(r"^(?:-|\d+\.)\s+", nxt):
                break
            para.append(nxt)
            i += 1
        para_style = ST["body"]
        if line.startswith("Fonte:"):
            para_style = ParagraphStyle("CodeSource", parent=ST["body"],
                                        alignment=TA_LEFT, fontSize=8.5, leading=11,
                                        keepWithNext=True)
        result.append(Paragraph(inline(" ".join(para)), para_style))
    return result


def build_report(source_name: str, output_name: str, label: str):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    doc = ReportDoc(OUTPUT / output_name, label)
    story = cover_flowables(label) + [PageBreak()] + markdown_flowables(SOURCE / "docs" / source_name)
    doc.build(story)


def build_cover():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    doc = ReportDoc(OUTPUT / "Folha_de_Rosto_Grupo_1.pdf", "Folha de rosto")
    doc.build(cover_flowables("Folha de rosto"))


if __name__ == "__main__":
    build_report("RELATORIO_TECNICO.md", "Relatorio_Tecnico_Grupo_1.pdf", "Relatório técnico")
    build_report("RELATORIO_IA.md", "Relatorio_IA_Grupo_1.pdf", "Relatório de IA")
    build_cover()
    print("\n".join(str(p) for p in sorted(OUTPUT.glob("*.pdf"))))
