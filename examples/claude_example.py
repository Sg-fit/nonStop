"""Real Claude wiring — the same loop, driven by Anthropic's Messages API.

This is the *entire* difference between the offline demo and a commercial model:
swap CallbackAdapter for ClaudeAdapter. The core loop, queue, checkpointing,
steering, confirmation gate, and role gating are all unchanged.

Run:
    pip install anthropic
    export ANTHROPIC_API_KEY=sk-...
    python examples/claude_example.py

While it works, type a line + Enter at any time to steer it; type nothing to let
it run. (This is a minimal stdin feeder — a real app pushes from its UI thread.)
"""

import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from steer import Steer, SteerQueue, SteerableRunner
from steer.adapters import ClaudeAdapter


# ---- your tools: plain callables ------------------------------------------- #
def web_search(query: str) -> str:
    return f"(pretend results for: {query})"

def write_file(path: str, content: str) -> str:
    return f"wrote {len(content)} chars to {path}"

TOOLS = {"web_search": web_search, "write_file": write_file}

TOOL_SCHEMAS = [
    {"name": "web_search", "description": "Search the web.",
     "input_schema": {"type": "object",
                      "properties": {"query": {"type": "string"}},
                      "required": ["query"]}},
    {"name": "write_file", "description": "Write a file.",
     "input_schema": {"type": "object",
                      "properties": {"path": {"type": "string"},
                                     "content": {"type": "string"}},
                      "required": ["path", "content"]}},
]


def confirm(name: str, args: dict) -> bool:
    # gate side-effecting tools; steering a pending action re-prompts here
    if name == "write_file":
        ans = input(f"  ↳ allow write_file({args.get('path')})? [y/N] ")
        return ans.strip().lower() == "y"
    return True


def stdin_feeder(queue: SteerQueue):
    for line in sys.stdin:            # each Enter = one steer
        line = line.strip()
        if line:
            queue.push(Steer(line))


def main():
    try:
        import anthropic
    except ImportError:
        sys.exit("pip install anthropic first")

    client = anthropic.Anthropic()   # reads ANTHROPIC_API_KEY
    adapter = ClaudeAdapter(
        client=client,
        model="claude-sonnet-5",            # any current model id (see docs)
        system="You are a helpful research agent. Use tools. Adapt to new "
               "instructions from the user as they arrive.",
        tools=TOOLS,
        tool_schemas=TOOL_SCHEMAS,
        confirm=confirm,
    )
    adapter.transcript.append({
        "role": "user",
        "content": "Research the best noise-cancelling headphones and save a "
                   "short summary to notes.txt.",
    })

    queue = SteerQueue()
    threading.Thread(target=stdin_feeder, args=(queue,), daemon=True).start()

    print(">> running. Type a line + Enter anytime to steer.\n")
    SteerableRunner(adapter, queue).run()


if __name__ == "__main__":
    main()
