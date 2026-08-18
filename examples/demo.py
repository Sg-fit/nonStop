"""Offline demo — no API key. Drives the loop with a scripted fake model via
CallbackAdapter, while a background thread pushes steer messages nonstop.

    python demo.py

Watch the agent absorb each steer at the next checkpoint (tool boundary) instead
of waiting for the whole task to finish.
"""

import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from steer import Steer, SteerQueue, SteerableRunner
from steer.adapters import CallbackAdapter


# ----- a fake "model": plans a trip in a few tool calls, adapts to steers ---- #
def fake_model(system, transcript):
    """Return vendor-neutral {"text","tool_calls"}.

    It counts how many tools it has already run and reads the latest user steers
    straight from the transcript to show adaptation — exactly what a real model
    would do on its own.
    """
    tools_run = sum(1 for t in transcript if t["role"] == "tool")
    # gather every user instruction so far (initial + steers)
    asks = [t["content"] for t in transcript if t["role"] == "user"]
    latest = asks[-1] if asks else ""

    if "cancel" in latest.lower() or "stop" in latest.lower():
        return {"text": "okay, stopping.", "tool_calls": []}

    plan = ["search_restaurants", "check_availability", "book_table"]
    if tools_run < len(plan):
        note = f" (noting: {latest})" if latest and tools_run > 0 else ""
        return {"text": f"step {tools_run+1}{note}", "tool_calls": [
            {"id": f"c{tools_run}", "name": plan[tools_run],
             "args": {"context": " | ".join(asks)}}]}
    return {"text": f"all done. constraints I honored: {asks[1:]}",
            "tool_calls": []}


TOOLS = {
    "search_restaurants": lambda **k: "found 3 spots",
    "check_availability": lambda **k: "friday 7pm open",
    "book_table":        lambda **k: "booked, confirmation #A17",
}


def feed(queue: SteerQueue):
    script = [
        (0.3, Steer("make it downtown")),
        (0.6, Steer("actually italian")),
        (0.6, Steer("actually italian")),        # duplicate -> deduped
        (1.0, Steer("party of 6 not 4")),
    ]
    start = time.time()
    for delay, s in script:
        wait = delay - (time.time() - start)
        if wait > 0:
            time.sleep(wait)
        ok = queue.push(s)
        print(f"    << {'pushed ' if ok else 'deduped'}: {s.text}")


def main():
    queue = SteerQueue()
    adapter = CallbackAdapter(fake_model, system="You book restaurants.",
                              tools=TOOLS)
    # seed the initial request
    adapter.transcript.append(
        {"role": "user", "content": "book a table for 4 friday"})

    runner = SteerableRunner(adapter, queue)

    t = threading.Thread(target=feed, args=(queue,), daemon=True)
    t.start()
    print(">> goal: book a table for 4 friday\n")
    # slow the model a touch so steers interleave visibly
    orig = adapter._complete
    adapter._complete = lambda: (time.sleep(0.4) or orig())
    runner.run()
    t.join(timeout=1)


if __name__ == "__main__":
    main()
