"""The bounded build loop. Code counts the rounds and decides the status; the model only asks for a build."""

import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .builder import build_deck
from .paths import PathRejected, redact, resolve_input

LISTS = ("coverage.required_parts", "completeness.sources", "completeness.no_placeholders", "coverage.main_components")  # the text names each defect
MAX_FAILED = 40  # defects sent back to the agent in one report


@dataclass(frozen=True)
class Limits:
    spec_attempts: int = 3  # rejected outlines before the first deck exists
    repairs: int = 2  # rounds after the first deck, whatever their result
    model_calls: int = 40
    seconds: float = 20 * 60
    cost_usd: float = 2.0  # estimated; checked only for models with known prices


@dataclass
class BuildLoop:
    """Runs every build request of one run and keeps a report per round."""

    workspace: Path
    folder: str  # of this run, relative to the workspace
    limits: Limits = field(default_factory=Limits)
    coverage: bool = True
    rounds: list[dict] = field(default_factory=list)
    unconfirmed: list[str] = field(default_factory=list)  # defects of earlier rounds that were not checked again
    refused: int = 0
    _last_outline: bytes = b""
    _seen_slides: set[str] = field(default_factory=set, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def built(self) -> bool:
        return any(entry["path"] for entry in self.rounds)

    @property
    def repairs(self) -> int:
        return sum(entry["kind"] == "repair" for entry in self.rounds)

    @property
    def passed(self) -> bool:
        return bool(self.rounds) and self.rounds[-1]["status"] == "passed"

    @property
    def exhausted(self) -> bool:
        if self.built:
            return self.repairs >= self.limits.repairs
        return len(self.rounds) >= self.limits.spec_attempts

    @property
    def finished(self) -> bool:
        return self.passed or self.exhausted

    def build(self, spec_path: str, output_name: str) -> dict:
        """One request of the agent. Requests beyond the limits do not build anything.

        One at a time: a model may send several tool calls together, and each must see the rounds before it.
        """
        with self._lock:
            return self._build(spec_path, output_name)

    def _build(self, spec_path: str, output_name: str) -> dict:
        if self.finished:
            self.refused += 1
            reason = "the deck already passed" if self.passed else "no attempts are left"
            return {"status": "already_passed" if self.passed else "limit_reached", "message": f"Nothing was built: {reason}. Stop here."}
        try:
            spec_file = resolve_input(self.workspace, spec_path)
            if not spec_file.is_relative_to((self.workspace / self.folder).resolve()):
                raise PathRejected("the outline must be in the folder of this run")
        except PathRejected as error:
            return {"status": "rejected_path", "failed": [f"path: {error}"]}
        raw = spec_file.read_bytes()
        try:
            result = build_deck(spec_path, output_name, self.workspace, self.folder, coverage=self.coverage)
        except Exception as error:  # also a request that crashed uses up a round
            message = redact(f"build: {type(error).__name__}: {error}", self.workspace)[:500]
            result = {"status": "build_error", "path": None, "slide_count": 0, "failed": [message]}
        if result["status"] == "rejected_path":
            return {"status": "rejected_path", "failed": result["failed"]}
        kind = "repair" if self.built else "first_build" if result["path"] else "no_deck"
        self._record(kind, result, raw)
        return self._answer(result)

    def _record(self, kind: str, result: dict, raw: bytes) -> None:
        number = len(self.rounds) + 1
        earlier = [*self.rounds[-1]["failed"], *self.unconfirmed] if self.rounds else []
        slides = _slide_ids(raw)
        self._seen_slides |= slides
        gone = self._seen_slides - slides
        fixed, changed, self.unconfirmed = compare_defects(earlier, result, gone)
        removed = []
        if result["status"] == "passed":  # the removed slides cannot come back any more
            removed = [item for item in self.unconfirmed if _slide(item) in gone]
            self.unconfirmed = [item for item in self.unconfirmed if item not in removed]
        entry = {
            "round": number,
            "kind": kind,
            "status": result["status"],
            "path": result["path"],
            "slide_count": result["slide_count"],
            "failed": result["failed"],
            "fixed_since_last_round": fixed,
            "still_failing_in_another_way": changed,
            "not_confirmed_as_fixed": self.unconfirmed,
            "removed_with_their_slide": removed,
            "outline_changes": outline_changes(self._last_outline, raw) if number > 1 else [],
        }
        self.rounds.append(entry)  # counted before anything is written: a full disk must not give extra rounds
        self._last_outline = raw
        folder = self.workspace / self.folder / "rounds"
        folder.mkdir(exist_ok=True)
        (folder / f"round_{number}.outline.json").write_bytes(raw)
        report = {**entry, "checks": result.get("checks", [])}
        save_json(folder / f"round_{number}.report.json", report)

    def not_confirmed(self) -> list[str]:
        return [f"{item[:400]} (from an earlier round; not confirmed as fixed)" for item in self.unconfirmed]

    def _answer(self, result: dict) -> dict:
        """What the agent sees: the facts it needs for a repair, and how many rounds are left."""
        found = result["failed"] + ([] if result["status"] == "passed" else self.not_confirmed())
        failed = [item[:500] for item in found[:MAX_FAILED]]
        if len(found) > MAX_FAILED:
            failed.append(f"... and {len(found) - MAX_FAILED} more")
        left = self.limits.repairs - self.repairs if self.built else self.limits.spec_attempts - len(self.rounds)
        return {
            "status": result["status"],
            "path": result["path"],
            "slide_count": result["slide_count"],
            "checks": {f"{check['group']}.{check['name']}": check["passed"] for check in result.get("checks", [])},
            "failed": failed,
            "attempts_left": 0 if result["status"] == "passed" else left,
        }


def _slide_ids(raw: bytes) -> set[str]:
    try:
        return {str(slide["id"]) for slide in json.loads(raw)["slides"]}
    except (ValueError, KeyError, TypeError, RecursionError):
        return set()


def compare_defects(earlier: list[str], result: dict, gone: set[str] = frozenset()) -> tuple[list[str], list[str], list[str]]:
    """Sorts the earlier defects that are not reported again word for word: fixed, changed, not confirmed.

    Not confirmed: the check did not run again, or the slide is `gone` from the outline and may come back.

    The place of a defect decides, not its text: a box that is still too full in another line is not fixed. The first
    schema errors can hide others, so a schema defect is fixed only when the whole schema passes.
    """
    checks = {f"{check['group']}.{check['name']}": check for check in result.get("checks", [])}
    failing = {_place(item) for item in result["failed"]}
    fixed, changed, unconfirmed = [], [], []
    for item in dict.fromkeys(earlier):
        name, slide = item.split(": ")[0], _slide(item)
        if item in result["failed"]:
            continue
        if _place(item) in failing:
            changed.append(item)
            continue
        if name == "build":
            ran = bool(result.get("path"))
        elif name == "file.report_written":  # reported only when it fails
            ran = bool(result.get("path"))
        elif name.startswith("schema."):
            ran = name in checks and checks[name]["passed"]
        else:
            check = checks.get(name, {})
            ran = bool(check) and slide not in gone and slide not in check.get("not_checked", [])
            if slide in check.get("accepted", []):  # it did not run: this settles only a request for this label, or a missing name
                ran = ran and ("'illustration'" in item or "never defines or imports" in item)
        (fixed if ran else unconfirmed).append(item)
    return fixed, changed, unconfirmed


def _slide(defect: str) -> str:
    """The slide (or the level) that a defect names."""
    return (defect.split(": ") + [""])[1]


def _place(defect: str) -> str:
    """`layout.text_fits: bb-01: code-api: line 2 ...` -> the check, the slide and the box."""
    parts = defect.split(": ")
    if parts[0] in LISTS:
        return defect
    if level := re.match(r"level '\w+'", ": ".join(parts[1:])):  # a missing level hides what else is wrong with it
        return f"{parts[0]}: {level.group()}"
    if parts[0].startswith("coverage."):
        return re.sub(r"\d+", "N", ": ".join(parts[:2]))
    return ": ".join(parts[: 3 if parts[0].startswith("layout.") or parts[0] == "completeness.code_syntax" else 2])


def save_json(path: Path, data: dict) -> None:
    """Accepts any text a model wrote, also invalid Unicode, and never leaves a half-written file."""
    content = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(content.encode("utf-8", "backslashreplace"))
    temporary.replace(path)


def outline_changes(before: bytes, after: bytes) -> list[str]:
    """Which slides changed between two outlines, and in which fields."""
    try:
        old, new = (json.loads(raw) for raw in (before, after))
        old_slides, new_slides = ({slide["id"]: slide for slide in spec["slides"]} for spec in (old, new))
    except (ValueError, KeyError, TypeError, RecursionError):
        return ["one of the two outlines is not readable, so they cannot be compared"]
    changes = [f"outline: changed {key}" for key in {**old, **new} if key != "slides" and old.get(key) != new.get(key)]
    changes += [f"{name}: removed" for name in old_slides if name not in new_slides]
    for name, slide in new_slides.items():
        if name not in old_slides:
            changes.append(f"{name}: added")
            continue
        before_slide = old_slides[name]
        fields = [key for key in {**before_slide, **slide} if key != "content" and slide.get(key) != before_slide.get(key)]
        content, old_content = slide.get("content"), old_slides[name].get("content")
        if isinstance(content, dict) and isinstance(old_content, dict):
            fields += [f"content.{key}" for key in {**old_content, **content} if content.get(key) != old_content.get(key)]
        if fields:
            changes.append(f"{name}: changed {', '.join(fields)}")
    if [name for name in old_slides if name in new_slides] != [name for name in new_slides if name in old_slides]:
        changes.append("the slide order changed")
    return changes
