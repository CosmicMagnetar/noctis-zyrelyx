# Noctis architecture

Noctis is an orchestration layer above existing coding harnesses. It owns no
model. It owns the plan, the schedule, the shared whiteboard and the review
loop, and hands the actual work to harnesses that are already installed and
signed in on the user's machine.

```
             ┌──────────────── you ────────────────┐
             │ goal · edit split · notes · confirm │
             └──────────────────┬──────────────────┘
                                ▼
 ┌─────────────────────────── Manager ───────────────────────────┐
 │ brain: rules | a harness (e.g. Claude Code) | any model by API │
 │ plan → confirm → schedule (CPU check) → review → send back     │
 └───────┬──────────────────────┬─────────────────────┬──────────┘
         ▼                      ▼                     ▼
   Claude Code            Gemini CLI / Codex     Aider / OpenCode      (adapters)
         │                      │                     │
         └────────── post claims, notes, results ─────┘
                                ▼
                     Whiteboard (JSON file)
                     ▲                    ▲
             terminal view          3D office app
```

## Layers

1. **Adapters** (`noctis/harnesses.py`). One class per harness: how to find it
   (`which`), what it is good at (skills), and the exact command for one task
   without a person at the keyboard (for Claude Code,
   `claude -p ... --output-format json --permission-mode acceptEdits`). Each can
   take its own model. A stand-in harness (`fake_harness.py`) runs the same
   path as a separate process, so demos and tests need no installs.
2. **Manager** (`noctis/manager.py`).
   - *Plan:* the brain splits the goal into tasks and assigns each to the
     best-fitting harness by skills. Unreadable plans fall back to rules.
   - *Confirm:* the user sees the split, can move tasks, add a note every
     harness receives, and approves before anything runs.
   - *Schedule:* up to `--max-parallel` harnesses at once. Before starting
     another while one is running, the manager samples CPU; above
     `--cpu-limit` it stops starting new ones in parallel and queues them.
   - *Review:* each result is checked (exit code and output, or by the brain);
     weak work goes back once with feedback, then is marked failed and left for
     the user rather than retried forever.
3. **Brains.** `rules` (no model), a harness (`--brain claude`), or any model
   by API (`api:gemini`, `api:openrouter`, any OpenAI-compatible URL) under a
   shared token cap (`noctis/providers.py`).
4. **Whiteboard** (`noctis/whiteboard.py`). One ordered log of entries
   (goal, plan, claim, note, result, review, sent_back, throttle, message,
   final, error) plus the task table and the harness roster, written
   atomically to a JSON file after every change. Harnesses append notes from
   their own terminal (`noctis board note`) to a side file that the manager
   merges, so they never race its writes.
5. **Views.** `noctis/view.py` turns the board into desk states. The terminal
   view (`noctis watch`, curses) and the app (`noctis serve` or `run --ui`:
   stdlib HTTP server plus a three.js page) both read only the board file, so
   they work live or on a saved run. The app can post messages back to the
   board.

## Design choices

- **Harnesses, not raw models.** Each harness already has tools, context
  handling and the user's sign-in. Noctis coordinates them instead of
  rebuilding them, and runs each one unmodified on the user's own account.
- **A file as the shared state.** Any process can read it, any view can
  render it, and a run can be replayed for a demo.
- **The user stays in charge.** Nothing runs before the split is confirmed,
  and failures stop at one retry.
- **No third-party Python packages.** Clone and run.

## Limits (Dec 2026)

- Adapters other than Claude Code's still need their flags checked on each machine.
- The hosted demo runs stand-in harnesses, since judges can't use your subscriptions.
- Later: drive each harness's full terminal UI, drag tasks between desks, a packaged desktop app.
