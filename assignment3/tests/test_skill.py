"""The Skill can be loaded through the backend, and its display rules agree with the builder and the checks."""

import json

import pytest
from conftest import PROJECT
from deepagents.backends import FilesystemBackend
from deepagents.middleware.skills import SkillsMiddleware

from deckgen import checks, slides
from deckgen.builder import load_sources, render
from deckgen.schema import Brief, Outline

WORKSPACE = PROJECT / "workspace"
SKILL = (WORKSPACE / "skills" / "four-levels-he-deck" / "SKILL.md").read_text(encoding="utf-8")
SOURCES = load_sources(WORKSPACE)
SAMPLE = json.loads((PROJECT / "tests" / "fixtures" / "sample_spec.json").read_text(encoding="utf-8"))
WORDS = "הסוכן קורא את הקטלוג המקומי ומחזיר תשובה קצרה וברורה לשאלה של הסטודנט בקורס "


def row(name: str) -> str:
    return next(line for line in SKILL.splitlines() if line.startswith(f"| {name} |"))


def text(length: int) -> str:
    """Hebrew with a long code name, which is wider than Hebrew letters. Backticks are not visible characters."""
    start = "הכלי `create_deep_agent`" if length >= 22 else "`create_deep_agent`"
    left = length - len(start) + 2
    return start + (" " + WORDS * 5)[: max(left - 1, 0)].rstrip().ljust(left, "א")


def lines(count: int, length: int) -> str:
    return "\n".join(["x" * length] * count)


def test_the_backend_finds_the_skill():
    backend = FilesystemBackend(root_dir=WORKSPACE, virtual_mode=True)
    found = SkillsMiddleware(backend=backend, sources=["/skills/"]).before_agent({"messages": []}, None, {})["skills_metadata"]
    assert [(skill["name"], skill["path"]) for skill in found] == [("four-levels-he-deck", "/skills/four-levels-he-deck/SKILL.md")]


def test_the_skill_defines_the_contract_of_build_deck():
    for word in ("spec_path", "output_name", "attempts_left", "failed", "slide_count"):
        assert f"`{word}`" in SKILL
    for status in ("passed", "invalid_spec", "failed_checks", "rejected_path", "build_error", "limit_reached", "already_passed"):
        assert f"`{status}`" in SKILL


def test_fonts_in_the_skill_are_the_fonts_of_the_builder():
    minimum = checks.MIN_FONT
    assert f"{slides.HEBREW_FONT} מודגש | {slides.TITLE_PT} (שער: 40) | {minimum['title']} |" in row("כותרת")
    assert row("גוף").endswith(f"| {slides.HEBREW_FONT} | 18-24 | {minimum['body']} |")
    sizes = f"{min(slides.CODE_SIZES)}-{max(slides.CODE_SIZES)}"
    assert slides.CODE_FONT in row("קוד, קלט ופלט") and sizes in row("קוד, קלט ופלט")
    assert row("קוד, קלט ופלט").endswith(f"| {minimum['code']} |")
    assert row("טבלה").endswith(f"| {slides.TABLE_PT} | {minimum['table']} |")
    assert row("רשימת מקורות").endswith(f"| {slides.SOURCE_PT} | {minimum['source']} |")
    assert row("כותרת תחתונה").endswith(f"| {slides.FOOTER_PT} | {minimum['footer']} |")


# Every template at the maximum density the Skill allows, and the words of the Skill that allow it
FULL = [
    ("title", "עד 80 תווים", {"subtitle": text(80)}),
    ("bullets", "3-5 נקודות, עד 120 תווים", {"bullets": [text(120)] * 5}),
    (
        "mechanism",
        "3-4 נקודות, עד 100 תווים; מעבר עד 85 תווים; API עד 12 שורות של 42 תווים",
        {"bullets": [text(100)] * 4, "transition": text(85), "api": lines(12, 42)},
    ),
    (
        "code",
        "קוד עד 16 שורות של 55 תווים; קלט עד 7 שורות ופלט עד 7, ביחד עד 11, של 36 תווים; מסר עד 120 תווים",
        {"code": lines(16, 55), "input": lines(4, 36), "expected_output": lines(7, 36), "takeaway": text(120)},
    ),
    ("code", "קלט עד 7 שורות ופלט עד 7, ביחד עד 11, של 36 תווים", {"code": lines(16, 55), "input": lines(7, 36), "expected_output": lines(4, 36), "takeaway": text(120)}),
    (
        "outcome",
        "עד 150 תווים לכרטיס",
        dict.fromkeys(("expected_result", "limitation", "use_case", "developer_responsibility"), text(150)),
    ),
    ("table", "עד 4 עמודות ו-5 שורות תוכן; כותרת עמודה ושם שורה עד 20 תווים, תא עד 45", {"columns": [text(20)] * 4, "rows": [[text(20)] + [text(45)] * 3] * 5}),
    ("diagram", "4 שכבות", {"style": "layers", "items": [{"label": text(22), "detail": text(80)}] * 4}),
    ("diagram", "4-6 שלבים", {"style": "flow", "items": [{"label": text(22), "detail": text(80)}] * 4}),
    ("diagram", "תווית עד 22 תווים, פירוט עד 80", {"style": "flow", "items": [{"label": text(22), "detail": text(80)}] * 6}),
    ("sources", "עד 16 מקורות", {"entries": [*SOURCES, "LAB1"][:16]}),
]


@pytest.mark.parametrize("kind, rule, content", FULL)
def test_the_maximum_density_fits_the_template(tmp_path, kind, rule, content):
    assert rule in row(f"`{kind}`")
    slide = next(json.loads(json.dumps(s)) for s in SAMPLE["slides"] if s["kind"] == kind)
    slide["content"].update(content)
    slide["title"] = text(50)
    outline = Outline.model_validate({**SAMPLE, "slides": [slide]})
    path = tmp_path / "deck.pptx"
    path.write_bytes(render(outline, SOURCES))
    assert {check.name: check.details for check in checks.check_pptx(path, outline, SOURCES) if not check.passed} == {}


REFERENCE = (WORKSPACE / "skills" / "four-levels-he-deck" / "references" / "outline-schema.md").read_text(encoding="utf-8")


def test_the_reference_names_every_field_and_value_of_the_schema():
    missing = set()
    for name, model in Outline.model_json_schema()["$defs"].items():
        for field, details in model.get("properties", {}).items():
            values = {field, *details.get("enum", []), *([details["const"]] if "const" in details else [])}
            missing |= {f"{name}: {value}" for value in values if f"`{value}`" not in REFERENCE}
    missing |= {field for field in Outline.model_fields if f"`{field}`" not in REFERENCE}
    assert not missing


def test_the_examples_in_the_reference_are_valid():
    blocks = [json.loads(block.split("```")[0]) for block in REFERENCE.split("```json\n")[1:]]
    slide, code = blocks
    wrapped = {**slide, "id": "lib-02", "kind": "code", "content": code}
    outline = Outline.model_validate({"deck_title": "x", "language": "he", "scenario": "x", "slides": [slide, wrapped]})
    assert all(check.passed for check in checks.check_examples(outline, WORKSPACE / "catalog.json"))


def test_the_brief_is_valid_and_names_known_sources():
    brief = Brief.model_validate_json((WORKSPACE / "brief.json").read_text(encoding="utf-8"))
    assert set(brief.allowed_sources) == set(SOURCES)
    assert (brief.slide_count_min, brief.slide_count_max) == (checks.MIN_SLIDES, checks.MAX_SLIDES)
    names = json.loads((WORKSPACE / "brief.json").read_text(encoding="utf-8"))["presenters"]
    assert names and all(name.strip() for name in names)


def test_the_filler_text_has_the_length_it_claims():
    assert [len(text(n).replace("`", "")) for n in (20, 22, 45, 120)] == [20, 22, 45, 120]
