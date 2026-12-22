"""Offline checks of the prepared inputs: the source list, its excerpts and the scenario catalog."""

import json
from datetime import date
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1] / "workspace"
SOURCES = json.loads((WORKSPACE / "sources.json").read_text(encoding="utf-8"))["sources"]
LAB_COMMIT = "f940128bf4bd671159a85ff9cdecb18faebbe300"


def test_every_source_has_the_required_fields():
    for source in SOURCES:
        assert all(source[field] for field in ("id", "title", "url", "type", "checked")), source
        assert source["url"].startswith("https://")
        date.fromisoformat(source["checked"])


def test_source_ids_are_unique():
    ids = [source["id"] for source in SOURCES]
    assert len(ids) == len(set(ids))


def test_excerpts_exist_and_name_their_source():
    listed = {source["excerpt"] for source in SOURCES if source["excerpt"]}
    assert listed == {f"sources/{path.name}" for path in (WORKSPACE / "sources").glob("*.md")}
    for source in SOURCES:
        if source["excerpt"]:
            text = (WORKSPACE / source["excerpt"]).read_text(encoding="utf-8")
            assert text.startswith(f"# {source['id']}: ")
            assert source["url"] in text


def test_course_code_is_pinned_and_licensed():
    course = [source for source in SOURCES if source["type"].startswith("course")]
    assert {"LAB1", "LAB2", "LAB3", "LAB4"} <= {source["id"] for source in course}
    for source in course:
        assert LAB_COMMIT in source["url"]
        assert "MIT" in source["license"]
    assert "MIT License" in (WORKSPACE / "sources" / "LICENSE-ed-donner-agents.txt").read_text()


def test_catalog_is_consistent():
    catalog = json.loads((WORKSPACE / "catalog.json").read_text(encoding="utf-8"))
    ids = {course["id"] for course in catalog}
    assert len(ids) == len(catalog)
    for course in catalog:
        assert set(course["prerequisites"]) <= ids - {course["id"]}
