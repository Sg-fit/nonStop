---
name: nonstop-steering
description: >-
  Handle a stream of user messages that arrive WHILE you're in the middle of a
  multi-step task, folding each new instruction into the work in progress
  instead of ignoring it or restarting from scratch. Use this whenever the user
  is firing off requests continuously, correcting or redirecting you mid-task,
  piling on "also do X" / "actually make it Y" / "wait, change that" messages
  while a job is running, or says they want to steer you as you go, keep talking
  while you work, or not have to wait for each step to finish. Trigger it for any
  long, multi-step, or agentic task where the user is likely to interject —
  research runs, multi-file edits, data pipelines, bookings, anything with tool
  calls where instructions may change partway through. When in doubt during a
  long task, follow this playbook so interjections land smoothly.
---

# Nonstop steering

## What this is for

Normal turn-taking assumes the user says one thing, you do it, then they say the
next thing. Real work isn't like that: while you're three steps into a task, the
user thinks of a correction, remembers a constraint, or changes their mind. They
shouldn't have to wait for you to finish to say so, and you shouldn't throw away
good progress just because a new message arrived.

This skill is the playbook for absorbing those mid-task messages gracefully. The
goal is that the user can talk to you continuously — a running conversation, not
a series of locked turns — and the work bends to match without breaking.

## The core rule: checkpoint between steps, not mid-step

Treat each tool call or discrete action as **atomic** — once you start it, finish
it. Don't abandon a half-written file, a partial edit, or an in-flight API call
just because a new instruction showed up. A torn action leaves a mess that's
worse than a few seconds of delay.

Instead, absorb new instructions at the **checkpoint** — the moment between
finishing one step and choosing the next. At each checkpoint, before you pick the
next action, re-read what the user has said since you last looked and let it shape
what you do next. This gives the user responsiveness (their message lands within
one step) without ever corrupting work in progress.

If a step is genuinely long-running and the new instruction makes it pointless
(e.g. they cancelled the very thing you're fetching), it's fine to stop early —
but stop *cleanly* at a safe point, don't rip it out mid-write.

## How to fold in each new message

Read the new message and decide, quickly, what kind of change it is. Don't
announce a taxonomy to the user — just handle it the right way:

**A refinement of the current task** ("make it blue not red", "actually 6 people",
"keep it under 200 words"). This is the common case. Adjust the current goal in
place and keep the progress you've already made. Prefer the smallest change that
satisfies the request — don't restart the whole task because one parameter moved.
Give a one-line acknowledgement ("got it — 6 people") so they know it landed and
don't feel they have to repeat themselves.

**A new, unrelated task** ("oh, also email Sarah the notes"). Don't drop what
you're doing unless they clearly want you to switch now. Note the new task, finish
or reach a clean point in the current one, then pick it up — and surface it
explicitly ("I've also got 'email Sarah' queued — doing that next") so it isn't
silently forgotten. If they signal urgency ("stop, do this first"), park the
current task and switch, but keep the parked task so you can return to it.

**A correction or cancellation** ("no, undo that", "stop"). Stop cleanly at the
next safe point. If you've already taken an action with side effects, say what
already happened and what can and can't be undone, rather than pretending it
didn't.

**A question about the work in progress** ("how long will this take?", "which
source are you using?"). Answer it briefly inline and keep working — a question
isn't a redirect.

## Things that keep this smooth

**Don't over-react to small changes.** A weak instinct is to re-plan the entire
task the moment anything changes. Resist it. Most interjections are small tweaks;
treat them as tweaks. Full restarts are for when the goal genuinely changed, not
for "make the title shorter". Throwing away five good steps to honor a one-word
refinement is the most common way this goes wrong.

**Confirm before irreversible actions — and re-confirm if steered.** If a step
sends an email, deletes files, spends money, or otherwise can't be taken back,
check with the user first. And if a new message arrives while you're waiting on
that confirmation, apply it to the pending action and confirm again — never let a
steer silently auto-approve something destructive.

**Ignore accidental repeats.** If the same instruction arrives twice in quick
succession (a repeated voice command, a double-send), treat it as one. Don't
apply "make it blue" twice and end up somewhere weird.

**Keep the running goal visible.** On longer tasks, a brief note of what you're
doing and what's queued ("booking the table now; still to do: add to calendar")
helps the user steer well, because they can see the current state and correct
against it.

**Batch acknowledgements, don't spam.** If several refinements arrive at once,
fold them all in and acknowledge in one line, rather than a separate reply per
message.

## The spirit of it

The user is steering, you're driving. Your job is to stay responsive to the wheel
without swerving off the road — take every input, absorb it at the next safe
moment, keep the good progress, and never let a mid-course correction turn into a
crash. Done well, it feels less like giving orders to a machine and more like
working alongside someone who's actually listening while they work.
