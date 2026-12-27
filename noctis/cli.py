"""Command line entry: python -m noctis "your goal" --provider mock"""

from __future__ import annotations

import argparse
import sys

from .agents import Manager, Worker
from .board import Board, Event
from .providers import BudgetExceeded, ProviderError, TokenBudget, make_provider


def _print_event(ev: Event) -> None:
    tag = f"[{ev.task_id}]" if ev.task_id else ""
    text = ev.text if len(ev.text) < 160 else ev.text[:157] + "..."
    print(f"{ev.seq:>3} {ev.actor:<9} {ev.kind:<7}{tag:<5} {text}", flush=True)


def build(provider_name: str, workers: int, token_cap: int, model: str | None = None):
    budget = TokenBudget(token_cap)
    kwargs = {"model": model} if model and provider_name != "mock" else {}
    provider = make_provider(provider_name, budget, **kwargs)
    board = Board()
    team = [Worker(f"worker-{i+1}", provider, board) for i in range(workers)]
    return Manager(provider, team, board), board, budget


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="noctis", description="A manager agent that splits a goal across workers and checks their work.")
    p.add_argument("goal")
    p.add_argument("--provider", default="mock", choices=["mock", "openrouter", "gemini"])
    p.add_argument("--model", help="model id for the provider (defaults to a free model)")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--token-cap", type=int, default=20000, help="stop the run past this many tokens")
    p.add_argument("--save", help="write the board's event log to this JSON file")
    a = p.parse_args(argv)

    try:
        manager, board, budget = build(a.provider, a.workers, a.token_cap, a.model)
    except ProviderError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    board.subscribe(_print_event)
    code = 0
    try:
        final = manager.run(a.goal)
        print("\n=== Final answer ===\n" + final)
    except (BudgetExceeded, ProviderError, ValueError) as e:
        board.post("manager", "error", str(e))
        print(f"\nrun stopped: {e}", file=sys.stderr)
        code = 1
    print(f"\ntokens used: {budget.used} of {budget.cap}")
    if a.save:
        with open(a.save, "w") as f:
            f.write(board.to_json())
    return code


if __name__ == "__main__":
    sys.exit(main())
