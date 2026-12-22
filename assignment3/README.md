# Assignment 3: Deep Agent deck generator

A Deep Agent reads a Skill and a brief, writes an outline and builds a complete Hebrew deck about the four LangChain abstraction levels. Code checks the result and limits the repairs.

| What | Where |
|---|---|
| Final deck (22 slides), PDF, outline and check report | [final/](final/): `deck.pptx`, `deck.pdf`, `outline.json`, `deck.report.json` |
| Notebook with the whole sequence, already executed | [assignment_03.ipynb](assignment_03.ipynb) |
| Logs and reports of the real runs, and the failure demonstrations | [evidence/](evidence/README.md) |
| The Skill | [workspace/skills/four-levels-he-deck/](workspace/skills/four-levels-he-deck/SKILL.md) |
| Brief and sources | [workspace/brief.json](workspace/brief.json), [workspace/sources.json](workspace/sources.json) |
| Changes between the runs, manual changes and costs | [changes.md](changes.md) |

**How the final deck was made.** The agent wrote the outline from the brief and repaired it once. The slides were then reviewed, and 18 notes, most of them with the corrected wording, were prepared with an AI coding assistant and thoroughly checked and approved by us. The agent applied the notes to the outline. Finally one label was corrected directly in the outline, at our request, and code built the deck again. No slide was edited by hand. The details are in [evidence/](evidence/README.md).

There are two separate ways to run it: [without an LLM](#build-and-check-without-an-llm) (free, from the saved outline) and [with the agent](#run-the-agent-paid) (paid, from the brief).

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

## Notebook

Open `assignment_03.ipynb` with the Python of `.venv` as its kernel, or run it from the command line:

```bash
mkdir -p rebuilt
.venv/bin/jupyter execute assignment_03.ipynb --output=rebuilt/notebook_executed.ipynb
```

By default it uses `final/outline.json` and needs no API key. Only `RUN_AGENT = True` in its first code cell starts the paid agent. New files go to `rebuilt/notebook/`.

## Run the agent (paid)

```bash
.venv/bin/python run_agent.py --sample   # small trial: five slides, without the coverage checks
.venv/bin/python run_agent.py            # the full deck from workspace/brief.json
.venv/bin/python run_agent.py --revise <outline.json> --notes <notes.md>   # correct a finished deck after a review
```

`--revise` is for errors that people find in a deck that passed the checks. The agent gets a copy of the finished outline and the notes of the reviewers, is told to edit only what the notes concern, and builds a new deck within the same limits. The run report lists the notes next to every change, and a run that changed nothing ends as `nothing_revised`. The checks cannot tell whether a note was handled or whether another field changed without need, so the new deck is reviewed again.

One Deep Agent reads the brief and the Skill, writes `outline.json` and calls `build_deck`. Each run gets a new folder, `workspace/runs/<time>/`, with the outline, every deck version, a report per round (`rounds/`), the run report and a sanitized log (`trace.jsonl`).

| Done by the model | Done by code |
|---|---|
| Content, outline, notes, repairs | Folders and permissions, validation, building, checks, limits, reports, final status |

| Limit | Value | When it is reached |
|---|---|---|
| Attempts before the first deck | 3 | `no_valid_outline`, or `build_failed` after a technical error |
| Repair rounds after the first deck | 2 | `failed_after_repairs` |
| Model calls | 40 | `model_call_limit` |
| Time | 20 minutes, checked before every model call (one call can take up to 15 minutes, and the client may repeat it once after a network or server error) | `time_limit` |
| Estimated cost | $2, checked before every model call; only for models with a price in `trace.py` (`gpt-5.4`) | `cost_limit` |

Other endings are `passed`, `agent_stopped` (the agent gave up; code reminds it at most twice), `nothing_revised` (a revision that changed nothing), `agent_error` and `interrupted`. Every ending except `passed` lists the remaining defects. A defect counts as fixed only when its check ran again and passed in the same place; otherwise the report lists it under `still_failing_in_another_way` or `not_confirmed_as_fixed`, or, after a pass, under `removed_with_their_slide` when the slide is gone. There is no evaluator model. deepagents would summarize a very long conversation with extra calls that are not counted; with `gpt-5.4` this starts at about 890,000 tokens in one conversation, which costs more than the default limit.

`skill_evidence` in the run report shows whether the agent read the whole Skill before it wrote the outline, and how many slides follow two rules that appear only in the Skill (the slide IDs and the opening of the transitions). The exact outline of a deck that passed is its `.spec.json` file. After the last build the agent gets at most two more model calls to sum up, and its tools are refused. Its summary is stored apart and never affects the status.

The agent can read only the inputs and the outline of its own run, and can write only that outline. Files whose names start with a dot can be neither opened nor created. It has no shell and cannot see earlier runs.

### Failure demonstrations

`demo_failures.py` breaks a copy of a finished outline on purpose. It is kept apart from the real run: every case gets its own folder, `workspace/runs/demo-<case>-<time>/`, with a `demo_report.json` that says what was injected, what the checks found, what changed and how it ended. An outline that already has defects is refused.

```bash
.venv/bin/python demo_failures.py path          --spec final/outline.json   # output names outside the folder; no model, no cost
.venv/bin/python demo_failures.py missing-level --spec final/outline.json   # paid: the agent writes the level again
.venv/bin/python demo_failures.py crowded       --spec final/outline.json   # paid: the agent shortens the crowded slide
```

What was changed between the real runs, and why, is in [changes.md](changes.md).

## Build and check without an LLM

```bash
.venv/bin/python rebuild.py --spec final/outline.json --out rebuilt                 # PPTX + check report
.venv/bin/python rebuild.py --spec final/outline.json --out rebuilt --pdf --images  # also PDF and PNG (LibreOffice)
```

Paths are relative to this folder. Every build creates a new version (`deck_v1.pptx`, `deck_v2.pptx`, ...) next to the exact spec it was built from (`.spec.json`) and its check report (`.report.json`). The exit code is 0 only when every check passed.

`final/deck.pdf` was exported from `final/deck.pptx` in this way (`--pdf`), with LibreOffice 26.8.3 and without any other editing. `tests/test_submission.py` checks that every page of the PDF has the same letters and digits, in the same numbers, as its slide.

A small sample shows every slide template. It is a test fixture, not a generated deck, so the coverage checks are skipped and reported as skipped:

```bash
.venv/bin/python rebuild.py --spec tests/fixtures/sample_spec.json --name sample.pptx --sample --pdf
```

### Code (`deckgen/`)

| File | Role |
|---|---|
| `schema.py` | Contracts of the brief and the outline (Pydantic); unknown or missing fields are rejected |
| `paths.py` | Keeps the input and output of our tools inside the working folder |
| `slides.py`, `text.py` | Slide templates; mixed Hebrew/English text and the size estimate |
| `agent.py`, `control.py`, `trace.py` | The Deep Agent; the bounded build loop with a report per round; the log and the limits |
| `builder.py` | `build_deck`: one Presentation, saved once, reopened and checked |
| `checks.py` | Acceptance checks |
| `examples.py` | Syntax check and local execution of the code shown on the slides |
| `export.py` | PDF and images |

The templates and the palette are adapted from `slide_kit.py` of the course's Lab 4 (MIT, Copyright (c) 2025 Ed Donner).

### Checks

| Group | What is checked | On |
|---|---|---|
| schema | Every required field exists and is not blank, nothing unknown, no line breaks inside a text line | spec |
| coverage | 20-24 slides; all four levels in order, each with at least 3 content slides including mechanism, code and outcome, and showing its main components (such as `ChatOpenAI`; for level 2 also routing in the code); transitions; goals, architecture diagram, comparison table, process, summary, sources | spec |
| completeness | Unique IDs; Hebrew notes on every slide, of 20-60 words on content slides; every source ID is known and listed; no leftovers such as `TODO`; valid Python; an example that names no model, passes the import filter and has a stable output is run, must be marked `measured` and must print exactly the shown output. The others are marked `illustration` on the slide, and the report names each one and why it has no measured output. An illustration that needs an OpenAI model is still run, with a fake model that costs nothing (except structured output and code outside the import filter): this finds code that cannot work, and says nothing about real answers. A failure that may come from the fixed answers of the fake model is reported as not confirmed and is not a defect | spec |
| file | The saved PPTX reopens; slide count, notes, links and the text of every shape (content, headings, citations) match the spec; no other text and no empty placeholders | reopened PPTX |
| layout | Shapes inside the slide; no overlap; text fits its box (estimate); Hebrew RTL and right aligned; code LTR in Courier New; minimum font sizes | reopened PPTX |

Minimum font sizes, fixed in advance: title 28 pt, body 18 pt, code, table and source list 14 pt, footer 12 pt.

### Known limitations

- **Text fit is an estimate**, based on font widths and a line height measured from a rendered PDF. It is conservative, but it does not replace looking at the rendered slides.
- **The checks do not judge the content.** They cannot tell whether an explanation is right or well written. The review found such errors in a deck that had passed (see [changes.md](changes.md)).
- **A new agent run gives a different deck.** The model is not deterministic, so only the build from the outline is repeatable.
- **Running the slide code is contained, but it is not a security sandbox.** Examples run in a separate process without API keys, in a temporary folder, with time and output limits and an import allowlist. A Python audit hook blocks files outside that folder (except reading the Python installation), network connections and new processes. Memory is not limited, and code written on purpose to escape could succeed.
- **Fonts.** Hebrew text uses Assistant (SIL Open Font License, copy in `deckgen/fonts/`). Microsoft 365 downloads it automatically; other viewers may replace it, so the size estimate also leaves room for Arial. The PDF export loads the bundled files without installing them. LibreOffice replaces Courier New with Liberation Mono, which has the same widths.

## Prepared inputs

| File | Content |
|---|---|
| `workspace/brief.json` | The brief: audience, goals, shared scenario, presenters, language, slide count and allowed sources |
| `workspace/skills/four-levels-he-deck/` | The Skill the agent reads: process, deck structure, templates, density, fonts, checks and repair; the outline format is in its `references/` |
| `workspace/sources.json` | Source ID, title, URL, type and check date of every allowed source |
| `workspace/sources/` | Verbatim excerpts of the course labs and the official documentation, collected in advance for the agent |
| `workspace/catalog.json` | Fictional course catalog, the shared data of the "course assistant" scenario |

The lab excerpts are copied from [ed-donner/agents](https://github.com/ed-donner/agents) at the commit named in each URL, under the MIT license ([copy](workspace/sources/LICENSE-ed-donner-agents.txt)).
