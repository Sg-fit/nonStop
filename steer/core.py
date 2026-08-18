"""Steerable loop core — completely model-agnostic.

This layer knows nothing about Claude, OpenAI, or any specific model. It owns
two things:

1. A thread-safe queue the UI pushes user messages into while the agent works.
2. A loop that, between each atomic step, drains the queue and hands the new
   messages to the *adapter* — which decides how the underlying AI folds them in.

The universal insight: every tool-calling AI already has a natural checkpoint —
the boundary between "model asked to call a tool" and "here is the tool result,
keep going". We inject queued user messages at exactly that boundary. Nothing is
interrupted mid-tool; the model itself absorbs the steer on its next turn.

An Adapter is anything with the `Adapter` shape (see adapters.py). The core just
calls `adapter.advance(steer_messages)` until the adapter reports done.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional, Protocol


# --------------------------------------------------------------------------- #
# Steer messages + queue
# --------------------------------------------------------------------------- #

@dataclass
class Steer:
    """A message the user injects while the agent is working."""
    text: str
    person: str = "user"
    urgent: bool = False           # urgent = also request soft-cancel of current step
    ts: float = field(default_factory=time.time)


class SteerQueue:
    """Thread-safe FIFO. UI thread pushes; the loop drains at checkpoints.

    Includes short-window dedup so a repeated utterance (common with voice /
    double-clicks) isn't folded in twice.
    """

    def __init__(self, dedup_window: float = 2.0):
        self._items: list[Steer] = []
        self._lock = threading.Lock()
        self._recent: list[tuple[str, float]] = []
        self._dedup_window = dedup_window
        self._cancel = threading.Event()

    def push(self, steer: Steer) -> bool:
        norm = steer.text.strip().lower()
        now = time.time()
        with self._lock:
            self._recent = [(t, ts) for (t, ts) in self._recent
                            if now - ts < self._dedup_window]
            if any(t == norm for (t, _) in self._recent):
                return False
            self._recent.append((norm, now))
            self._items.append(steer)
            if steer.urgent:
                self._cancel.set()
            return True

    def drain(self) -> list[Steer]:
        with self._lock:
            items, self._items = self._items, []
            return items

    # cooperative-cancel signal a long-running tool can poll
    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()

    def clear_cancel(self) -> None:
        self._cancel.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


# --------------------------------------------------------------------------- #
# Adapter contract
# --------------------------------------------------------------------------- #

@dataclass
class StepResult:
    """Outcome of one atomic step."""
    text: str = ""             # anything the agent said this step
    done: bool = False         # True when the agent produced its final answer
    tool: Optional[str] = None # name of the tool run this step, if any


class Adapter(Protocol):
    """Wraps one underlying AI. Implementations live in adapters.py.

    advance() performs exactly ONE atomic step:
      - fold in any steer messages (as a new user turn / context),
      - ask the model for its next move,
      - if the model wants a tool, run it and return (done=False),
      - if the model gave a final answer, return (done=True).
    """
    def advance(self, steer: list[Steer]) -> StepResult: ...
    def is_done(self) -> bool: ...


# --------------------------------------------------------------------------- #
# The loop
# --------------------------------------------------------------------------- #

class SteerableRunner:
    def __init__(
        self,
        adapter: Adapter,
        queue: SteerQueue,
        on_event: Callable[[str], None] = print,
        can_steer: Optional[Callable[[Steer], bool]] = None,
        max_steps: int = 100,
    ):
        self.adapter = adapter
        self.queue = queue
        self.on_event = on_event
        self.can_steer = can_steer or (lambda s: True)
        self.max_steps = max_steps

    def run(self) -> None:
        steps = 0
        while not self.adapter.is_done() and steps < self.max_steps:
            # ---- checkpoint: absorb queued steers before the next step ----
            steer = [s for s in self.queue.drain() if self.can_steer(s)]
            if steer:
                self.queue.clear_cancel()
                preview = "; ".join(s.text for s in steer)
                self.on_event(f"[steer] absorbing: {preview}")

            # ---- one atomic step (adapter runs at most one tool) ----
            result = self.adapter.advance(steer)
            steps += 1
            if result.tool:
                self.on_event(f"[tool] {result.tool}")
            if result.text:
                self.on_event(result.text)

        if steps >= self.max_steps:
            self.on_event("[stopped] step budget exhausted")
