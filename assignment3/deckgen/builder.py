"""build_deck: one validated spec in, one Presentation out, saved once and reopened for verification."""

import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Inches
from pydantic import ValidationError

from .checks import Check, check_layout, check_examples, check_outline, check_pptx
from .paths import PathRejected, check_output_name, redact, resolve_input, resolve_output_dir
from .schema import Outline, Source, SourceList
from .slides import SLIDE_H, SLIDE_W, add_slide

MAX_SPEC_BYTES = 1_000_000


def load_sources(workspace: Path) -> dict[str, Source]:
    data = SourceList.model_validate_json((workspace / "sources.json").read_bytes())
    return {source.id: source for source in data.sources}


def _schema_check(problems: list[str]) -> Check:
    return Check(group="schema", name="valid_schema", passed=not problems, details=problems)


def parse_outline(raw: bytes) -> tuple[Outline | None, Check]:
    if len(raw) > MAX_SPEC_BYTES:
        return None, _schema_check([f"the spec is larger than {MAX_SPEC_BYTES} bytes"])
    try:
        return Outline.model_validate_json(raw), _schema_check([])
    except ValidationError as error:
        slides: list = []
        try:
            slides = json.loads(raw).get("slides", [])
        except (ValueError, AttributeError):
            pass
        problems = []
        for item in error.errors():
            place = list(item["loc"])
            if len(place) > 1 and place[0] == "slides" and isinstance(place[1], int):
                slide = slides[place[1]] if place[1] < len(slides) else None
                name = slide.get("id") if isinstance(slide, dict) else None
                place = [f"slide {place[1] + 1} ({name or 'no id'})", *place[2:]]
            problems.append(f"{' > '.join(map(str, place)) or 'document'}: {item['msg']}")
        return None, _schema_check(problems)


def validate_spec(raw: bytes, workspace: Path, coverage: bool = True) -> tuple[Outline | None, list[Check]]:
    """All the checks that do not need a PPTX: schema, coverage, completeness and the code examples."""
    outline, schema = parse_outline(raw)
    if outline is None:
        return None, [schema]
    checks = [schema, *check_outline(outline, load_sources(workspace), coverage)]
    return outline, checks + check_examples(outline, workspace / "catalog.json")


def _blank_presentation():
    """python-pptx's default template is 4:3; stretch its master and layouts to 16:9."""
    prs = Presentation()
    ratio = Inches(SLIDE_W) / prs.slide_width
    prs.slide_width, prs.slide_height = Inches(SLIDE_W), Inches(SLIDE_H)
    size = prs.element.find(qn("p:sldSz"))
    size.attrib.pop("type", None)  # it said screen4x3
    for master in prs.slide_masters:
        for part in (master, *master.slide_layouts):
            for transform in part.element.iter(qn("a:xfrm")):
                for tag, name in (("a:off", "x"), ("a:ext", "cx")):
                    element = transform.find(qn(tag))
                    element.set(name, str(round(int(element.get(name)) * ratio)))
        for relation in master.part.rels.values():
            if relation.reltype.endswith("/theme"):  # hyperlinks always take the theme colour
                theme = relation.target_part
                theme._blob = re.sub(rb"(<a:hlink>\s*<a:srgbClr val=\")[0-9A-Fa-f]{6}", rb"\g<1>0A2540", theme.blob)
    return prs


def render(outline: Outline, sources: dict[str, Source]) -> bytes:
    """One Presentation with all the slides, saved once."""
    prs = _blank_presentation()
    properties, now = prs.core_properties, datetime.now(timezone.utc).replace(tzinfo=None)
    properties.title, properties.language, properties.comments = outline.deck_title, "he-IL", ""
    properties.author = properties.last_modified_by = "deckgen"
    properties.created = properties.modified = now
    for number, slide in enumerate(outline.slides, start=1):
        add_slide(prs, slide, number, {"sources": sources})
    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def _reserve(folder: Path, stem: str) -> tuple[int, Path]:
    """Create the deck, spec and report files of the next free version. Nothing existing is overwritten."""
    for version in range(1, 1000):
        path, created = folder / f"{stem}_v{version}.pptx", []
        try:
            for file in (path, path.with_suffix(".spec.json"), path.with_suffix(".report.json")):
                file.open("xb").close()  # exclusive: fails on an existing file and on a symlink
                created.append(file)
            return version, path
        except FileExistsError:
            for file in created:
                file.unlink()
    raise PathRejected("too many versions in the output folder")


def build_deck(
    spec_path: str, output_name: str, root: Path, output_dir: str, workspace: Path | None = None, coverage: bool = True
) -> dict:
    """Build a deck from a spec inside `root` and report what is really on disk.

    status: passed | failed_checks | invalid_spec | rejected_path | build_error
    `workspace` holds sources.json and catalog.json (default: `root`). `coverage=False` is only for the small
    test sample, and the report says so.
    """
    workspace = workspace or root
    result = {"status": "", "path": None, "slide_count": 0, "version": None, "coverage_checked": coverage, "failed": []}
    try:
        stem = check_output_name(output_name)
        spec_file = resolve_input(root, spec_path)
        raw = spec_file.read_bytes()
        outline, checks = validate_spec(raw, workspace, coverage)
        if outline is None:
            return _finish(result, "invalid_spec", checks)
        sources = load_sources(workspace)
        if not all(check.passed for check in checks):  # nothing is saved, but the layout defects are reported too
            try:
                checks += check_layout(render(outline, sources), outline)
            except Exception:  # some rejected outlines cannot be drawn, such as a table row with too many cells
                detail = "the slides cannot be drawn before the other defects are fixed, so the layout was not checked"
                checks.append(Check(group="layout", name="drawn", passed=False, details=[detail]))
            return _finish(result, "invalid_spec", checks)
        content = render(outline, sources)
        folder = resolve_output_dir(root, output_dir)
        version, path = _reserve(folder, stem)
    except PathRejected as error:
        return {**result, "status": "rejected_path", "failed": [f"path: {error}"]}
    except Exception as error:
        return {**result, "status": "build_error", "failed": [redact(f"build: {type(error).__name__}: {error}", root, workspace)]}

    try:
        path.with_suffix(".spec.json").write_bytes(raw)
        path.write_bytes(content)
    except OSError as error:  # do not leave empty files that look like a deck
        for file in (path, path.with_suffix(".spec.json"), path.with_suffix(".report.json")):
            file.unlink(missing_ok=True)
        return {**result, "status": "build_error", "failed": [f"build: the deck was not saved: {type(error).__name__}"]}
    try:
        checks += check_pptx(path, outline, sources)
        stopped = []
    except Exception as error:  # the deck exists, so this is a failed check of that deck
        stopped = [redact(f"the checks of the saved file stopped: {type(error).__name__}: {error}", root, workspace)]
    checks.append(Check(group="file", name="checks_completed", passed=not stopped, details=stopped))
    result.update(
        path=path.relative_to(root.resolve()).as_posix(),
        slide_count=_count_slides(path),
        version=version,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    result = _finish(result, "passed" if all(check.passed for check in checks) else "failed_checks", checks)
    try:
        path.with_suffix(".report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as error:  # the deck is saved, so its path and its checks must not get lost
        checks.append(Check(group="file", name="report_written", passed=False, details=[f"the report was not saved: {type(error).__name__}"]))
        result = _finish(result, "failed_checks", checks)
    return result


def _count_slides(path: Path) -> int:
    try:
        return len(Presentation(str(path)).slides)
    except Exception:
        return 0


def _finish(result: dict, status: str, checks: list[Check]) -> dict:
    failed = [f"{check.group}.{check.name}: {detail}" for check in checks if not check.passed for detail in check.details]
    return {**result, "status": status, "failed": failed, "checks": [check.model_dump() for check in checks]}
