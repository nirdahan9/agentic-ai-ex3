"""Slide templates. `add_slide(prs, slide, ...)` adds one slide to an existing Presentation.

The helpers and the navy/teal palette are adapted from slide_kit.py of the course's Lab 4
(MIT, Copyright (c) 2025 Ed Donner), changed to a light background, Hebrew RTL text and many slides.

Every shape gets a role-based name (title, body-*, code-*, table, footer-*, deco-*). The layout checks
read these names back from the saved file.
"""

import io
import keyword
import tokenize

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from .text import LINE_HEIGHT, MONO_WIDTH, RLM, SAFETY, lines_needed, plain, spans

NAVY = RGBColor(0x0A, 0x25, 0x40)
TEAL = RGBColor(0x00, 0xC2, 0xA8)
TEAL_DARK = RGBColor(0x00, 0x6D, 0x64)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PAPER = RGBColor(0xF7, 0xF9, 0xFC)
MIST = RGBColor(0xE3, 0xEA, 0xF1)
SLATE = RGBColor(0x4A, 0x5B, 0x6C)
CODE_BG = RGBColor(0x12, 0x2B, 0x45)
CODE_TEXT = RGBColor(0xEC, 0xF2, 0xF8)
CODE_KEYWORD = RGBColor(0x5F, 0xE0, 0xCE)
CODE_STRING = RGBColor(0xFF, 0xD4, 0x8A)
CODE_COMMENT = RGBColor(0xA9, 0xB8, 0xC8)

HEBREW_FONT, CODE_FONT = "Assistant", "Courier New"  # Assistant: OFL, a cloud font of Microsoft 365
SLIDE_W, SLIDE_H = 13.333, 7.5
LEFT, WIDTH = 0.5, 12.333
TOP, BOTTOM = 1.5, 6.75  # content area
TITLE_PT, BODY_PT, TABLE_PT, SOURCE_PT, FOOTER_PT = 30, 20, 16, 14, 12
BULLET_SIZES, MAX_GAP = (24, 22), 44  # points; the first size that fits
INPUT_HEIGHT = 1.85  # inches at most: 7 lines; the output gets the rest of the column, 11 lines together
CODE_SIZES = (18, 16, 14)  # the largest that fits; never below the last one, even if the code overflows

SECTION_LABELS = {
    "opening": "פתיחה",
    "building_blocks": "רמה 1: אבני בניין",
    "orchestration": "רמה 2: תזמור",
    "agent": "רמה 3: סוכן",
    "harness": "רמה 4: מסגרת עבודה לסוכן",
    "comparison": "השוואה ובחירה",
    "process": "איך נוצרה המצגת",
    "closing": "סיכום ומקורות",
}
OUTPUT_LABELS = {"measured": "פלט שנמדד בהרצה מקומית", "illustration": "פלט להמחשה (לא נמדד)"}
FIXED_LABELS = {  # shape name -> text, by slide kind
    "mechanism": {"body-api-label": "ה-API המרכזי"},
    "code": {"body-input-label": "קלט"},
    "outcome": {
        "body-result-heading": "תוצאה צפויה",
        "body-limitation-heading": "מגבלה",
        "body-use-case-heading": "מתי מתאים",
        "body-responsibility-heading": "מה נשאר באחריות המפתח",
    },
}
ORIGIN_LABELS = {"source": "קוד מהמקור", "adaptation": "התאמה שלנו לקוד מהמקור", "new": "דוגמה חדשה"}


# --- low-level helpers ---


def _style(run, size, color, bold=False, font=HEBREW_FONT, lang="he-IL"):
    run.font.size, run.font.bold, run.font.name = Pt(size), bold, font
    run.font.color.rgb = color
    properties = run._r.get_or_add_rPr()
    properties.set("lang", lang)
    for tag in ("a:ea", "a:cs"):  # Hebrew glyphs use the complex-script font, not `latin`
        element = properties.makeelement(qn(tag), {"typeface": font})
        properties.append(element)


def _direction(paragraph, rtl, size):
    paragraph.alignment = PP_ALIGN.RIGHT if rtl else PP_ALIGN.LEFT
    paragraph._p.get_or_add_pPr().set("rtl", "1" if rtl else "0")
    paragraph.line_spacing = Pt(size * LINE_HEIGHT)  # fixed, so a replaced font cannot change the layout


def _hebrew(paragraph, text, size, color=NAVY, bold=False, code_color=TEAL_DARK):
    _direction(paragraph, True, size)
    for piece, is_code in spans(text):
        run = paragraph.add_run()
        run.text = piece
        if is_code:
            _style(run, size, code_color, bold, CODE_FONT, "en-US")
        else:
            _style(run, size, color, bold)


def _frame(shape, margin=0.0, anchor=MSO_ANCHOR.TOP):
    frame = shape.text_frame
    frame.word_wrap, frame.auto_size, frame.vertical_anchor = True, MSO_AUTO_SIZE.NONE, anchor
    frame.margin_left = frame.margin_right = Inches(margin)
    frame.margin_top = frame.margin_bottom = Inches(margin / 2)
    return frame


def _box(slide, name, left, top, width, height, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE):
    box = slide.shapes.add_shape(shape, Inches(left), Inches(top), Inches(width), Inches(height))
    box.name = name
    box._element.remove(box._element.find(qn("p:style")))  # no theme shadow, line or font color
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        box.adjustments[0] = min(0.08 / min(width, height), 0.5)
    if fill is None:
        box.fill.background()
    else:
        box.fill.solid()
        box.fill.fore_color.rgb = fill
    if line is None:
        box.line.fill.background()
    else:
        box.line.color.rgb, box.line.width = line, Pt(1)
    return box


def _text(slide, name, left, top, width, height, paragraphs, size=BODY_PT, color=NAVY, bold=False, gap=0, bullet=False):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    box.name = name
    frame = _frame(box)
    for index, text in enumerate(paragraphs):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        _hebrew(paragraph, text, size, color, bold)
        if index:
            paragraph.space_before = Pt(gap)
        if bullet:
            _bullet(paragraph)
    return box


def _bullet(paragraph):
    properties = paragraph._p.get_or_add_pPr()
    properties.set("marL", str(Inches(0.3)))  # in an RTL paragraph marL is the leading (right) margin
    properties.set("marR", "0")
    properties.set("indent", str(-Inches(0.3)))
    color = properties.makeelement(qn("a:buClr"), {})
    color.append(color.makeelement(qn("a:srgbClr"), {"val": str(TEAL)}))
    font = properties.makeelement(qn("a:buFont"), {"typeface": HEBREW_FONT})
    char = properties.makeelement(qn("a:buChar"), {"char": "•"})
    properties.extend([color, font, char])


def _code_colors(code):
    """Color per character, from the Python tokenizer. Text that is not valid Python stays plain."""
    lines = code.split("\n")
    colors = [[CODE_TEXT] * len(line) for line in lines]
    try:
        for token in tokenize.generate_tokens(io.StringIO(code).readline):
            if token.type == tokenize.COMMENT:
                color = CODE_COMMENT
            elif token.type in (tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1)):
                color = CODE_STRING
            elif token.type == tokenize.NAME and keyword.iskeyword(token.string):
                color = CODE_KEYWORD
            else:
                continue
            for row in range(token.start[0] - 1, token.end[0]):
                first = token.start[1] if row == token.start[0] - 1 else 0
                last = token.end[1] if row == token.end[0] - 1 else len(lines[row])
                colors[row][first:last] = [color] * (last - first)
    except (tokenize.TokenError, SyntaxError, IndexError):
        return lines, [[CODE_TEXT] * len(line) for line in lines]
    return lines, colors


def _code_size(lines, width, height):
    """Font size and panel height for a code panel with at most `height` inches."""
    longest = max(map(len, lines))
    for size in CODE_SIZES:
        needed = len(lines) * size * LINE_HEIGHT / 72 + 0.2
        if needed <= height and longest * MONO_WIDTH * SAFETY * size / 72 <= width - 0.3:
            return size, needed
    return CODE_SIZES[-1], min(needed, height)


def _code(slide, name, left, top, width, height, code, highlight=True):
    """A dark panel, `height` inches at most. Returns the bottom edge of the panel."""
    size, height = _code_size(code.split("\n"), width, height)
    box = _box(slide, name, left, top, width, height, CODE_BG, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    frame = _frame(box, margin=0.15)
    lines, colors = _code_colors(code) if highlight else (code.split("\n"), None)
    for index, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        _direction(paragraph, False, size)
        start = 0
        while start < len(line):
            color, end = colors[index][start] if colors else CODE_TEXT, start + 1
            while end < len(line) and (not colors or colors[index][end] == color):
                end += 1
            run = paragraph.add_run()
            run.text = line[start:end]
            _style(run, size, color, font=CODE_FONT, lang="en-US")
            start = end
        if not line:  # keep the height of an empty line
            end_properties = paragraph._p.makeelement(qn("a:endParaRPr"), {"lang": "en-US", "sz": str(size * 100)})
            paragraph._p.append(end_properties)
    return top + height


def _label(slide, name, left, top, width, text):
    return _text(slide, name, left, top, width, 0.34, [text], size=18, color=TEAL_DARK, bold=True)


# --- templates ---


def _title(slide, content, context):
    _box(slide, "deco-band", SLIDE_W - 0.45, 0, 0.45, SLIDE_H, NAVY)
    _box(slide, "deco-accent", SLIDE_W - 0.55, 0, 0.1, SLIDE_H, TEAL)
    _text(slide, "body-subtitle", LEFT, 3.55, 11.6, 1.1, [content.subtitle], size=24, color=SLATE)
    _text(slide, "body-presenters", LEFT, 5.4, 11.6, 0.8, [content.presenters], size=20)


def _bullets(slide, content, context):
    """Few short points get a larger font and more space between them, so they do not leave half a slide empty."""
    height, count = BOTTOM - TOP - 0.15, len(content.bullets)
    for size in BULLET_SIZES:
        lines = sum(lines_needed([(t, size, False, code) for t, code in spans(b)], (WIDTH - 0.3) * 72) for b in content.bullets)
        spare = 0.9 * height * 72 - lines * size * LINE_HEIGHT
        gap = min(MAX_GAP, int(spare / max(count - 1, 1)))
        if gap >= 16:
            break
    _text(slide, "body-bullets", LEFT, TOP + 0.15, WIDTH, height, content.bullets, size, gap=max(gap, 16), bullet=True)


def _mechanism(slide, content, context):
    top = TOP
    if content.transition:
        strip = _box(slide, "body-transition", LEFT, top, WIDTH, 0.55, MIST, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
        _hebrew(_frame(strip, 0.15, MSO_ANCHOR.MIDDLE).paragraphs[0], content.transition, 18, SLATE)
        top += 0.75
    _text(slide, "body-bullets", 6.4, top, LEFT + WIDTH - 6.4, BOTTOM - top, content.bullets, gap=12, bullet=True)
    _label(slide, "body-api-label", LEFT, top, 5.6, FIXED_LABELS["mechanism"]["body-api-label"])
    _code(slide, "code-api", LEFT, top + 0.42, 5.6, BOTTOM - top - 0.42, content.api)


def _code_example(slide, content, context):
    right, right_width = 7.9, LEFT + WIDTH - 7.9
    _code(slide, "code-main", LEFT, TOP, 7.2, BOTTOM - TOP, content.code)
    _text(slide, "body-takeaway", right, TOP, right_width, 1.25, [content.takeaway], size=18)
    _label(slide, "body-input-label", right, 2.8, right_width, FIXED_LABELS["code"]["body-input-label"])
    output_lines = content.expected_output.count("\n") + 1  # keep room for them, at the smallest size
    room = BOTTOM - 3.16 - 0.51 - (output_lines * CODE_SIZES[-1] * LINE_HEIGHT / 72 + 0.2)
    end = _code(slide, "code-input", right, 3.16, right_width, max(min(INPUT_HEIGHT, room), 1.25), content.input)
    _label(slide, "body-output-label", right, end + 0.15, right_width, OUTPUT_LABELS[content.output_kind])
    _code(slide, "code-output", right, end + 0.51, right_width, BOTTOM - end - 0.51, content.expected_output, highlight=False)


def _outcome(slide, content, context):
    cards = [
        ("result", content.expected_result),
        ("limitation", content.limitation),
        ("use-case", content.use_case),
        ("responsibility", content.developer_responsibility),
    ]
    width, height, gap = (WIDTH - 0.3) / 2, (BOTTOM - TOP - 0.3) / 2, 0.3
    for index, (name, text) in enumerate(cards):
        left = LEFT + (1 - index % 2) * (width + gap)  # first card on the right
        top = TOP + (index // 2) * (height + gap)
        _box(slide, f"deco-card-{name}", left, top, width, height, WHITE, MIST)
        _box(slide, f"deco-edge-{name}", left + width - 0.08, top, 0.08, height, TEAL)
        heading = f"body-{name}-heading"
        _label(slide, heading, left + 0.2, top + 0.15, width - 0.5, FIXED_LABELS["outcome"][heading])
        _text(slide, f"body-{name}", left + 0.2, top + 0.62, width - 0.5, height - 0.75, [text])


def _table(slide, content, context):
    rows, columns = len(content.rows) + 1, len(content.columns)
    height = min(0.75 * rows, BOTTOM - TOP - 0.1)
    graphic = slide.shapes.add_table(rows, columns, Inches(LEFT), Inches(TOP + 0.1), Inches(WIDTH), Inches(height))
    graphic.name = "table"
    table = graphic.table
    for r, values in enumerate([content.columns, *content.rows]):
        # Columns are written physically right to left: the table-level rtl flag is ignored by LibreOffice.
        for c, text in enumerate(reversed(values)):
            cell = table.cell(r, c)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = cell.margin_right = Inches(0.1)
            cell.margin_top = cell.margin_bottom = Inches(0.05)
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY if r == 0 else WHITE if r % 2 else MIST
            head = r == 0 or c == columns - 1
            colors = {"color": WHITE, "code_color": WHITE} if r == 0 else {}
            _hebrew(cell.text_frame.paragraphs[0], text, TABLE_PT, bold=head, **colors)


def _diagram(slide, content, context):
    (_layers if content.style == "layers" else _flow)(slide, content.items)


def _layers(slide, items):
    gap = 0.14
    height = min((BOTTOM - TOP - gap * (len(items) - 1)) / len(items), 1.2)
    for index, item in enumerate(items):  # item 0 is the bottom layer
        top = BOTTOM - (index + 1) * height - index * gap
        inset = index * 0.35
        left, width = LEFT + inset, WIDTH - 2 * inset
        shade = index / max(len(items) - 1, 1)
        fill = RGBColor(*(round(a + (b - a) * shade) for a, b in zip(NAVY, TEAL_DARK)))
        _box(slide, f"deco-layer-{index}", left, top, width, height, fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
        middle = top + height / 2
        _white(slide, f"body-layer-{index}-label", left + width - 4.0, middle, 3.8, height, item.label, 20, True)
        _white(slide, f"body-layer-{index}-detail", left + 0.2, middle, width - 4.4, height, item.detail, 18, False)


def _white(slide, name, left, middle, width, height, text, size, bold):
    box = slide.shapes.add_textbox(Inches(left), Inches(middle - height / 2 + 0.05), Inches(width), Inches(height - 0.1))
    box.name = name
    _hebrew(_frame(box, 0, MSO_ANCHOR.MIDDLE).paragraphs[0], text, size, WHITE, bold, code_color=WHITE)


def _flow(slide, items):
    per_row = len(items) if len(items) <= 3 else (len(items) + 1) // 2
    row_count = (len(items) + per_row - 1) // per_row
    gap, row_gap = 0.55, 0.35
    width = (WIDTH - gap * (per_row - 1)) / per_row
    height = min((BOTTOM - TOP - row_gap * (row_count - 1)) / row_count, 3.4)
    for index, item in enumerate(items):
        row, column = divmod(index, per_row)
        left = LEFT + WIDTH - (column + 1) * width - column * gap  # right to left
        top = TOP + row * (height + row_gap)
        _box(slide, f"deco-step-{index}", left, top, width, height, WHITE, MIST)
        _box(slide, f"deco-step-edge-{index}", left, top, width, 0.08, TEAL)
        _text(slide, f"body-step-{index}-label", left + 0.15, top + 0.2, width - 0.3, 0.68, [f"{RLM}{index + 1}. {item.label}"],
              size=18, color=TEAL_DARK, bold=True)  # fmt: skip
        _text(slide, f"body-step-{index}-detail", left + 0.15, top + 0.92, width - 0.3, height - 1.0, [item.detail], 18)
        if column < per_row - 1 and index < len(items) - 1:
            _box(slide, f"deco-arrow-{index}", left - gap + 0.1, top + height / 2 - 0.16, gap - 0.2, 0.32, TEAL,
                 shape=MSO_SHAPE.LEFT_ARROW)  # fmt: skip


def _sources(slide, content, context):
    """Two columns of titles with links. Titles are English, so the entries are left to right."""
    half = max((len(content.entries) + 1) // 2, 4)
    width = (WIDTH - 0.4) / 2
    for index, source_id in enumerate(content.entries):
        source = context["sources"].get(source_id)
        column, row = divmod(index, half)
        height = (BOTTOM - TOP) / half
        box = slide.shapes.add_textbox(
            Inches(LEFT + column * (width + 0.4)), Inches(TOP + row * height), Inches(width), Inches(height - 0.06)
        )
        box.name = f"source-{index}"
        paragraph = _frame(box).paragraphs[0]
        _direction(paragraph, False, SOURCE_PT)
        tag, title = paragraph.add_run(), paragraph.add_run()
        tag.text = f"[{source_id}] "
        _style(tag, SOURCE_PT, TEAL_DARK, True, lang="en-US")
        title.text = source.title if source else "unknown source"
        _style(title, SOURCE_PT, NAVY, lang="en-US")
        if source:
            title.hyperlink.address = source.url


_TEMPLATES = {
    "title": _title,
    "bullets": _bullets,
    "mechanism": _mechanism,
    "code": _code_example,
    "outcome": _outcome,
    "table": _table,
    "diagram": _diagram,
    "sources": _sources,
}


def footer_number(spec, number: int) -> str:
    """Slide number and the sources the slide cites."""
    return str(number) if spec.kind == "sources" else f"{number}  |  {', '.join(spec.source_ids)}"


def add_slide(prs, spec, number, context):
    """Add one slide to `prs`. `context` holds the source list by ID."""
    slide = prs.slides.add_slide(prs.slide_layouts[5])  # "Title Only": keeps a real title for outline view
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = PAPER

    title, cover = slide.shapes.title, spec.kind == "title"
    title.name = "title"
    title.left, title.width = Inches(LEFT), Inches(11.6 if cover else WIDTH)
    title.top, title.height = Inches(1.9 if cover else 0.45), Inches(1.5 if cover else 0.7)
    frame = _frame(title, 0, MSO_ANCHOR.BOTTOM if cover else MSO_ANCHOR.MIDDLE)
    _hebrew(frame.paragraphs[0], spec.title, 40 if cover else TITLE_PT, bold=True)
    if not cover:
        _box(slide, "deco-rule", LEFT + WIDTH - 2.2, 1.2, 2.2, 0.05, TEAL)

    _TEMPLATES[spec.kind](slide, spec.content, context)

    if not cover:
        label = SECTION_LABELS[spec.section]
        if spec.kind == "code":
            label += f" | {ORIGIN_LABELS[spec.content.code_origin]}"
        _text(slide, "footer-section", 8.4, 6.95, LEFT + WIDTH - 8.4, 0.3, [label], FOOTER_PT, SLATE)
        box = slide.shapes.add_textbox(Inches(LEFT), Inches(6.95), Inches(7.8), Inches(0.3))
        box.name = "footer-number"
        paragraph = _frame(box).paragraphs[0]
        _direction(paragraph, False, FOOTER_PT)
        run = paragraph.add_run()
        run.text = footer_number(spec, number)
        _style(run, FOOTER_PT, SLATE, lang="en-US")

    notes = slide.notes_slide.notes_text_frame
    notes.text = plain(spec.notes)
    for paragraph in notes.paragraphs:
        paragraph.alignment = PP_ALIGN.RIGHT
        paragraph._p.get_or_add_pPr().set("rtl", "1")
    return slide
