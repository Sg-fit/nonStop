# steer — design

## Problem

A user wants to make several requests in a row and have the AI respond nonstop,
adjusting its work as each new request arrives — instead of the usual
request → wait → done → next-request turn-taking.

## Why this must live outside the model

For a model you host yourself, you could add steering inside the agent loop. But
the goal is a tool that works with **commercial** AIs (Claude, GPT, …) whose
inference you don't control — you can't pause generation on their servers or
reach into their planner. So the steering layer has to sit at the one place you
*do* control: the API boundary, between requests.

Fortunately that's enough, because agentic use of these APIs is already a loop:

    model asks for a tool  →  you run it  →  you send the result  →  model continues

The gap between "you run it" and "you send the result" is a checkpoint you fully
own. Injecting the user's queued messages there — as an ordinary user turn — lets
the model itself decide how to fold them in. The model is the smartest component
available for "how does this new instruction change the plan?", so we delegate
that judgment to it rather than hand-coding merge rules.

## Checkpoint vs interrupt

Two ways to handle a mid-task request:

- **Interrupt** — stop the current step immediately, re-plan. Most responsive,
  but you can tear a half-run tool (a partial file write, a committed API call
  with no result recorded) and commercial APIs give you no clean way to abort a
  step mid-flight anyway.
- **Checkpoint** (chosen) — finish the current atomic step, then absorb queued
  requests before the next. Latency is bounded by one step; correctness is clean.

For genuinely long tools, checkpoint latency can be reduced with a *cooperative*
cancel: the queue exposes `cancel_requested`, and a long tool can poll it and
return early by choice. It's opt-in per tool, so nothing is ever aborted unsafely.

## Architecture

Two layers, one seam.

- **Core** (`core.py`) — `SteerQueue` + `SteerableRunner`. Knows nothing about
  any model. It drains the queue at each checkpoint and calls
  `adapter.advance(steer)` until the adapter says it's done.
- **Adapters** (`adapters.py`) — all vendor knowledge. `ToolLoopAdapter`
  implements the shared mechanics (vendor-neutral transcript, injecting steers at
  the tool boundary, running one tool per step, confirm gating). Each concrete
  adapter implements only `_complete()` — translate the transcript to the vendor
  request, call it, translate the response back to
  `{"text", "tool_calls"}`.

The seam is that return shape. Any AI that can be coaxed into "here's optional
text, plus zero-or-more tool calls" plugs in. That covers Anthropic Messages,
OpenAI chat.completions and everything compatible with it, and — via
`CallbackAdapter` — anything at all, including a local model behind an HTTP call
or a plain function.

## One tool per step

`ToolLoopAdapter.advance()` runs at most one tool call per step even if the model
requested several, so a steer can land right after each one. This is the finest
useful checkpoint granularity. If you prefer coarser checkpoints (run the whole
batch the model asked for, then check the queue), run all calls in `advance()` —
it's a two-line change and the rest of the system is unaffected.

## Safety properties

- Atomic steps: a tool completes or doesn't run; no partial side effects.
- Dedup window: repeated utterances (voice, double-tap) fold in once.
- `can_steer(steer)`: who may steer — e.g. a guest can't redirect an admin's task.
- `confirm(name, args)`: side-effecting tools are gated; a steer that changes a
  pending action re-triggers the prompt, so steering can never auto-approve.
- `max_steps`: hard bound against a model that loops on tools forever.

## Limits / honest caveats

- **Checkpoint latency = worst-case single-step duration.** A 30s tool means a
  correction can wait up to 30s unless that tool polls `cancel_requested`.
- **No true barge-in on generation.** If the model is mid-generation (not mid-
  tool), the steer waits for that generation to finish. With streaming you can
  stop *display* immediately, but the request itself still completes server-side.
- **The model owns the merge.** Delegating "how does this change the plan?" to
  the model is the strength (no brittle rules) and the risk (a weak model may
  over-react to a small refine). Mitigation: a system-prompt instruction to
  prefer small adjustments over restarting, and/or route just the steering turns
  to a stronger model.
- **Context growth.** Long nonstop sessions grow the transcript; add windowing or
  summarization in the adapter for very long runs. The core is agnostic to this.

## Extending

Add an adapter: subclass `ToolLoopAdapter`, implement `_complete()`. Add a
transport (WebSocket, gRPC, voice): push `Steer` objects into the queue from that
thread — the core is already thread-safe. Nothing about the loop changes.
