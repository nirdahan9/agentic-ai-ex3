"""A sanitized JSONL log of the agent run: every model call and every tool call, as they happened.

Long texts are stored as length and hash with a short preview. Keys and local folder names are removed.
"""

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langgraph.errors import GraphBubbleUp

from .control import BuildLoop
from .paths import redact

PREVIEW = 300
CLOSING_CALLS = 2  # after the last build; a model often updates its to-do list before it sums up
_SECRET = re.compile(r"(?:(?<![A-Za-z0-9])|(?<=\\[nrtbf])|(?<=\\u[0-9a-fA-F]{4}))(?:sk|lsv2|ghp|github_pat)[-_][A-Za-z0-9_-]{10,}|(?i:bearer)(?:\s|:|\\[nrt])+[\\\"']*[^\s\"'\\]+")


# USD per million tokens (input, cached input, output), from the model's page on 2026-12-22
PRICES = {"gpt-5.4": (2.5, 0.25, 15.0)}


class RunStopped(RuntimeError):
    """The code ended the run. `status` goes into the report; None means that the build rounds decide it."""

    def __init__(self, status: str | None, message: str):
        super().__init__(message)
        self.status = status


def clean(text: str, *folders: Path) -> str:
    return _SECRET.sub("[secret]", redact(text, *folders))


def clean_all(value: Any, *folders: Path) -> Any:
    """`clean` for every string in a nested structure. Done before serializing, so the line stays valid JSON."""
    if isinstance(value, str):
        return clean(value, *folders)
    if isinstance(value, dict):
        return {str(key): clean_all(item, *folders) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_all(item, *folders) for item in value]
    return value


class Trace:
    """Writes the log and counts model calls and tokens. The counts come from here, not from the model."""

    def __init__(self, path: Path, *folders: Path, prices: tuple | None = None, clock=time.monotonic):
        self.prices = prices
        self.path, self.folders, self.clock, self.started = path, folders, clock, clock()
        self.model_calls = self.input_tokens = self.cached_tokens = self.output_tokens = 0
        self._lines_read: dict[str, set[int]] = {}
        path.touch(exist_ok=False)

    @property
    def seconds(self) -> float:
        return self.clock() - self.started

    @property
    def cost(self) -> float | None:
        """Estimated USD, or None when the prices of the model are not known."""
        if self.prices is None:
            return None
        amounts = (self.input_tokens - self.cached_tokens, self.cached_tokens, self.output_tokens)
        return round(sum(tokens * price for tokens, price in zip(amounts, self.prices)) / 1_000_000, 4)

    def text(self, value: str) -> Any:
        value = clean(value, *self.folders)
        if len(value) <= PREVIEW:
            return value
        return {"chars": len(value), "sha256": hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:16], "preview": value[:PREVIEW]}

    def whole_file_read(self, path: str, shown: str) -> bool | None:
        """Whether the reads of a workspace file so far returned all its lines. `read_file` cuts without a notice."""
        root = self.folders[0].resolve() if self.folders else None
        file = (root / path.lstrip("/")).resolve() if root else None
        if file is None or not file.is_relative_to(root) or not file.is_file():
            return None
        lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
        read = self._lines_read.setdefault(path, set())
        read |= {number for number, line in enumerate(lines) if line.strip() in shown}
        return len(read) == len(lines)

    def write(self, event: str, **fields) -> None:
        line = {"t": round(self.seconds, 1), "event": event, **fields}
        with self.path.open("a", encoding="utf-8", errors="backslashreplace") as file:
            file.write(json.dumps(clean_all(line, *self.folders), ensure_ascii=False, default=str) + "\n")


class TraceMiddleware(AgentMiddleware):
    """Logs every call. Before each model call, stops a run that used up its calls, its time or its budget."""

    def __init__(self, trace: Trace, loop: BuildLoop):
        super().__init__()
        self.trace, self.loop, self.closing = trace, loop, 0

    def wrap_model_call(self, request, handler):
        trace, limits = self.trace, self.loop.limits
        if self.loop.finished:  # the agent may sum up; its tool calls are refused below
            if self.closing == CLOSING_CALLS:
                raise RunStopped(None, "the deck passed" if self.loop.passed else "the build attempts are used up")
            self.closing += 1
        if trace.model_calls >= limits.model_calls:
            raise RunStopped("model_call_limit", f"the run used its {limits.model_calls} model calls")
        if trace.seconds > limits.seconds:
            raise RunStopped("time_limit", f"the run passed its limit of {limits.seconds:g} seconds")
        if trace.cost is not None and trace.cost > limits.cost_usd:
            raise RunStopped("cost_limit", f"the run passed its limit of ${limits.cost_usd:g}")
        trace.model_calls += 1  # counted before the call: a failed call is also a call
        number, started = trace.model_calls, trace.seconds
        response = handler(request.override(messages=answer_malformed_calls(request.messages)))
        for message in response.result:
            usage = getattr(message, "usage_metadata", None) or {}
            cached = (usage.get("input_token_details") or {}).get("cache_read", 0)
            trace.input_tokens += usage.get("input_tokens", 0)
            trace.cached_tokens += cached
            trace.output_tokens += usage.get("output_tokens", 0)
            trace.write(
                "model_call",
                number=number,
                seconds=round(trace.seconds - started, 1),
                input_tokens=usage.get("input_tokens", 0),
                cached_tokens=cached,
                output_tokens=usage.get("output_tokens", 0),
                tools_requested=[call["name"] for call in getattr(message, "tool_calls", [])],
                text=trace.text(str(message.text)),
            )
        return response

    def wrap_tool_call(self, request, handler):
        call = request.tool_call
        arguments = {name: self.trace.text(v) if isinstance(v, str) else v for name, v in call["args"].items()}
        self.trace.write("tool_call", tool=call["name"], args=arguments)
        try:
            if self.loop.finished and call["name"] != "build_deck":  # `build_deck` answers this itself
                raise PermissionError("the run is over and nothing can change; write your summary now, without tools")
            if names_a_hidden_file(call["args"]):
                raise PermissionError("names that start with a dot are not available")
            result = handler(request)
        except (GraphBubbleUp, RunStopped):
            raise
        except Exception as error:  # a bad path or pattern is the model's mistake: tell it, and go on
            message = clean(f"{type(error).__name__}: {error}", *self.trace.folders)[:500]
            result = ToolMessage(message, tool_call_id=call["id"], name=call["name"], status="error")
        if not isinstance(result, ToolMessage):
            self.trace.write("tool_result", tool=call["name"], status="state update")
            return result
        text, extra = str(result.text), {}
        if call["name"] == "read_file" and result.status != "error":
            extra["path"] = call["args"].get("file_path")
            extra["whole_file_read"] = self.trace.whole_file_read(str(extra["path"]), text)
        if call["name"] == "build_deck":
            extra = _build_facts(text, self.trace)
        self.trace.write("tool_result", tool=call["name"], status=result.status, **extra, result=self.trace.text(text))
        return result


def answer_malformed_calls(messages: list) -> list:
    """A tool call with broken JSON is not executed, but it is sent back to the API, which needs an answer to every call."""
    answered = {message.tool_call_id for message in messages if isinstance(message, ToolMessage)}
    result = []
    for message in messages:
        result.append(message)
        for call in getattr(message, "invalid_tool_calls", None) or []:
            if call.get("id") and call["id"] not in answered:
                text = "This call was not executed: its arguments are not valid JSON. Send it again."
                result.append(ToolMessage(text, tool_call_id=call["id"], name=call.get("name") or "unknown", status="error"))
    return result


def names_a_hidden_file(arguments: dict) -> bool:
    """The permission patterns of deepagents 0.6.8 do not match names such as `/skills/.x/SKILL.md` and allow them."""
    paths = [str(arguments.get(name) or "").replace("\\", "/") for name in ("file_path", "path")]
    return any(part.startswith(".") and part not in (".", "..") for path in paths for part in path.split("/"))


def _build_facts(text: str, trace: Trace) -> dict:
    """The result of a build in full: the checks are the point of the log."""
    try:
        answer = json.loads(text)
        return {"build_status": answer["status"], "failed": [clean(item, *trace.folders) for item in answer.get("failed", [])]}
    except (ValueError, KeyError, TypeError):
        return {}
