import io

import pytest

from deskpilot.agent import HALT_TEXT, Agent
from deskpilot.brain import Turn
from deskpilot.console import Console
from deskpilot.desktop import FakeDesktop, parse_combo
from deskpilot.executor import (MAX_VISUAL_TOKENS, Executor, UserTookOver,
                                fit_size, visual_tokens)


# ---- helpers ---------------------------------------------------------------
def call(i, name, inp=None, toolset="computer"):
    b = {"type": "tool_use", "id": f"t{i}", "name": name, "input": inp or {}}
    if toolset:
        b["toolset_name"] = toolset
    return b


class ScriptBrain:
    """Replays prepared turns and remembers what it was sent."""

    def __init__(self, *turns):
        self.turns = list(turns)
        self.seen = []

    def next_turn(self, messages):
        self.seen.append([m for m in messages])
        blocks, stop = self.turns.pop(0)
        return Turn(raw_content=blocks, blocks=blocks, stop_reason=stop)


class FakeConsole:
    def __init__(self, answers=(), typed=()):
        self.answers, self.typed = list(answers), list(typed)
        self.stop_requested = False
        self.said, self.asked = [], []

    def say(self, t): self.said.append(t)
    def drain(self):
        out, self.typed = self.typed, []
        return out
    def ask(self, prompt):
        self.asked.append(prompt)
        a = self.answers.pop(0) if self.answers else None
        if a is None:
            self.stop_requested = True
        return a
    def approve(self, summary):
        return Console.approve(self, summary)


def make(brain, console, desktop=None, **kw):
    desktop = desktop or FakeDesktop()
    return Agent(brain, Executor(desktop, settle=0), console, interactive=False, **kw), desktop


# ---- scaling ---------------------------------------------------------------
@pytest.mark.parametrize("size", [(1920, 1080), (3840, 2160), (1512, 982), (1080, 1920), (800, 600)])
def test_fit_size_respects_limits(size):
    for edge in (1568, 2576, 9999):
        w, h = fit_size(*size, long_edge=edge)
        assert max(w, h) <= 2576 and visual_tokens(w, h) <= MAX_VISUAL_TOKENS
        assert abs(w / h - size[0] / size[1]) < 0.01
    assert fit_size(800, 600) == (800, 600)  # never upscales


def test_coordinates_scale_back_to_screen_points():
    d = FakeDesktop(3840, 2160)
    ex = Executor(d, settle=0)
    iw, ih = ex.sent_size
    assert iw == 1568
    ex.run("left_click", {"coordinate": [iw / 2, ih / 2]})
    assert d.log[-1] == ("click", 1920, 1080, "left", 1)
    with pytest.raises(ValueError):
        ex.run("left_click", {"coordinate": [iw + 50, 10]})


def test_retina_screenshot_matches_logical_coordinates():
    d = FakeDesktop(1512, 982, pixel_ratio=2)  # screenshot is 3024x1964
    ex = Executor(d, settle=0)
    ex.run("screenshot", {})
    assert ex.sent_size == (1512, 982)
    ex.run("left_click", {"coordinate": [100, 200]})
    assert d.log[-1][:3] == ("click", 100, 200)


def test_screenshot_and_zoom_return_png_images():
    ex = Executor(FakeDesktop(), settle=0)
    for content in (ex.run("screenshot", {}), ex.run("zoom", {"region": [0, 0, 400, 300]})):
        assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/png"
    with pytest.raises(ValueError):
        ex.run("zoom", {"region": [10, 10, 5, 5]})


# ---- actions ---------------------------------------------------------------
def test_action_dispatch():
    d = FakeDesktop(1568, 882)
    ex = Executor(d, settle=0)
    ex.run("double_click", {"coordinate": [10, 20]})
    ex.run("left_click", {"coordinate": [5, 5], "text": "ctrl+shift"})
    ex.run("left_click_drag", {"start_coordinate": [1, 2], "coordinate": [30, 40]})
    ex.run("scroll", {"coordinate": [50, 60], "scroll_direction": "down", "scroll_amount": 5})
    ex.run("type", {"text": "hello"})
    ex.run("key", {"text": "ctrl+Return", "repeat": 2})
    assert d.log == [
        ("click", 10, 20, "left", 2),
        ("keys_down", ("ctrl", "shift")), ("click", 5, 5, "left", 1), ("keys_up", ("ctrl", "shift")),
        ("drag", 1, 2, 30, 40),
        ("scroll", 50, 60, "down", 5),
        ("type", "hello"),
        ("key", "ctrl+enter", 2),
    ]
    with pytest.raises(ValueError):
        ex.run("teleport", {})
    with pytest.raises(ValueError):
        ex.run("key", {"text": "a", "repeat": 500})


def test_parse_combo():
    assert parse_combo("super+Escape") == ["win", "esc"]
    assert parse_combo("ctrl++") == ["ctrl", "+"]


def test_takeover_detected_when_person_moves_mouse():
    d = FakeDesktop()
    ex = Executor(d, settle=0)
    ex.run("left_click", {"coordinate": [100, 100]})
    d.pos = (900, 700)  # the person grabbed the mouse
    with pytest.raises(UserTookOver):
        ex.run("left_click", {"coordinate": [200, 200]})
    ex.run("type", {"text": "x"})  # typing alone doesn't trip it; next mouse action is fine after resync
    ex.resync()
    ex.run("left_click", {"coordinate": [200, 200]})


# ---- agent loop ------------------------------------------------------------
def test_loop_runs_batch_and_echoes_toolset_name():
    brain = ScriptBrain(
        ([call(1, "screenshot"), call(2, "left_click", {"coordinate": [10, 10]})], "tool_use"),
        ([{"type": "text", "text": "All done."}], "end_turn"),
    )
    agent, d = make(brain, FakeConsole())
    assert agent.run("click it") == "done"
    results = agent.messages[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"]
    assert all(r["toolset_name"] == "computer" for r in results)
    assert results[0]["content"][0]["type"] == "image"
    assert ("click", 12, 12, "left", 1) in d.log  # 1568px screenshot -> 1920pt screen


def test_batch_halts_after_failure():
    brain = ScriptBrain(
        ([call(1, "left_click", {"coordinate": [99999, 1]}), call(2, "type", {"text": "never"})], "tool_use"),
        ([{"type": "text", "text": "stopping"}], "end_turn"),
    )
    agent, d = make(brain, FakeConsole())
    agent.run("x")
    r1, r2 = agent.messages[2]["content"]
    assert r1["is_error"] and "outside" in r1["content"]
    assert r2["is_error"] and r2["content"] == HALT_TEXT
    assert d.log == []


def test_mid_task_instruction_is_delivered_with_results():
    brain = ScriptBrain(
        ([call(1, "screenshot")], "tool_use"),
        ([{"type": "text", "text": "ok"}], "end_turn"),
    )
    agent, _ = make(brain, FakeConsole(typed=["use the blue button instead"]))
    agent.run("x")
    content = agent.messages[2]["content"]
    assert content[0]["type"] == "tool_result"  # results first, then the person's text
    assert content[-1] == {"type": "text", "text": "Instruction from the person: use the blue button instead"}


def test_approval_denied_and_granted():
    ask = call(1, "request_approval", {"summary": "Send the email to Sam"}, toolset=None)
    for answer, expect in (("n", "NOT approved"), ("y", "Approved"), ("send it tomorrow", "send it tomorrow")):
        brain = ScriptBrain(([ask], "tool_use"), ([{"type": "text", "text": "ok"}], "end_turn"))
        agent, _ = make(brain, FakeConsole(answers=[answer]))
        agent.run("x")
        res = agent.messages[2]["content"][0]
        assert expect in res["content"] and "toolset_name" not in res


def test_confirm_all_blocks_declined_step():
    brain = ScriptBrain(
        ([call(1, "screenshot"), call(2, "type", {"text": "rm -rf"})], "tool_use"),
        ([{"type": "text", "text": "ok"}], "end_turn"),
    )
    agent, d = make(brain, FakeConsole(answers=["n"]), confirm_all=True)
    agent.run("x")
    assert d.log == [] and agent.messages[2]["content"][1]["is_error"]


def test_takeover_pauses_and_passes_on_new_instruction():
    d = FakeDesktop()
    brain = ScriptBrain(
        ([call(1, "left_click", {"coordinate": [10, 10]})], "tool_use"),
        ([call(2, "left_click", {"coordinate": [20, 20]}), call(3, "type", {"text": "a"})], "tool_use"),
        ([{"type": "text", "text": "ok"}], "end_turn"),
    )
    console = FakeConsole(answers=["do the other tab"])
    agent, _ = make(brain, console, desktop=d)
    orig = brain.next_turn
    def moved(messages):
        if len(brain.turns) == 2:
            d.pos = (1500, 900)
        return orig(messages)
    brain.next_turn = moved
    agent.run("x")
    content = agent.messages[4]["content"]
    assert content[0]["is_error"] and content[1]["content"] == HALT_TEXT
    assert content[-1]["text"].endswith("do the other tab")
    assert ("type", "a") not in d.log


def test_stop_refusal_and_step_limit():
    c = FakeConsole(); c.stop_requested = True
    agent, _ = make(ScriptBrain(), c)
    assert agent.run("x") == "stopped"

    brain = ScriptBrain(([{"type": "text", "text": ""}], "refusal"))
    assert make(brain, FakeConsole())[0].run("x") == "refused"

    loop = ScriptBrain(*[([call(i, "screenshot")], "tool_use") for i in range(3)])
    assert make(loop, FakeConsole(), max_steps=3)[0].run("x") == "max_steps"


def test_console_reads_instructions_and_stop():
    c = Console(stream=io.StringIO("go left\nstop\n"), out=io.StringIO())
    c.start(); c._thread.join()
    assert c.stop_requested and c.drain() == ["go left"]
