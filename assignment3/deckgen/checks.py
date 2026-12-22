"""Deterministic acceptance checks.

`check_outline` looks at the spec before anything is built. `check_pptx` looks only at the file that was
saved and reopened, and compares it with the spec. A model's opinion is never an input here.
"""

import io
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
from pathlib import Path

from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt
from pydantic import BaseModel

from . import examples
from .schema import LEVELS, Outline, Source
from .slides import CODE_FONT, FIXED_LABELS, HEBREW_FONT, ORIGIN_LABELS, OUTPUT_LABELS, SECTION_LABELS, footer_number
from .text import HEBREW, LINE_HEIGHT, MONO_WIDTH, SAFETY, lines_needed, plain

MIN_SLIDES, MAX_SLIDES = 20, 24
MIN_LEVEL_SLIDES = 3
NOTES_WORDS = (20, 60)
# Minimum font size in points by role. Fixed before any deck was generated.
MIN_FONT = {"title": 28, "body": 18, "code": 14, "table": 14, "source": 14, "footer": 12}
MAX_BULLET_CHARS = 160
CONTENT_BOTTOM = Inches(6.9)  # the footer starts below this line
TOLERANCE = Pt(1)
CODE_FIELDS = {"code", "input", "expected_output", "api"}
# Unfinished text. `todo`, `[add]` and `{{topic}}` are also valid content here (`write_todos`, a list of tools,
# a prompt template), so prose and code have different rules, and only clear leftovers match.
_ANYWHERE = (
    r"(?i:lorem ipsum)"
    r"|<(?i:your|insert|enter|add)[\s_-][^<>\n]*>"
    r"|\[\s*(?i:insert|your|add|fill|enter)\s+(?!(?:for|if|else|or|and|in|is|not)\b)[A-Za-z\u05d0-\u05ea][^\]\n]*\]"
    r"|\[\s*(?:להשלים|השלימו|השלם|הכנס|הכניסו)\b[^\]\n]*\]"
    r"|\A\s*(?:\.{3}|…|TODO|TBD|FIXME)\s*\Z"
)
_PROSE_LEFTOVER = re.compile(
    _ANYWHERE + r"|(?<![A-Za-z0-9_])(?:TODO|XXX|(?i:tbd|fixme))(?![A-Za-z0-9])"
    r"|\A\s*(?i:todo|placeholder)\s*:"
    r"|\A\s*(?i:placeholder(?: text)?)\s*\Z"
    r"|\A\s*<[\w \-]+>\s*\Z"
    r"|\{\{[^{}]*\}\}"
)
_CODE_LEFTOVER = re.compile(_ANYWHERE + r"|#\s*(?:(?:TODO|FIXME|XXX|TBD)\b|(?i:todo|fixme)\s*:|(?i:your|insert)\b[^\n]*\b(?i:here)\b)")
NEEDS_MODEL = "needs a model"  # as `examples.not_measurable` says it
RAN_WITH_FAKE = f"{NEEDS_MODEL}; the code ran with a fake model"
# The main components of each level, as the assignment lists them. "Message" is part of AIMessage, HumanMessage, ToolMessage
MAIN_COMPONENTS = {
    "building_blocks": ("ChatOpenAI", "Message", "@tool"),
    "orchestration": ("StateGraph",),
    "agent": ("create_agent",),
    "harness": ("create_deep_agent",),
}
ROUTING = "add_conditional_edges"  # must be called in the code of level 2: that code runs, so its routing function exists
ROOM = dict.fromkeys(("code-input", "code-output"), "; at most 7 lines each, and 11 lines of input and output together")
CONTENT_KINDS = {"bullets", "mechanism", "code", "outcome", "table", "diagram"}


class Check(BaseModel):
    group: str
    name: str
    passed: bool
    details: list[str] = []
    info: str = ""
    not_checked: list[str] = []  # slides (or levels) that this check could not check
    accepted: list[str] = []  # slides whose example is an illustration and did not run to its end


def _check(group: str, name: str, problems: list[str], info: str = "", not_checked: list[str] | None = None) -> Check:
    return Check(group=group, name=name, passed=not problems, details=problems, info=info, not_checked=not_checked or [])


def leftover(text: str, code: bool = False) -> str | None:
    """The first piece of unfinished text, or None. Prose may mention a real term such as `TODO` in backticks."""
    without_spans = re.sub(r"`[^`]*`", " ", text)
    if code or not without_spans.strip():  # a text that is only a code span follows the rules of code
        match = _CODE_LEFTOVER.search(plain(text))
    else:
        match = _PROSE_LEFTOVER.search(without_spans)
    return match.group(0).strip() if match else None


# --- the spec ---


def check_outline(outline: Outline, sources: dict[str, Source], coverage: bool = True) -> list[Check]:
    checks = _coverage(outline) if coverage else []
    return checks + _completeness(outline, sources)


def _coverage(outline: Outline) -> list[Check]:
    slides, count = outline.slides, len(outline.slides)
    problems = [] if MIN_SLIDES <= count <= MAX_SLIDES else [f"{count} slides; {MIN_SLIDES}-{MAX_SLIDES} are required"]
    checks = [_check("coverage", "slide_count", problems)]

    problems = []
    for level in LEVELS:
        kinds = Counter(slide.kind for slide in slides if slide.section == level and slide.kind in CONTENT_KINDS)
        if not kinds:
            problems.append(f"level '{level}' is missing")
            continue
        if kinds.total() < MIN_LEVEL_SLIDES:
            problems.append(f"level '{level}' has {kinds.total()} content slides; at least {MIN_LEVEL_SLIDES} are required")
        problems += [f"level '{level}' has no '{kind}' slide" for kind in ("mechanism", "code", "outcome") if not kinds[kind]]
    checks.append(_check("coverage", "four_levels", problems))

    problems = []
    for level, names in MAIN_COMPONENTS.items():
        shown = " ".join(slide.content.model_dump_json() for slide in slides if slide.section == level)
        problems += [f"level '{level}': `{name}` is never shown; explain it on a slide of this level" for name in names if shown and name not in shown]
    codes = [slide.content.code for slide in slides if slide.section == "orchestration" and slide.kind == "code"]
    level_2 = [] if any(examples.syntax_error(code) for code in codes) else codes  # reported by the syntax check
    if level_2 and not any(examples.calls(code, ROUTING) for code in level_2):
        problems.append(f"level 'orchestration': the code slide never calls `{ROUTING}`; define a routing function there and use it")
    absent = [f"level '{level}'" for level in MAIN_COMPONENTS if all(slide.section != level for slide in slides)]
    absent += ["level 'orchestration'"] if not level_2 else []
    checks.append(_check("coverage", "main_components", problems, not_checked=absent))

    sequence = [level for level, _ in groupby(slide.section for slide in slides if slide.section in LEVELS)]
    expected = [level for level in LEVELS if level in sequence]
    problems = [] if sequence == expected else [f"the levels are not in teaching order: {' > '.join(sequence)}"]
    for slide in slides:
        if slide.kind == "mechanism" and slide.section in LEVELS[1:] and not slide.content.transition:
            problems.append(f"{slide.id}: the transition from the previous level is missing")
    checks.append(_check("coverage", "order_and_transitions", problems))

    def has(kind, test=lambda slide: True):
        return any(slide.kind == kind and test(slide) for slide in slides)

    required = {
        "a title slide first": slides[0].kind == "title",
        "learning goals (bullets, purpose 'goals')": has("bullets", lambda s: s.content.purpose == "goals"),
        "a summary (bullets, purpose 'summary')": has("bullets", lambda s: s.content.purpose == "summary"),
        "an architecture diagram (style 'layers', 4 layers)": has(
            "diagram", lambda s: s.content.style == "layers" and len(s.content.items) == len(LEVELS)
        ),
        "a comparison table with a row per level": has(
            "table", lambda s: s.section == "comparison" and len(s.content.rows) >= len(LEVELS)
        ),
        "a slide about how the deck was created (section 'process')": any(s.section == "process" for s in slides),
        "a source list": has("sources"),
    }
    checks.append(_check("coverage", "required_parts", [f"missing: {name}" for name, found in required.items() if not found]))
    return checks


def _strings(value, field: str = "") -> list[tuple[str, str]]:
    """(field name, text) of every string in a nested structure."""
    if isinstance(value, str):
        return [(field, value)]
    if isinstance(value, dict):
        return [pair for name, item in value.items() for pair in _strings(item, name)]
    if isinstance(value, list):
        return [pair for item in value for pair in _strings(item, field)]
    return []


def _completeness(outline: Outline, sources: dict[str, Source]) -> list[Check]:
    slides = outline.slides
    repeated = [slide_id for slide_id, count in Counter(s.id for s in slides).items() if count > 1]
    checks = [_check("completeness", "unique_ids", [f"ID '{slide_id}' is used more than once" for slide_id in repeated])]

    problems = []
    for slide in slides:
        words = len(slide.notes.split())
        if slide.kind in CONTENT_KINDS and not NOTES_WORDS[0] <= words <= NOTES_WORDS[1]:
            problems.append(f"{slide.id}: the notes have {words} words; {NOTES_WORDS[0]}-{NOTES_WORDS[1]} are required")
        if not HEBREW.search(slide.notes):
            problems.append(f"{slide.id}: the notes are not in Hebrew")
        elif len(re.sub(r"https?://\S+", "", slide.notes).split()) < words / 2:
            problems.append(f"{slide.id}: the notes are mostly URLs")
    checks.append(_check("completeness", "speaker_notes", problems))

    listed = {entry for slide in slides if slide.kind == "sources" for entry in slide.content.entries}
    problems = []
    for slide in slides:
        for source_id in [*slide.source_ids, *(slide.content.entries if slide.kind == "sources" else [])]:
            if source_id not in sources:
                problems.append(f"{slide.id}: unknown source '{source_id}'")
            elif source_id not in listed:
                problems.append(f"{slide.id}: source '{source_id}' does not appear on the sources slide")
    checks.append(_check("completeness", "sources", sorted(set(problems))))

    problems = []
    for slide in slides:
        for field, text in _strings(slide.model_dump(include={"title", "notes", "content"})):
            if found := leftover(text, code=field in CODE_FIELDS):
                problems.append(f"{slide.id}: unfinished text '{found}' in {field}; if it is a real term, put it in backticks")
    checks.append(_check("completeness", "no_placeholders", sorted(set(problems))))

    problems = []
    for slide in slides:
        for bullet in getattr(slide.content, "bullets", []):
            if len(plain(bullet)) > MAX_BULLET_CHARS:
                problems.append(f"{slide.id}: a bullet has {len(plain(bullet))} characters; the limit is {MAX_BULLET_CHARS}")
        if slide.kind == "table" and any(len(row) != len(slide.content.columns) for row in slide.content.rows):
            problems.append(f"{slide.id}: every table row must have {len(slide.content.columns)} cells")
    checks.append(_check("completeness", "density_and_tables", problems))
    return checks


def check_examples(outline: Outline, catalog: Path) -> list[Check]:
    """Syntax of all the code; execution of every example that can run locally with a stable output."""
    syntax, runs, programs, with_model, skipped, not_run = [], [], [], [], [], []
    for slide in outline.slides:
        parts = {"mechanism": ["api"], "code": ["code", "input"]}.get(slide.kind, [])
        broken = [(part, error) for part in parts if (error := examples.syntax_error(getattr(slide.content, part)))]
        syntax += [f"{slide.id}: {part}: {error}" for part, error in broken]
        for part in set(parts) - {part for part, _ in broken}:
            for name in examples.tools_without_description(getattr(slide.content, part)):
                syntax.append(f"{slide.id}: {part}: the @tool function {name} needs a docstring; LangChain refuses it without one")
        if slide.kind != "code":
            continue
        try:
            program = examples.assemble(outline, slide.id)
        except ValueError as error:
            syntax.append(f"{slide.id}: {error}")
            not_run.append(slide.id)
            continue
        if len(set(slide.content.depends_on)) != len(slide.content.depends_on):
            syntax.append(f"{slide.id}: depends_on repeats a slide")
        if broken:
            not_run.append(slide.id)
            continue
        measured = slide.content.output_kind == "measured"
        if error := examples.syntax_error(program):
            runs.append(f"{slide.id}: not executed: the code it depends on is not valid: {error}")
        elif not measured and (names := examples.undefined_names(program)):
            runs.append(
                f"{slide.id}: the example uses {', '.join(names)} and never defines or imports it; import it, define it, "
                "or add the slide that defines it to depends_on"
            )
        elif not measured and examples.not_measurable(program) == NEEDS_MODEL:
            if len(outline.slides) > MAX_SLIDES:
                skipped.append(f"{slide.id}: {NEEDS_MODEL}; not tried: the outline has too many slides")
                not_run.append(slide.id)
            elif reason := examples.no_fake_run(program):
                skipped.append(f"{slide.id}: {NEEDS_MODEL}; not tried: {reason}")
            else:
                with_model.append((slide, program))
        elif not measured and (reason := examples.not_measurable(program)):
            skipped.append(f"{slide.id}: {reason}")
        elif len(outline.slides) > MAX_SLIDES:
            runs.append(f"{slide.id}: not executed: the outline has too many slides")
        elif reason := examples.unsafe_reason(program):
            runs.append(f"{slide.id}: not executed: {reason}; change the code, or label the output 'illustration'")
        elif reason := examples.changes_between_runs(program):
            runs.append(f"{slide.id}: not executed: {reason}; use a seed or a fixed date, or label it 'illustration'")
        else:
            programs.append((slide, program))
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(lambda item: _run_example(*item, catalog), programs)
        results = [*results, *pool.map(lambda item: _try_with_fake_model(*item, catalog), with_model)]
    for (slide, _), (problem, reason) in zip(programs + with_model, results):
        runs += [f"{slide.id}: {problem}"] if problem else []
        skipped += [f"{slide.id}: {reason}"] if reason else []
    measured = sum(slide.content.output_kind == "measured" for slide, _ in programs)
    accepted = [item.split(": ")[0] for item in skipped if not item.endswith(RAN_WITH_FAKE)]
    info = f"{measured} measured examples executed; {len(skipped)} illustrations accepted without a measured output"
    info += f" ({'; '.join(skipped)})" if skipped else ""
    ran = _check("completeness", "measured_examples", runs, info, not_run)
    ran.accepted = [slide_id for slide_id in accepted if slide_id not in not_run]
    return [_check("completeness", "code_syntax", syntax), ran]


def _try_with_fake_model(slide, program: str, catalog: Path) -> tuple[str | None, str | None]:
    """The code must run and print something. Its output stays an illustration: no real model was asked.

    A failure that may come from the fixed answers of the fake model is reported and is not a defect.
    """
    succeeded, output = examples.run_program(program, catalog, fake_model=True)
    if not succeeded and examples.NEEDS_SERVICE.search(output):
        return None, f"{NEEDS_MODEL}; not tried: needs another service"
    if not succeeded and examples.depends_on_the_answer(output):
        return None, f"{NEEDS_MODEL}; not confirmed: with a fake model it stopped at a step that may depend on the real answer: {output}"
    if not succeeded:
        missing_key = "KeyError" in output and "create_deep_agent" in output
        hint = "; every sub-agent needs `name`, `description` and `system_prompt`" if missing_key else ""
        return f"the example fails even with a fake model in place of the real one: {output}{hint}", None
    if examples.prints_raw_blocks(program, output):
        return "with this model `.content` is a list of blocks, so the example prints the raw list; print `.text` of the message", None
    if not output.strip() and examples.prints(program):
        return None, f"{NEEDS_MODEL}; not confirmed: it printed nothing with a fake model, and that may depend on the real answer"
    if not output.strip():
        return "the slide shows an output, but the example prints nothing; print it in `input`", None
    return None, RAN_WITH_FAKE


def _run_example(slide, program: str, catalog: Path) -> tuple[str | None, str | None]:
    """Run one example and compare. Returns (problem, reason why an illustration is accepted).

    A second run tells a wrong output from an output that changes.
    """
    measured = slide.content.output_kind == "measured"
    succeeded, output = examples.run_program(program, catalog)
    if not succeeded and examples.NEEDS_SERVICE.search(output):
        return (f"needs a service, so label it 'illustration': {output}", None) if measured else (None, "needs a service")
    if not succeeded:
        return f"the example failed: {output}", None
    real = examples.normalize(output)
    matches = real == examples.normalize(slide.content.expected_output)
    if measured and matches and not examples.not_measurable(program):
        return None, None
    again, second = examples.run_program(program, catalog)
    if not again or examples.normalize(second) != real:
        problem = "the output changes between runs; print a stable value, or label it 'illustration'"
        return (problem, None) if measured else (None, "its output changes between runs")
    if not measured:
        return f"this example runs locally, so its output must be 'measured'. The real output is:\n{real[:400]}", None
    return (None if matches else f"expected_output does not match the real output, which is:\n{real[:400]}"), None


# --- the saved file ---


def _role(name: str) -> str:
    return name.split("-")[0]


def _paragraphs(shape):
    if shape.has_text_frame:
        yield from shape.text_frame.paragraphs
    elif shape.has_table:
        for row in shape.table.rows:
            for cell in row.cells:
                yield from cell.text_frame.paragraphs


def _shape_text(shape) -> str:
    return plain("\n".join("".join(run.text for run in p.runs) for p in _paragraphs(shape)))


def _runs(paragraph):
    for run in paragraph.runs:
        size = run.font.size.pt if run.font.size else 0
        yield run.text, size, bool(run.font.bold), run.font.name == CODE_FONT


def _height(paragraphs, width_pt: float) -> float:
    """Estimated height in points of paragraphs wrapped to a width."""
    total = 0.0
    for index, paragraph in enumerate(paragraphs):
        runs = list(_runs(paragraph))
        properties = paragraph._p.pPr
        margin = Emu(int(properties.get("marL", 0))).pt if properties is not None else 0
        end = paragraph._p.find(qn("a:endParaRPr"))
        empty = int(end.get("sz", 1800)) / 100 if end is not None else 18
        size = max((run[1] for run in runs), default=empty)
        total += lines_needed(runs, width_pt - margin) * size * LINE_HEIGHT
        if index and paragraph.space_before:
            total += paragraph.space_before.pt
    return total


def _overflow(shape) -> str | None:
    if shape.has_table:
        table, bottom = shape.table, shape.top
        for row in table.rows:
            needed = 0.0
            for cell, column in zip(row.cells, table.columns):
                inner = Emu(column.width - cell.margin_left - cell.margin_right).pt
                needed = max(needed, _height(cell.text_frame.paragraphs, inner) + Emu(cell.margin_top + cell.margin_bottom).pt)
            bottom += max(row.height, Pt(needed))  # a row grows to fit its text
        if bottom > CONTENT_BOTTOM + TOLERANCE:
            return f"the table needs {Emu(bottom - shape.top).inches:.1f} in and has {Emu(CONTENT_BOTTOM - shape.top).inches:.1f} in"
        return None
    frame = shape.text_frame
    width = Emu(shape.width - frame.margin_left - frame.margin_right).pt
    available = Emu(shape.height - frame.margin_top - frame.margin_bottom).pt
    if _role(shape.name) == "code":  # first: a long line also makes the text higher, and the fix is different
        long, size = [], 0
        for number, paragraph in enumerate(frame.paragraphs, 1):
            runs = list(_runs(paragraph))
            if lines_needed(runs, width) > 1:
                long.append(f"line {number} has {len(paragraph.text)} characters")
                size = runs[0][1]
        if long:  # all of them, and the room for more lines, so that one repair is enough
            fits = int(width / (size * MONO_WIDTH * SAFETY))
            return f"{', '.join(long)} and at most {fits} fit; split inside parentheses, or shorten{ROOM.get(shape.name, '')}"
    needed = _height(frame.paragraphs, width)
    if needed > available + 1:
        if shape.name == "footer-number":  # the text comes from `source_ids`: shorter slide text would not help
            return "the IDs of the sources do not fit in one line; keep only the sources that support this slide in `source_ids`"
        lines = f" ({len(frame.paragraphs)} lines; use fewer){ROOM.get(shape.name, '')}" if _role(shape.name) == "code" else "; shorten it"
        return f"the text needs about {needed / 72:.1f} in of height and has {available / 72:.1f} in{lines}"
    return None


def expected_texts(spec, sources: dict[str, Source], number: int) -> dict[str, str]:
    """What every shape with text on a slide must say, derived from the spec only."""
    content, kind = spec.content, spec.kind
    texts = {"title": spec.title, "footer-section": SECTION_LABELS[spec.section], "footer-number": footer_number(spec, number)}
    texts |= FIXED_LABELS.get(kind, {})
    if kind == "title":
        texts = {"title": spec.title, "body-subtitle": content.subtitle, "body-presenters": content.presenters}
    elif kind == "bullets":
        texts["body-bullets"] = "\n".join(content.bullets)
    elif kind == "mechanism":
        texts |= {"body-bullets": "\n".join(content.bullets), "code-api": content.api}
        if content.transition:
            texts["body-transition"] = content.transition
    elif kind == "code":
        texts |= {
            "body-takeaway": content.takeaway,
            "code-main": content.code,
            "code-input": content.input,
            "code-output": content.expected_output,
            "body-output-label": OUTPUT_LABELS[content.output_kind],
            "footer-section": f"{SECTION_LABELS[spec.section]} | {ORIGIN_LABELS[content.code_origin]}",
        }
    elif kind == "outcome":
        texts |= {
            "body-result": content.expected_result,
            "body-limitation": content.limitation,
            "body-use-case": content.use_case,
            "body-responsibility": content.developer_responsibility,
        }
    elif kind == "table":
        texts["table"] = "\n".join(cell for row in [content.columns, *content.rows] for cell in reversed(row))
    elif kind == "diagram":
        name = "layer" if content.style == "layers" else "step"
        for index, item in enumerate(content.items):
            number = "" if name == "layer" else f"{index + 1}. "
            texts |= {f"body-{name}-{index}-label": number + item.label, f"body-{name}-{index}-detail": item.detail}
    elif kind == "sources":
        for index, source_id in enumerate(content.entries):
            texts[f"source-{index}"] = f"[{source_id}] {sources[source_id].title if source_id in sources else '?'}"
    return {name: plain(text) for name, text in texts.items()}


def check_pptx(path: Path, outline: Outline, sources: dict[str, Source]) -> list[Check]:
    """Reopen the saved file and check it. An unreadable file is a failed check, not an exception."""
    try:
        prs = Presentation(str(path))
        slides = list(prs.slides)
    except Exception as error:  # python-pptx raises many types for a damaged package
        return [_check("file", "reopens", [f"the file cannot be opened: {type(error).__name__}"])]
    checks = [_check("file", "reopens", [])]
    expected = len(outline.slides)
    problems = [] if len(slides) == expected else [f"the file has {len(slides)} slides and the outline has {expected}"]
    checks.append(_check("file", "slide_count_matches", problems))

    text: list[str] = []
    for number, (slide, spec) in enumerate(zip(slides, outline.slides), 1):
        if slide.shapes.title is None:
            text.append(f"{spec.id}: the slide has no title placeholder")
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        if plain(notes) != plain(spec.notes):
            text.append(f"{spec.id}: the speaker notes were not written as specified")
        shapes = {shape.name: shape for shape in slide.shapes}
        wanted = expected_texts(spec, sources, number)
        text += [f"{spec.id}: {name} is missing from the slide" for name in wanted if name not in shapes]
        for shape in slide.shapes:
            found = _shape_text(shape)
            if shape.name in wanted and found != wanted[shape.name]:
                text.append(f"{spec.id}: {shape.name} was not written as specified")
            elif shape.name not in wanted and found.strip():  # also a leftover placeholder prompt
                text.append(f"{spec.id}: {shape.name} has text that is not in the outline")
        for index, source_id in enumerate(spec.content.entries if spec.kind == "sources" else []):
            runs = [run for p in _paragraphs(shapes[f"source-{index}"]) for run in p.runs] if f"source-{index}" in shapes else []
            if source_id in sources and sources[source_id].url not in [run.hyperlink.address for run in runs]:
                text.append(f"{spec.id}: the link of '{source_id}' was not written")
        if any(shape.is_placeholder and not _shape_text(shape).strip() for shape in slide.shapes):
            text.append(f"{spec.id}: the slide has an empty placeholder")
    checks.append(_check("file", "text_matches", text))
    return checks + _layout(prs, slides, outline)


def check_layout(content: bytes, outline: Outline) -> list[Check]:
    """The layout checks of a deck that was not saved, so one report can name all the defects of a rejected outline."""
    prs = Presentation(io.BytesIO(content))
    return _layout(prs, list(prs.slides), outline)


def _layout(prs, slides, outline: Outline) -> list[Check]:
    bounds, overlap, overflow, direction, fonts = [], [], [], [], []
    for slide, spec in zip(slides, outline.slides):
        texts = []
        for shape in slide.shapes:
            where = f"{spec.id}: {shape.name}"
            right, bottom = shape.left + shape.width, shape.top + shape.height
            if min(shape.left, shape.top) < 0 or right > prs.slide_width + TOLERANCE or bottom > prs.slide_height + TOLERANCE:
                bounds.append(f"{where} is outside the slide")
            if not (shape.has_text_frame or shape.has_table) or not _shape_text(shape).strip():
                continue
            texts.append(shape)
            if problem := _overflow(shape):
                overflow.append(f"{where}: {problem}")
            role = _role(shape.name)
            if role not in MIN_FONT:
                fonts.append(f"{where}: text in a shape with an unknown role")
                continue
            for paragraph in _paragraphs(shape):
                if not paragraph.text.strip():
                    continue
                properties = paragraph._p.pPr
                rtl = properties is not None and properties.get("rtl") == "1"
                if role == "code":
                    if rtl or paragraph.alignment != PP_ALIGN.LEFT:
                        direction.append(f"{where}: code must be left to right and left aligned")
                elif HEBREW.search(paragraph.text) and not (rtl and paragraph.alignment == PP_ALIGN.RIGHT):
                    direction.append(f"{where}: Hebrew text must be RTL and right aligned")
                for run in paragraph.runs:
                    size = run.font.size.pt if run.font.size else 0
                    if size < MIN_FONT[role]:
                        fonts.append(f"{where}: {size:g} pt text; the minimum for {role} is {MIN_FONT[role]} pt")
                    if role == "code" and run.font.name != CODE_FONT:
                        fonts.append(f"{where}: code must use {CODE_FONT}")
                    elif run.font.name not in (HEBREW_FONT, CODE_FONT):
                        fonts.append(f"{where}: unexpected font {run.font.name}")
                    complex_font = run._r.rPr.find(qn("a:cs")) if run._r.rPr is not None else None
                    if HEBREW.search(run.text) and role != "code":
                        if complex_font is None or complex_font.get("typeface") not in (HEBREW_FONT, CODE_FONT):
                            fonts.append(f"{where}: the Hebrew font is not set")
        for index, first in enumerate(texts):
            for second in texts[index + 1 :]:
                across = min(first.left + first.width, second.left + second.width) - max(first.left, second.left)
                down = min(first.top + first.height, second.top + second.height) - max(first.top, second.top)
                if across > TOLERANCE and down > TOLERANCE:
                    overlap.append(f"{spec.id}: {first.name} and {second.name} overlap")
    unique = lambda items: list(dict.fromkeys(items))  # noqa: E731
    return [
        _check("layout", "drawn", []),
        _check("layout", "within_bounds", unique(bounds)),
        _check("layout", "no_overlap", unique(overlap)),
        _check("layout", "text_fits", unique(overflow)),
        _check("layout", "text_direction", unique(direction)),
        _check("layout", "fonts", unique(fonts)),
    ]
