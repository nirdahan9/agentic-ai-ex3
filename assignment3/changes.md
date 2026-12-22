# Changes between the runs

What was changed between the runs outside the agent, and why. No slide was edited by hand, and one label was edited by hand in the outline (see "Manual change" at the end). Up to full run 5 every fix went into the Skill or the code, and the agent then created the deck again. The next correction was different: 18 review notes, most of them with the new wording, were prepared with an AI coding assistant and thoroughly checked and approved by us, and the agent applied them to the finished outline. The budget below is an estimate from the token counts.

| Run | Mode | Result | Cost |
|---|---|---|---|
| `20261222-160810` | trial, 5 slides | `failed_after_repairs` | $0.31 |
| `20261222-162042` | trial, 5 slides | `passed` | $0.16 |
| `20261222-164503` | full, 22 slides | `passed`; replaced after the review below | $0.42 |
| `20261222-165458` | full, 22 slides | `failed_after_repairs` | $0.64 |
| `20261222-170618` | full, 22 slides | `agent_error`: the API account ran out of credit | $0.52 |
| `20261222-173207` | full, 22 slides | `passed` in the first build; the review below found an error the checks had missed | $0.40 |
| `20261222-181004` | full, 22 slides | `passed` after one repair; corrected after the review below | $0.68 |
| `20261222-182429` | revision of the deck of full run 5 by 18 review notes | `passed` in the first build | $0.36 |
| `demo-crowded-20261222-173752` | failure demo on the outline of full run 4 | `passed` after one repair | $0.09 |
| `demo-missing-level-20261222-173752` | failure demo on the outline of full run 4 | `passed` | $0.27 |
| `demo-path-20261222-182849` | failure demo, offline | `passed` | $0 |
| `demo-crowded-20261222-182854` | failure demo on the outline of `20261222-182429` | `passed` after one repair | $0.08 |
| `demo-missing-level-20261222-182854` | failure demo on the outline of `20261222-182429` | `passed`; the agent wrote the three missing slides again | $0.29 |
| `manual-20261222-open-03-label` | one label corrected in the outline, deck built again by code | `passed` | $0 |

Total: about $4.22.

## After trial 1

The agent wrote code fields as lists, wrote code lines that were too long, and broke a line after `=`.

- `SKILL.md`: example lines that show the width limits, how to split a line, short output lines, English inside code.
- `references/outline-schema.md`: code fields are one string.
- Code: the run ends when the attempts are used up; the agent sees only the inputs and its own outline.

## After trial 2

The API slide showed a `@tool` function without a docstring, which LangChain refuses, and with an invented body.

- `SKILL.md`: an API snippet uses the names and the signature of the code slide, has a docstring, and shortens the body to `...`.
- Checks: a `@tool` function without a docstring is a defect.

## After full run 1

All the automatic checks passed. The review of the slides found problems they could not see:

- The Deep Agent example called `agent.invoke()` with a string, which fails, and showed an output that the code never prints.
- `ChatOpenAI`, what the model returns, and routing in a graph were missing, although the assignment requires them.
- The names of two levels differed from the assignment, one example output contained facts that the tool does not return, and the slide about the checks cited unrelated sources.
- Slides with short bullet points were half empty.

Changes:

- `SKILL.md`: names of the levels, required content of each level, how to call an agent, sources of the process slides.
- Checks: examples that need a model are run with a fake model; such an example must print something; names must be defined or imported.
- Builder: bullet slides use a larger font and more space when there is room.

## After full run 2

Run `20261222-165458` (full, 22 slides, $0.64) ended `failed_after_repairs`. The required content was there, but one input box had 5 lines and held 4. Both repairs went to that box: the report named only the first long line, and the limit on lines only after the lines had been split.

- Checks: a report names all the long lines of a box, and how many lines the box holds.
- Builder: the input and the output share the free column, so the input may have up to 7 lines.
- `SKILL.md`: the new limit of the input box, how to write the call to an agent, Hebrew words where they exist, the study guide in the output of level 4, the last column of the comparison table, and the Skill and the limit of two repair rounds in the process slide.

## After full run 3

Run `20261222-170618` (full, $0.52) ended `agent_error` during the repair of the first rejected outline: the API answered that the account has no credit left. No deck was created. The round that did finish showed problems in our reports, and the outline had one gap that no check found:

- Builder: the footer has room for the IDs of five sources.
- Checks: when the sources do not fit in the footer, the report says so. Before, it said "shorten it", and the agent shortened unrelated text.
- Checks: an incomplete sub-agent is reported with all its required fields, not one missing field per round.
- Checks: every level must show the main components that the assignment lists. `ChatOpenAI` was missing in the outlines of full runs 1 and 3.
- `SKILL.md`: more Hebrew terms, what the study guide in the output of level 4 looks like, and the required fields of a sub-agent.

## After full run 4

The deck passed all the checks of that time. An independent review of the code on the slides then found:

- `harness-02` prints `reply.content`. deepagents uses the Responses API for a model given by name, so the real output would be a list of blocks and not the guide on the slide.
- `agent-02` shows the title of a course, but the tool returns only IDs.
- `route` is used in the API snippet of level 2 and never defined, and the code slide has no routing.

Changes in the code:

- Checks: the fake model answers in blocks where the real API does, so printing `.content` there is a defect.
- Checks: a failure that may come from the fixed answers of the fake model is no longer a defect; it is reported as not confirmed.
- Checks: the code of level 2 must call `add_conditional_edges`. That code runs, so the routing function must exist.
- Reports: a defect is not called fixed when its example did not run again, or when its whole level was removed.
- Demos: an outline that already has defects is refused, and the path demo also compares the content of files outside the folder.

With these checks the outline of full run 4 no longer passes, so its deck is not the final one. The same is true for the outlines of the two paid demos, so they ran again later on the outline of `20261222-182429`.

Changes in `SKILL.md`: print the answer of an agent with `.text`; `search_catalog` returns the ID and the title of each course; the code of level 2 defines and uses `route`; slide 2 also presents the scenario.

## After full run 5

The deck passed all the checks. A technical review of every slide (with the help of a separate AI reviewer that ran the code) found errors that the checks cannot see. The main ones:

- `orch-01`, `orch-02`: `route` can return `END`, but `END` was missing in the list of targets, so that branch failed with `KeyError`. The shown input never reached it.
- `bb-01`: a tool request was described as an alternative to `AIMessage`, and it is part of it.
- `proc-03`: described checks that do not exist and left out the checks of the saved file.
- `cmp-01`: unclear cells in the column of what each level saves.

A new full run writes every slide again, so it can lose good slides and bring new errors. The deck was therefore corrected through the outline:

- `run_agent.py --revise`: the agent gets a copy of the finished outline and the review notes, edits it and builds a new deck.
- The notes are in `review/notes_20261222-181004.md`. They contain the corrected wording, so the text of most of these fields comes from the review and not from the agent's own writing. Under note 17 (the name of level 4) the agent adapted several sentences by itself.
- One field changed without a note that asks for it: the title of `harness-01`. All other text is unchanged from full run 5.
- The slide IDs of the revision come from full run 5, and two of its three transitions were reworded (`agent-01` by note 8, `harness-01` under note 17). The evidence that the Skill shaped the outline is therefore in the report of `20261222-181004`.
- The run report of `20261222-182429` lists the notes and every changed field. All 18 notes were checked in the new outline.

The three failure demos ran again on the outline of `20261222-182429` and passed. In the missing-level demo the count of repair rounds is 0: the outline was rejected before any deck was built, and only corrections after the first deck count as repair rounds.

## Manual change: one label in the outline

Note 17 of the review used the short name of level 4, so the agent shortened the label in the diagram of `open-03`. The assignment and the Skill call this level "מסגרת עבודה לסוכן".

- Changed directly, at our request, in a copy of the outline of `20261222-182429`: `open-03`, label of the fourth layer, "מסגרת עבודה" to "מסגרת עבודה לסוכן". Nothing else.
- `rebuild.py` then built the whole deck again from that outline, without a model. All the checks passed, and a comparison of the texts and notes of both decks shows only this difference.
- The result, `manual-20261222-open-03-label`, is the final deck. The failure demos ran on the outline before this change of one label.

## Visual review of the final deck

The deck was exported to PDF and rendered. All 22 pages were looked at with an AI coding assistant for cut text, overlaps, mixed Hebrew and English, brackets, numbers, tables and Python indentation, and no defect was found. We then opened the final PPTX in PowerPoint, checked it and approved it.
