# Noctis

Noctis runs the coding harnesses you already have installed (Claude Code, Codex
CLI, Gemini CLI, Aider, OpenCode) as one team. It has no model of its own. It is
a layer above the harnesses: it finds them, splits your goal by what each one is
good at, checks the split with you, runs each harness through its own
command-line app on your own sign-in, checks the work, and sends weak work back.

Built for the Zyrelyx Global AI Hackathon (theme: multi-agent orchestration).
All code in this repository was written in December 2026.

## How a run works

1. **Find:** `noctis detect` lists the harnesses on your PATH and their skills.
2. **Plan:** the manager splits the goal into tasks and gives each to the best-fitting harness.
3. **Confirm:** you see the split, can move tasks (`t1=codex`), add a note every harness gets, then say go.
4. **Run:** harnesses run side by side. If CPU stays over the limit, the manager stops starting
   new ones in parallel and queues them one at a time.
5. **Whiteboard:** every claim, note, result, review and message goes on one shared board
   (a JSON file). Harnesses post notes to it from their own terminal with `noctis board note`.
6. **Check:** the manager reviews each result; weak work goes back once with feedback.

Who plans and reviews (`--brain`):
- `rules` (default): no model, matches tasks to skills.
- a harness name, e.g. `--brain claude`: that harness plans and reviews.
- `api:gemini` or `api:openrouter` with `--brain-model`: any model through an API, with a token cap.

Any harness can also get a different model: `--model claude=sonnet --model aider=openrouter/...`.

## Seeing a run

- **Terminal view:** `python -m noctis watch --board runs/board-<time>.json` shows a desk per harness
  (working, handing in, sent back, done), the task board, CPU and the whiteboard log, live. `q` quits.
- **The app (3D office):** `python -m noctis run "..." --ui` (or `python -m noctis serve --board FILE`) and
  open http://127.0.0.1:8765. Each harness sits at a desk with a status light and a label showing its task
  and latest note; the manager sits at the front; handoffs fly between desks; the whiteboard on the back
  wall shows To do, Working, Done and Stuck. The side panel has CPU, tasks, the log, and a box to post a
  message to one harness or everyone. Drag to orbit, scroll to zoom. The page loads three.js from unpkg.

## Setup

Python 3.10+, no third-party packages.

```bash
python -m noctis detect
python -m noctis run "Add a CSV export to the members page" --demo        # two stand-in harnesses, any machine
python -m noctis run "Add a CSV export to the members page" --cwd ../club-site
python -m noctis run "..." --brain claude --cpu-limit 80 --max-parallel 2
python -m noctis board show --board runs/board-<time>.json
```

API keys for an `api:` brain come from environment variables only (see `.env.example`).

## Harness commands

| Harness | Command Noctis runs | Checked |
| - | - | - |
| Claude Code | `claude -p PROMPT --output-format json --permission-mode acceptEdits` | against its docs, Dec 27 |
| Codex CLI | `codex exec PROMPT` | not yet |
| Gemini CLI | `gemini -p PROMPT` | not yet |
| Aider | `aider --message PROMPT --yes-always` | not yet |
| OpenCode | `opencode run PROMPT` | not yet |

Run each one's `--help` before a demo and fix `noctis/harnesses.py` if a flag changed.

## Layout

- `noctis/harnesses.py`: one adapter per harness, plus a stand-in for demos
- `noctis/manager.py`: plan, confirm, run with the CPU check, review, send back
- `noctis/whiteboard.py`: the shared board
- `noctis/cpu.py`: CPU monitor
- `noctis/providers.py`: optional API path for the manager
- `noctis/view.py`: turns the whiteboard into desk states for both views
- `noctis/tui.py`: terminal view
- `noctis/server.py`, `noctis/web/`: the app and its 3D office

## Tests

```bash
python -m unittest discover
```
