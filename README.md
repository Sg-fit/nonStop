# steer — nonstop, steerable AI tasks

**Talk to an AI agent continuously while it works.** Fire off requests one after
another; the agent keeps going and folds each new instruction into the task in
progress — no waiting for each step to finish, no throwing away good progress
when you change your mind.

`steer` is a tiny, dependency-free Python layer that wraps **any** tool-calling
AI (Claude, OpenAI, local models) and adds a live steering channel. It works by
picking the one moment that's always safe to add new instructions: the boundary
between tool calls.

```
you, typing nonstop ──►  [ queue ]  ──►  agent finishes current step
                                          → drains queue → adapts → next step
                                          → ... → final answer
```

---

## Why

Normal chat is turn-based: say one thing, wait for the whole reply, say the next.
But real work isn't like that. Three steps into a task you remember a constraint,
spot a mistake, or change your mind — and you shouldn't have to wait, and the
agent shouldn't have to restart. `steer` makes the conversation continuous while
keeping every action safe and atomic.

## The one idea

Every tool-calling API already has a natural pause point: after the model asks to
run a tool and before you hand back the result. `steer` injects your queued
messages at exactly that point, and the model itself decides how to fold them in.

That single seam works for any vendor, so the core never imports an SDK — each AI
is a ~20-line adapter.

## Install

```bash
pip install anthropic          # or: openai, or nothing for the offline demo
# then drop the `steer/` package into your project, or:
pip install -e .               # installs the `steer` package locally
```

Python 3.9+. The core has **zero dependencies**; you only install the SDK for the
vendor you actually use.

## Quickstart — 60-second offline demo (no API key)

```bash
python examples/demo.py
```

A scripted fake model works a task while a background thread fires steering
messages at it. You'll watch each one get absorbed at the next tool boundary,
duplicates get dropped, and an unrelated request get parked and surfaced.

## Use it with Claude

```python
from steer import SteerQueue, SteerableRunner, Steer
from steer.adapters import ClaudeAdapter
import anthropic

adapter = ClaudeAdapter(
    client=anthropic.Anthropic(),          # reads ANTHROPIC_API_KEY
    model="claude-sonnet-5",               # any current model id
    system="You are a helpful agent. Use tools; adapt to new instructions.",
    tools={"web_search": my_search_fn},    # your own Python functions
    tool_schemas=[...],                    # Anthropic tool definitions
)
adapter.transcript.append({"role": "user", "content": "your first request"})

queue = SteerQueue()
# from your UI / voice / stdin thread, at any time:
queue.push(Steer("actually, focus on the budget options"))

SteerableRunner(adapter, queue).run()
```

Full runnable version with live stdin steering: [`examples/claude_example.py`](examples/claude_example.py).
Switching to OpenAI / Ollama / vLLM is a one-line swap to `OpenAIAdapter`.

## What it guarantees

| Property | How |
| --- | --- |
| **Atomic steps** | A tool runs to completion or not at all — no half-writes. |
| **Steer at the boundary** | New messages land between steps; the model folds them in. |
| **Cooperative cancel** | Urgent steers set a flag a long tool can poll to bail early. |
| **Dedup** | Repeated utterances in a short window fold in once (voice / double-tap). |
| **Who can steer** | `can_steer(steer)` gates it — e.g. a guest can't hijack an admin's task. |
| **Confirm gate** | Side-effecting tools are gated; a steer re-prompts, never auto-approves. |
| **Bounded** | `max_steps` stops a runaway tool loop. |

## Adapt it to any AI

Subclass `ToolLoopAdapter` and implement one method:

```python
def _complete(self) -> dict:
    # call your model with self.system + self.transcript, then return:
    return {"text": "...", "tool_calls": [{"id": "...", "name": "...", "args": {...}}]}
    # empty tool_calls => final answer
```

That return shape is the entire contract. `ClaudeAdapter`, `OpenAIAdapter`, and
`CallbackAdapter` (wrap any function — local model, HTTP endpoint, test fake) all
build on it.

## Repository layout

```
steer/                  the library (zero-dependency core + adapters)
  core.py               SteerQueue, Steer, SteerableRunner
  adapters.py           ToolLoopAdapter + Claude / OpenAI / Callback adapters
examples/
  demo.py               offline end-to-end demo, no API key
  claude_example.py     real Anthropic wiring with live stdin steering
tests/
  test_core.py          deterministic tests (no keys, no network)
docs/
  DESIGN.md             why checkpointing, what it guarantees, the limits
skill/
  SKILL.md              a Claude "skill" version — the steering policy as
  nonstop-steering.skill instructions, installable in the Claude app
```

## Two flavors: library vs. skill

This repo ships the idea in two forms, for two different situations:

- **The `steer` library** — for **your own apps** and any model. It's a real outer
  loop, so it can do true mid-flight steering. Use this in a custom agent, a voice
  assistant, or against OpenAI / local models.
- **The `skill/` skill** — for use **inside the Claude app**, where Claude owns the
  loop and you can't wrap it. The skill can't add the plumbing, but it teaches
  Claude the *policy* — checkpoint between steps, prefer small adjustments, park
  unrelated asks, re-confirm destructive actions. Install it by opening the
  `.skill` file in the Claude app and clicking **Save skill**.

## Tests

```bash
pip install pytest && pytest        # or: python tests/test_core.py
```

## Limits (read `docs/DESIGN.md` for the full version)

- Checkpoint latency equals your worst-case single step. A 30s tool means a
  correction can wait up to 30s unless that tool polls the cancel flag.
- No true barge-in *during generation* — a steer waits for the current generation
  to finish. (Streaming can stop the display sooner; the request still completes.)
- The model owns the merge. That's the strength (no brittle rules) and the risk (a
  weak model may over-react) — mitigated by a "prefer small changes" system prompt.

## License

MIT — see [LICENSE](LICENSE).
