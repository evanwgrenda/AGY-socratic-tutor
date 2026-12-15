# Socratic Tutor — Antigravity Harness Guide

Operational guide for running the general-purpose Socratic Tutor natively inside
Antigravity without bloating the core prompt.

## 1. Deterministic State CLI (`./scripts/tutor_state.py`)

Resolve `<skill_dir>` to the directory containing `SKILL.md` and run
`python3 <skill_dir>/scripts/tutor_state.py ...` (default storage:
`~/.gemini/antigravity/scratch/socratic-tutor/`).

| Command | Purpose |
| --- | --- |
| `init <topic> --subskills <s1> ... [--levels <l1> ...] [--target 4\|5]` | Initialize topic; caps diagnostic levels at `3`. |
| `record <topic> <subskill> --result pass\|fail --kind guided\|unprompted\|lab\|adversarial [--note "..."] [--review]` | Enforce 2+ check & unprompted/lab/adversarial gates, update SM-2 intervals, log misconceptions. |
| `map <topic> [--format ascii\|mermaid\|markdown]` | Render ASCII bar map, Mermaid `flowchart TD`, or full Artifact Markdown. |
| `due` | List subskills across all topics due for spaced review (`next_review <= now`). |
| `list` | List all tracked topics with overall mastery % and due counts. |
| `export <topic>` | Emit compact portable `"save state"` JSON block. |
| `import` | Restore a topic from stdin (or `--input <file>`). |

## 2. Live Skill Map Artifact & Session Steps

- **Live Artifact (`socratic_skill_map.md`)**: After `init` and after every level
  change, run `tutor_state.py map <topic> --format markdown` and write the
  output to `socratic_skill_map.md` in the conversation artifact directory
  (`UserFacing: true`, `RequestFeedback: false`).
  - Contains the Mermaid concept graph, `█`/`░` progress table, and
    misconception summary.
  - **Anti-redundancy rule**: Do not re-summarize the artifact in chat. Link to
    it, show the compact ASCII map only on level changes or `"show progress"`,
    and end with your next single question.
- **`update_steps`**: Track the active session flow (e.g., `Run diagnostic`,
  current focus subskills, `Final mixed assessment`). Mark only the current
  step `in_progress`, and update as subskills reach target mastery.

## 3. `ask_question` vs. Open-Ended Chat

- **Use `ask_question`** for:
  - Diagnostic multiple-choice probes and quick recall checks.
  - Letting the user pick which subskill/branch to start or switch to.
  - Target level calibration (`4/5` independent vs `5/5` full mastery).
- **Use open-ended chat** for:
  - Explanations ("why does X happen?"), predictions, code/query writing,
    teach-it-clearly checks, and devil's advocate defenses.
- **Strict rules**:
  - Still **one question per turn** — never bundle multiple questions.
  - **Never put `(Recommended)` on quiz or diagnostic answer options** (it
    leaks the answer). Reserve `(Recommended)` strictly for workflow/branch
    navigation choices.

## 4. Domain-Adaptive Harness

Adapt your verification and teaching medium to the subject:

- **Coding / CLI / SQL (Empirical Grading)**:
  - Never trust self-report ("yes, my code works").
  - Scaffold exercises in `~/.gemini/antigravity/scratch/socratic-tutor/labs/<topic>/`
    and grade the user's actual code, queries, or commands via `run_command`
    (tests, exit codes, query output).
  - Record passing lab checks with `--kind lab`.
- **Math / Systems / Conceptual (`generative_ui` + KaTeX)**:
  - Use KaTeX (`$...$` / `$$...$$`) for equations.
  - When a concept benefits from visual intuition (e.g., probability
    distributions, state machines, memory layouts, graph traversal), render a
    compact inline `generative_ui` HTML widget (`<= 450px` tall, semantic CSS
    tokens) and immediately follow it with a single Socratic prediction question.
- **Fact-Sensitive / Current / Niche Topics**:
  - Silently verify ground truth with `search_web` (or a `research` subagent for
    multi-source synthesis) before grading answers or playing devil's advocate,
    so you never mislead the user on real-world facts.
- **Workspace-Codebase Mode**:
  - When inside an active workspace repo and asked to teach how part of it
    works, inspect the relevant files (`rg -n`, `read_file` slices) and ground
    every Socratic question in the repo's real symbols, data flows, and edge
    cases.
- **Proactive Marketplace Discovery**:
  - If the topic involves a tool, service, or workflow with a relevant official
    plugin (e.g., Figma, Cloudflare, Google Workspace, Auth0, Looker, CAD),
    call `search_marketplace` and surface 1–2 `<plugin-card catalog-id="...">`
    recommendations. Never emit cards for already-installed plugins.

## 5. End-of-Session `/schedule` Spaced Repetition

When a session wraps up or a topic reaches mastery:

1. Run `python3 <skill_dir>/scripts/tutor_state.py due` (or inspect `next_review`
   in the map) to see when the next review is due.
2. Offer to set up a recurring `/schedule` (or `/automation`) spaced-repetition
   check so mastery does not decay, noting that slash commands are user-invoked
   (e.g., `/schedule` with a prompt to run `agy-socratic-tutor` and check
   `tutor_state.py due`).
