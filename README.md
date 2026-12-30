# Noctis

**Give one goal to the coding agents you already have. Noctis splits it, runs them side by side, and accepts nothing
until your own tests pass.**

It is for a developer who already pays for Claude Code or Codex, and spends the time that saves on copying work between
terminals and finding out that "done" wasn't done. Noctis has no model of its own. It drives the coding harnesses
installed on your machine (Claude Code, Codex CLI, Gemini CLI, Aider, OpenCode) through their own command-line apps, on
your own sign-in.

Built for the Zyrelyx Global AI Hackathon. All code here was written in December 2026.

## What it does that a single agent doesn't

- **It checks, instead of believing.** You name a command (`--check "npm test"`). Noctis runs it itself on every piece of
  work. If it fails, the agent gets the real output back and one more try.
- **Your branch is never touched.** Each task works in its own git worktree. Accepted work is merged into a separate
  `noctis/<run>/result` branch, checked once more as a whole, and left for you to merge.
- **It keeps going when an agent can't.** An agent that hits its usage limit, is signed out or has a broken setup is
  taken off the run, and its task goes to the next best one. A crash or a timeout gets one retry first.
- **You can see it.** A 3D office where a desk lamp is on while that agent works, a terminal view, and a replay of any run.

## Try it in a minute

Python 3.9 or newer and git. No packages to install.

```bash
python3 -m noctis run "Add a CSV export to the members page" --demo --ui --hold
```

Then open http://127.0.0.1:8765. The demo uses three scripted stand-ins, not AI models: one ships a bug on its first try
and one is out of quota. Planning, worktrees, tests, sending back, handing over and merging are the real thing.

## Use it on your project

```bash
python3 -m noctis detect
```

```bash
python3 -m noctis run "Add a CSV export to the members page" --cwd ../club-site --check "npm test" --brain claude --ui
```

You see the split first. You can move a task (`t1=codex`), add a note for everyone, or say no. When the run ends:

```bash
git merge noctis/<run>/result
```

| Option | What it does |
| - | - |
| `--check CMD` | Must pass before work is accepted. Leave it out and work is judged without running anything. |
| `--brain NAME` | Who plans and reviews: `rules` (default, no model), a harness such as `claude`, or `api:gemini` / `api:openrouter` with a token cap |
| `--harness NAME` | Only use this one (repeatable) |
| `--model NAME=MODEL` | Give one harness a different model |
| `--max-parallel N`, `--cpu-limit PCT` | How many run at once (2), and the CPU load above which they take turns (85) |
| `--timeout SECONDS` | Longest a harness may spend on one try (900) |
| `--shared` | Work in the folder itself instead of a copy per task |
| `--yes` | Skip the questions |

Watch from another terminal with `python3 -m noctis watch --board runs/board-<time>.json`. Play a finished run back with
`python3 -m noctis serve --board runs/board-<time>.json` and http://127.0.0.1:8765/?replay. API keys for an `api:` brain
come from environment variables only (`.env.example`).

## Harnesses

| Harness | How it is run | Tried in a real run |
| - | - | - |
| Claude Code | `claude -p`, may edit files; the only shell commands allowed are your check and posting a note | yes, Dec 30 |
| Codex CLI | `codex exec` in its `workspace-write` sandbox | yes, Dec 30 |
| Gemini CLI | `gemini -p`, may edit files | flags checked against `--help` only |
| OpenCode | `opencode run` | flags checked against `--help` only |
| Aider | `aider --message --yes-always` | not checked |

What those runs showed, including what went wrong, is in [REAL_RUNS.md](REAL_RUNS.md).

## Limits

- The check is as good as your tests. With no `--check`, a finished-looking answer is accepted unless a reviewing brain objects.
- A new worktree has only what is committed: no `node_modules`, no `.env`, no uncommitted changes. If the check needs
  installing first, put that in it (`--check "npm ci && npm test"`).
- A folder that isn't a git repository has no isolation; there the harnesses share it and can overwrite each other.
- Messages you post reach an agent at its next task or try, not in the middle of one.
- Real runs so far were on one small Python project on one Mac. There is no measurement yet of time or cost against a
  single agent, so none is claimed.

## How it's built

[ARCHITECTURE.md](ARCHITECTURE.md) has the design and how each failure is handled.

```bash
python3 -m unittest discover
```

The hosted demo is this same page: `python3 -m noctis site` builds it from the recorded runs in `examples/`, and
`api/demo.py` runs the manager with the stand-ins. It takes no input and starts no model.

## Credits

[three.js](https://threejs.org) 0.160 (MIT), loaded from unpkg, draws the office. Everything else is Python's standard
library and code written for this project, with Claude used as a coding assistant. Claude Code, Codex, Gemini CLI, Aider
and OpenCode belong to their makers; Noctis runs them unmodified and is not affiliated with them.
