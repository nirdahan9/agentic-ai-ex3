"""The failure demonstrations, with a scripted model."""

import json

import pytest
from conftest import find
from test_agent import READ_SKILL, build, call, full, script  # noqa: F401  (`full` is a fixture)

import demo_failures as demo
from deckgen.control import Limits


def edits(run_id):
    path = f"/runs/{run_id}/outline.json"
    return lambda old, new: call("edit_file", file_path=path, old_string=old, new_string=new)


def dumps(value):
    return json.dumps(value, ensure_ascii=False)


def test_the_crowded_slide_is_found_and_repaired(full, outline):  # noqa: F811
    broken, injected = demo.with_crowded_slide(outline)
    slide_id = injected.split(":")[0]
    long, short = (find(spec, slide_id)["content"]["limitation"] for spec in (broken, outline))
    edit = edits("d")(dumps(long)[1:-1], dumps(short)[1:-1])
    model = script(call("read_file", **READ_SKILL), edit, build("runs/d/outline.json"))
    report = demo.repair_demo("crowded", outline, model, full, Limits(), "d")
    assert report["result"] == "passed" and any("text_fits" in item and slide_id in item for item in report["detected"])
    assert report["changed_since_the_injection"] == [f"{slide_id}: changed content.limitation"]
    run_report = json.loads((full / "runs/d/run_report.json").read_text(encoding="utf-8"))
    assert run_report["injected_failure"] == injected and [r["kind"] for r in run_report["rounds"]] == ["first_build", "repair"]
    assert run_report["skill_evidence"]["whole_skill_read_before_writing"] is True
    prompt = str(model.seen[0][-1].text)
    assert "text_fits" in prompt and injected not in prompt


def test_the_missing_level_is_found_and_not_called_a_success(full, outline):  # noqa: F811
    report = demo.repair_demo("missing-level", outline, script(), full, Limits(), "d")
    assert any("level 'harness' is missing" in item for item in report["detected"])
    assert report["result"] == "agent_stopped" and report["deck"] is None and report["remaining_defects"]


def test_the_missing_level_is_restored(full, outline):  # noqa: F811
    broken, _ = demo.without_level(outline)
    old, new = (json.dumps(spec, ensure_ascii=False, indent=2) for spec in (broken, outline))
    report = demo.repair_demo("missing-level", outline, script(edits("d")(old, new), build("runs/d/outline.json")), full, Limits(), "d")
    assert report["result"] == "passed" and report["remaining_defects"] == []
    assert report["changed_since_the_injection"] == [f"harness-{kind}: added" for kind in ("mechanism", "code", "outcome")]


def test_an_outline_with_other_defects_is_refused(full, outline):  # noqa: F811
    find(outline, "agent-outcome")["source_ids"] = ["NO_SUCH_SOURCE"]
    with pytest.raises(ValueError, match="already has defects.*NO_SUCH_SOURCE"):
        demo.repair_demo("crowded", outline, script(), full, Limits(), "d")
    assert not (full / "runs/d").exists()


def test_an_outline_without_outcome_slides_is_refused(full, outline):  # noqa: F811
    outline["slides"] = [slide for slide in outline["slides"] if slide["kind"] != "outcome"]
    with pytest.raises(ValueError, match="already has defects"):
        demo.repair_demo("crowded", outline, script(), full, Limits(), "d")
    with pytest.raises(ValueError, match="no outcome slide"):
        demo.with_crowded_slide(outline)


def test_a_change_of_a_file_outside_the_folder_is_noticed(full, outline, monkeypatch):  # noqa: F811
    outside, other = full / "runs/outside.pptx", full / "runs/20260101-000000"
    other.mkdir(parents=True)
    outside.write_text("before", encoding="utf-8")
    real = demo.BuildLoop.build

    def build_and_write(self, spec, name):
        (other / "deck.pptx").write_text(name, encoding="utf-8")  # another run, at the same time
        if changed:
            outside.write_text("after", encoding="utf-8")
        return real(self, spec, name)

    monkeypatch.setattr(demo.BuildLoop, "build", build_and_write)
    for changed in (False, True):
        report = demo.path_demo(dumps(outline).encode(), full, full, f"d{changed}")
        assert report["no_file_was_created_or_changed"] is not changed and (report["result"] == "failed") is changed


def test_a_path_outside_the_folder_is_refused_and_nothing_is_written(full, outline):  # noqa: F811
    report = demo.path_demo(dumps(outline).encode(), full, full.parent, "d")
    assert report["result"] == "passed" and report["no_file_was_created_or_changed"] and report["no_repair_round_was_used"]
    assert [request["answer"]["status"] for request in report["detected"]] == ["rejected_path"] * len(demo.BAD_NAMES)


def test_an_injection_that_is_not_detected_is_an_error(full, outline):  # noqa: F811
    from deckgen import agent

    with pytest.raises(ValueError, match="not detected"):
        agent.run(script(), full, run_id="d", broken_outline=dumps(outline).encode(), injected_failure="nothing")
