"""steer — a model-agnostic steering layer for nonstop, interruptible AI tasks.

Wrap any tool-calling AI so a user can fire off requests continuously and the
agent folds them in at the next safe checkpoint (the tool-call boundary),
without interrupting work mid-action.

    from steer import SteerQueue, SteerableRunner, Steer
    from steer.adapters import ClaudeAdapter   # or OpenAIAdapter / CallbackAdapter
"""

from .core import Adapter, Steer, SteerQueue, SteerableRunner, StepResult
from .adapters import (
    ToolLoopAdapter,
    ClaudeAdapter,
    OpenAIAdapter,
    CallbackAdapter,
)

__all__ = [
    "Adapter", "Steer", "SteerQueue", "SteerableRunner", "StepResult",
    "ToolLoopAdapter", "ClaudeAdapter", "OpenAIAdapter", "CallbackAdapter",
]
