# DOC_DEEPAGENTS: Deep Agents - Overview

Source: https://docs.langchain.com/oss/python/deepagents/overview
Checked: 2026-12-22. Verbatim excerpts; link and card markup removed.

> Deep Agents is the agent harness for complex, multi-step work. It adds planning, a virtual filesystem for context, subagent spawning, and long-term memory on top of LangChain and LangGraph. On popular benchmarks, Deep Agents is competitive with each frontier model's native harness, often at a lower cost. For results, see Benchmarks.

> Task planning is an opt-in harness capability that lets agents maintain a structured task list during execution.

> Starting in v0.7 task planning is opt-in only. In earlier versions, task planning middleware was included by default.

> The harness includes a built-in `task` tool that lets the main agent create ephemeral subagents for isolated, long-running, multi-step, or parallel tasks.

> The harness supports declarative permission rules that control which files and directories the agent can read or write. Permissions apply to the built-in filesystem tools listed above and are evaluated in declaration order with first-match-wins semantics.

> For building custom agents without these built-in capabilities, consider using LangChain's `create_agent` or building a custom LangGraph workflow.

**Project note (not from the source):** this project pins deepagents 0.6.8, where the planning tool `write_todos` is included by default (`TodoListMiddleware` in `graph.py`). The page above describes v0.7 and later, where planning is opt-in.
