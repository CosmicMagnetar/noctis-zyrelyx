"""Model layer for Noctis.

Every agent talks to a model through a Provider. Providers are swappable, so a
run can use a free tier (Gemini or OpenRouter free models) while testing, or the
offline MockProvider when no key is set. A TokenBudget shared by all agents in a
run stops the run once its token cap is reached.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass


class BudgetExceeded(RuntimeError):
    """Raised when a run would go past its token cap."""


class ProviderError(RuntimeError):
    """Raised when a model call fails."""


class TokenBudget:
    """Thread-safe token counter with a hard cap for one run."""

    def __init__(self, cap: int):
        self.cap = cap
        self.used = 0
        self._lock = threading.Lock()

    def check(self) -> None:
        with self._lock:
            if self.used >= self.cap:
                raise BudgetExceeded(f"token cap of {self.cap} reached ({self.used} used)")

    def add(self, tokens: int) -> None:
        with self._lock:
            self.used += max(0, int(tokens))

    @property
    def remaining(self) -> int:
        return max(0, self.cap - self.used)


@dataclass
class Reply:
    text: str
    tokens: int


def _estimate_tokens(*texts: str) -> int:
    # Rough count used when a provider does not report usage: ~4 chars per token.
    return sum(len(t) for t in texts) // 4 + 1


class Provider:
    name = "base"

    def __init__(self, budget: TokenBudget):
        self.budget = budget

    def complete(self, system: str, prompt: str, max_tokens: int = 1024) -> Reply:
        self.budget.check()
        reply = self._complete(system, prompt, min(max_tokens, self.budget.remaining))
        self.budget.add(reply.tokens)
        return reply

    def _complete(self, system: str, prompt: str, max_tokens: int) -> Reply:  # pragma: no cover
        raise NotImplementedError


def _post_json(url: str, payload: dict, headers: dict, timeout: float = 60) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:500]
        raise ProviderError(f"HTTP {e.code} from {url}: {body}") from e
    except urllib.error.URLError as e:
        raise ProviderError(f"could not reach {url}: {e.reason}") from e


class OpenRouterProvider(Provider):
    """OpenAI-compatible chat API. Defaults to OpenRouter; any compatible URL works."""

    name = "openrouter"

    def __init__(self, budget: TokenBudget, model: str | None = None,
                 api_key: str | None = None, base_url: str | None = None):
        super().__init__(budget)
        self.model = model or os.environ.get("NOCTIS_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY")
        self.base_url = (base_url or os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")).rstrip("/")
        if not self.api_key:
            raise ProviderError("OPENROUTER_API_KEY is not set")

    def _complete(self, system: str, prompt: str, max_tokens: int) -> Reply:
        data = _post_json(
            f"{self.base_url}/chat/completions",
            {
                "model": self.model,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            },
            {"Authorization": f"Bearer {self.api_key}"},
        )
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"unexpected reply: {str(data)[:300]}") from e
        usage = data.get("usage") or {}
        tokens = usage.get("total_tokens") or _estimate_tokens(system, prompt, text)
        return Reply(text, tokens)


class GeminiProvider(Provider):
    """Google Gemini generateContent API (works on the free tier)."""

    name = "gemini"

    def __init__(self, budget: TokenBudget, model: str | None = None, api_key: str | None = None):
        super().__init__(budget)
        self.model = model or os.environ.get("NOCTIS_MODEL", "gemini-2.0-flash")
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is not set")

    def _complete(self, system: str, prompt: str, max_tokens: int) -> Reply:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        data = _post_json(
            url,
            {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": max_tokens},
            },
            {"x-goog-api-key": self.api_key},
        )
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"unexpected reply: {str(data)[:300]}") from e
        usage = data.get("usageMetadata") or {}
        tokens = usage.get("totalTokenCount") or _estimate_tokens(system, prompt, text)
        return Reply(text, tokens)


class MockProvider(Provider):
    """Offline provider for tests and demos without a key.

    It reads the role tag at the start of the system prompt and answers in the
    shape that role expects, so the whole manager/worker loop can run offline.
    """

    name = "mock"

    def __init__(self, budget: TokenBudget, reject_first_review: bool = True):
        super().__init__(budget)
        self.reject_first_review = reject_first_review
        self._reviewed: set[str] = set()
        self._lock = threading.Lock()

    def _complete(self, system: str, prompt: str, max_tokens: int) -> Reply:
        if system.startswith("[ROLE:PLANNER]"):
            text = json.dumps({
                "subtasks": [
                    {"id": "t1", "title": "Research and outline",
                     "instructions": "List the key points the answer needs.", "assignee": "worker-1"},
                    {"id": "t2", "title": "Draft the deliverable",
                     "instructions": "Write the deliverable from the goal.", "assignee": "worker-2"},
                ]
            })
        elif system.startswith("[ROLE:WORKER]"):
            revising = "Feedback from the manager" in prompt
            text = ("Revised output addressing the feedback. " if revising else "First draft. ") + \
                   "Point A, point B, point C."
        elif system.startswith("[ROLE:REVIEWER]"):
            key = prompt.split("Subtask id:", 1)[-1].split("\n", 1)[0].strip()
            with self._lock:
                first = key not in self._reviewed
                self._reviewed.add(key)
            if first and self.reject_first_review and key == "t2":
                text = json.dumps({"verdict": "revise", "feedback": "Add a short conclusion."})
            else:
                text = json.dumps({"verdict": "accept", "feedback": "Meets the instructions."})
        elif system.startswith("[ROLE:SYNTHESIZER]"):
            text = "Final answer combining the accepted work from every worker."
        else:
            text = "OK"
        return Reply(text, _estimate_tokens(system, prompt, text))


PROVIDERS = {
    "mock": MockProvider,
    "openrouter": OpenRouterProvider,
    "gemini": GeminiProvider,
}


def make_provider(name: str, budget: TokenBudget, **kwargs) -> Provider:
    try:
        cls = PROVIDERS[name]
    except KeyError:
        raise ProviderError(f"unknown provider {name!r}; choose from {', '.join(PROVIDERS)}")
    return cls(budget, **kwargs)
