"""Every acceptance check must fail on a deck or a spec with exactly that defect."""

import pytest
from conftest import PROJECT, find
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt
from pydantic import ValidationError

from deckgen.builder import load_sources, render
from deckgen.checks import check_outline, check_pptx, expected_texts
from deckgen.schema import Brief, Outline

SOURCES = load_sources(PROJECT / "workspace")


def failed_spec(spec: dict) -> dict[str, list[str]]:
    return {c.name: c.details for c in check_outline(Outline.model_validate(spec), SOURCES) if not c.passed}


def test_the_synthetic_outline_passes(outline):
    assert failed_spec(outline) == {}


def drop(spec, *ids):
    spec["slides"] = [slide for slide in spec["slides"] if slide["id"] not in ids]


@pytest.mark.parametrize(
    "check, change",
    [
        ("slide_count", lambda s: drop(s, "compare-choice")),
        ("four_levels", lambda s: drop(s, "harness-outcome")),
        ("four_levels", lambda s: find(s, "agent-code").update(section="process")),
        ("order_and_transitions", lambda s: find(s, "agent-mechanism")["content"].update(transition=None)),
        ("order_and_transitions", lambda s: s["slides"].insert(3, s["slides"].pop(6))),
        ("required_parts", lambda s: find(s, "open-goals")["content"].update(purpose="explain")),
        ("required_parts", lambda s: find(s, "open-layers")["content"].update(style="flow")),
        ("required_parts", lambda s: find(s, "compare-table")["content"]["rows"].pop()),
        ("required_parts", lambda s: find(s, "process-flow").update(section="closing")),
        ("unique_ids", lambda s: find(s, "agent-code").update(id="harness-code")),
        ("speaker_notes", lambda s: find(s, "agent-code").update(notes="קצר מדי")),
        ("speaker_notes", lambda s: find(s, "agent-code").update(notes="מקור " + "https://example.org/a " * 25)),
        ("speaker_notes", lambda s: find(s, "agent-code").update(notes="word " * 30)),
        ("sources", lambda s: find(s, "agent-code").update(source_ids=["NOPE"])),
        ("sources", lambda s: find(s, "closing-sources")["content"]["entries"].remove("LAB1")),
        ("no_placeholders", lambda s: find(s, "agent-outcome")["content"].update(limitation="TODO להשלים")),
        ("order_and_transitions", lambda s: s["slides"].insert(14, s["slides"].pop(5))),
        ("density_and_tables", lambda s: find(s, "open-goals")["content"].update(bullets=["א" * 200, "ב"])),
        ("density_and_tables", lambda s: find(s, "compare-table")["content"]["rows"][0].pop()),
    ],
)
def test_spec_defects_are_found(outline, check, change):
    change(outline)
    assert check in failed_spec(outline)


LEFTOVERS = ["TODO", "todo: להשלים", "TODO_LATER", "Lorem ipsum dolor", "Placeholder", "<YOUR TEXT>", "<your text>"]
LEFTOVERS += ["[insert text]", "[להשלים]", "...", "{{name}}", "tbd", "FIXME", "<title>", "`TODO`", "`<your key>`", "כאן יבוא TODO בהמשך"]


@pytest.mark.parametrize("text", LEFTOVERS)
def test_leftovers_are_found_in_any_case(outline, text):
    find(outline, "agent-outcome")["content"]["limitation"] = text
    assert "no_placeholders" in failed_spec(outline)


REAL_CONTENT = ["הכלי `write_todos` מתעד תוכנית.", "המפתח `todos` במצב", "`list[str]` ו-`a < b`", "המשך יבוא..."]
REAL_CONTENT += ["הסוכן מנהל רשימת todo ומעדכן אותה", "רשימת todo: תוכנית העבודה", "הבדיקות מחפשות placeholders ו-`TODO` שנשארו"]
REAL_CONTENT += ["`tools = [add, multiply]`", "התבנית `{{topic}}` מקבלת ערך", "todos", "`{{topic}}`", "`<thread_id>`", "רשימת `TODO` של הסוכן"]


@pytest.mark.parametrize("text", REAL_CONTENT)
def test_real_names_are_not_leftovers(outline, text):
    find(outline, "agent-outcome")["content"]["limitation"] = text
    assert "no_placeholders" not in failed_spec(outline)


REAL_CODE = [
    "tools = [add]",
    "tools = [add, multiply]",
    "names = [add for add in tools]",
    "for todo in result['todos']:\n    print(todo['content'])",
    "from langchain.agents.middleware.todo import TodoListMiddleware",
    "prompt = 'Plan your work with your todo tool'",
    "if 0 < len(text) and limit > 5:\n    pass",
    "x = 1\nprint(f'{{\"id\": {x}}}')",
    "template = 'Explain {{topic}}'",
    "class State(TypedDict):\n    ...",
    "status = 'TODO'",
    "if x < add and y > 2:\n    pass",
]


@pytest.mark.parametrize("code", REAL_CODE)
def test_real_code_is_not_a_leftover(outline, code):
    find(outline, "agent-code")["content"]["code"] = code
    assert "no_placeholders" not in failed_spec(outline)


@pytest.mark.parametrize("code", ["# TODO finish", "x = 1  # todo: finish", "name = '<your name>'", "x = '[insert text]'", "...", "# FIXME", "k = '<your-api-key>'", "# Your code here"])
def test_leftovers_in_code_are_found(outline, code):
    find(outline, "agent-code")["content"]["code"] = code
    assert "no_placeholders" in failed_spec(outline)


@pytest.mark.parametrize("value", ["``", "\u200e", " `\u200f` ", "\u200b"])
def test_text_with_nothing_to_see_is_rejected(outline, value):
    find(outline, "agent-outcome")["content"]["limitation"] = value
    with pytest.raises(ValidationError, match="limitation"):
        Outline.model_validate(outline)


@pytest.mark.parametrize("field", ["code", "input", "expected_output"])
@pytest.mark.parametrize("value", [" ", "\n\n", "a = 1\x0b"])
def test_blank_or_broken_code_is_rejected(outline, field, value):
    find(outline, "agent-code")["content"][field] = value
    with pytest.raises(ValidationError, match=field):
        Outline.model_validate(outline)


def test_line_breaks_are_rejected_in_text_and_normalized_in_code(outline):
    find(outline, "agent-code")["content"]["code"] = "a = 1\r\nif a:\r\n\tb = 2  \r\n"
    assert next(s for s in Outline.model_validate(outline).slides if s.id == "agent-code").content.code == "a = 1\nif a:\n    b = 2"
    find(outline, "agent-outcome")["content"]["limitation"] = "שורה\nשורה"
    with pytest.raises(ValidationError, match="single line"):
        Outline.model_validate(outline)


def test_brief_range():
    brief = {"audience": "a", "goals": ["b"], "scenario": "c", "language": "he", "allowed_sources": ["LAB1"], "presenters": ["x"]}
    Brief.model_validate({**brief, "slide_count_min": 20, "slide_count_max": 24})
    with pytest.raises(ValidationError):
        Brief.model_validate({**brief, "slide_count_min": 24, "slide_count_max": 20})


# --- defects injected into a saved file ---


@pytest.fixture
def deck(tmp_path, outline):
    """Build a good deck, damage it through python-pptx, and return the failed checks of the saved file."""
    spec = Outline.model_validate(outline)
    path = tmp_path / "deck.pptx"
    path.write_bytes(render(spec, SOURCES))
    ids = [slide["id"] for slide in outline["slides"]]

    def damage(change=None) -> dict[str, list[str]]:
        prs = Presentation(str(path))
        if change:
            change(lambda slide_id, name: next(s for s in prs.slides[ids.index(slide_id)].shapes if s.name == name), prs)
            prs.save(str(path))
        return {c.name: c.details for c in check_pptx(path, spec, SOURCES) if not c.passed}

    return damage


def test_a_good_file_passes(deck):
    assert deck() == {}


def test_every_content_shape_is_compared_with_the_spec(deck, outline):
    """Remove all the content shapes at once: each of them must be reported."""
    expected = {
        (slide.id, name)
        for number, slide in enumerate(Outline.model_validate(outline).slides, 1)
        for name in expected_texts(slide, SOURCES, number)
        if name != "title"
    }

    def remove(get, prs):
        for slide in prs.slides:
            for shape in [s for s in slide.shapes if s.name != "title"]:
                shape._element.getparent().remove(shape._element)

    details = deck(remove)["text_matches"]
    assert {(d.split(": ")[0], d.split(": ")[1].split(" is missing")[0]) for d in details if "is missing" in d} == expected


def test_no_content_shape_is_left_out_of_the_comparison(tmp_path, outline):
    """Every text the builder writes is known to the check."""
    spec = Outline.model_validate(outline)
    path = tmp_path / "deck.pptx"
    path.write_bytes(render(spec, SOURCES))
    for number, (slide, slide_spec) in enumerate(zip(Presentation(str(path)).slides, spec.slides), 1):
        written = {s.name for s in slide.shapes if (s.has_text_frame and s.text_frame.text.strip()) or s.has_table}
        assert written == set(expected_texts(slide_spec, SOURCES, number))


def move(shape, **position):
    for name, value in position.items():
        setattr(shape, name, value)


def set_rtl(shape, value):
    shape.text_frame.paragraphs[0]._p.pPr.set("rtl", value)


@pytest.mark.parametrize(
    "check, change",
    [
        ("text_matches", lambda get, prs: setattr(get("agent-code", "title").text_frame.paragraphs[0].runs[0], "text", "אחר")),
        ("text_matches", lambda get, prs: setattr(prs.slides[4].notes_slide.notes_text_frame, "text", "")),
        ("text_matches", lambda get, prs: setattr(get("agent-code", "code-main").text_frame.paragraphs[0].runs[0], "text", "x")),
        ("text_matches", lambda get, prs: setattr(get("agent-code", "code-output").text_frame.paragraphs[0].runs[0], "text", "WRONG")),
        ("text_matches", lambda get, prs: setattr(get("compare-table", "table").table.cell(1, 1), "text", "אחר")),
        ("text_matches", lambda get, prs: setattr(get("agent-code", "footer-number").text_frame.paragraphs[0].runs[0], "text", "1")),
        ("text_matches", lambda get, prs: setattr(get("agent-code", "body-input-label").text_frame.paragraphs[0].runs[0], "text", "x")),
        ("text_matches", lambda get, prs: setattr(get("agent-outcome", "deco-card-result").text_frame, "text", "TODO")),
        (
            "text_matches",
            lambda get, prs: setattr(
                get("closing-sources", "source-0").text_frame.paragraphs[0].runs[1].hyperlink, "address", "https://example.org"
            ),
        ),
        ("within_bounds", lambda get, prs: move(get("agent-outcome", "body-result"), left=Inches(12))),
        ("within_bounds", lambda get, prs: move(get("agent-outcome", "deco-card-result"), top=Inches(-1))),
        ("no_overlap", lambda get, prs: move(get("agent-outcome", "body-result"), left=Inches(0.7))),
        ("text_fits", lambda get, prs: move(get("open-goals", "body-bullets"), height=Inches(1))),
        ("text_direction", lambda get, prs: set_rtl(get("open-goals", "body-bullets"), "0")),
        ("text_direction", lambda get, prs: set_rtl(get("agent-code", "code-main"), "1")),
        (
            "text_direction",
            lambda get, prs: setattr(get("agent-outcome", "body-result").text_frame.paragraphs[0], "alignment", PP_ALIGN.LEFT),
        ),
        (
            "fonts",
            lambda get, prs: setattr(get("open-goals", "body-bullets").text_frame.paragraphs[0].runs[0].font, "size", Pt(12)),
        ),
        (
            "fonts",
            lambda get, prs: setattr(get("agent-code", "code-main").text_frame.paragraphs[0].runs[0].font, "name", "Arial"),
        ),
        (
            "fonts",
            lambda get, prs: setattr(get("open-goals", "body-bullets").text_frame.paragraphs[0].runs[0].font, "name", "Wingdings"),
        ),
    ],
)
def test_file_defects_are_found(deck, check, change):
    assert check in deck(change)


@pytest.mark.parametrize(
    "slide_id, field, value, shape",
    [
        ("agent-code", "code", "\n".join(f"line_{n} = {n}" for n in range(40)), "code-main"),
        ("agent-code", "code", "value = '" + "x" * 80 + "'", "code-main"),
        ("agent-code", "expected_output", "\n".join("line" for _ in range(20)), "code-output"),
        ("agent-mechanism", "bullets", ["משפט ארוך שחוזר על עצמו כמה פעמים " * 4] * 5, "body-bullets"),
        ("compare-table", "rows", [["תא עם הרבה מאוד טקסט " * 6] * 4] * 5, "table"),
        ("process-flow", "items", [{"label": "שלב", "detail": "פירוט ארוך מדי לתיבה אחת " * 8}] * 6, "body-step-0-detail"),
    ],
)
def test_overflow_is_found_in_every_template(tmp_path, outline, slide_id, field, value, shape):
    find(outline, slide_id)["content"][field] = value
    spec = Outline.model_validate(outline)
    path = tmp_path / "deck.pptx"
    path.write_bytes(render(spec, SOURCES))
    problems = {c.name: c.details for c in check_pptx(path, spec, SOURCES) if not c.passed}
    assert any(detail.startswith(f"{slide_id}: {shape}:") for detail in problems["text_fits"])


def test_long_title_is_found(tmp_path, outline):
    find(outline, "agent-code")["title"] = "כותרת ארוכה מאוד " * 8
    spec = Outline.model_validate(outline)
    path = tmp_path / "deck.pptx"
    path.write_bytes(render(spec, SOURCES))
    assert any("agent-code: title" in d for c in check_pptx(path, spec, SOURCES) if c.name == "text_fits" for d in c.details)
