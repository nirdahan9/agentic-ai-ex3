# Evidence of the real runs

Copied unchanged from `workspace/runs/`, which is not in the repository. The paths inside the reports (`runs/...`) point to that folder. The PPTX files of the intermediate rounds are left out; `rebuild.py` creates them again from the outlines in `rounds/`.

## How the final deck was made

| Step | Who did it | Evidence |
|---|---|---|
| 1. Creation from the brief, with one repair round | The Deep Agent | `1-creation-20261222-181004/` |
| 2. Correction by 18 review notes, most of them with the corrected wording | The notes were prepared with an AI coding assistant and thoroughly checked and approved by us; the agent edited the outline and built the deck | `2-revision-20261222-182429/`, `../review/notes_20261222-181004.md` |
| 3. One label in the diagram of slide 3 | Changed directly in the outline by the coding assistant, at our request; `rebuild.py` built the deck | `../final/`, "Manual change" in `../changes.md` |

No PPTX was edited by hand. Each step starts from the exact outline of the step before; `tests/test_submission.py` checks this.

## Files

| File | Content |
|---|---|
| `trace.jsonl` | Log of the run: every model call with its tokens, every tool call, every check result. Long texts are shortened to a preview, a length and a hash; keys and local paths are removed. `whole_file_read` means that the reads of this file so far, together, covered all of it, so it is also true for a later read of a few lines |
| `run_report.json` | Final status, limits, use, and what failed and changed in every round |
| `rounds/round_N.outline.json`, `round_N.report.json` | The exact outline of a round and all its checks |
| `demo_report.json` | Failure demonstrations only: what was injected, what was found and how it ended |

## Where to look

- **Reading the Skill:** in `1-creation-.../trace.jsonl`, the `read_file` result of `/skills/four-levels-he-deck/SKILL.md` with `whole_file_read: true`, before the first `write_file`. The hash in the `start` line is the hash of the submitted Skill.
- **Writing the outline, building, checking, repairing:** in the same file, `write_file` and two corrections by the agent itself (`edit_file`), then `build_deck` with four defects, then `edit_file`, then `build_deck` with `passed`.
- **Effect of the Skill:** `skill_evidence` in the run report of the **creation**. The same field in the report of the revision proves less, because the revision started from an outline that already had these IDs, and two of its three transitions were reworded after the review notes.

## Failure demonstrations

They ran separately, on copies of the outline of step 2 (before the change of one label).

| Folder | Injected | Found | Handled |
|---|---|---|---|
| `demo-missing-level/` | Level 4 removed | 19 slides, and level `harness` is missing | The agent wrote the three slides again. Its first version was refused too (a wrong import and a code line that was too long), and the next one passed. The report says 0 repair rounds: no deck existed yet, so these were attempts before the first deck |
| `demo-path/` | Five output names outside the folder | `rejected_path` for each | Nothing was written; a valid name was then accepted. No model was used |
| `demo-crowded/` | A card with 655 characters | The text needs 5.7 in and has 1.7 in | The agent shortened the text in one repair round; the font size did not change |

All the runs, also the failed ones, and their costs are listed in `../changes.md`.
