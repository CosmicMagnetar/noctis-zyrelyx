# Noctis

A manager agent that runs a small team of AI workers. You give it a goal; the
manager splits it into subtasks, hands one to each worker, checks what comes
back, sends weak work back with feedback, and writes the final answer from the
accepted work. Every handoff is posted to a shared board, so the whole run can
be followed step by step.

Built for the Zyrelyx Global AI Hackathon (theme: multi-agent orchestration).
All code in this repository was written in December 2026.

## How a run works

```
goal -> manager.plan -> [assign t1 -> worker-1]   [assign t2 -> worker-2]   (in parallel)
                              result -> review          result -> review
                                         accept           revise -> result -> review -> accept
        -> manager.synthesize -> final answer
```

- **Manager** (`noctis/agents.py`): plans, assigns, reviews (accept or revise), synthesizes.
- **Workers**: do one subtask each; on revise they get their last output plus the manager's feedback.
- **Board** (`noctis/board.py`): ordered event log of every step (goal, plan, assign, result, review, revise, final, error). Printed live and saved as JSON with `--save`.
- **Providers** (`noctis/providers.py`): swappable model layer. `mock` (offline, no key), `gemini` (free tier), `openrouter` (free models, or any OpenAI-compatible API).
- **Token cap**: one budget shared by every agent in a run; the run stops cleanly when it is reached.

## Setup

Python 3.10+; no third-party packages.

```bash
python -m noctis "Plan a weekend study schedule for operating systems"            # offline mock
GEMINI_API_KEY=... python -m noctis "your goal" --provider gemini --token-cap 20000
OPENROUTER_API_KEY=... python -m noctis "your goal" --provider openrouter --save runs/run1.json
```

Options: `--workers N`, `--model ID`, `--token-cap N`, `--save FILE`. Keys come from
environment variables only (see `.env.example`); never put them in the code.

## Tests

```bash
python -m unittest discover
```
