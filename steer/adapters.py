"""Adapters — one per underlying AI. This is the "adaptable to any AI" layer.

All the model-specific knowledge lives here. The core (core.py) never imports a
vendor SDK. Each adapter implements two methods:

    advance(steer) -> StepResult    # one atomic step, folding in steer messages
    is_done()      -> bool

`ToolLoopAdapter` implements the shared tool-calling mechanics (conversation
state, injecting steer at the tool boundary, running one tool per step) and
leaves exactly one vendor-specific method abstract: `_complete()`. Claude and
OpenAI adapters are ~20 lines each on top of it. A `CallbackAdapter` wraps any
plain callable — a local model, a script, a mock — with no SDK at all.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from .core import Adapter, Steer, StepResult


# --------------------------------------------------------------------------- #
# Message-shape helpers (vendor-neutral)
# --------------------------------------------------------------------------- #
# We keep an internal, vendor-neutral transcript and translate it per vendor.
# A turn is {"role": "user"|"assistant"|"tool", ...}. Adapters convert.

class ToolLoopAdapter:
    """Shared tool-calling loop. Subclass and implement `_complete`.

    tools: {name: callable(**args) -> str}. Tools run to completion (atomic).
    A tool may accept a special `_cancel` kwarg (a callable returning bool) to
    support cooperative cancellation on urgent steers — see the runner/queue.
    """

    def __init__(
        self,
        system: str,
        tools: Optional[dict[str, Callable[..., str]]] = None,
        confirm: Optional[Callable[[str, dict], bool]] = None,
    ):
        self.system = system
        self.tools = tools or {}
        self.confirm = confirm            # optional gate for side-effecting tools
        self.transcript: list[dict] = []  # vendor-neutral
        self._done = False

    # -- to implement per vendor -------------------------------------------- #
    def _complete(self) -> dict:
        """Send self.system + self.transcript to the model.

        Return a vendor-neutral dict:
          {"text": str, "tool_calls": [{"id","name","args"}]}
        tool_calls empty => this is the final answer.
        """
        raise NotImplementedError

    # -- shared mechanics --------------------------------------------------- #
    def is_done(self) -> bool:
        return self._done

    def _inject_steer(self, steer: list[Steer]) -> None:
        # The whole trick: queued user messages become a normal user turn,
        # delivered at the tool boundary. The model decides how to adapt.
        for s in steer:
            tag = "[URGENT] " if s.urgent else ""
            self.transcript.append(
                {"role": "user", "content": f"{tag}{s.text}"}
            )

    def advance(self, steer: list[Steer]) -> StepResult:
        self._inject_steer(steer)
        reply = self._complete()

        # record the assistant turn
        self.transcript.append({
            "role": "assistant",
            "content": reply.get("text", ""),
            "tool_calls": reply.get("tool_calls", []),
        })

        calls = reply.get("tool_calls") or []
        if not calls:
            self._done = True
            return StepResult(text=reply.get("text", ""), done=True)

        # Atomic: run exactly ONE tool call per step so a steer can land right
        # after. (Run all N here instead if you prefer coarser checkpoints.)
        call = calls[0]
        name, args = call["name"], call.get("args", {})

        if self.confirm and not self.confirm(name, args):
            out = f"(user declined tool '{name}')"
        elif name not in self.tools:
            out = f"(unknown tool '{name}')"
        else:
            out = self.tools[name](**args)

        self.transcript.append({
            "role": "tool",
            "tool_call_id": call.get("id", name),
            "name": name,
            "content": str(out),
        })
        return StepResult(text=reply.get("text", ""), tool=name, done=False)


# --------------------------------------------------------------------------- #
# Claude (Anthropic Messages API)
# --------------------------------------------------------------------------- #

class ClaudeAdapter(ToolLoopAdapter):
    """Wraps Anthropic's Messages API. Pass an `anthropic.Anthropic()` client.

    tool_schemas: list of Anthropic tool defs (name/description/input_schema).
    """

    def __init__(self, client, model: str, system: str,
                 tools=None, tool_schemas=None, confirm=None,
                 max_tokens: int = 1024):
        super().__init__(system, tools, confirm)
        self.client = client
        self.model = model
        self.tool_schemas = tool_schemas or []
        self.max_tokens = max_tokens

    def _to_anthropic(self) -> list[dict]:
        msgs: list[dict] = []
        for t in self.transcript:
            if t["role"] == "user":
                msgs.append({"role": "user",
                             "content": [{"type": "text", "text": t["content"]}]})
            elif t["role"] == "assistant":
                content: list[dict] = []
                if t.get("content"):
                    content.append({"type": "text", "text": t["content"]})
                for c in t.get("tool_calls", []):
                    content.append({"type": "tool_use", "id": c["id"],
                                    "name": c["name"], "input": c.get("args", {})})
                msgs.append({"role": "assistant", "content": content})
            elif t["role"] == "tool":
                msgs.append({"role": "user", "content": [{
                    "type": "tool_result",
                    "tool_use_id": t["tool_call_id"],
                    "content": t["content"],
                }]})
        return msgs

    def _complete(self) -> dict:
        resp = self.client.messages.create(
            model=self.model,
            system=self.system,
            max_tokens=self.max_tokens,
            tools=self.tool_schemas,
            messages=self._to_anthropic(),
        )
        text, calls = "", []
        for block in resp.content:
            if block.type == "text":
                text += block.text
            elif block.type == "tool_use":
                calls.append({"id": block.id, "name": block.name,
                              "args": block.input})
        return {"text": text, "tool_calls": calls}


# --------------------------------------------------------------------------- #
# OpenAI-compatible (OpenAI, Azure, Ollama, vLLM, ...)
# --------------------------------------------------------------------------- #

class OpenAIAdapter(ToolLoopAdapter):
    """Wraps any OpenAI-compatible chat.completions client with tool calling.

    tool_schemas: list of {"type":"function","function":{...}} defs.
    """

    def __init__(self, client, model: str, system: str,
                 tools=None, tool_schemas=None, confirm=None):
        super().__init__(system, tools, confirm)
        self.client = client
        self.model = model
        self.tool_schemas = tool_schemas or []

    def _to_openai(self) -> list[dict]:
        msgs: list[dict] = [{"role": "system", "content": self.system}]
        for t in self.transcript:
            if t["role"] == "user":
                msgs.append({"role": "user", "content": t["content"]})
            elif t["role"] == "assistant":
                m: dict[str, Any] = {"role": "assistant",
                                     "content": t.get("content") or None}
                if t.get("tool_calls"):
                    import json
                    m["tool_calls"] = [{
                        "id": c["id"], "type": "function",
                        "function": {"name": c["name"],
                                     "arguments": json.dumps(c.get("args", {}))},
                    } for c in t["tool_calls"]]
                msgs.append(m)
            elif t["role"] == "tool":
                msgs.append({"role": "tool", "tool_call_id": t["tool_call_id"],
                             "content": t["content"]})
        return msgs

    def _complete(self) -> dict:
        import json
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=self._to_openai(),
            tools=self.tool_schemas or None,
        )
        msg = resp.choices[0].message
        calls = []
        for tc in (msg.tool_calls or []):
            calls.append({"id": tc.id, "name": tc.function.name,
                          "args": json.loads(tc.function.arguments or "{}")})
        return {"text": msg.content or "", "tool_calls": calls}


# --------------------------------------------------------------------------- #
# Callback — wrap ANY AI (local model, script, mock) with no SDK
# --------------------------------------------------------------------------- #

class CallbackAdapter(ToolLoopAdapter):
    """Wraps a plain function. `fn(system, transcript) -> vendor-neutral dict`.

    Use this to drive the loop from a local model, an HTTP endpoint, or a test
    fake. It's also the reference for what any adapter must return from
    `_complete`.
    """

    def __init__(self, fn: Callable[[str, list[dict]], dict],
                 system: str = "", tools=None, confirm=None):
        super().__init__(system, tools, confirm)
        self.fn = fn

    def _complete(self) -> dict:
        return self.fn(self.system, self.transcript)
