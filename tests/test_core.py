"""Deterministic tests — no threads, no sleeps, no API keys."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from steer import Steer, SteerQueue, SteerableRunner
from steer.adapters import CallbackAdapter


def collect_runner(model_fn, tools=None, initial="do the thing", queue=None):
    q = queue or SteerQueue()
    adapter = CallbackAdapter(model_fn, tools=tools or {})
    adapter.transcript.append({"role": "user", "content": initial})
    events = []
    runner = SteerableRunner(adapter, q, on_event=events.append)
    return runner, adapter, q, events


def test_dedup_window():
    q = SteerQueue(dedup_window=5)
    assert q.push(Steer("blue")) is True
    assert q.push(Steer("blue")) is False
    assert q.push(Steer("red")) is True
    assert len(q) == 2


def test_finishes_when_model_gives_final():
    model = lambda sys, tr: {"text": "final", "tool_calls": []}
    runner, adapter, q, events = collect_runner(model)
    runner.run()
    assert adapter.is_done()
    assert "final" in events


def test_runs_one_tool_per_step_then_finishes():
    calls = {"n": 0}
    def model(sys, tr):
        if calls["n"] < 2:
            calls["n"] += 1
            return {"text": "", "tool_calls":
                    [{"id": f"c{calls['n']}", "name": "work", "args": {}}]}
        return {"text": "done", "tool_calls": []}
    runner, adapter, q, events = collect_runner(model, tools={"work": lambda **k: "ok"})
    runner.run()
    # two tool turns recorded in transcript
    assert sum(1 for t in adapter.transcript if t["role"] == "tool") == 2
    assert adapter.is_done()


def test_steer_is_injected_before_next_step():
    seen = {}
    def model(sys, tr):
        users = [t["content"] for t in tr if t["role"] == "user"]
        seen["users"] = users
        # one tool, then finish
        if not any(t["role"] == "tool" for t in tr):
            return {"text": "", "tool_calls": [{"id": "c", "name": "w", "args": {}}]}
        return {"text": "done", "tool_calls": []}
    q = SteerQueue()
    q.push(Steer("make it blue"))
    runner, adapter, q2, events = collect_runner(model, tools={"w": lambda **k: "ok"}, queue=q)
    runner.run()
    assert "make it blue" in seen["users"]   # steer reached the model context


def test_can_steer_gate_blocks_guest():
    def model(sys, tr):
        users = [t["content"] for t in tr if t["role"] == "user"]
        assert "hijack" not in users
        return {"text": "done", "tool_calls": []}
    q = SteerQueue()
    q.push(Steer("hijack", person="guest"))
    adapter = CallbackAdapter(model)
    adapter.transcript.append({"role": "user", "content": "start"})
    runner = SteerableRunner(adapter, q, on_event=lambda e: None,
                             can_steer=lambda s: s.person != "guest")
    runner.run()
    assert adapter.is_done()


def test_confirm_gate_declines_side_effecting_tool():
    def model(sys, tr):
        if not any(t["role"] == "tool" for t in tr):
            return {"text": "", "tool_calls": [{"id": "c", "name": "delete", "args": {}}]}
        return {"text": "done", "tool_calls": []}
    ran = {"deleted": False}
    def do_delete(**k):
        ran["deleted"] = True
        return "gone"
    adapter = CallbackAdapter(model, tools={"delete": do_delete},
                              confirm=lambda name, args: False)  # always decline
    adapter.transcript.append({"role": "user", "content": "clean up"})
    runner = SteerableRunner(adapter, SteerQueue(), on_event=lambda e: None)
    runner.run()
    assert ran["deleted"] is False           # tool never executed
    assert adapter.is_done()


def test_max_steps_budget_stops_runaway():
    model = lambda sys, tr: {"text": "", "tool_calls":
                             [{"id": "c", "name": "loop", "args": {}}]}  # never finishes
    adapter = CallbackAdapter(model, tools={"loop": lambda **k: "again"})
    adapter.transcript.append({"role": "user", "content": "go"})
    events = []
    runner = SteerableRunner(adapter, SteerQueue(), on_event=events.append, max_steps=5)
    runner.run()
    assert any("step budget" in e for e in events)


if __name__ == "__main__":
    import sys
    fns = [v for k, v in sorted(globals().items())
           if k.startswith("test_") and callable(v)]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL {fn.__name__}: {e}")
    print(f"\n{len(fns)-failed}/{len(fns)} passed")
    sys.exit(1 if failed else 0)
