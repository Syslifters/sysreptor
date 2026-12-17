# AI Agent

The AI agent assists with pentest report writing and analysis. It can answer questions about your project, suggest and review content, create and edit findings and sections.

To be able to use the agent, enable it in applications settings and configure an LLM provider (see [configuration](/setup/configuration#ai-agent)). Multiple LLM providers and also self-hosted models are supported.

![AI agent](/images/ai-agent.png)

The agent has access to project data through context and tools.

## Project scoping

The SysReptor AI agent is bound to the **current pentest project** only.

It **can**:

* Read that project's structure, report sections, findings, notes, and the project's design field definitions
* See which section, finding, or note you currently have open in the UI
* Analyze screenshots and images referenced in markdown texts (when a vision-capable LLM is configured)
* Search **finding templates** in the instance knowledge base (templates are shared, not limited to one project)

It **cannot**:

* Read or edit **other projects**
* Access other users' private data, instance admin settings, or findings and notes that belong to a different project


## Agent Mode

- **Agent**: Full write access in this project. In addition to everything in Ask mode, the agent can create findings and notes and update section, finding, and note fields.
- **Ask**: Read-only. The agent can view the project and answer questions or suggest text. It does not create or edit any data; you copy and apply suggestions yourself.


## Asking clarifying questions

When information is missing or there are multiple valid approaches, the agent can pause and ask you a multiple-choice question. Pick an option (or type your own answer) to continue, or send a new message to skip the question.


## Background runs

Agent runs continue on the server after you close the sidebar, reload the page, or navigate away. Re-open the chat to resume the live stream from where it left off.

Closing the sidebar does **not** stop a running agent. Use the stop button to cancel the agent.


## AGENTS.md

You can give the agent reusable instructions with an `AGENTS.md` note:

![`AGENTS.md` in project notes](/images/agent-agentsmd.png)

Place a `.agents` folder note at the root of the project notes tree, then add a child note titled `AGENTS.md`. Put your guidance in the note text as markdown e.g. tone, conventions, what to prioritize, and other project-specific instructions.

The full contents of `AGENTS.md` are loaded into the agent's system message at the start of every chat. Edits may not apply until you start a new chat. Edit the note in the notes UI.


## Skills

For specialized, on-demand workflows you can add [Agent Skills](https://agentskills.io/specification) under the same `.agents` tree. Skills differ from `AGENTS.md`: only a short catalog is always visible; full instructions are loaded later, and only if the model decides a skill fits the task. See the agentskills.io guides on [writing skills](https://agentskills.io/skill-creation/best-practices) and [optimizing descriptions](https://agentskills.io/skill-creation/optimizing-descriptions) for how to structure effective skills.

You can import the [report-writing skill](/assets/agent-skills.tar.gz) into project notes as a starting point.

![Agent skills](/images/agent-skills.png)

Each skill is a folder note under `skills` with a child note titled exactly `SKILL.md`. Put the skill frontmatter and instructions in the `SKILL.md` note body (markdown), for example:

````md
---
name: my-skill
description: >
  Tells the agent when to use this skill. 
  This is how the agent decides whether to activate it.
---

# My skill

Instructions the agent follows when the skill activates
````

At the start of a chat the agent only sees each skill's name and description (from the catalog). It reads the full `SKILL.md` (and any supporting notes) only when it chooses to use that skill. A skill might not be picked up even if it would help. The LLM decides based on the description and the user's request.

::: tip How to improve skill descriptions
See [Optimizing skill descriptions](https://agentskills.io/skill-creation/optimizing-descriptions).
:::

Optional sibling notes and nested notes under the skill folder are available as markdown files the agent can read (for example `references.md` or `references/api.md`). Scripts, binaries, and other non-note resources are not supported.

The skill catalog is loaded when the thread starts; new or changed skills may not appear until you start a new chat. Skill notes are normal notes: edit them in the notes UI.

### Global skills
Skills that should be available in all projects can be provided as a directory on the server instead of copying them into every project.
Set [`AI_AGENT_SKILLS_DIR`](/setup/configuration#ai-agent) to a directory that contains one sub-directory per skill with a `SKILL.md` file (e.g. `<AI_AGENT_SKILLS_DIR>/my-skill/SKILL.md`).
Supporting files in the skill directory (e.g. `references/api.md`) can be read by the agent.

The agent sees global skills under `/.global/skills/` (read-only).
If a project defines a skill with the same name in its `.agents/skills` notes, the project skill takes precedence.


## Example Use Cases

- Generate executive summary from findings
- Write findings based on brief notes and screenshots using report writing skills
- Generate finding recommendation from technical description
- Review texts for grammar and spelling
- Create findings from notes
- Analyze the report and ask questions about it
- and much more


