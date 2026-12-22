# DOC_GRAPH: LangGraph - Graph API

Source: https://docs.langchain.com/oss/python/langgraph/graph-api
Checked: 2026-12-22. Verbatim excerpts; link and card markup removed.

> State is the shared data that nodes read and update. LangGraph stores that data in **channels**: named slots in the state schema (the keys of your state object). Each channel holds a value and defines how updates merge into it. Most channels use last-write-wins. Channels with a reducer combine values instead, for example by appending to a list.

> Reducers control how node updates merge into state. Each key has its own reducer. With no reducer, updates overwrite the previous value.

> Nodes are sync or async functions that implement a step of the graph.

> If you want to optionally route to one or more nodes (or terminate), use `add_conditional_edges`. Pass the source node and a routing function to call after that node runs:

> You must compile the graph before you invoke or stream it. This is the smallest end-to-end example:

> The recursion limit caps how many super-steps one run may execute. When the limit is exceeded, LangGraph raises `GraphRecursionError`.
