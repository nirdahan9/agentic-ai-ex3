# LAB1: Lab 1 - The four levels and the building blocks

Source: https://github.com/ed-donner/agents/blob/f940128bf4bd671159a85ff9cdecb18faebbe300/4_langchain_langgraph/1_lab1.ipynb
Checked: 2026-12-22. Verbatim cells from the lab. License: MIT, Copyright (c) 2025 Ed Donner (see sources/LICENSE-ed-donner-agents.txt).

> ## The four levels of abstraction
>
> LangChain and LangGraph form 4 levels of abstraction, with each one built on the ones before. The terminology is confusing because 'LangChain' appears in a few places..
>
> | Layer | Packages | What it gives you | What you control |
> |---|---|---|---|
> | 1. Building blocks | `langchain-core` + `langchain-openai` | chat models, the `@tool` decorator, messages, structured output | everything, including the tool loop by hand |
> | 2. Orchestration | `langgraph` | a graph of steps, with state, memory and checkpointing | the control flow (you design the graph) |
> | 3. Agent | `langchain` (`create_agent`) | the standard agent loop, prebuilt | just model, tools and a prompt |
> | 4. Harness | `deepagents` (`create_deep_agent`) | an opinionated harness with planning, sub-agents and a filesystem | your intent |
>
>
> ## Order of play for this week:
>
> DAY 1 (today): The building blocks
> DAY 2: LangGraph
> DAY 3: LangChain create_agent
> DAY 4: Deep Agents
> DAY 5: The Sidekick project

> ### Tools with the `@tool` decorator
>
> A tool is a Python function the model is allowed to call. The modern way to make one is the `@tool` decorator. Your docstring becomes the description the model reads, and your type hints become the argument schema, just like `@function_tool` with OpenAI Agents SDK.
>
> This replaces the older `Tool(...)` wrapper from earlier versions of LangChain.

```python
@tool
def get_share_price(symbol: str) -> float:
    """Return the current share price for a given ticker symbol."""
    fake_prices = {"AAPL": 241.5, "GOOG": 168.2, "AMZN": 198.0}
    return fake_prices.get(symbol.upper(), 0.0)

print("name:", get_share_price.name)
print("description:", get_share_price.description)
print("args:", get_share_price.args)
print("called directly:", get_share_price.invoke({"symbol": "AAPL"}))
```

> ### Giving tools to the model
>
> This is a bit clunky; redemption will come in Day 3 when we use the create_agent features,
>
> For now, we have to write the loop ourselves, rather like we did in Week 1.
>
> The first step is to bind the tools to the model with `bind_tools`. Now when we invoke, the model may come back not with an answer but with a request to run a tool. That request shows up in `.tool_calls`.

```python
llm_with_tools = llm.bind_tools([get_share_price])

response = llm_with_tools.invoke("What is the share price of Amazon?")
print("content:", repr(response.content))
print("tool_calls:", response.tool_calls)
```

```python
# Start the conversation and keep the model's tool request in the history
conversation = [HumanMessage("What is the share price of Amazon?")]
ai_message = llm_with_tools.invoke(conversation)
conversation.append(ai_message)

# Run each requested tool and add its result as a ToolMessage
for call in ai_message.tool_calls:
    if call["name"] == "get_share_price":
        result = get_share_price.invoke(call["args"])
        conversation.append(ToolMessage(content=str(result), tool_call_id=call["id"]))

# Invoke again, now that the model can see the tool result
final = llm_with_tools.invoke(conversation)
print(final.content)
```
