"""The submitted files: they fit each other, the evidence is clean, and the notebook runs without an API key."""

import collections
import copy
import hashlib
import json
import os
import re
import shutil
import zipfile

import nbformat
import pypdfium2
import pytest
from conftest import PROJECT
from nbclient import NotebookClient
from pptx import Presentation

from deckgen.builder import build_deck, load_sources, parse_outline
from deckgen.checks import check_pptx

FINAL, EVIDENCE, WORKSPACE = PROJECT / "final", PROJECT / "evidence", PROJECT / "workspace"
CREATION = EVIDENCE / "1-creation-20261222-181004"
REVISION = EVIDENCE / "2-revision-20261222-182429"
PRIVATE = re.compile(r"sk-[A-Za-z0-9_-]{8,}|lsv2_\w+|/Users/|/home/|[A-Z]:\\\\Users|/private/|/var/folders|(?<![0-9a-f])\d{9}(?![0-9a-f])|[\w.+-]+@[\w-]+\.(?:com|org|net|ac|co|il)\b")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def events(folder):
    return [json.loads(line) for line in (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()]


def test_the_final_deck_matches_its_outline_and_report():
    outline, schema = parse_outline((FINAL / "outline.json").read_bytes())
    assert schema.passed and len(outline.slides) == 22
    assert [c.name for c in check_pptx(FINAL / "deck.pptx", outline, load_sources(WORKSPACE)) if not c.passed] == []
    report = read(FINAL / "deck.report.json")
    assert report["status"] == "passed" and report["coverage_checked"] and report["sha256"] == sha(FINAL / "deck.pptx")


def test_the_pdf_has_the_letters_and_digits_of_every_slide():
    """The order of mixed Hebrew text differs in a PDF, so the letters and digits of every slide are counted."""
    def count(text):
        return collections.Counter(character for character in text if character.isalnum())

    slides, pdf = Presentation(str(FINAL / "deck.pptx")).slides, pypdfium2.PdfDocument(FINAL / "deck.pdf")
    assert len(slides) == len(pdf)
    for slide, page in zip(slides, pdf):
        texts = [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame]
        texts += [cell.text for shape in slide.shapes if shape.has_table for row in shape.table.rows for cell in row.cells]
        assert count(" ".join(texts)) == count(page.get_textpage().get_text_range())
    pdf.close()


def test_every_step_starts_from_the_outline_of_the_step_before():
    created, revised = CREATION / "rounds/round_2.outline.json", REVISION / "rounds/round_1.outline.json"
    assert read(REVISION / "run_report.json")["revision"]["outline_sha256"] == sha(created)
    notes = (PROJECT / "review/notes_20261222-181004.md").read_text(encoding="utf-8").strip().splitlines()
    assert read(REVISION / "run_report.json")["revision"]["review_notes"] == notes
    before, after = read(revised), read(FINAL / "outline.json")
    label = before["slides"][2]["content"]["items"][3]
    assert label["label"] == "מסגרת עבודה" and before != after
    label["label"] = "מסגרת עבודה לסוכן"
    assert before == after  # the one manual change


def test_the_log_of_the_creation_shows_the_whole_process():
    log = events(CREATION)
    skill = WORKSPACE / "skills/four-levels-he-deck/SKILL.md"
    assert log[0]["skill"]["sha256"] == sha(skill)[:16] and log[0]["brief"]["sha256"] == sha(WORKSPACE / "brief.json")[:16]
    done = [e for e in log if e["event"] == "tool_result"]
    skill_read = next(i for i, e in enumerate(done) if str(e.get("path")).endswith("/SKILL.md") and e["whole_file_read"])
    written = next(i for i, e in enumerate(done) if e["tool"] == "write_file")
    builds = [(i, e["build_status"]) for i, e in enumerate(done) if e["tool"] == "build_deck"]
    assert [status for _, status in builds] == ["failed_checks", "passed"]
    repaired = [i for i, e in enumerate(done) if e["tool"] == "edit_file" and builds[0][0] < i < builds[1][0]]
    assert skill_read < written < builds[0][0] and repaired
    report = read(CREATION / "run_report.json")
    assert report["used"]["repairs"] == 1 and report["injected_failure"] is None


@pytest.mark.parametrize("name, defect", [("missing-level", "level 'harness' is missing"), ("crowded", "body-limitation: the text needs")])
def test_the_injected_failures_are_still_found(name, defect, tmp_path):
    folder = EVIDENCE / f"demo-{name}"
    (tmp_path / "outline.json").write_bytes((folder / "rounds/round_1.outline.json").read_bytes())
    found = build_deck("outline.json", "deck.pptx", tmp_path, "out", WORKSPACE)["failed"]
    saved = read(folder / "demo_report.json")
    assert found == saved["detected"] and any(defect in item for item in found)
    assert saved["result"] == "passed" and read(folder / "run_report.json")["rounds"][-1]["status"] == "passed"


def test_no_private_data_in_the_submitted_files():
    files = [path for folder in (FINAL, EVIDENCE, PROJECT / "review") for path in folder.rglob("*") if path.is_file()]
    files += [PROJECT / "assignment_03.ipynb", PROJECT / "README.md", PROJECT / "changes.md", PROJECT.parent / "README.md"]
    assert len(files) > 30
    for path in files:
        if path.suffix not in (".pptx", ".pdf"):
            assert not PRIVATE.search(path.read_text(encoding="utf-8")), path.name
    with zipfile.ZipFile(FINAL / "deck.pptx") as package:  # slides, notes and properties
        parts = [package.read(name).decode("utf-8") for name in package.namelist() if name.endswith((".xml", ".rels"))]
    # the sizes of shapes are long numbers, so only the texts are searched for ID numbers
    assert not any(PRIVATE.search(text) for part in parts for text in re.findall(r">([^<]+)<|Target=\"([^\"]+)\"", part) for text in text)
    properties = Presentation(str(FINAL / "deck.pptx")).core_properties
    pdf = pypdfium2.PdfDocument(FINAL / "deck.pdf")
    assert not any(PRIVATE.search(page.get_textpage().get_text_range()) for page in pdf)
    assert (properties.author, properties.last_modified_by, pdf.get_metadata_dict()["Author"]) == ("deckgen",) * 3
    pdf.close()


FAKE_AGENT = """
import re
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
import deckgen.agent

class Scripted(BaseChatModel):
    @property
    def _llm_type(self):
        return "scripted"
    def bind_tools(self, tools, **options):
        return self
    def _generate(self, messages, stop=None, run_manager=None, **options):
        folder = re.search(r"runs/[\\w-]+", str(messages)).group()
        steps = [
            ("write_file", {"file_path": f"/{folder}/outline.json", "content": Path("final/outline.json").read_text(encoding="utf-8")}),
            ("build_deck", {"spec_path": f"{folder}/outline.json", "output_name": "deck.pptx"}),
        ]
        done = sum(message.type == "tool" for message in messages)
        calls = [{"name": name, "args": args, "id": str(done)} for name, args in steps[done:done + 1]]
        return ChatResult(generations=[ChatGeneration(message=AIMessage("" if calls else "done", tool_calls=calls))])

deckgen.agent.openai_model = lambda name: Scripted()
"""


@pytest.fixture
def notebook(tmp_path, monkeypatch):
    """The saved notebook, and a function that runs it in a copy of the project without keys, .env and earlier runs."""
    for name in ("deckgen", "evidence", "final"):
        shutil.copytree(PROJECT / name, tmp_path / name)
    shutil.copytree(WORKSPACE, tmp_path / "workspace", ignore=shutil.ignore_patterns("runs"))
    shutil.copy(PROJECT / "demo_failures.py", tmp_path)
    for name in [name for name in os.environ if name.endswith("_API_KEY")]:
        monkeypatch.delenv(name)

    def execute(cells):
        NotebookClient(cells, timeout=300, kernel_name="python3", resources={"metadata": {"path": str(tmp_path)}}).execute()
        return cells

    return nbformat.read(PROJECT / "assignment_03.ipynb", 4), execute


def shown(cell):
    """Printed text and tables; a kernel may send one print in several parts. The version of the deck does not matter."""
    text = "".join(o.get("text", "") or o.get("data", {}).get("text/markdown", "") for o in cell.outputs)
    return re.sub(r"rebuilt/notebook/deck_v\d+", "rebuilt/notebook/deck_v1", text)


def test_the_saved_notebook_shows_what_its_cells_print_now_without_a_key(notebook):
    saved, execute = notebook
    code = [cell for cell in saved.cells if cell.cell_type == "code"]
    assert [cell.execution_count for cell in code] == list(range(1, len(code) + 1)) and "RUN_AGENT = False" in code[0].source
    new = [cell for cell in execute(copy.deepcopy(saved)).cells if cell.cell_type == "code"]
    for before, after in zip(code, new):
        if "find_soffice()" not in before.source:  # this cell also works without LibreOffice, with another message
            assert shown(before) == shown(after)
    printed = "".join(map(shown, new))
    for line in ("same content as the submitted final/deck.pptx: True", "same answers as in the saved run: True", "nothing was created outside: True", "status decided by the checks: passed"):
        assert line in printed
    assert printed.count("same as in the log: True") == 2


def test_the_paid_branch_of_the_notebook_works_with_a_fake_model(notebook):
    saved, execute = notebook
    first = next(cell for cell in saved.cells if cell.cell_type == "code")
    first.source = first.source.replace("RUN_AGENT = False", "RUN_AGENT = True") + FAKE_AGENT
    printed = "".join(shown(cell) for cell in execute(saved).cells if cell.cell_type == "code")
    assert re.search(r"outline: workspace/runs/[\w-]+/deck_v1\.spec\.json", printed)
    assert "status decided by the checks: passed" in printed
