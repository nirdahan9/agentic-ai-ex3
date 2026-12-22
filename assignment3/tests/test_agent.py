"""The agent, its limits and its log, with a scripted model. No network and no cost."""

import copy
import hashlib
import json
import re
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import PROJECT, find
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from deckgen import agent
from deckgen.control import BuildLoop, Limits, compare_defects, outline_changes
from deckgen.trace import clean

SKILL = agent.SKILL_PATH


class ScriptedModel(GenericFakeChatModel):
    """Plays prepared messages. Remembers which tools it was given and what it was sent."""

    tools: list = []
    seen: list = []

    def bind_tools(self, tools, **kwargs):
        self.tools.extend(getattr(tool, "name", None) or tool.get("name", "") for tool in tools)
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(messages)
        return super()._generate(messages, *args, **kwargs)


def call(name, **args):
    usage = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": uuid.uuid4().hex}], usage_metadata=usage)


def script(*messages):
    def endless():
        yield from messages
        while True:
            yield AIMessage("I am done.")

    return ScriptedModel(messages=endless(), tools=[], seen=[])


@pytest.fixture
def full(tmp_path):
    """A copy of the real workspace without earlier runs."""
    return shutil.copytree(PROJECT / "workspace", tmp_path / "workspace", ignore=shutil.ignore_patterns("runs"))


OUTLINE = "/runs/t/outline.json"
BREAK = ('"language": "he"', '"language": 5')  # an edit after which the schema check fails
READ_SKILL = dict(file_path=SKILL, limit=1000)


def write(spec):
    return call("write_file", file_path=OUTLINE, content=json.dumps(spec, ensure_ascii=False))


def build(spec_path="runs/t/outline.json", name="deck.pptx"):
    return call("build_deck", spec_path=spec_path, output_name=name)


def edit(old, new):
    return call("edit_file", file_path=OUTLINE, old_string=old, new_string=new)


def events(workspace):
    return [json.loads(line) for line in (workspace / "runs/t/trace.jsonl").read_text(encoding="utf-8").splitlines()]


def start(model, workspace, **options):
    return agent.run(model, workspace, run_id="t", **options)


def test_a_full_run_reads_the_skill_writes_builds_and_passes(full, outline):
    model = script(call("read_file", **READ_SKILL), write(outline), build(), AIMessage("The deck is ready."))
    report = start(model, full)
    assert report["status"] == "passed" and report["deck"] == "runs/t/deck_v1.pptx" and (full / report["deck"]).is_file()
    assert [entry["kind"] for entry in report["rounds"]] == ["first_build"]
    assert report["used"]["model_calls"] == 4 and report["used"]["input_tokens"] == 30
    assert report["skill_evidence"]["whole_skill_read_before_writing"] is True
    order = [event["tool"] for event in events(full) if event["event"] == "tool_call"]
    assert order == ["read_file", "write_file", "build_deck"]
    assert json.loads((full / "runs/t/run_report.json").read_text(encoding="utf-8")) == json.loads(json.dumps(report))


def test_the_agent_gets_the_whole_skill_and_only_the_expected_tools(full, outline):
    model = script(call("read_file", **READ_SKILL))
    start(model, full)
    expected = {"read_file", "write_file", "edit_file", "ls", "glob", "grep", "write_todos", "build_deck"}
    assert set(model.tools) == expected | {"task"}  # `task` is turned off by the model name; tested with the real model
    received = str(model.seen[1][-1].text)
    lines = (full / SKILL.lstrip("/")).read_text(encoding="utf-8").strip().splitlines()
    assert lines[0] in received and lines[-1] in received
    assert "four-levels-he-deck" in str(model.seen[0][0].text)  # the Skill is offered in the system prompt


def test_the_rules_of_the_skill_are_not_in_the_prompt_or_the_tools(full):
    model = script()
    start(model, full)
    prompt = " ".join(str(message.text) for message in model.seen[0])
    prompt += agent.SYSTEM_PROMPT + agent.TASK + agent.SAMPLE_TASK + agent.REPAIR_TASK + agent.REVISE_TASK + (full / "brief.json").read_text(encoding="utf-8")
    skill = (full / SKILL.lstrip("/")).read_text(encoding="utf-8")
    for rule in (agent.TRANSITION, *agent.ID_PREFIX.values()):
        assert rule in skill
        assert not re.search(rf"(?<![\w-]){re.escape(rule)}\d", prompt) and agent.TRANSITION not in prompt


def test_one_defect_is_repaired_and_every_round_is_reported(full, outline):
    crowded = copy.deepcopy(outline)
    find(crowded, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    model = script(write(crowded), build(), edit("משפט ארוך מאוד שלא נכנס לכרטיס " * 11, ""), build())
    report = start(model, full)
    first, second = report["rounds"]
    assert (first["status"], first["kind"]) == ("failed_checks", "first_build")
    assert (second["status"], second["kind"]) == ("passed", "repair") and report["used"]["repairs"] == 1
    assert second["outline_changes"] == ["agent-outcome: changed content.limitation"]
    assert any("text_fits" in item for item in second["fixed_since_last_round"])
    folder = full / "runs/t"
    assert (folder / "deck_v1.pptx").is_file() and (folder / "deck_v2.pptx").is_file()
    assert (folder / "rounds/round_1.report.json").is_file() and (folder / "rounds/round_2.outline.json").is_file()


def test_repairs_stop_after_two_rounds_with_the_remaining_defects(full, outline):
    find(outline, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    report = start(script(write(outline), *[build() for _ in range(6)]), full)
    assert report["status"] == "failed_after_repairs" and report["deck"] is None
    assert [entry["kind"] for entry in report["rounds"]] == ["first_build", "repair", "repair"]
    assert any("agent-outcome" in defect for defect in report["remaining_defects"])
    assert not (full / "runs/t/deck_v4.pptx").exists()


def together(*messages):
    return AIMessage("", tool_calls=[message.tool_calls[0] for message in messages])


def test_builds_requested_together_cannot_pass_the_limit(full, outline):
    find(outline, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    report = start(script(write(outline), build(), together(*[build() for _ in range(6)])), full)
    assert report["status"] == "failed_after_repairs" and report["used"]["repairs"] == 2
    assert len(report["rounds"]) == len(list((full / "runs/t").glob("*.pptx"))) == 3


def test_the_build_loop_itself_is_safe_for_parallel_calls(full, outline):
    find(outline, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    (full / "runs/t").mkdir(parents=True)
    (full / "runs/t/outline.json").write_text(json.dumps(outline), encoding="utf-8")
    loop = BuildLoop(full, "runs/t")
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda _: loop.build("runs/t/outline.json", "deck.pptx"), range(6)))
    assert [entry["round"] for entry in loop.rounds] == [1, 2, 3] and loop.refused == 3


def test_edits_requested_together_are_all_kept(full, outline):
    edits = [edit(f'"id": "{level}-outcome"', f'"id": "{level}-result"') for level in ("building_blocks", "orchestration", "agent", "harness")]
    start(script(write(outline), together(*edits)), full)
    saved = (full / "runs/t/outline.json").read_text(encoding="utf-8")
    assert saved.count("-result") == 4 and "-outcome" not in saved


@pytest.mark.parametrize("options, complete", [({"limit": 1000}, True), ({}, False), ({"limit": 1}, False), ({"offset": 5000}, False)])
def test_only_a_complete_read_of_the_skill_counts(full, options, complete):
    report = start(script(call("read_file", file_path=SKILL, **options)), full)
    assert report["skill_evidence"]["whole_skill_read_before_writing"] is complete


def test_a_tool_error_goes_back_to_the_model(full, outline):
    report = start(script(call("glob", pattern="../*.md"), call("read_file", file_path="/a..b"), write(outline), build()), full)
    assert report["status"] == "passed"
    assert len([e for e in events(full) if e["event"] == "tool_result"]) == 4


def test_the_log_shows_the_defects_of_a_failed_build(full, outline):
    outline["slides"] = [slide for slide in outline["slides"] if slide["section"] != "agent"]
    start(script(write(outline), build()), full)
    result = next(e for e in events(full) if e["event"] == "tool_result" and e["tool"] == "build_deck")
    assert result["build_status"] == "invalid_spec" and any("level 'agent' is missing" in item for item in result["failed"])


def test_a_missing_level_is_rejected_before_anything_is_built(full, outline):
    outline["slides"] = [slide for slide in outline["slides"] if slide["section"] != "agent"]
    report = start(script(write(outline), *[build() for _ in range(5)]), full)
    assert report["status"] == "no_valid_outline" and len(report["rounds"]) == Limits.spec_attempts
    assert any("level 'agent' is missing" in defect for defect in report["remaining_defects"])
    assert not list((full / "runs/t").glob("*.pptx"))


@pytest.mark.parametrize(
    "arguments",
    [("runs/t/outline.json", "../deck.pptx"), ("runs/t/outline.json", "/tmp/deck.pptx"), ("../x.json", "d.pptx"), ("brief.json", "d.pptx")],
)
def test_paths_outside_the_run_are_rejected_without_using_a_round(full, outline, arguments):
    report = start(script(write(outline), build(*arguments), build()), full)
    results = [event["result"] for event in events(full) if event["event"] == "tool_result" and event["tool"] == "build_deck"]
    assert "rejected_path" in str(results[0])
    assert report["status"] == "passed" and len(report["rounds"]) == 1
    assert not list(full.parent.glob("*.pptx")) and not list(full.glob("*.pptx"))


@pytest.mark.parametrize("path", [SKILL, "/brief.json", "/sources/lab1.md", "/runs/t/trace.jsonl", "/runs/other/outline.json", "/new.txt"])
def test_the_agent_cannot_write_outside_its_outline(full, path):
    before = {p: p.read_bytes() for p in full.rglob("*") if p.is_file()}
    start(script(call("write_file", file_path=path, content="x"), call("edit_file", file_path=path, old_string="a", new_string="b")), full)
    assert all(p.read_bytes() == content for p, content in before.items())
    assert not (full / "new.txt").exists() and not (full / "runs/other").exists()
    assert '"event": "start"' in (full / "runs/t/trace.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize("path", ["/.x", "/runs/old/.x", "/skills/.x/SKILL.md", "/runs/t/.x", "/.a/.b", r"skills\.x\SKILL.md"])
def test_names_that_start_with_a_dot_cannot_be_created(full, path):
    before = {p for p in full.rglob("*") if p.is_file()}
    start(script(call("write_file", file_path=path, content="planted")), full)
    created = {p.name for p in full.rglob("*") if p.is_file()} - {p.name for p in before}
    assert created == {"trace.jsonl", "run_report.json"}


@pytest.mark.parametrize("path", ["/.x", "/runs/old/.x", "/skills/.x/SKILL.md", "/.a/.b"])
def test_names_that_start_with_a_dot_cannot_be_read_or_changed(full, path):
    hidden = full / path.lstrip("/")
    hidden.parent.mkdir(parents=True, exist_ok=True)
    hidden.write_text("dot-secret", encoding="utf-8")
    model = script(call("read_file", file_path=path), call("edit_file", file_path=path, old_string="dot", new_string="new"))
    start(model, full)
    results = [str(message.text) for message in model.seen[2] if message.type == "tool"]
    assert len(results) == 2 and all("start with a dot" in text for text in results)
    assert hidden.read_text(encoding="utf-8") == "dot-secret"


def test_a_defect_is_not_fixed_when_its_check_did_not_run_again(full, outline):
    crowded = copy.deepcopy(outline)
    find(crowded, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    report = start(script(write(crowded), build(), edit(*BREAK), build(), edit(*reversed(BREAK)), build()), full)
    first, second, third = report["rounds"]
    overflow = [item for item in first["failed"] if "text_fits" in item]
    assert overflow and second["status"] == "invalid_spec" and second["fixed_since_last_round"] == []
    assert second["not_confirmed_as_fixed"] == first["failed"]
    assert third["failed"] == first["failed"] and third["not_confirmed_as_fixed"] == []
    assert all(item.startswith("schema.") for item in third["fixed_since_last_round"])


@pytest.mark.parametrize("skip", [('"input": "', '"input": "('), ('"depends_on": [', '"depends_on": ["no-such-slide", ')])
def test_a_wrong_output_is_not_fixed_when_the_example_did_not_run_again(full, outline, skip):
    slides = [slide for slide in outline["slides"] if slide["kind"] == "code" and slide["content"]["output_kind"] == "measured"]
    slide = slides[0]
    slide["content"]["expected_output"] = "wrong"
    good = json.dumps(slide["content"], ensure_ascii=False)
    assert good.count(skip[0]) == 1
    bad = good.replace(*skip)
    report = start(script(write(outline), build(), edit(good, bad), build(), edit(bad, good), build()), full)
    first, second, third = report["rounds"]
    wrong = [item for item in first["failed"] if item.startswith(f"completeness.measured_examples: {slide['id']}")]
    assert wrong and set(wrong) <= set(second["not_confirmed_as_fixed"]) and not set(wrong) & set(second["fixed_since_last_round"])
    assert set(wrong) <= set(third["failed"])


def test_a_broken_model_example_is_not_fixed_by_an_outline_with_too_many_slides(full, outline):
    code = "from langchain.agents import create_agent\n\nagent = create_agent('openai:gpt-5.4')"
    find(outline, "agent-code")["content"].update(code=code, input="print(agent.invoke('hi'))", expected_output="x", output_kind="illustration", depends_on=[])
    long = copy.deepcopy(outline)
    choice = find(outline, "compare-choice")
    long["slides"][-2:-2] = [{**choice, "id": f"extra-{n}"} for n in range(25 - len(outline["slides"]))]
    old, new = (json.dumps(spec, ensure_ascii=False) for spec in (outline, long))
    first, second = start(script(write(outline), build(), edit(old, new), build()), full)["rounds"]
    assert [item for item in first["failed"] if "agent-code" in item] == second["not_confirmed_as_fixed"]
    assert second["slide_count"] == 0 and second["fixed_since_last_round"] == []


@pytest.mark.parametrize("skip", ["import os", "from datetime import datetime\nprint(datetime.now())"])
def test_a_broken_example_is_not_fixed_by_a_label_that_stops_it_from_running(full, outline, skip):
    content = find(outline, "agent-code")["content"]
    content.update(code="courses = {}", input="print(courses['AI101'])", expected_output="x", depends_on=[])
    old = json.dumps(content, ensure_ascii=False)
    new = json.dumps({**content, "code": f"{skip}\ncourses = {{}}", "output_kind": "illustration"}, ensure_ascii=False)
    first, second = start(script(write(outline), build(), edit(old, new), build()), full)["rounds"]
    assert "KeyError" in first["failed"][0] and second["status"] == "passed"
    assert second["not_confirmed_as_fixed"] == first["failed"] and second["fixed_since_last_round"] == []


def test_a_request_for_the_label_is_settled_by_the_label(full, outline):
    content = find(outline, "agent-code")["content"]
    content.update(code="import os", input="print(os.name)", expected_output="posix", depends_on=[])
    old = json.dumps(content, ensure_ascii=False)
    new = json.dumps({**content, "output_kind": "illustration"}, ensure_ascii=False)
    first, second = start(script(write(outline), build(), edit(old, new), build()), full)["rounds"]
    assert "label the output 'illustration'" in first["failed"][0] and second["fixed_since_last_round"] == first["failed"]


def test_a_level_that_was_removed_did_not_get_its_main_component(full, outline):
    find(outline, "harness-mechanism")["content"]["bullets"][0] = "בלי שם הרכיב"
    without = {**outline, "slides": [slide for slide in outline["slides"] if slide["section"] != "harness"]}
    old, new = (json.dumps(spec, ensure_ascii=False) for spec in (outline, without))
    first, second = start(script(write(outline), build(), edit(old, new), build()), full)["rounds"]
    assert len(first["failed"]) == 1 and "main_components: level 'harness'" in first["failed"][0]
    assert second["not_confirmed_as_fixed"] == first["failed"] and second["fixed_since_last_round"] == []


def test_a_model_example_that_can_no_longer_be_tried_stays_unconfirmed_after_a_pass(full, outline):
    content = find(outline, "agent-code")["content"]
    code = "from langchain_openai import ChatOpenAI\n\nllm = ChatOpenAI(model='x').no_such_method()"
    content.update(code=code, input="print(llm.invoke('hi'))", expected_output="x", output_kind="illustration", depends_on=[])
    model = script(write(outline), build(), edit("no_such_method()", "with_structured_output(dict)"), build())
    report = start(model, full)
    first, second = report["rounds"]
    assert report["status"] == "passed" and second["not_confirmed_as_fixed"] == first["failed"]
    assert second["fixed_since_last_round"] == second["removed_with_their_slide"] == []
    answers = [str(message.text) for message in model.seen[-1] if message.type == "tool"]
    assert "not confirmed" not in answers[-1]


def test_the_final_list_keeps_the_defects_that_were_not_checked_again(full, outline):
    crowded = copy.deepcopy(outline)
    find(crowded, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    report = start(script(write(crowded), build(), edit(*BREAK), build(), build()), full)
    assert report["status"] == "failed_after_repairs" and report["rounds"][-1]["status"] == "invalid_spec"
    assert any("text_fits" in item and "not confirmed as fixed" in item for item in report["remaining_defects"])


def test_a_defect_does_not_look_fixed_when_its_slide_is_renamed_or_removed(full, outline):
    crowded = copy.deepcopy(outline)
    find(crowded, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    rename = edit('"id": "agent-outcome"', '"id": "agent-new"')
    report = start(script(write(crowded), build(), rename, build(), edit("משפט ארוך מאוד שלא נכנס לכרטיס " * 11, ""), build()), full)
    first, second, third = report["rounds"]
    assert second["fixed_since_last_round"] == [] and second["not_confirmed_as_fixed"] == first["failed"]
    assert third["status"] == "passed" and third["not_confirmed_as_fixed"] == [] and third["removed_with_their_slide"] == first["failed"]
    assert third["fixed_since_last_round"] == second["failed"]


def test_the_place_of_a_defect_decides_whether_it_is_fixed():
    def result(status, failed, **checks):
        found = [{"group": name.split("__")[0], "name": name.split("__")[1], "passed": passed} for name, passed in checks.items()]
        return {"status": status, "failed": failed, "checks": found}

    fits = "layout.text_fits: bb-01: code-api: line 2 has 48 characters"
    same_box = result("failed_checks", ["layout.text_fits: bb-01: code-api: line 3 has 49 characters"], layout__text_fits=False)
    assert compare_defects([fits], same_box) == ([], [fits], [])
    other_box = result("failed_checks", ["layout.text_fits: bb-02: code-api: line 3 has 49 characters"], layout__text_fits=False)
    assert compare_defects([fits], other_box) == ([fits], [], [])
    count = "coverage.slide_count: 26 slides; 20-24 are required"
    assert compare_defects([count], result("invalid_spec", [count.replace("26", "25")], coverage__slide_count=False)) == ([], [count], [])
    schema = "schema.valid_schema: slide 2 (bb-01): wrong type"
    assert compare_defects([schema], result("invalid_spec", ["schema.valid_schema: not JSON"], schema__valid_schema=False)) == ([], [], [schema])
    part = "coverage.four_levels: level 'agent' has no 'outcome' slide"
    gone = result("invalid_spec", ["coverage.four_levels: level 'agent' is missing"], coverage__four_levels=False)
    assert compare_defects([part], gone) == ([], [part], [])
    crash = "build: OSError: disk full"
    assert compare_defects([crash, fits], result("build_error", [crash])) == ([], [], [fits])
    assert compare_defects([crash], result("invalid_spec", [schema], schema__valid_schema=False)) == ([], [], [crash])
    assert compare_defects([crash], {**result("failed_checks", [fits], layout__text_fits=False), "path": "deck_v1.pptx"}) == ([crash], [], [])
    fine = result("failed_checks", [], layout__text_fits=True)
    assert compare_defects([fits], fine, {"bb-01"}) == ([], [], [fits]) and compare_defects([fits], fine, {"bb-02"}) == ([fits], [], [])
    chat, tool = (f"coverage.main_components: level 'building_blocks': `{name}` is never shown" for name in ("ChatOpenAI", "@tool"))
    assert compare_defects([chat, tool], result("invalid_spec", [tool], coverage__main_components=False)) == ([chat], [], [])
    name = "completeness.measured_examples: a-02: the example uses f and never defines or imports it"
    crashed = "completeness.measured_examples: a-02: the example failed: KeyError"
    skipped = result("passed", [], completeness__measured_examples=True)
    skipped["checks"][0]["accepted"] = ["a-02"]
    assert compare_defects([name, crashed], skipped) == ([name], [], [crashed])
    summary, table = "coverage.required_parts: missing: a summary", "coverage.required_parts: missing: a comparison table"
    assert compare_defects([summary, table], result("invalid_spec", [table], coverage__required_parts=False)) == ([summary], [], [])


def test_a_revision_edits_a_copy_of_the_finished_outline_by_the_notes(full, outline):
    find(outline, "agent-outcome")["content"]["limitation"] = "מגבלה לא ברורה"
    raw = json.dumps(outline, ensure_ascii=False).encode()
    model = script(call("read_file", **READ_SKILL), edit("מגבלה לא ברורה", "מגבלה חדשה וברורה"), build())
    notes = "- agent-outcome: the limitation is unclear.\n"
    report = start(model, full, revise={"outline": raw, "notes": notes, "source": "runs/old/deck_v1.spec.json"})
    assert report["status"] == "passed" and [r["kind"] for r in report["rounds"]] == ["first_build"]
    revision = report["revision"]
    assert revision["changes"] == ["agent-outcome: changed content.limitation"] and revision["review_notes"] == [notes.strip()]
    assert revision["of"] == "runs/old/deck_v1.spec.json" and revision["outline_sha256"] == hashlib.sha256(raw).hexdigest()
    assert notes.strip() in str(model.seen[0][-1].text) and "revision" in [event["event"] for event in events(full)]


def test_a_revision_without_a_build_is_not_a_success(full, outline):
    raw = json.dumps(outline, ensure_ascii=False).encode()
    report = start(script(), full, revise={"outline": raw, "notes": "- x", "source": "s"})
    assert report["status"] == "agent_stopped" and report["deck"] is None and report["revision"]["changes"] == []


def test_a_revision_that_changes_nothing_is_not_a_success(full, outline):
    raw = json.dumps(outline, ensure_ascii=False).encode()
    source = f"{full}/runs/old/deck_v1.spec.json"
    report = start(script(build()), full, revise={"outline": raw, "notes": f"- see {source}", "source": source})
    assert report["status"] == "nothing_revised" and report["deck"] is None and report["outline_of_the_deck"] is None
    assert report["remaining_defects"] == ["the outline is the same as before the revision"]
    assert str(full) not in json.dumps(report["revision"]) and "revision starts from" in report["skill_evidence"]["note"]
    assert events(full)[-1]["status"] == "nothing_revised"


def test_a_failed_build_of_a_revision_is_repaired(full, outline):
    find(outline, "agent-outcome")["content"]["limitation"] = "מגבלה לא ברורה"
    raw, long = json.dumps(outline, ensure_ascii=False).encode(), "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    model = script(edit("מגבלה לא ברורה", long), build(), edit(long, "מגבלה חדשה"), build())
    report = start(model, full, revise={"outline": raw, "notes": "- x", "source": "s"})
    assert report["status"] == "passed" and report["used"]["repairs"] == 1
    assert report["revision"]["changes"] == ["agent-outcome: changed content.limitation"]


@pytest.mark.parametrize("arguments", [["--revise", "o.json"], ["--notes", "n.md"], ["--sample", "--revise", "o.json", "--notes", "n.md"], ["--revise", "o.json", "--notes", "empty.md"]])
def test_wrong_revision_arguments_stop_before_any_cost(arguments, tmp_path, monkeypatch):
    import run_agent

    (tmp_path / "o.json").write_text("{}")
    (tmp_path / "n.md").write_text("- x")
    (tmp_path / "empty.md").write_text(" \n")
    monkeypatch.setattr(run_agent, "ROOT", tmp_path)
    monkeypatch.setattr(run_agent, "run", lambda *a, **k: pytest.fail("the agent was started"))
    monkeypatch.setattr("sys.argv", ["run_agent.py", *arguments])
    with pytest.raises(SystemExit) as stop:
        run_agent.main()
    assert stop.value.code == 2


def test_earlier_runs_are_hidden(full):
    (full / "runs/old").mkdir(parents=True)
    (full / "runs/old/outline.json").write_text("old-secret-outline", encoding="utf-8")
    calls = [call("read_file", file_path="/run\u017f/old/outline.json"), call("read_file", file_path="/runs/old/outline.json"), call("grep", pattern="old-secret", path="/"), call("glob", pattern="**/*.json")]
    model = script(*calls)
    start(model, full)
    results = [str(message.text) for message in model.seen[4] if message.type == "tool"]
    assert len(results) == 4 and not any("old-secret-outline" in text or "/runs/old/outline.json:" in text for text in results)
    assert "/runs/old" not in results[3]


def test_the_model_call_limit_ends_the_run(full):
    model = script(*[call("ls", path="/") for _ in range(50)])
    report = start(model, full, limits=Limits(model_calls=5))
    assert report["status"] == "model_call_limit" and report["used"]["model_calls"] == 5 == len(model.seen)


def test_the_call_limit_covers_the_reminders_and_the_conversation_goes_on(full):
    model = script(call("ls", path="/"), AIMessage("done"), call("ls", path="/"), AIMessage("done"), call("ls", path="/"))
    report = start(model, full, limits=Limits(model_calls=4))
    assert report["status"] == "model_call_limit" and len(model.seen) == 4
    assert len(model.seen[2]) > len(model.seen[1]) and "has not passed yet" in str(model.seen[2][-1].text)


def test_the_time_limit_ends_the_run(full):
    report = start(script(*[call("ls", path="/") for _ in range(50)]), full, limits=Limits(seconds=0))
    assert report["status"] == "time_limit" and report["used"]["model_calls"] == 0


def test_the_cost_limit_ends_the_run(full, monkeypatch):
    monkeypatch.setitem(agent.PRICES, "scripted", (1_000_000, 0, 0))  # ten input tokens cost ten dollars
    model = script(*[call("ls", path="/") for _ in range(50)])
    monkeypatch.setattr(ScriptedModel, "model_name", "scripted", raising=False)
    report = start(model, full, limits=Limits(cost_usd=15))
    assert report["status"] == "cost_limit" and report["used"]["model_calls"] == 2 and report["used"]["estimated_cost_usd"] == 20


def test_a_claim_of_success_is_not_success(full):
    report = start(script(AIMessage("The deck passed all checks!")), full)
    assert report["status"] == "agent_stopped" and report["deck"] is None
    assert report["agent_statement"]["text"] and report["used"]["model_calls"] == 1 + agent.MAX_REMINDERS


def test_an_api_failure_leaves_a_clean_report(full):
    class Broken(ScriptedModel):
        def _generate(self, *args, **kwargs):
            raise RuntimeError(f"bad key sk-{'a' * 30} in {full}/x")

    report = start(Broken(messages=iter([]), tools=[], seen=[]), full)
    assert report["status"] == "agent_error" and "[secret]" in report["stopped_by"] and str(full) not in report["stopped_by"]


def test_the_log_has_no_secrets_or_local_paths(full):
    start(script(call("write_file", file_path=OUTLINE, content=f"key sk-{'b' * 30} {full} Bearer abc.def")), full)
    log = (full / "runs/t/trace.jsonl").read_text(encoding="utf-8")
    assert "sk-b" not in log and str(full) not in log and "abc.def" not in log and "[secret]" in log
    assert clean("task-force and risk-management-plan") == "task-force and risk-management-plan"


@pytest.mark.parametrize("change", [{"id": None}, {"id": 7}, {"id": "\ud800"}, {"content": {"transition": ["x"]}}, {"content": 5}])
def test_a_broken_last_outline_still_gives_a_report(full, outline, change):
    broken = copy.deepcopy(outline)
    find(broken, "agent-mechanism").update(change)
    text = json.dumps(broken)
    report = start(script(call("write_file", file_path=OUTLINE, content=text), build(), build()), full)
    assert report["status"] == "agent_stopped" and report["rounds"][0]["status"] == "invalid_spec"
    assert json.loads((full / "runs/t/run_report.json").read_text(encoding="utf-8"))["status"] == "agent_stopped"


def test_secrets_inside_lists_are_removed_from_the_log(full):
    start(script(call("write_todos", todos=[{"content": f"use sk-{'c' * 30}", "status": "pending"}])), full)
    assert "sk-c" not in (full / "runs/t/trace.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize("text", ["line\u2028separator", "next\u0085line", 'Bearer "abc"', "key:\nsk-" + "c" * 30])
def test_any_text_keeps_the_log_and_the_report_readable(full, outline, text):
    todo = call("write_todos", todos=[{"content": text, "status": "pending"}])
    report = start(script(call("read_file", **READ_SKILL), todo, write(outline), build(), AIMessage(text)), full)
    assert report["status"] == "passed" and report["skill_evidence"]["whole_skill_read_before_writing"] is True
    log = (full / "runs/t/trace.jsonl").read_text(encoding="utf-8")
    assert all(json.loads(line) for line in log.split("\n") if line) and "sk-c" not in log


def test_a_skill_read_in_the_same_message_as_the_outline_does_not_count(full, outline):
    report = start(script(together(call("read_file", **READ_SKILL), write(outline)), build()), full)
    assert report["skill_evidence"]["whole_skill_read_before_writing"] is False


def test_a_crashed_build_uses_up_a_round(full, outline, monkeypatch):
    def crash(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("deckgen.control.build_deck", crash)
    report = start(script(write(outline), *[build() for _ in range(9)]), full)
    assert report["status"] == "build_failed" and len(report["rounds"]) == Limits.spec_attempts
    assert "disk full" in report["remaining_defects"][0]


def test_an_interrupted_run_leaves_a_report(full):
    class Interrupted(ScriptedModel):
        def _generate(self, *args, **kwargs):
            raise KeyboardInterrupt

    report = start(Interrupted(messages=iter([]), tools=[], seen=[]), full)
    assert report["status"] == "interrupted" and (full / "runs/t/run_report.json").is_file()


def test_at_most_two_calls_are_paid_after_the_attempts_are_used_up(full, outline):
    find(outline, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    report = start(script(write(outline), *[build() for _ in range(20)]), full)
    assert report["status"] == "failed_after_repairs" and report["used"]["model_calls"] == 6
    assert report["agent_statement"]["text"] == ""  # the model asked for more builds and wrote no summary


@pytest.mark.parametrize("crowded", [False, True])
def test_the_outline_cannot_change_after_the_last_build(full, outline, crowded):
    if crowded:
        find(outline, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    builds = [build() for _ in range(3 if crowded else 1)]
    report = start(script(write(outline), *builds[:-1], together(builds[-1], edit(*BREAK)), edit(*BREAK)), full)
    assert report["status"] == ("failed_after_repairs" if crowded else "passed")
    assert (full / "runs/t/outline.json").read_bytes() == (full / f"runs/t/deck_v{len(builds)}.spec.json").read_bytes()


def test_the_summary_of_the_agent_is_kept_after_a_failure(full, outline):
    find(outline, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    report = start(script(write(outline), build(), build(), build(), AIMessage("One card is too full.")), full)
    assert report["status"] == "failed_after_repairs" and report["agent_statement"]["text"] == "One card is too full."


def test_a_to_do_update_after_the_last_build_leaves_room_for_the_summary(full, outline):
    todo = call("write_todos", todos=[{"content": "build", "status": "completed"}])
    report = start(script(write(outline), build(), todo, AIMessage("The deck is ready.")), full)
    assert report["status"] == "passed" and report["agent_statement"]["text"] == "The deck is ready."


def test_a_malformed_call_next_to_a_valid_one_gets_an_answer(full, outline):
    mixed = call("ls", path="/")
    mixed.invalid_tool_calls = [{"name": "read_file", "args": "{broken", "id": "bad-1", "error": None, "type": "invalid_tool_call"}]
    model = script(mixed, write(outline), build(), AIMessage("Done."))
    report = start(model, full)
    assert report["status"] == "passed"
    for messages in model.seen[1:]:
        answers = [message.tool_call_id for message in messages if message.type == "tool"]
        assert answers.count("bad-1") == 1 and len(answers) == len(set(answers))


def test_a_round_that_cannot_be_written_is_still_counted(full, outline, monkeypatch):
    def full_disk(*args):
        raise OSError("disk full")

    find(outline, "agent-outcome")["content"]["limitation"] = "משפט ארוך מאוד שלא נכנס לכרטיס " * 12
    monkeypatch.setattr("deckgen.control.save_json", full_disk)
    report = start(script(write(outline), *[build() for _ in range(9)]), full)
    assert report["status"] == "failed_after_repairs" and len(list((full / "runs/t").glob("*.pptx"))) == 3


def test_keys_are_removed_after_an_escaped_line_break_and_inside_quotes():
    key = "sk-" + "d" * 30
    for text in (f"a\\n{key}", f'Bearer "{key}"', f'Bearer \\"abcdef\\"', "Bearer 'abcdef'", f"\\u2028{key}", "Bearer\\nabcdef", "bearer: abcdef"):
        assert "ddd" not in clean(text) and "abcdef" not in clean(text)


def test_a_run_folder_is_never_reused(full):
    start(script(), full)
    with pytest.raises(FileExistsError):
        start(script(), full)


def test_outline_changes():
    old = {"slides": [{"id": "a", "title": "x", "content": {"k": 1}}, {"id": "b", "title": "y", "content": {}}]}
    new = {"slides": [{"id": "c", "title": "z", "content": {}}, {"id": "a", "title": "w", "content": {"k": 2}}]}
    changes = outline_changes(json.dumps(old).encode(), json.dumps(new).encode())
    assert changes == ["b: removed", "c: added", "a: changed title, content.k"]
    renamed = {"deck_title": "new", "slides": [{"id": "a", "content": {"k": 1}}, old["slides"][1]]}
    assert outline_changes(json.dumps(old).encode(), json.dumps(renamed).encode()) == ["outline: changed deck_title", "a: changed title"]
    assert "cannot be compared" in outline_changes(b"{", b"{}")[0]


def test_the_real_model_has_no_sub_agents(monkeypatch, full):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")
    loop = BuildLoop(full, "runs/t")
    (full / "runs/t").mkdir(parents=True)
    graph = agent.create_agent_for_run(agent.openai_model("gpt-5.4"), loop, agent.Trace(full / "runs/t/trace.jsonl"))
    names = set(graph.nodes["tools"].bound.tools_by_name)
    assert names == {"build_deck", "write_todos", "ls", "read_file", "write_file", "edit_file", "glob", "grep"} | (names & {"execute"})
