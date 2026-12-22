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


def test_illustration_that_needs_a_model_is_tried_with_a_fake_one(single):
    content = find(single, "agent-code")["content"]
    code = "from langchain.agents import create_agent\n\nagent = create_agent('openai:gpt-5.4')"
    ask = "print(agent.invoke({'messages': 'hi'})['messages'][-1].text)"
    content.update(expected_output="anything", output_kind="illustration", code=code, input=ask)
    assert failed(single) == {}
    checks = check_examples(Outline.model_validate(single), CATALOG)
    assert checks[1].info == "0 measured examples executed; 1 illustrations accepted without a measured output (agent-code: needs a model; the code ran with a fake model)"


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
        ("from pydantic import BaseModel\nclass S(BaseModel):\n    'Find it.'\n    q: str\n@tool(args_schema=S)\ndef f(q: str) -> str:\n    ...", []),
        ("from pydantic import BaseModel\nclass S(BaseModel):\n    q: str\n@tool(args_schema=S)\ndef f(q: str) -> str:\n    ...", ["f"]),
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


@pytest.mark.parametrize(
    "code, names",
    [
        ("from langchain.agents import create_agent\ncreate_agent(model=llm, tools=[])\nHumanMessage('x')", ["HumanMessage", "llm"]),
        ("import os.path as p, json\nfor i in range(3):\n    print(p.sep, json, i)", []),
        ("def f(a, *b, c=1, **d):\n    return [x for x in (a, b, c, d)]\nprint((lambda q: q)(f(1)))", []),
        ("try:\n    pass\nexcept ValueError as e:\n    print(e)\nwith open('x') as h:\n    print(h)\nif (n := 3):\n    print(n)", []),
        ("match [1]:\n    case [a, *rest]:\n        print(a, rest)\n    case {'k': v, **more}:\n        print(v, more)", []),
        ("class A:\n    x: int = 1\nprint(A().x, __name__)", []),
        ("from os import *\nprint(getcwd())", []),
    ],
)
def test_undefined_names(code, names):
    assert examples.undefined_names(code) == names


def test_an_illustration_with_a_missing_import_is_a_defect(single):
    content = find(single, "agent-code")["content"]
    content.update(output_kind="illustration", input="ChatOpenAI(model='x').invoke([HumanMessage('hi')])", expected_output="hi")
    assert "HumanMessage" in failed(single)["measured_examples"][0]


TOOL = """from langchain_core.tools import tool

@tool
def search_catalog(topic: str) -> list:
    \"\"\"Find courses.\"\"\"
    return [topic]
"""
MODEL_EXAMPLES = {
    "manual loop": """from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, ToolMessage
llm = ChatOpenAI(model="gpt-5.4-mini").bind_tools([search_catalog])
messages = [HumanMessage("Which courses teach agents?")]
ai = llm.invoke(messages)
call = ai.tool_calls[0]
result = search_catalog.invoke(call["args"])
messages += [ai, ToolMessage(str(result), tool_call_id=call["id"])]
print(call["name"], llm.invoke(messages).content)""",
    "routed graph": """from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
llm = ChatOpenAI(model="gpt-5.4-mini").bind_tools([search_catalog])
builder = StateGraph(MessagesState)
builder.add_node("model", lambda state: {"messages": [llm.invoke(state["messages"])]})
builder.add_node("tools", ToolNode([search_catalog]))
builder.add_edge(START, "model")
builder.add_conditional_edges("model", tools_condition)
builder.add_edge("tools", "model")
print(len(builder.compile().invoke({"messages": "hi"})["messages"]))""",
    "agent with memory and middleware": """from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware
from langgraph.checkpoint.memory import InMemorySaver
limit = ModelCallLimitMiddleware(run_limit=5)
agent = create_agent("openai:gpt-5.4-mini", tools=[search_catalog], middleware=[limit], checkpointer=InMemorySaver())
config = {"configurable": {"thread_id": "1"}}
print(agent.invoke({"messages": [{"role": "user", "content": "hi"}]}, config)["messages"][-1].content)""",
    "deep agent": """from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
backend = FilesystemBackend(root_dir="workspace", virtual_mode=True)
agent = create_deep_agent(model="openai:gpt-5.4-mini", tools=[search_catalog], skills=["/skills/"], backend=backend)
print(agent.invoke({"messages": [{"role": "user", "content": "Write a guide"}]})["messages"][-1].text)""",
    "streaming": """from langchain_openai import ChatOpenAI
for chunk in ChatOpenAI(model="gpt-5.4-mini").stream("hi"):
    print(chunk.text)""",
}


@pytest.mark.parametrize("name", MODEL_EXAMPLES)
def test_correct_examples_run_with_the_fake_model(name):
    program = f"{TOOL}\n{MODEL_EXAMPLES[name]}"
    assert examples.not_measurable(program) and not examples.no_fake_run(program) and not examples.undefined_names(program)
    succeeded, output = examples.run_program(program, CATALOG, fake_model=True)
    assert succeeded and output.strip(), output


@pytest.mark.parametrize(
    "ask, problem",
    [("print(agent.invoke('Build a guide'))", "Expected dict"), ("agent.invoke({'messages': 'hi'})", "prints nothing")],
)
def test_a_wrong_use_of_an_agent_is_found_without_a_real_model(single, ask, problem):
    code = "from deepagents import create_deep_agent\n\nagent = create_deep_agent(model='openai:gpt-5.4')"
    content = find(single, "agent-code")["content"]
    content.update(expected_output="Saved", output_kind="illustration", code=code, input=ask)
    assert problem in failed(single)["measured_examples"][0]


# Correct code that a fixed answer cannot satisfy, and what the fake model makes of it
DEPENDS_ON_THE_ANSWER = {
    "routing by the answer": """from typing import TypedDict
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
class State(TypedDict):
    intent: str
llm = ChatOpenAI(model="gpt-5.4-mini")
g = StateGraph(State)
g.add_node("classify", lambda s: {"intent": llm.invoke("catalog or chat?").text})
g.add_edge(START, "classify")
g.add_conditional_edges("classify", lambda s: s["intent"], {"catalog": END, "chat": END})
print(g.compile().invoke({"intent": ""}))""",
    "a file of the deep agent": """from deepagents import create_deep_agent
agent = create_deep_agent(model="openai:gpt-5.4-mini", tools=[search_catalog])
r = agent.invoke({"messages": [("user", "Write /guide.md")]})
print(r["files"]["/guide.md"]["content"])""",
    "a file on the disk": """from pathlib import Path
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
agent = create_deep_agent(model="openai:gpt-5.4-mini", backend=FilesystemBackend(root_dir=".", virtual_mode=True))
agent.invoke({"messages": [("user", "Write /guide.md")]})
print(Path("guide.md").read_text())""",
    "a lookup by ID": """from langchain.agents import create_agent
from langchain_core.tools import tool
@tool
def hours(course_id: str) -> int:
    \"\"\"Hours of a course.\"\"\"
    return {"AI101": 24}[course_id]
agent = create_agent("openai:gpt-5.4-mini", tools=[hours])
print(agent.invoke({"messages": [("user", "How long is AI101?")]})["messages"][-1].text)""",
    "output only for some answers": """from langchain_openai import ChatOpenAI
if "yes" in ChatOpenAI(model="gpt-5.4-mini").invoke("yes or no?").text:
    print("yes")""",
}


@pytest.mark.parametrize("name", DEPENDS_ON_THE_ANSWER)
def test_a_failure_that_depends_on_the_answer_is_not_a_defect(single, name):
    content = find(single, "agent-code")["content"]
    code = f"{TOOL}\n{DEPENDS_ON_THE_ANSWER[name]}"
    content.update(expected_output="Saved", output_kind="illustration", code=code, input="done = True", depends_on=[])
    assert failed(single) == {}
    check = check_examples(Outline.model_validate(single), CATALOG)[1]
    assert "agent-code: needs a model; not confirmed" in check.info and check.accepted == ["agent-code"]


@pytest.mark.parametrize(
    "code",
    [
        "from typing import Literal\nfrom langchain_core.tools import tool\nfrom langchain_openai import ChatOpenAI\n@tool\ndef find(level: Literal['beginner', 'advanced']) -> str:\n    'Find.'\n    return level\n"
        "ai = ChatOpenAI(model='x').bind_tools([find]).invoke('hi')\nprint(find.invoke(ai.tool_calls[0]['args']))",
        "from langchain_core.tools import tool\nfrom langchain_openai import ChatOpenAI\n@tool('search_catalog')\ndef search(topic: str) -> str:\n    'Find.'\n    return topic\n"
        "ai = ChatOpenAI(model='x').bind_tools([search]).invoke('hi')\nprint(ai.tool_calls[0]['name'])",
    ],
)
def test_the_fake_model_uses_the_allowed_values_and_the_given_name_of_a_tool(code):
    succeeded, output = examples.run_program(code, CATALOG, fake_model=True)
    assert succeeded and output.strip() in ("beginner", "search_catalog"), output


def test_a_result_without_the_attribute_is_a_defect_also_after_the_answer(single):
    code = "from langchain.agents import create_agent\n\nagent = create_agent('openai:gpt-5.4')"
    content = find(single, "agent-code")["content"]
    content.update(expected_output="Saved", output_kind="illustration", code=code, input="print(agent.invoke({'messages': 'hi'}).content)")
    assert "'dict' object has no attribute 'content'" in failed(single)["measured_examples"][0]


@pytest.mark.parametrize("field, problem", [("content", "print `.text`"), ("text", None)])
def test_a_deep_agent_with_a_model_name_answers_in_blocks(single, field, problem):
    """deepagents turns on the Responses API for `openai:...`, so `.content` is a list there."""
    code = "from deepagents import create_deep_agent\n\nagent = create_deep_agent(model='openai:gpt-5.4')"
    ask = f"print(agent.invoke({{'messages': 'hi'}})['messages'][-1].{field})"
    find(single, "agent-code")["content"].update(expected_output="Saved", output_kind="illustration", code=code, input=ask)
    found = failed(single)
    assert problem in found["measured_examples"][0] if problem else found == {}


@pytest.mark.parametrize("model", ["", "model='google_genai:gemini-2.5-pro'", "model='anthropic:claude-sonnet-5-6'"])
def test_a_model_of_another_provider_is_not_a_defect(single, model):
    code = f"from deepagents import create_deep_agent\n\nagent = create_deep_agent({model})"
    ask = "print(agent.invoke({'messages': 'hi'})['messages'][-1].text)"
    find(single, "agent-code")["content"].update(expected_output="Saved", output_kind="illustration", code=code, input=ask)
    assert failed(single) == {}


@pytest.mark.parametrize(
    "code, ask",
    [
        ("from langchain_openai import ChatOpenAI\n\nreply = ChatOpenAI(model='gpt-5.4').invoke('hi')", "print(reply.content_blocks)"),
        ("from deepagents import create_deep_agent\n\nagent = create_deep_agent(model='openai:gpt-5.4')", "print(agent.invoke({'messages': 'hi'}))"),
    ],
)
def test_printing_blocks_or_a_whole_result_on_purpose_is_accepted(single, code, ask):
    find(single, "agent-code")["content"].update(expected_output="Saved", output_kind="illustration", code=code, input=ask)
    assert failed(single) == {}


def test_a_wrong_input_is_a_defect_also_after_a_correct_call(single):
    code = "from langchain.agents import create_agent\n\nagent = create_agent('openai:gpt-5.4')\nagent.invoke({'messages': 'hi'})"
    find(single, "agent-code")["content"].update(expected_output="x", output_kind="illustration", code=code, input="print(agent.invoke('hi'))")
    assert "Expected dict" in failed(single)["measured_examples"][0]


def test_structured_output_of_an_agent_is_not_tried():
    program = "from langchain.agents import create_agent\nagent = create_agent('openai:gpt-5.4', response_format=dict)"
    assert examples.no_fake_run(program) == "it needs structured output"


def test_an_option_that_turns_on_the_responses_api_is_noticed(single):
    code = "from langchain_openai import ChatOpenAI\n\nllm = ChatOpenAI(model='gpt-5.4-mini', reasoning={'effort': 'low'})"
    find(single, "agent-code")["content"].update(expected_output="x", output_kind="illustration", code=code, input="print(llm.invoke('hi').content)")
    assert "print `.text`" in failed(single)["measured_examples"][0]


def test_type_parameters_are_defined_names():
    assert examples.undefined_names("def first[T](items: list[T]) -> T:\n    return items[0]") == []


def test_an_incomplete_sub_agent_is_reported_with_all_its_required_fields(single):
    code = "from deepagents import create_deep_agent\n\nagent = create_deep_agent(model='openai:gpt-5.4', subagents=[{'name': 'writer'}])"
    content = find(single, "agent-code")["content"]
    content.update(expected_output="Saved", output_kind="illustration", code=code, input="print(agent.invoke({'messages': 'hi'}))")
    assert "`name`, `description` and `system_prompt`" in failed(single)["measured_examples"][0]


def test_structured_output_is_accepted_and_reported_as_not_tried(single):
    code = "from langchain_openai import ChatOpenAI\n\nllm = ChatOpenAI(model='x').with_structured_output(dict)"
    content = find(single, "agent-code")["content"]
    content.update(expected_output="Saved", output_kind="illustration", code=code, input="print(llm.invoke('hi'))")
    assert failed(single) == {}
    assert "not tried: it needs structured output" in check_examples(Outline.model_validate(single), CATALOG)[1].info
