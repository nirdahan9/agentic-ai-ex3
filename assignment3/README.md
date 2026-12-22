# Assignment 3: Deep Agent deck generator

Work in progress. The run commands and known limitations are added as the parts are built.

## Setup

Requirements: **Python 3.12** and [uv](https://docs.astral.sh/uv/). Run everything from this folder (`assignment3/`).

```bash
uv venv --python 3.12
uv pip install -r requirements.txt
cp .env.example .env        # only for running the agent; not needed to build or check a deck
.venv/bin/python -m pytest -q
```

| Variable | Required | Meaning |
|---|---|---|
| `OPENAI_API_KEY` | only for the agent run | OpenAI key for the Deep Agent |
| `AGENT_MODEL` | no | Model of the Deep Agent (default `gpt-5.4`) |

**Export dependency:** [LibreOffice](https://www.libreoffice.org/) converts the PPTX to PDF (`brew install --cask libreoffice` on macOS). It is not needed to build or check the PPTX.

### Library versions

The library versions are the ones of the course environment; nothing was upgraded. The only addition is `pytest`, for the tests. This matters for the content too: in `deepagents` 0.6.8 the planning tool (`write_todos`) is on by default, while from version 0.7 it is opt-in.

| Library | Version |
|---|---|
| deepagents | 0.6.8 |
| langchain, langchain-core, langchain-openai | 1.3.4, 1.4.2, 1.2.2 |
| langgraph | 1.2.4 |
| openai | 2.34.0 |
| pydantic | 2.13.3 |
| python-pptx | 1.0.2 |
| python-dotenv | 1.2.2 |
| ipykernel, nbclient (notebook) | 7.2.0, 0.11.0 |
| pytest (tests) | 9.2.0 |

## Prepared inputs

| File | Content |
|---|---|
| `workspace/sources.json` | Source ID, title, URL, type and check date of every allowed source |
| `workspace/sources/` | Verbatim excerpts of the course labs and the official documentation, collected in advance for the agent |
| `workspace/catalog.json` | Fictional course catalog, the shared data of the "course assistant" scenario |

The lab excerpts are copied from [ed-donner/agents](https://github.com/ed-donner/agents) at the commit named in each URL, under the MIT license ([copy](workspace/sources/LICENSE-ed-donner-agents.txt)).
