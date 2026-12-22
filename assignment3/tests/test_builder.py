"""build_deck: one file per build, a truthful status, and path containment."""

import json
import os
from pathlib import Path

import pytest
from conftest import PROJECT, find
from pptx import Presentation

import deckgen.builder as builder
from deckgen.builder import build_deck, load_sources
from deckgen.checks import check_pptx
from deckgen.schema import Outline


def files(folder):
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


def test_builds_one_complete_deck_and_keeps_its_spec(workspace, write_spec, outline):
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs/a")
    assert result["status"] == "passed", result["failed"]
    assert result["slide_count"] == len(outline["slides"]) == 20
    deck = workspace / result["path"]
    assert len(Presentation(str(deck)).slides) == 20
    assert json.loads(deck.with_suffix(".spec.json").read_text(encoding="utf-8")) == outline
    assert json.loads(deck.with_suffix(".report.json").read_text(encoding="utf-8"))["status"] == "passed"


def test_a_second_build_never_overwrites_the_first(workspace, write_spec, outline):
    spec = write_spec(outline)
    first = build_deck(spec, "deck.pptx", workspace, "runs/a")
    before = (workspace / first["path"]).read_bytes()
    second = build_deck(spec, "deck.pptx", workspace, "runs/a")
    assert (first["version"], second["version"]) == (1, 2)
    assert first["path"] != second["path"]
    assert (workspace / first["path"]).read_bytes() == before


@pytest.mark.parametrize(
    "name", ["/tmp/deck.pptx", "../deck.pptx", "a/deck.pptx", "..", "", "deck", "deck.pdf", "C:\\deck.pptx", "~/x.pptx", ".pptx"]
)
def test_output_name_outside_the_folder_is_rejected_and_nothing_is_written(workspace, write_spec, outline, name):
    spec = write_spec(outline)
    before = files(workspace.parent)
    result = build_deck(spec, name, workspace, "runs/a")
    assert result["status"] == "rejected_path"
    assert result["path"] is None and result["failed"]
    assert files(workspace.parent) == before


@pytest.mark.parametrize("spec_path", ["/etc/hosts", "../secret.json", "a/../../secret.json", "missing.json", ""])
def test_spec_outside_the_folder_is_rejected(workspace, outline, spec_path):
    (workspace.parent / "secret.json").write_text(json.dumps(outline), encoding="utf-8")
    assert build_deck(spec_path, "deck.pptx", workspace, "runs/a")["status"] == "rejected_path"


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="needs symlinks")
def test_symlinks_that_leave_the_folder_are_rejected(workspace, write_spec, outline):
    outside = workspace.parent / "outside"
    outside.mkdir()
    (outside / "outline.json").write_text(json.dumps(outline), encoding="utf-8")
    (workspace / "link").symlink_to(outside)
    assert build_deck("link/outline.json", "deck.pptx", workspace, "runs/a")["status"] == "rejected_path"
    assert build_deck(write_spec(outline), "deck.pptx", workspace, "link/runs")["status"] == "rejected_path"
    assert files(outside) == ["outline.json"]


def test_invalid_json_and_schema_errors_are_reported_by_slide(workspace, write_spec, outline):
    (workspace / "broken.json").write_text("{", encoding="utf-8")
    assert build_deck("broken.json", "deck.pptx", workspace, "runs/a")["status"] == "invalid_spec"
    del find(outline, "agent-code")["content"]["input"]
    find(outline, "open-goals")["surprise"] = 1
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs/a")
    assert result["status"] == "invalid_spec"
    assert any("agent-code" in problem and "input" in problem for problem in result["failed"])
    assert any("open-goals" in problem and "surprise" in problem for problem in result["failed"])
    assert not (workspace / "runs").exists()


def test_missing_level_is_not_built(workspace, write_spec, outline):
    """Deliberate failure 1 of the assignment."""
    outline["slides"] = [slide for slide in outline["slides"] if slide["section"] != "agent"]
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs/a")
    assert result["status"] == "invalid_spec"
    assert "coverage.four_levels: level 'agent' is missing" in result["failed"]
    assert not (workspace / "runs").exists()


def test_a_crowded_slide_is_built_but_reported_as_failed(workspace, write_spec, outline):
    """Deliberate failure 3 of the assignment: found in the saved file, and fixed by reducing the content."""
    card = find(outline, "agent-outcome")["content"]
    original = card["limitation"]
    card["limitation"] = original + " " + "טקסט ארוך מדי שלא נכנס לכרטיס. " * 12
    spec = write_spec(outline)
    result = build_deck(spec, "deck.pptx", workspace, "runs/a")
    assert result["status"] == "failed_checks"
    assert [p for p in result["failed"] if p.startswith("layout.text_fits: agent-outcome: body-limitation")]
    assert len(result["failed"]) == 1

    card["limitation"] = original
    write_spec(outline)
    assert build_deck(spec, "deck.pptx", workspace, "runs/a")["status"] == "passed"


def test_a_damaged_file_is_never_reported_as_success(workspace, write_spec, outline, monkeypatch):
    monkeypatch.setattr(builder, "render", lambda *args: b"not a pptx")
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs/a")
    assert result["status"] == "failed_checks"
    assert result["slide_count"] == 0
    assert result["failed"][0].startswith("file.reopens")


def test_a_file_with_missing_slides_is_detected(workspace, write_spec, outline, monkeypatch):
    real = builder.render

    def short(spec, sources):
        return real(spec.model_copy(update={"slides": spec.slides[:-1]}), sources)

    monkeypatch.setattr(builder, "render", short)
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs/a")
    assert result["status"] == "failed_checks"
    assert any("slide_count_matches" in problem for problem in result["failed"])


def test_an_unreadable_file_is_a_failed_check(tmp_path, outline):
    checks = check_pptx(tmp_path / "missing.pptx", Outline.model_validate(outline), load_sources(PROJECT / "workspace"))
    assert [check.passed for check in checks] == [False]


def test_spec_and_report_files_are_never_overwritten(workspace, write_spec, outline):
    folder = workspace / "runs"
    folder.mkdir()
    outside = workspace.parent / "outside.txt"
    outside.write_text("keep", encoding="utf-8")
    (folder / "deck_v1.spec.json").write_text("older spec", encoding="utf-8")
    (folder / "deck_v2.report.json").symlink_to(outside)
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")
    assert result["version"] == 3
    assert (folder / "deck_v1.spec.json").read_text(encoding="utf-8") == "older spec"
    assert outside.read_text(encoding="utf-8") == "keep"
    assert not (folder / "deck_v1.pptx").exists() and not (folder / "deck_v2.pptx").exists()


def test_a_table_row_with_too_many_cells_is_reported_with_the_other_defects(workspace, write_spec, outline):
    table = next(slide for slide in outline["slides"] if slide["kind"] == "table")
    table["content"]["rows"][0].append("עוד תא")
    outline["slides"][1]["source_ids"] = ["NOPE"]
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")
    assert result["status"] == "invalid_spec"
    assert any("cells" in item for item in result["failed"]) and any("NOPE" in item for item in result["failed"])
    assert any("the layout was not checked" in item for item in result["failed"])


def test_a_failed_write_leaves_no_empty_files(workspace, write_spec, outline, monkeypatch):
    spec = write_spec(outline)

    def full_disk(*args):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_bytes", full_disk)
    result = build_deck(spec, "deck.pptx", workspace, "runs")
    assert result["status"] == "build_error" and not list((workspace / "runs").glob("deck_v*"))


def test_a_saved_deck_is_reported_when_its_report_cannot_be_written(workspace, write_spec, outline, monkeypatch):
    write_text = Path.write_text

    def full_disk(path, *args, **kwargs):
        if path.name.endswith(".report.json"):
            raise OSError("disk full")
        return write_text(path, *args, **kwargs)

    spec = write_spec(outline)
    monkeypatch.setattr(Path, "write_text", full_disk)
    result = build_deck(spec, "deck.pptx", workspace, "runs")
    assert result["status"] == "failed_checks" and (workspace / result["path"]).stat().st_size > 10_000
    assert any("report was not saved" in item for item in result["failed"])


def test_a_crash_in_the_checks_of_a_saved_deck_is_a_failed_check(workspace, write_spec, outline, monkeypatch):
    monkeypatch.setattr("deckgen.builder.check_pptx", lambda *args: 1 / 0)
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")
    assert result["status"] == "failed_checks" and (workspace / result["path"]).is_file()
    assert any("ZeroDivisionError" in item for item in result["failed"])


def test_errors_do_not_contain_local_folders(workspace, write_spec, outline):
    (workspace / "sources.json").unlink()
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")
    assert result["status"] == "build_error"
    assert str(workspace) not in result["failed"][0] and "sources.json" in result["failed"][0]


def test_file_metadata_and_size(workspace, write_spec, outline):
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")
    prs = Presentation(str(workspace / result["path"]))
    assert prs.core_properties.last_modified_by == "deckgen"
    assert "type" not in prs.element.sldSz.attrib
    layout_title = prs.slide_layouts[5].placeholders[0]
    assert layout_title.left + layout_title.width <= prs.slide_width


def test_a_rejected_outline_reports_its_layout_defects_too(workspace, write_spec, outline):
    """One report names everything, so one repair can fix everything."""
    outline["slides"] = [slide for slide in outline["slides"] if slide["section"] != "harness"]
    code = next(slide for slide in outline["slides"] if slide["id"] == "agent-mechanism")
    code["content"]["api"] = "x = '" + "a" * 60 + "'"
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")
    assert result["status"] == "invalid_spec" and result["path"] is None
    assert any("level 'harness' is missing" in item for item in result["failed"])
    assert any("line 1 has 66 characters" in item and "and at most" in item for item in result["failed"])
    assert not list((workspace).rglob("*.pptx"))


def test_all_the_long_lines_of_a_box_are_reported_at_once_with_the_room_for_lines(workspace, write_spec, outline):
    find(outline, "agent-code")["content"]["input"] = "a = 1  # " + "x" * 40 + "\nb = 2\nc = 3  # " + "y" * 50 + "\nprint(a)"
    failed = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")["failed"]
    found = next(item for item in failed if "code-input" in item)
    assert "line 1 has 49 characters, line 3 has 59 characters and at most 38 fit" in found and "at most 7 lines each" in found


@pytest.mark.parametrize("count, output, fits", [(7, 4, True), (4, 7, True), (5, 6, True), (8, 1, False), (7, 6, False)])
def test_the_input_and_the_output_share_the_column(workspace, write_spec, outline, count, output, fits):
    code = "\n".join([*["x = 1"] * (count - 1), f"for n in range({output}): print(n)"])
    find(outline, "agent-code")["content"].update(input=code, expected_output="\n".join(map(str, range(output))))
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")
    assert result["failed"] == [] if fits else all("agent-code: code-" in item for item in result["failed"]) and result["failed"]


@pytest.mark.parametrize("change", ["remove", "break"])
def test_routing_is_not_judged_without_readable_code(workspace, write_spec, outline, change):
    slide = find(outline, "orchestration-code")
    slide["content"]["code"] += "\nx = ("
    if change == "remove":
        outline["slides"].remove(slide)
    result = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")
    check = next(check for check in result["checks"] if check["name"] == "main_components")
    assert check["passed"] and check["not_checked"] == ["level 'orchestration'"] and result["status"] == "invalid_spec"


def test_five_sources_fit_in_the_footer_of_every_level(workspace, write_spec, outline):
    ids = ["LAB4", "DOC_AGENTS", "DOC_DEEPAGENTS", "DOC_SKILLS", "DOC_BACKENDS"]
    for slide in outline["slides"]:
        if slide["kind"] == "code":
            slide["source_ids"] = ids
            slide["content"]["code_origin"] = "adaptation"  # the longest label on the other side
    next(slide for slide in outline["slides"] if slide["kind"] == "sources")["content"]["entries"] = list(load_sources(workspace))
    assert build_deck(write_spec(outline), "deck.pptx", workspace, "runs")["failed"] == []


def test_too_many_sources_are_reported_as_a_problem_of_the_sources(workspace, write_spec, outline):
    find(outline, "agent-code")["source_ids"] = list(load_sources(workspace))
    failed = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")["failed"]
    assert any("agent-code: footer-number" in item and "`source_ids`" in item and "shorten" not in item for item in failed)


@pytest.mark.parametrize("level, name", [("building_blocks", "ChatOpenAI"), ("building_blocks", "Message"), ("orchestration", "add_conditional_edges"), ("harness", "create_deep_agent")])
def test_a_level_must_show_its_main_component(workspace, write_spec, outline, level, name):
    for slide in outline["slides"]:
        if slide["section"] == level:
            slide["content"] = json.loads(json.dumps(slide["content"]).replace(name, "other"))
    failed = build_deck(write_spec(outline), "deck.pptx", workspace, "runs")["failed"]
    assert any("main_components" in item and level in item and name in item for item in failed)
