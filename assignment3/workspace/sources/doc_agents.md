# DOC_AGENTS: LangChain - Agents

Source: https://docs.langchain.com/oss/python/langchain/agents
Checked: 2026-12-22. Verbatim excerpts; link and card markup removed.

> An agent is a model calling tools in a loop until a given task is complete.

> A harness is everything around that loop: the prompt, the tools, and any middleware that shapes the model's behavior.

> To provide the agent with tools, pass any Python callable, LangChain tool, or tool dict. See Tools for tool definition, context access, and dynamic tool selection.

> `create_agent` is highly extensible. Middleware is the primitive for customization: each piece handles one concern, hooks into the agent loop at the right moment, and composes freely with any other. Take exactly what your use case needs and skip the rest.

> Persisting conversation history with `thread_id` requires the agent to be configured with a checkpointer. When deployed on LangSmith Agent Server, a checkpointer is provisioned automatically. Locally, pass one explicitly, for example `create_agent(..., checkpointer=InMemorySaver())`.

> `create_deep_agent` pre-assembles this stack for long-running coding and research tasks (filesystem, summarization, subagents, and prompt caching included by default). See Deep Agents for the full prebuilt harness.

**Project note (not from the source):** this project pins deepagents 0.6.8, where the planning tool `write_todos` is included by default (`TodoListMiddleware` in `graph.py`). The default stack listed above describes the current documentation version.
