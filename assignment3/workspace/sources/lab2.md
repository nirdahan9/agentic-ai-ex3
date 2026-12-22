# LAB2: Lab 2 - LangGraph

Source: https://github.com/ed-donner/agents/blob/f940128bf4bd671159a85ff9cdecb18faebbe300/4_langchain_langgraph/2_lab2.ipynb
Checked: 2026-12-22. Verbatim cells from the lab. License: MIT, Copyright (c) 2025 Ed Donner (see sources/LICENSE-ed-donner-agents.txt).

> ## What LangGraph is
>
> LangGraph lets you describe a piece of work as a graph: a handful of nodes, which are just Python functions, joined by edges that decide what runs next. The framework holds a shared object called the state, passes it from node to node, and can save a snapshot at every step so your application can remember and recover.
>
> It's worth appreciating that LangGraph is agnostic to what it's orchestrating - you don't even need an LLM in the picture!

> ## The State, and a word about reducers
>
> The state is the object that flows through the graph. We describe it with a `TypedDict`. Each field updates on its own, and by default a new value simply replaces the old one.
>
> Sometimes we want updates to accumulate instead. A reducer is a small function that says how to combine the old value with the new one. We attach it with `Annotated`. LangGraph ships the reducer we want for chat, `add_messages`, which appends new messages to the running list rather than overwriting it.

```python
class State(TypedDict):
    messages: Annotated[list, add_messages]
```

> ## Five steps to a graph, with no LLM in sight
>
> Building a graph always follows the same shape: define the state, start a builder, add nodes, add edges, then compile. Here is the whole thing with a node that just makes up a silly sentence, to keep the focus on the mechanics.

```python
nouns = ["Cabbages", "Unicorns", "Toasters", "Penguins", "Bananas", "Eels", "Pickles"]
adjectives = ["outrageous", "smelly", "pedantic", "existential", "sparkly", "haunted"]

def silly_node(state: State) -> dict:
    sentence = f"{random.choice(nouns)} are {random.choice(adjectives)}"
    return {"messages": [{"role": "assistant", "content": sentence}]}

builder = StateGraph(State)
builder.add_node("silly", silly_node)
builder.add_edge(START, "silly")
builder.add_edge("silly", END)
graph = builder.compile()

display(Image(graph.get_graph().draw_mermaid_png()))
```

> ## Adding tools: a node, a condition, and a loop
>
> To let the model use tools, we add two prebuilt pieces. `ToolNode` is a node that runs whatever tools the model asked for. `tools_condition` is a ready made router that sends the flow to the tools node when the model wants a tool, and to the end when it is finished.
>
> The tools themselves come from two different places, quite deliberately. The search tool comes off the shelf: `langchain-community` ships ready-made tools for hundreds of services, and `GoogleSerperRun` wraps the same Serper API you already have a key for. The push notification tool we write ourselves with the `@tool` decorator, exactly as in lab 1. Notice that both kinds plug into the graph in exactly the same way.
>
> By the way, you may have noticed a deprecation warning when we ran the imports. The `langchain-community` package is gradually being wound down in favor of standalone packages, one per integration, the same way `langchain-openai` ships on its own. It still works well and you will meet it in tutorials all over the web, so it is worth knowing. If you would prefer a fully supported alternative, the `langchain-tavily` package offers a `TavilySearch` tool that does the same job with a free API key from tavily.com.
>
> We bind the tools to the model so it knows they exist, then wire a loop: the chatbot decides, the tools run, and we come back to the chatbot so it can see the results and continue.

```python
def chatbot_node(state: State) -> dict:
    return {"messages": [llm_with_tools.invoke(state["messages"])]}

builder = StateGraph(State)

builder.add_node("chatbot", chatbot_node)
builder.add_node("tools", ToolNode(tools))

builder.add_edge(START, "chatbot")
builder.add_conditional_edges("chatbot", tools_condition)
builder.add_edge("tools", "chatbot")

graph = builder.compile()

display(Image(graph.get_graph().draw_mermaid_png()))
```

> ## Memory: why the graph forgets, and how to fix it
>
> Try chatting twice with the graph above and it will not remember the first exchange. That feels odd, because the state was carefully passing messages along. The reason is that one call to `invoke` is one run of the graph: a sequence of super-steps, one for each layer of nodes that executes (the LLM call is one super-step; the tool calls it requests run together in the next). The reducer accumulates messages within that run, but the next `invoke` starts fresh.
>
> To remember across calls we add a checkpointer. It saves a snapshot of the state after every super-step, filed under a `thread_id`. Give it the same `thread_id` next time and the saved history is loaded before your new message is added.
