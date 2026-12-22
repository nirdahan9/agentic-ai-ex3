"""Syntax check and local execution of the code examples shown on the slides.

The examples are written by a model, so they run in a separate process with an empty environment (no API
keys), a temporary folder, a time limit, an output limit and an import allowlist. A Python audit hook in that
process blocks reading and writing outside the folder, network connections and new processes. This contains
mistakes; it is not a security sandbox, and code written to escape it could succeed.
"""

import ast
import builtins
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import warnings
from pathlib import Path

from .paths import redact
from .schema import Outline

TIMEOUT_SECONDS = 30
MAX_OUTPUT_BYTES = 20_000
MODEL_NAMES = {"ChatOpenAI", "init_chat_model", "create_agent", "create_deep_agent"}
ALLOWED_IMPORTS = {
    "__future__", "abc", "asyncio", "collections", "contextlib", "copy", "dataclasses", "datetime", "decimal", "deepagents",
    "enum", "functools", "itertools", "json", "langchain", "langchain_core", "langgraph", "math", "operator", "pathlib",
    "pprint", "pydantic", "random", "re", "statistics", "string", "textwrap", "time", "typing", "typing_extensions", "uuid",
}  # fmt: skip
FORBIDDEN_NAMES = {
    "__builtins__", "__import__", "attrgetter", "breakpoint", "compile", "delattr", "eval", "exec", "getattr", "globals",
    "locals", "methodcaller", "open", "setattr", "vars", "LocalShellBackend",
}  # fmt: skip
# Reachable through allowed modules, for example `from pathlib import os` or `pathlib.os`
FORBIDDEN_MODULES = {
    "builtins", "codecs", "ctypes", "http", "importlib", "io", "multiprocessing", "os", "pickle", "requests",
    "httpx", "shutil", "signal", "socket", "subprocess", "sys", "threading", "urllib", "LocalShellBackend",
}  # fmt: skip
FORBIDDEN_ATTRIBUTES = FORBIDDEN_MODULES | {
    "attrgetter", "chmod", "create_subprocess_exec", "create_subprocess_shell", "hardlink_to", "home", "expanduser", "local_shell", "methodcaller", "open", "rename", "replace_file", "rmdir",
    "symlink_to", "system", "touch", "unlink", "write_bytes", "write_text",
}  # fmt: skip
ALLOWED_DUNDERS = {"__annotations__", "__doc__", "__init__", "__name__", "__qualname__"}
CLOCK_AND_IDS = {"monotonic", "perf_counter", "time_ns", "uuid1", "uuid4"}
# A local run stops with one of these when the example needs a service
NEEDS_SERVICE = re.compile(
    r"may not use the network|OpenAIError: .*(?:api_key|credentials)|resolve authentication method|ConnectionError"
    r"|api[ _-]?key\b.{0,40}\b(?:required|missing|must be set|not set)|requires the \S*langchain-\S+ package", re.IGNORECASE
)  # fmt: skip
CLOCK_CALLS = {"now", "today", "utcnow"}
CLOCK_FUNCTIONS = {"asctime", "ctime", "gmtime", "localtime", "strftime", "time"}  # of the module `time`
_ERROR_MARK = "example-error: "
_AFTER_ANSWER = "after the first fake answer: "
# An error after the first answer of the fake model may come from what it said. These cannot: a wrong input of a graph, a
# missing import, or an attribute that a message, a result or a graph does not have. Others stay unclear, also real mistakes.
_CERTAIN = r"AttributeError: '(?!NoneType|str|list)\w+' object|ImportError|ModuleNotFoundError|InvalidUpdateError: Expected dict"
_UNCLEAR = re.compile(rf"\A(?:{_AFTER_ANSWER}(?!{_CERTAIN})|timed out|stopped: )")


def syntax_error(code: str) -> str | None:
    """Top-level `await` is accepted, as in a notebook cell; the runner supports it too."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            compile(code, "<slide>", "exec", ast.PyCF_ALLOW_TOP_LEVEL_AWAIT, dont_inherit=True)  # stricter than ast.parse
    except (SyntaxError, ValueError) as error:
        return f"{getattr(error, 'msg', error)} (line {getattr(error, 'lineno', '?')})"
    except (MemoryError, RecursionError):
        return "the code is nested too deeply"
    return None


def tools_without_description(code: str) -> list[str]:
    """Functions with `@tool` that LangChain refuses at definition time: no docstring and no description.

    The docstring of an `args_schema` class counts too. A schema that this code does not define gets the benefit of the doubt.
    """
    names, tree = [], ast.parse(code)
    undescribed = {node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and not ast.get_docstring(node)}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or ast.get_docstring(node):
            continue
        for decorator in node.decorator_list:
            called = isinstance(decorator, ast.Call)
            given = {keyword.arg for keyword in decorator.keywords} if called else set()
            schemas = [ast.unparse(keyword.value) for keyword in decorator.keywords if keyword.arg == "args_schema"] if called else []
            if schemas and schemas[0] not in undescribed:
                continue
            if getattr(decorator.func if called else decorator, "id", "") == "tool" and not given & {"description", None}:
                names.append(node.name)
    return names


def undefined_names(code: str) -> list[str]:
    """Names that a program uses and never defines or imports. For examples that are not executed."""
    tree, used, known = ast.parse(code), [], set(dir(builtins)) | {"__name__", "__file__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            used.append(node.id) if isinstance(node.ctx, ast.Load) else known.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            known.add(node.name)
        elif isinstance(node, (ast.TypeVar, ast.ParamSpec, ast.TypeVarTuple)):
            known.add(node.name)
        elif isinstance(node, ast.arg):
            known.add(node.arg)
        elif isinstance(node, ast.alias):
            if node.name == "*":
                return []
            known.add((node.asname or node.name).split(".")[0])
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            known.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            known.add(node.rest)
    return sorted(set(used) - known)


def unsafe_reason(code: str, also_allowed: frozenset[str] = frozenset()) -> str | None:
    """Why this program must not be executed, or None."""
    for node in ast.walk(ast.parse(code)):
        modules = []
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module or "."]
            blocked = FORBIDDEN_NAMES | FORBIDDEN_MODULES
            modules += [f"{node.module}.{alias.name}" for alias in node.names if alias.name.lstrip("_") in blocked]
        for module in modules:
            parts = module.split(".")
            if parts[0] not in ALLOWED_IMPORTS | also_allowed or (FORBIDDEN_NAMES | FORBIDDEN_MODULES) & {part.lstrip("_") for part in parts}:
                return f"import of '{module}' is not allowed in a measured example"
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            return f"'{node.id}' is not allowed in a measured example"
        if isinstance(node, ast.Attribute):
            hidden = node.attr.startswith("__") and node.attr not in ALLOWED_DUNDERS
            if hidden or node.attr.lstrip("_") in FORBIDDEN_ATTRIBUTES:  # also `collections._sys`
                return f"'.{node.attr}' is not allowed in a measured example"
    return None


def calls(code: str, name: str) -> bool:
    """Whether the code calls a function or method of this name. Code with a syntax error calls nothing."""
    if syntax_error(code):
        return False
    return any(isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] == name for node in ast.walk(ast.parse(code)))


def _names(program: str) -> set[str]:
    """Every variable, attribute and imported name the program mentions."""
    names = set()
    for node in ast.walk(ast.parse(program)):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names |= {alias.name for alias in node.names} | {getattr(node, "module", None) or ""}
    return names


def no_fake_run(program: str) -> str | None:
    """Why an example that needs a model cannot be tried with the fake one, or None."""
    given = {node.arg for node in ast.walk(ast.parse(program)) if isinstance(node, ast.keyword)}
    if "with_structured_output" in _names(program) or "response_format" in given:
        return "it needs structured output"
    return unsafe_reason(program, frozenset({"langchain_openai"}))


def depends_on_the_answer(error: str) -> bool:
    """Whether a failure with the fake model may come from its answer and not from the code."""
    return bool(_UNCLEAR.match(error))


def prints_raw_blocks(program: str, output: str) -> bool:
    """`.content` was printed as if it were text. Printing `content_blocks` or a whole result is a choice, not a mistake."""
    names = _names(program)
    return "content" in names and "content_blocks" not in names and "[{'type': 'text', 'text': 'A fake answer.'" in output


def prints(program: str) -> bool:
    return bool(_names(program) & {"print", "pprint", "pretty_print"})


def changes_between_runs(program: str) -> str | None:
    """Why the output cannot be reproduced later, even if two runs in a row agree. None if no reason is known."""
    imported, clock, seeded = set(), False, False
    for node in ast.walk(ast.parse(program)):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            clock |= node.module == "time" and bool({alias.name for alias in node.names} & CLOCK_FUNCTIONS)
        elif isinstance(node, ast.Call):
            owner, _, name = ast.unparse(node.func).rpartition(".")
            seeded |= name in ("seed", "Random") and bool(node.args or node.keywords)
            clock |= name in CLOCK_CALLS and owner.split(".")[-1] in ("date", "datetime")
            clock |= owner == "time" and name in CLOCK_FUNCTIONS
    if "random" in imported and not seeded:
        return "it uses random without a seed"
    return "it uses the current date or time" if clock else None


def not_measurable(program: str) -> str | None:
    """Why an example may be shown as an illustration without being run, or None."""
    names = _names(program)
    if names & MODEL_NAMES:
        return "needs a model"
    if reason := unsafe_reason(program):
        return reason
    if reason := changes_between_runs(program):
        return reason
    if names & CLOCK_AND_IDS:
        return "it uses the clock or generated IDs"
    return None


def _future_imports_first(program: str) -> str:
    """`from __future__` is only valid at the top of a file, and a later slide may start with it."""
    lines = program.split("\n")
    try:
        body = ast.parse(program).body
    except SyntaxError:
        return program + "\n"  # reported by the syntax check
    future = [node for node in body if isinstance(node, ast.ImportFrom) and node.module == "__future__"]
    if any(other.lineno <= (node.end_lineno or 0) and other.end_lineno >= node.lineno for node in future for other in body if other is not node):
        return program + "\n"  # shares a line with other code
    top = [" ".join(ast.unparse(node).split()) for node in future]
    for node in reversed(future):
        del lines[node.lineno - 1 : node.end_lineno]
    return "\n".join(top + lines) + "\n"


def assemble(outline: Outline, slide_id: str) -> str:
    """The full program of a code slide: the code it depends on, its own code, and its input."""
    slides = {slide.id: slide for slide in outline.slides if slide.kind == "code"}
    position = {slide.id: index for index, slide in enumerate(outline.slides)}
    order: list[str] = []

    def visit(current: str) -> None:
        if current in order:
            return
        for dependency in slides[current].content.depends_on:
            # Only earlier code slides are allowed, so the recursion always moves back and ends.
            if dependency not in slides or position[dependency] >= position[current]:
                raise ValueError(f"depends_on '{dependency}' (in {current}) is not an earlier slide with code")
            visit(dependency)
        order.append(current)

    visit(slide_id)
    return _future_imports_first("\n\n".join([slides[item].content.code for item in order] + [slides[slide_id].content.input]))


# Runs inside the child process, before the example. Audit hooks cannot be removed by Python code.
_BOOTSTRAP = """
import ast, asyncio, inspect, os, sys, types
folder = os.path.realpath(os.getcwd())
readable = [folder] + [os.path.realpath(p) for p in {sys.prefix, sys.base_prefix, sys.exec_prefix, *sys.path} if p]
devices = {"/dev/null", "/dev/urandom", "/dev/random"}
blocked = ("socket.connect", "socket.getaddrinfo", "subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.fork",
           "os.spawn", "os.startfile", "ctypes.dlsym", "sqlite3.load_extension", "webbrowser.")
changes = ("os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.link", "os.symlink", "os.chmod", "os.chown",
           "os.truncate", "shutil.")
real, inside_of = os.path.realpath, os.path.commonpath
def inside(path, roots):
    path = real(os.fsdecode(path))
    for root in roots:
        try:
            if inside_of([path, root]) == root:
                return True
        except ValueError:
            pass
    return path in devices
def guard(event, args):
    if event == "open":
        path, mode, flags = args
        if isinstance(path, int) or path is None:
            return
        writes = (flags or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        if not inside(path, [folder] if writes else readable):
            raise PermissionError("an example may only use files in its own folder")
    elif event in ("os.listdir", "os.scandir"):
        if args[0] is not None and not isinstance(args[0], int) and not inside(args[0], readable):
            raise PermissionError("an example may only use files in its own folder")
    elif event == "sqlite3.connect":
        if str(args[0]).startswith("file:") or not inside(args[0], [folder]):
            raise PermissionError("an example may only use files in its own folder")
    elif event.startswith(changes):
        if not all(inside(a, [folder]) for a in args if isinstance(a, (str, bytes))):
            raise PermissionError("an example may only change files in its own folder")
    elif event.startswith(blocked):
        raise PermissionError("an example may not use the network or start processes")
sys.dont_write_bytecode = True
with open("example.py", encoding="utf-8") as file:
    source = file.read()
answered = []
if sys.argv[1:] == ["fake-model"]:
    import json
    from langchain_core.messages import AIMessage, HumanMessage
    from langchain_core.messages.tool import ToolCall
    from langchain_core.outputs import ChatGeneration, ChatResult
    from langchain_openai import ChatOpenAI
    functions = [node for node in ast.walk(ast.parse(source)) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    given = [call.args[0] for node in functions for call in node.decorator_list if isinstance(call, ast.Call) and call.args]
    own = {node.name for node in functions} | {name.value for name in given if isinstance(name, ast.Constant)}  # @tool("name")
    samples = {"string": "agents", "integer": 1, "number": 1.0, "boolean": True, "array": [], "object": {}}
    def value(field):
        return field["enum"][0] if field.get("enum") else field.get("const", samples.get(field.get("type"), "agents"))
    def answer(self, messages, stop=None, run_manager=None, **options):
        answered.append(True)
        text = "A fake answer."
        if self._use_responses_api({**self._default_params, **options}):  # this API returns a list of blocks; deepagents turns it on for a model given by name
            text = [{"type": "text", "text": text, "annotations": []}]
        asked = [message.type for message in messages][::-1]
        since = asked[: asked.index("human")] if "human" in asked else asked
        for item in options.get("tools") or []:
            item = item.get("function", item)
            if item.get("name") in own and "tool" not in since:  # one request for a tool of the example, then an answer
                schema = item.get("parameters", {})
                values = {name: value(schema["properties"][name]) for name in schema.get("required", [])}
                calls = [ToolCall(name=item["name"], args=values, id="call_1")]
                return ChatResult(generations=[ChatGeneration(message=AIMessage("", tool_calls=calls))])
        return ChatResult(generations=[ChatGeneration(message=AIMessage(text))])
    async def answer_async(self, messages, stop=None, run_manager=None, **options):
        return answer(self, messages, stop, run_manager, **options)
    ChatOpenAI._generate, ChatOpenAI._agenerate = answer, answer_async
    ChatOpenAI._should_stream = lambda self, **options: False
main = sys.modules["__main__"] = types.ModuleType("__main__")
sys.addaudithook(guard)
code = compile(source, "example.py", "exec", ast.PyCF_ALLOW_TOP_LEVEL_AWAIT, dont_inherit=True)
try:
    result = eval(code, main.__dict__)
    if inspect.iscoroutine(result):  # the example uses top-level await
        asyncio.run(result)
except Exception as error:  # one clear line: the libraries end their tracebacks with links and notes
    trace, line = error.__traceback__, 0
    while trace:
        line = trace.tb_lineno if trace.tb_frame.f_code.co_filename == "example.py" else line
        trace = trace.tb_next
    after = "after the first fake answer: " if answered else ""
    where = f" (at: {source.splitlines()[line - 1].strip()})" if line else ""  # slides have no program line numbers
    print(f"\\nexample-error: {after}{type(error).__name__}: {' '.join(str(error).split())[:350]}{where}", file=sys.stderr)
    sys.exit(1)
"""


def _stop(process: subprocess.Popen) -> None:
    try:
        if hasattr(os, "killpg"):
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except (ProcessLookupError, PermissionError):
        pass  # already gone


def run_program(program: str, catalog: Path, timeout: float = TIMEOUT_SECONDS, fake_model: bool = False) -> tuple[bool, str]:
    """Run a program next to a copy of the catalog. Returns (succeeded, stdout or error).

    `fake_model` answers in place of every OpenAI model: it asks once for a tool of the example and then gives a fixed
    text. That shows whether the code runs, not what a real model would say.
    """
    with tempfile.TemporaryDirectory(prefix="example-", ignore_cleanup_errors=True) as folder:
        shutil.copy(catalog, Path(folder) / "catalog.json")
        (Path(folder) / "example.py").write_text(program, encoding="utf-8")
        environment = {"PATH": "/usr/bin:/bin", "HOME": folder, "TMPDIR": folder, "LANGSMITH_TRACING": "false"}
        if fake_model:
            environment["OPENAI_API_KEY"] = "not-a-key"  # the client is created and never used
        environment["PYTHONHASHSEED"] = "0"  # sets print in the same order in every run
        if "SYSTEMROOT" in os.environ:  # Windows cannot start Python without it
            environment["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        process = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-s", "-P", "-c", _BOOTSTRAP, *(["fake-model"] if fake_model else [])], cwd=folder, env=environment,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        )  # fmt: skip
        captured: dict[str, bytes] = {}

        def read(name, stream):
            captured[name] = stream.read(MAX_OUTPUT_BYTES + 1)  # never holds more than this
            if len(captured[name]) > MAX_OUTPUT_BYTES:
                _stop(process)

        readers = [
            threading.Thread(target=read, args=(name, stream), daemon=True)
            for name, stream in (("out", process.stdout), ("err", process.stderr))
        ]
        for reader in readers:
            reader.start()
        timed_out = False
        try:
            process.wait(timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        _stop(process)  # also ends anything the example left running
        process.wait()
        for reader in readers:
            reader.join(5)
        process.stdout.close()
        process.stderr.close()
        output, errors = (captured.get(name, b"") for name in ("out", "err"))
        if max(len(output), len(errors)) > MAX_OUTPUT_BYTES:
            return False, f"stopped: it printed more than {MAX_OUTPUT_BYTES} bytes"
        if timed_out:
            return False, f"timed out after {timeout:g} seconds"
        if process.returncode != 0:
            lines = errors.decode("utf-8", "replace").strip().splitlines() or ["no error text"]
            marked = [line.removeprefix(_ERROR_MARK) for line in lines if line.startswith(_ERROR_MARK)]
            message = marked[-1] if marked else f"exit code {process.returncode}: {lines[-1]}"
            return False, redact(message, Path(folder), catalog.parent)[:500]
        return True, redact(output.decode("utf-8", "replace"), Path(folder), catalog.parent)


def normalize(output: str) -> str:
    """The same whitespace rules as the `Code` fields of the schema."""
    lines = output.replace("\t", "    ").splitlines()
    return "\n".join(line.rstrip() for line in lines).strip()
