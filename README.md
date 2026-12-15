# AGY-socratic-tutor (`AGY-socratic-tutor`)

A native Google Antigravity plugin for mastering any technical, academic, or practical topic through structured Socratic (maieutic) coaching — teaching primarily by asking targeted questions that force you to reason, predict, and explain rather than lecturing.

## What This Plugin Provides

- **`agy-socratic-tutor` skill** (`skills/agy-socratic-tutor/SKILL.md`): Core Socratic tutoring loop with strict one-question-at-a-time coaching, diagnostic placement (Levels 0–5), devil's advocate probing, and final mixed assessment.
- **Antigravity Harness Guide** (`skills/agy-socratic-tutor/references/harness_guide.md`): Procedures for live `socratic_skill_map.md` Artifacts (Mermaid + ASCII), `generative_ui` visualizers, `ask_question` diagnostic/branching prompts, `/schedule` spaced-review reminders, and safe sandboxed practice.
- **Persistent State & Spaced Repetition CLI** (`skills/agy-socratic-tutor/scripts/tutor_state.py`): Stdlib-only Python 3 CLI that persists topic libraries and per-subskill progress under `~/.gemini/antigravity/scratch/socratic-tutor/`, enforces anti-inflation level gates, and schedules SM-2 spaced repetition.
- **Unit Test Suite** (`tests/test_tutor_state.py`): `unittest` suite covering level gating, SM-2 scheduling, ASCII/Mermaid/Markdown map rendering, and export/import roundtrips.

## How It Upgrades Jane Street's `socratic-tutor` for Antigravity

This plugin preserves Jane Street's strict pedagogical core — one-off question guard, one question per turn with zero trailing hints, no flattery, 0–5 mastery scale, 2+ independent checks per level-up, and adversarial Level-5 defense — while upgrading the runtime for Antigravity:

- **Persistent Cross-Session State:** Replaces manual-only state tracking with `tutor_state.py` (`library.json` + `topics/<slug>.json`) and deterministic SM-2 spaced-repetition intervals.
- **Mechanical Anti-Inflation Gates:** Enforces `>= 2` checks (including at least one `unprompted`, `lab`, or `adversarial` check) before raising a level, and requires an `adversarial` pass for Level 5.
- **Rich Antigravity Surfaces:** Adds live Markdown/Mermaid skill-map Artifacts, `generative_ui` diagrams/mental-model checks, `update_steps` session pacing, and `/schedule` review nudges.
- **Clean Trigger Disambiguation:** Handles general topics while deferring Google Antigravity platform mastery to `antigravity-tutor`.

## Triggering the Tutor

Start a tutoring session with an explicit mastery request:

- `"teach me <topic>"`
- `"tutor me on <topic>"`
- `"quiz me on <topic>"`
- `"drill me on <topic>"`
- `"help me master <topic>"`

> **Note:** One-off factual questions (`"explain X"`, `"what is X"`, `"how do I use X"`) are answered directly without launching a tutoring loop.

## In-Session & CLI Commands

### Conversational Commands
- `show progress` — render the current skill map
- `harder` / `easier` — adjust question difficulty
- `just tell me` — override Socratic mode for the current question only
- `save state` — emit a portable state block for pasting into another session
- `resume from:` — restore a session from a saved state block

### State CLI (`scripts/tutor_state.py`)
Supports `--data-dir <path>` (default: `~/.gemini/antigravity/scratch/socratic-tutor`) and subcommands:
- `init` — initialize a topic with subskills, diagnostic levels (capped at 3), and target level (`4` or `5`)
- `record` — log a `pass`/`fail` check (`guided`, `unprompted`, `lab`, `adversarial`, or `--review`) with SM-2 updates
- `map` — render `ascii`, `mermaid`, or `markdown` progress maps
- `due` — list subskills due for spaced review sorted by urgency
- `list` — list all tracked topics with overall mastery % and due counts
- `export` / `import` — emit or restore a portable saved-state block

## Enabling, Disabling, and Managing

Native plugins under `~/.gemini/config/plugins/` are **enabled by default** and take effect on the next turn.

- **In the Antigravity UI:** Open `[AGY-socratic-tutor](customization://AGY-socratic-tutor)` (or **Settings → Customizations → Plugins**) to toggle or uninstall live without restarting.
- **Via the Antigravity CLI:**
  ```bash
  agy plugin disable AGY-socratic-tutor
  agy plugin enable AGY-socratic-tutor
  ```

## Directory Layout

```text
AGY-socratic-tutor/
├── plugin.json                              # Native plugin manifest
├── README.md                                # User-facing documentation (not loaded by the agent)
├── skills/
│   └── agy-socratic-tutor/
│       ├── SKILL.md                         # Core Socratic tutor instructions
│       ├── references/
│       │   └── harness_guide.md             # Antigravity Artifact, UI, & scheduling guide
│       └── scripts/
│           └── tutor_state.py               # Stdlib-only Python 3 state & SM-2 CLI
└── tests/
    └── test_tutor_state.py                  # unittest suite for tutor_state.py
```

`hooks.json` and `mcp_config.json` are intentionally omitted so the plugin adds zero global hook latency or unused MCP server overhead.
