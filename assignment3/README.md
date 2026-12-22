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

The library versions are the ones of the course environment; nothing was upgraded. The additions are `pypdfium2` for rendering and `pytest` with `pytest-xdist` for the tests. This matters for the content too: in `deepagents` 0.6.8 the planning tool (`write_todos`) is on by default, while from version 0.7 it is opt-in.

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
| pypdfium2 (renders the PDF to images) | 5.2.0 |
| pytest, pytest-xdist (tests) | 9.2.0, 3.9.0 |

## Build and check without an LLM

```bash
.venv/bin/python rebuild.py --spec <outline.json> --out rebuilt                 # PPTX + check report
.venv/bin/python rebuild.py --spec <outline.json> --out rebuilt --pdf --images  # also PDF and PNG (LibreOffice)
```

Paths are relative to this folder. Every build creates a new version (`deck_v1.pptx`, `deck_v2.pptx`, ...) next to the exact spec it was built from (`.spec.json`) and its check report (`.report.json`). The exit code is 0 only when every check passed.

Until the real deck exists, a small sample shows every slide template. It is a test fixture, not a generated deck, so the coverage checks are skipped and reported as skipped:

```bash
.venv/bin/python rebuild.py --spec tests/fixtures/sample_spec.json --name sample.pptx --sample --pdf
```

### Code (`deckgen/`)

| File | Role |
|---|---|
| `schema.py` | Contracts of the brief and the outline (Pydantic); unknown or missing fields are rejected |
| `paths.py` | Keeps the input and output of our tools inside the working folder |
| `slides.py`, `text.py` | Slide templates; mixed Hebrew/English text and the size estimate |
| `builder.py` | `build_deck`: one Presentation, saved once, reopened and checked |
| `checks.py` | Acceptance checks |
| `examples.py` | Syntax check and local execution of the code shown on the slides |
| `export.py` | PDF and images |

The templates and the palette are adapted from `slide_kit.py` of the course's Lab 4 (MIT, Copyright (c) 2025 Ed Donner).

### Checks

| Group | What is checked | On |
|---|---|---|
| schema | Every required field exists and is not blank, nothing unknown, no line breaks inside a text line | spec |
| coverage | 20-24 slides; all four levels in order, each with at least 3 content slides including mechanism, code and outcome; transitions; goals, architecture diagram, comparison table, process, summary, sources | spec |
| completeness | Unique IDs; Hebrew notes on every slide, of 20-60 words on content slides; every source ID is known and listed; no leftovers such as `TODO`; valid Python; an example that names no model, passes the import filter and has a stable output is run, must be marked `measured` and must print exactly the shown output. The others are marked `illustration` on the slide, and the report names each one and why it has no measured output | spec |
| file | The saved PPTX reopens; slide count, notes, links and the text of every shape (content, headings, citations) match the spec; no other text and no empty placeholders | reopened PPTX |
| layout | Shapes inside the slide; no overlap; text fits its box (estimate); Hebrew RTL and right aligned; code LTR in Courier New; minimum font sizes | reopened PPTX |

Minimum font sizes, fixed in advance: title 28 pt, body 18 pt, code, table and source list 14 pt, footer 12 pt.

### Known limitations

- **Text fit is an estimate**, based on font widths and a line height measured from a rendered PDF. It is conservative, but it does not replace looking at the rendered slides.
- **Running the slide code is contained, but it is not a security sandbox.** Examples run in a separate process without API keys, in a temporary folder, with time and output limits and an import allowlist. A Python audit hook blocks files outside that folder (except reading the Python installation), network connections and new processes. Memory is not limited, and code written on purpose to escape could succeed.
- **LibreOffice replaces Arial and Courier New** with Liberation fonts, whose Hebrew letters have slightly different widths. Line breaks in the PDF can differ from PowerPoint.

## Prepared inputs

| File | Content |
|---|---|
| `workspace/sources.json` | Source ID, title, URL, type and check date of every allowed source |
| `workspace/sources/` | Verbatim excerpts of the course labs and the official documentation, collected in advance for the agent |
| `workspace/catalog.json` | Fictional course catalog, the shared data of the "course assistant" scenario |

The lab excerpts are copied from [ed-donner/agents](https://github.com/ed-donner/agents) at the commit named in each URL, under the MIT license ([copy](workspace/sources/LICENSE-ed-donner-agents.txt)).
