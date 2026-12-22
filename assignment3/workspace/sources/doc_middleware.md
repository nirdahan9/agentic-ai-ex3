# DOC_MIDDLEWARE: LangChain - Prebuilt middleware

Source: https://docs.langchain.com/oss/python/langchain/middleware/built-in
Checked: 2026-12-22. Verbatim excerpts; link and card markup removed.

> ### Model call limit
>
> Limit the number of model calls to prevent infinite loops or excessive costs. Model call limit is useful for the following:
>
> * Preventing runaway agents from making too many API calls.
> * Enforcing cost controls on production deployments.
> * Testing agent behavior within specific call budgets.
>
> **API reference:** `ModelCallLimitMiddleware`
>
> ```python
> from langchain.agents import create_agent
> from langchain.agents.middleware import ModelCallLimitMiddleware
> from langgraph.checkpoint.memory import InMemorySaver
>
> agent = create_agent(
>     model="gpt-6.1-sol",
>     checkpointer=InMemorySaver(),  # Required for thread limiting
>     tools=[],
>     middleware=[
>         ModelCallLimitMiddleware(
>             thread_limit=10,
>             run_limit=5,
>             exit_behavior="end",
>         ),
>     ],
> )
> ```
>
> Configuration options
>
> **thread_limit** `number`
>
> Maximum model calls across all runs in a thread. Defaults to no limit.
>
> **run_limit** `number`
>
> Maximum model calls per single invocation. Defaults to no limit.
>
> **exit_behavior** `string` (default: end)
>
> Behavior when limit is reached. Options: `'end'` (graceful termination) or `'error'` (raise exception)
