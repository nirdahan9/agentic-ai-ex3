import copy
import json
import shutil
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
SAMPLE = json.loads((PROJECT / "tests" / "fixtures" / "sample_spec.json").read_text(encoding="utf-8"))
LEVELS = {  # with the main components that the slides of the level must show
    "building_blocks": "`ChatOpenAI`, `AIMessage`, `@tool`",
    "orchestration": "`StateGraph`",
    "agent": "`create_agent`",
    "harness": "`create_deep_agent`",
}


def synthetic_outline() -> dict:
    """A 20-slide spec made by cloning the sample's templates. It tests the machinery; it is not a real deck."""
    by_id = {slide["id"]: slide for slide in SAMPLE["slides"]}
    slides = []

    def add(template: str, new_id: str, section: str, **content) -> None:
        slide = copy.deepcopy(by_id[template])
        slide.update(id=new_id, section=section)
        slide["content"].update(content)
        slides.append(slide)

    add("T1", "open-title", "opening")
    add("T2", "open-goals", "opening", purpose="goals")
    add("T3", "open-layers", "opening")
    for level, components in LEVELS.items():
        add("T4", f"{level}-mechanism", level, bullets=[components, *by_id["T4"]["content"]["bullets"][1:]])
        add("T5", f"{level}-code", level)
        add("T6", f"{level}-outcome", level)
        if level == "orchestration":  # the check looks for a call; a real graph would only make the tests slower
            slides[-2]["content"]["code"] += "\nclass Graph:\n    def add_conditional_edges(self, *names): ...\nGraph().add_conditional_edges('search', len)"
    add("T7", "compare-table", "comparison")
    add("T2", "compare-choice", "comparison")
    add("T8", "process-flow", "process")
    add("T2", "closing-summary", "closing", purpose="summary")
    add("T9", "closing-sources", "closing")
    return {**{key: SAMPLE[key] for key in ("deck_title", "language", "scenario")}, "slides": slides}


@pytest.fixture
def outline() -> dict:
    return synthetic_outline()


@pytest.fixture
def workspace(tmp_path) -> Path:
    """A temporary working folder with the real source list and catalog."""
    root = tmp_path / "workspace"
    root.mkdir()
    for name in ("sources.json", "catalog.json"):
        shutil.copy(PROJECT / "workspace" / name, root / name)
    return root


@pytest.fixture
def write_spec(workspace):
    def write(spec: dict, name: str = "outline.json") -> str:
        (workspace / name).write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        return name

    return write


def find(spec: dict, slide_id: str) -> dict:
    return next(slide for slide in spec["slides"] if slide["id"] == slide_id)
