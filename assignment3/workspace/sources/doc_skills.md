# DOC_SKILLS: Deep Agents - Skills

Source: https://docs.langchain.com/oss/python/deepagents/skills
Checked: 2026-12-22. Verbatim excerpts; link and card markup removed.

> Skills use **progressive disclosure**: the agent loads skill information in layers instead of all at once. At startup, it sees only each skill's name and description. When a skill is invoked, it reads the full `SKILL.md` instructions. Supporting files load afterward, only when the instructions call for them.

> Send a task to the agent with `invoke()`. At startup, the agent loads each skill's `name` and `description` from frontmatter into the system prompt. When your task matches a skill's description, the agent reads that skill's `SKILL.md` and follows its instructions.

Parameter `skills` of `create_deep_agent` (label added):

> List of skill source paths.
>
> Paths must be specified using forward slashes and are relative to the backend's root.

> | `name` | Yes | Lowercase alphanumeric with hyphens, 1-64 characters. Must match the parent directory name. |

> | `description` | Yes | What the skill does and when to use it. Max 1,024 characters. |

> * **General-purpose subagent**: Automatically inherits skills from the main agent when you pass `skills` to `create_deep_agent`. No additional configuration is needed.

> * **Custom subagents**: Do not inherit the main agent's skills. Add a `skills` parameter to each subagent definition with that subagent's skill source paths.
