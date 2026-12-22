"""Slide code: syntax, dependencies, and real execution of the examples marked as measured."""

import os
import time

import pytest
from conftest import PROJECT, find

from deckgen import examples
from deckgen.checks import check_examples
from deckgen.schema import Outline

CATALOG = PROJECT / "workspace" / "catalog.json"


def failed(spec):
    return {c.name: c.details for c in check_examples(Outline.model_validate(spec), CATALOG) if not c.passed}


@pytest.fixture
def single(outline):
    """Only one code slide, to keep the tests fast."""
    outline["slides"] = [slide for slide in outline["slides"] if slide["kind"] != "code" or slide["id"] == "agent-code"]
    return outline


def test_measured_example_really_runs(single):
    assert failed(single) == {}


def test_wrong_measured_output_is_found_and_the_real_one_is_shown(single):
    find(single, "agent-code")["content"]["expected_output"] = "['AI101']"
    details = failed(single)["measured_examples"]
    assert "['AI101', 'LG201', 'DA301']" in details[0]


def test_illustration_that_needs_a_model_is_not_executed(single):
    content = find(single, "agent-code")["content"]
    content.update(expected_output="anything", output_kind="illustration", code="agent = create_agent(model)\nraise SystemExit(1)")
    assert failed(single) == {}
    checks = check_examples(Outline.model_validate(single), CATALOG)
    assert checks[1].info == "0 measured examples executed; 1 illustrations accepted without a measured output (agent-code: needs a model)"


def test_a_local_example_cannot_be_called_an_illustration(single):
    find(single, "agent-code")["content"].update(expected_output="total nonsense", output_kind="illustration")
    assert "must be 'measured'" in failed(single)["measured_examples"][0]


LOCAL = {
    "import re\nprint(re.sub('a', 'b', 'aa'))": "bb",
    "from datetime import date\nprint(date(2026, 1, 2))": "2026-01-02",
    "import random\nrandom.seed(1)\nprint(random.choice([7]))": "7",
    "input = {'topic': 'x'}\nprint(input)": "{'topic': 'x'}",
    "def f():\n    'Search.'\nprint(f.__doc__)": "Search.",
    "print('id\\ttitle')": "id    title",
    "import asyncio\nasync def f(): return 1\nprint(asyncio.run(f()))": "1",
    "async def f(): return 1\nprint(await f())": "1",
    "from typing import TypedDict, get_type_hints\nclass S(TypedDict):\n    a: 'int'\nprint(get_type_hints(S))": "{'a': <class 'int'>}",
    "from pathlib import Path\nprint(Path.cwd())": "[local]",
    "class Clock:\n    def now(self): return 5\nprint(Clock().now())": "5",
    "from datetime import date\ntoday = date(2026, 1, 2)\nprint(today)": "2026-01-02",
}


def set_example(single, code, output, kind):
    code, _, call = code.rpartition("\n")
    find(single, "agent-code")["content"].update(code=code or "x = 1", input=call, expected_output=output, output_kind=kind)


@pytest.mark.parametrize("code", LOCAL)
def test_ordinary_local_examples_can_be_measured(single, code):
    set_example(single, code, LOCAL[code], "measured")
    assert failed(single) == {}


UNSTABLE = [
    "import random\nprint(random.Random().choice([1, 2]))",
    "import random\nprint(random.choice([1, 2]))",
    "from datetime import datetime\nprint(datetime.now())",
    "from datetime import date\nprint(date.today())",
    "import time\nprint(time.strftime('%Y'))",
    "from time import ctime\nprint(ctime()[:3])",
    "import uuid\nprint(uuid.uuid4())",
    "from langgraph.prebuilt import create_react_agent\nprint(create_react_agent('openai:gpt-5.4', []))",
    "print(object())",
]


@pytest.mark.parametrize("code", [*UNSTABLE, "print(open('catalog.json').read())"])
def test_an_example_that_cannot_be_measured_may_be_an_illustration(single, code):
    set_example(single, code, "something", "illustration")
    assert failed(single) == {}
    checks = check_examples(Outline.model_validate(single), CATALOG)
    assert "0 measured examples executed; 1 illustrations" in checks[1].info and "agent-code: " in checks[1].info
    set_example(single, code, "something", "measured")
    assert "'illustration'" in failed(single)["measured_examples"][0]


def test_sets_print_in_the_same_order_in_every_run():
    program = "print({'agent', 'graph', 'model', 'tool', 'skill'})"
    assert len({examples.run_program(program, CATALOG) for _ in range(4)}) == 1


def test_very_deep_code_is_a_failed_check(single):
    find(single, "agent-mechanism")["content"]["api"] = "x = " + "-" * 100_000 + "1"
    assert "code_syntax" in failed(single)


def test_code_that_parses_but_does_not_compile_is_found(single):
    find(single, "agent-mechanism")["content"]["api"] = "return 1"
    assert "code_syntax" in failed(single)


def test_repeated_dependencies_are_rejected_quickly(single):
    slides = [slide for slide in single["slides"] if slide["kind"] != "code"]
    template = find(single, "agent-code")
    chain = []
    for n in range(12):
        content = {**template["content"], "depends_on": [f"c{n - 1}"] * 6 if n else [], "output_kind": "illustration"}
        chain.append({**template, "id": f"c{n}", "content": {**content, "code": "create_agent"}})
    single["slides"] = slides + chain
    started = time.monotonic()
    assert any("repeats a slide" in d for d in failed(single)["code_syntax"])
    assert time.monotonic() - started < 2


def test_syntax_errors_are_found_in_every_code_field(single):
    find(single, "agent-code")["content"]["input"] = "print("
    find(single, "agent-mechanism")["content"]["api"] = "agent = = 1"
    details = failed(single)["code_syntax"]
    assert any("agent-code: input" in d for d in details) and any("agent-mechanism: api" in d for d in details)


def test_dependencies_run_first_and_must_be_earlier(outline):
    first, second = find(outline, "building_blocks-code"), find(outline, "agent-code")
    outline["slides"] = [s for s in outline["slides"] if s["kind"] != "code" or s in (first, second)]
    second["content"].update(
        code="total = len(CATALOG)", input="print(total)", expected_output="4", depends_on=["building_blocks-code"]
    )
    assert failed(outline) == {}
    first["content"]["depends_on"] = ["agent-code"]  # later, and circular
    assert "not an earlier slide" in failed(outline)["code_syntax"][0]
    first["content"]["depends_on"] = ["agent-mechanism"]  # not a code slide
    assert "not an earlier slide" in failed(outline)["code_syntax"][0]


@pytest.mark.parametrize(
    "code",
    [
        "import os",
        "import subprocess",
        "from pathlib import os",
        "from urllib.request import urlopen",
        "eval('1')",
        "open('x')",
        "().__class__",
        "from pathlib import Path\nPath('x').write_text('y')",
        "from deepagents.backends import LocalShellBackend",
        "import deepagents.backends as b\nb.LocalShellBackend()",
        "from . import x",
        "import pathlib\npathlib.os.system('ls')",
        "import operator\noperator.methodcaller('write_text', 'x')",
        "import collections\ncollections._sys.modules",
        "from collections import _sys",
        "import asyncio\nasyncio.create_subprocess_exec('ls')",
    ],
)
def test_unsafe_programs_are_refused(code):
    assert examples.unsafe_reason(code)


def test_api_keys_are_not_visible_to_examples(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret-value")
    succeeded, output = examples.run_program("import os\nprint(sorted(os.environ))", CATALOG)
    assert succeeded and "OPENAI_API_KEY" not in output
    assert os.environ["OPENAI_API_KEY"] == "secret-value"


def test_an_endless_example_is_stopped():
    assert examples.run_program("while True: pass", CATALOG, timeout=1) == (False, "timed out after 1 seconds")


@pytest.mark.parametrize("line", ["'x'", "'x' * 10**6"])
def test_an_example_that_prints_forever_is_stopped_early(line):
    started = time.monotonic()
    succeeded, message = examples.run_program(f"while True: print({line})", CATALOG, timeout=20)
    assert not succeeded and "printed more than" in message
    assert time.monotonic() - started < 10


@pytest.mark.parametrize(
    "program",
    [
        "print(open({outside!r}).read())",
        "from pathlib import Path\nprint(Path({outside!r}).read_text())",
        "import operator, pathlib\noperator.methodcaller('write_text', 'x')(pathlib.Path({outside!r}))",
        "import os\nos.remove({outside!r})",
        "import os\nos.rename({outside!r}, 'here')",
        "import os\nos.symlink({outside!r}, 'link')\nprint(open('link').read())",
        "import os\nprint(os.listdir(os.path.dirname({outside!r})))",
        "import subprocess\nprint(subprocess.run(['cat', {outside!r}], capture_output=True).stdout)",
        "import os\nos.system('cat ' + {outside!r})",
        "import socket\nsocket.create_connection(('127.0.0.1', 9))",
        "import sqlite3\nsqlite3.connect({outside!r} + '.db')",
        "import sqlite3\nsqlite3.connect('file:' + {outside!r} + '.db?mode=rwc', uri=True)",
        "import asyncio\nasyncio.run(asyncio.create_subprocess_exec('cat', {outside!r}))",
    ],
)
def test_the_running_example_cannot_leave_its_folder(tmp_path, program):
    """These programs skip the static filter on purpose, to test the guard inside the process."""
    outside = tmp_path / "secret.txt"
    outside.write_text("secret-value", encoding="utf-8")
    succeeded, message = examples.run_program(program.format(outside=str(outside)), CATALOG)
    assert not succeeded and "PermissionError: an example may" in message
    assert "secret-value" not in message
    assert outside.read_text(encoding="utf-8") == "secret-value"


def test_langgraph_and_langchain_examples_run_under_the_guard():
    program = """
from typing import TypedDict
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain.agents import create_agent
from langgraph.graph import START, END, StateGraph
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend

class State(TypedDict):
    topic: str

graph = StateGraph(State)
graph.add_node("shout", lambda state: {"topic": state["topic"].upper()})
graph.add_edge(START, "shout")
graph.add_edge("shout", END)
print(graph.compile().invoke({"topic": "agents"}))
model = GenericFakeChatModel(messages=iter([AIMessage("hi")]))
print(create_agent(model).invoke({"messages": [("user", "x")]})["messages"][-1].content)
create_deep_agent(model=model, backend=FilesystemBackend(root_dir=".", virtual_mode=True))
print("ok")
"""
    assert examples.run_program(program, CATALOG) == (True, "{'topic': 'AGENTS'}\nhi\nok\n")


ERRORS = {
    "from langchain_core.tools import tool\n@tool\ndef f(n: int) -> int:\n    'x'\n    return n\nf.invoke({'n': 'a'})": "ValidationError",
    "async def f(): return 1\nimport asyncio\nawait f()\nasyncio.run(f())": "asyncio.run() cannot be called",
    "x = 1\nprint(y)": "NameError: name 'y' is not defined (at: print(y))",
}


@pytest.mark.parametrize("program", ERRORS)
def test_a_failed_example_reports_the_exception_itself(program):
    succeeded, message = examples.run_program(program, CATALOG)
    assert not succeeded and ERRORS[program] in message


@pytest.mark.parametrize("code", ["print({}['api_key'])", "raise ValueError('bad credentials')"])
def test_a_broken_illustration_is_not_mistaken_for_a_missing_service(single, code):
    set_example(single, code, "something", "illustration")
    assert "the example failed" in failed(single)["measured_examples"][0]


def test_a_future_import_in_a_later_slide_is_moved_to_the_top(outline):
    code = find(outline, "agent-code")
    code["content"].update(code="from __future__ import (\n    annotations,\n)\nn = 1", input="print(n)", expected_output="1")
    code["content"]["depends_on"] = ["building_blocks-code"]
    assert failed(outline) == {}


def test_errors_do_not_contain_local_folders():
    succeeded, message = examples.run_program("from langchain_core.tools import nothing_here", CATALOG)
    assert not succeeded and "nothing_here" in message
    assert str(PROJECT) not in message


@pytest.mark.parametrize(
    "code, names",
    [
        ("@tool\ndef f(q: str) -> str:\n    return q", ["f"]),
        ("@tool('find')\nasync def f(q: str) -> str:\n    ...", ["f"]),
        ("@tool\ndef f(q: str) -> str:\n    'Find it.'\n    ...", []),
        ("@tool(description='Find it.')\ndef f(q: str) -> str:\n    ...", []),
        ("def f(q: str) -> str:\n    return q", []),
    ],
)
def test_a_tool_needs_a_docstring_as_in_langchain(code, names):
    assert examples.tools_without_description(code) == names
    program = "from langchain_core.tools import tool\n" + code
    if names:
        with pytest.raises(ValueError, match="docstring"):
            exec(program, {})
    else:
        exec(program, {})


def test_a_tool_without_a_docstring_on_an_api_slide_is_a_defect(outline):
    slide = next(slide for slide in outline["slides"] if slide["kind"] == "mechanism")
    slide["content"]["api"] = "@tool\ndef search_catalog(q: str) -> str:\n    return q"
    syntax = check_examples(Outline.model_validate(outline), CATALOG)[0]
    assert not syntax.passed and "needs a docstring" in syntax.details[0]
