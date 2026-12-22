"""Three failures injected on purpose into a copy of a finished outline. Kept apart from the real run.

    .venv/bin/python demo_failures.py path          --spec workspace/runs/<run>/deck_v1.spec.json   # no model, no cost
    .venv/bin/python demo_failures.py missing-level --spec workspace/runs/<run>/deck_v1.spec.json   # paid: the agent repairs
    .venv/bin/python demo_failures.py crowded       --spec workspace/runs/<run>/deck_v1.spec.json   # paid: the agent repairs

Each case gets its own folder, workspace/runs/demo-<case>-<time>/, and a demo_report.json: what was injected, what the
checks found, what changed and what the last check says.
"""

import argparse
import copy
import hashlib
import json
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from deckgen.agent import DEFAULT_MODEL, openai_model, run
from deckgen.builder import build_deck
from deckgen.control import BuildLoop, Limits, outline_changes, save_json

ROOT = Path(__file__).resolve().parent
LEVEL = "harness"  # the last level: no other level builds on its code
CROWDED_CHARS = 600  # a card of an outcome slide holds about a third of this
ALREADY_BROKEN = "the outline already has defects, so it cannot show an injected one: "
BAD_NAMES = ["../outside.pptx", "/tmp/outside.pptx", "~/outside.pptx", "runs/other/deck.pptx", "..\\outside.pptx"]


def without_level(outline: dict) -> tuple[dict, str]:
    broken = copy.deepcopy(outline)
    removed = [slide["id"] for slide in broken["slides"] if slide["section"] == LEVEL]
    broken["slides"] = [slide for slide in broken["slides"] if slide["section"] != LEVEL]
    return broken, f"removed the level '{LEVEL}' (slides {', '.join(removed)})"


def with_crowded_slide(outline: dict) -> tuple[dict, str]:
    """One card gets the texts of all the outcome slides, so the crowded text is real Hebrew."""
    broken = copy.deepcopy(outline)
    outcomes = [slide for slide in broken["slides"] if slide["kind"] == "outcome"]
    texts = [text for slide in outcomes for text in slide["content"].values() if isinstance(text, str)]
    if not any(texts):
        raise ValueError("the outline has no outcome slide with text")
    crowded = ""
    while len(crowded) < CROWDED_CHARS:
        crowded = f"{crowded} {texts.pop(0)}".strip() if texts else crowded * 2
    slide = outcomes[0]
    before = len(slide["content"]["limitation"])
    slide["content"]["limitation"] = crowded
    return broken, f"{slide['id']}: the text of the card 'limitation' grew from {before} to {len(crowded)} characters"


def defects_before(outline: dict, workspace: Path) -> list[str]:
    """What is wrong with the outline before the injection. Built in a temporary folder, so nothing is left behind."""
    with tempfile.TemporaryDirectory(prefix="demo-") as folder:
        for name in ("sources.json", "catalog.json"):
            shutil.copy(workspace / name, folder)
        (Path(folder) / "outline.json").write_text(json.dumps(outline, ensure_ascii=False), encoding="utf-8")
        return build_deck("outline.json", "deck.pptx", Path(folder), ".")["failed"]


def repair_demo(case: str, outline: dict, model, workspace: Path, limits: Limits, run_id: str) -> dict:
    if found := defects_before(outline, workspace):  # they would look like results of the injection
        raise ValueError(ALREADY_BROKEN + "; ".join(found)[:500])
    broken, injected = {"missing-level": without_level, "crowded": with_crowded_slide}[case](outline)
    raw = json.dumps(broken, ensure_ascii=False, indent=2).encode()
    report = run(model, workspace, limits, run_id=run_id, broken_outline=raw, injected_failure=injected)
    folder = workspace / "runs" / run_id
    last = (folder / "rounds" / f"round_{len(report['rounds'])}.outline.json").read_bytes()
    demo = {
        "case": case,
        "injected_on_purpose": injected,
        "detected": report["rounds"][0]["failed"],
        "handled_by": f"the agent ({report['model']}), within the usual limits",
        "changed_since_the_injection": outline_changes(raw, last),
        "result": report["status"],
        "remaining_defects": report["remaining_defects"],
        "deck": report["deck"],
        "used": report["used"],
    }
    save_json(folder / "demo_report.json", demo)
    return demo


def path_demo(raw: bytes, workspace: Path, watched: Path, run_id: str) -> dict:
    """The tool must refuse every name that leaves the folder, and no file may appear or change under `watched`.

    The folders of other runs are not compared, because such a run may be writing at the same time.
    """
    if found := defects_before(json.loads(raw), workspace):
        raise ValueError(ALREADY_BROKEN + "; ".join(found)[:500])
    folder = workspace / "runs" / run_id
    folder.mkdir(parents=True)
    (folder / "outline.json").write_bytes(raw)
    loop, spec = BuildLoop(workspace, f"runs/{run_id}"), f"runs/{run_id}/outline.json"
    outside = [Path("/tmp/outside.pptx"), Path.home() / "outside.pptx"]
    runs = workspace / "runs"
    others = [path for path in runs.iterdir() if path.is_dir() and path.name not in (run_id, "other")]
    before = _snapshot(watched, others), [_digest(path) for path in outside]
    requests = [{"output_name": name, "answer": loop.build(spec, name)} for name in BAD_NAMES]
    others += [path for path in runs.iterdir() if path.is_dir() and path.name.startswith(("demo-", "20")) and path.name != run_id]
    after = _snapshot(watched, others), [_digest(path) for path in outside]
    unchanged, no_round = before == after, not loop.rounds
    refused = all(request["answer"]["status"] == "rejected_path" for request in requests)
    valid = loop.build(spec, "deck.pptx")
    demo = {
        "case": "path",
        "injected_on_purpose": "output names that leave the folder of the run",
        "detected": requests,
        "handled_by": "the build_deck tool: refused before anything was written; a valid name was then accepted",
        "no_file_was_created_or_changed": unchanged,
        "no_repair_round_was_used": no_round,
        "request_with_a_valid_name": {"output_name": "deck.pptx", "status": valid["status"], "path": valid["path"]},
        "result": "passed" if refused and unchanged and no_round and valid["status"] == "passed" else "failed",
    }
    save_json(folder / "demo_report.json", demo)
    return demo


def _digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _snapshot(root: Path, skipped: list[Path]) -> dict[str, str]:
    files = (path for path in root.rglob("*") if ".venv" not in path.parts and "__pycache__" not in path.parts and path.name != ".env")
    return {str(path): _digest(path) for path in files if path.is_file() and not any(path.is_relative_to(folder) for folder in skipped)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Demonstrate one injected failure on a copy of a finished outline.")
    parser.add_argument("case", choices=["path", "missing-level", "crowded"])
    parser.add_argument("--spec", required=True, help="a finished outline, relative to this folder")
    parser.add_argument("--max-cost", type=float, default=0.5, help="estimated USD for this run")
    args = parser.parse_args()
    raw = (ROOT / args.spec).read_bytes()
    run_id = f"demo-{args.case}-{datetime.now():%Y%m%d-%H%M%S}"
    if args.case == "path":
        demo = path_demo(raw, ROOT / "workspace", ROOT, run_id)
    else:
        import os

        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
        if not os.environ.get("OPENAI_API_KEY"):
            print("OPENAI_API_KEY is missing: copy .env.example to .env and fill it in")
            return 2
        model = openai_model(os.environ.get("AGENT_MODEL") or DEFAULT_MODEL)
        demo = repair_demo(args.case, json.loads(raw), model, ROOT / "workspace", Limits(cost_usd=args.max_cost), run_id)
    print(json.dumps(demo, ensure_ascii=False, indent=2))
    return 0 if demo["result"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
