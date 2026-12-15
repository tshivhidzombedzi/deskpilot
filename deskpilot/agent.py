"""The supervised agent loop: model turn -> run its actions -> send results back,
checking for the person's instructions, approvals and takeovers on the way."""

from __future__ import annotations

import json
import time
from pathlib import Path

from .executor import Executor, UserTookOver

HALT_TEXT = "Not executed: an earlier computer action in this turn failed."
READ_ONLY = {"screenshot", "zoom", "cursor_position", "wait"}


class Agent:
    def __init__(self, brain, executor: Executor, console, *, max_steps: int = 60,
                 confirm_all: bool = False, interactive: bool = True,
                 log_path: str | Path | None = None) -> None:
        self.brain = brain
        self.executor = executor
        self.console = console
        self.max_steps = max_steps
        self.confirm_all = confirm_all
        self.interactive = interactive
        self.log_path = Path(log_path) if log_path else None
        self.messages: list = []

    # -- audit log ---------------------------------------------------------
    def _log(self, **event) -> None:
        if not self.log_path:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a") as f:
            f.write(json.dumps({"t": round(time.time(), 2), **event}) + "\n")

    # -- one tool call -----------------------------------------------------
    def _result(self, block: dict, content, is_error: bool = False) -> dict:
        res = {"type": "tool_result", "tool_use_id": block["id"], "content": content}
        if block.get("toolset_name"):
            res["toolset_name"] = block["toolset_name"]  # required on every toolset result
        if is_error:
            res["is_error"] = True
        return res

    def _run_block(self, block: dict) -> tuple[dict, bool, str | None]:
        """Returns (tool_result, failed, note_from_person)."""
        name, inp = block["name"], block.get("input") or {}

        if name == "request_approval":
            summary = inp.get("summary", "(no summary given)")
            ok, note = self.console.approve(summary)
            self._log(event="approval", summary=summary, approved=ok, note=note)
            return self._result(block, "Approved. Go ahead." if ok else f"NOT approved. {note}"), False, None

        if block.get("toolset_name") != "computer":
            return self._result(block, f"Unknown tool {name!r}.", is_error=True), True, None

        if self.confirm_all and name not in READ_ONLY:
            ok, note = self.console.approve(f"{name} {json.dumps(inp)}")
            if not ok:
                self._log(event="declined", action=name, input=inp)
                return self._result(block, f"The person declined this step. {note}", is_error=True), True, None

        try:
            content = self.executor.run(name, inp)
        except UserTookOver as e:
            self._log(event="takeover", action=name)
            answer = self.console.ask(
                "\n✋ You moved the mouse, so I've paused. Press Enter to hand control back, "
                "type a new instruction, or 'stop'.")
            self.executor.resync()
            return self._result(block, str(e), is_error=True), True, answer or None
        except Exception as e:  # report the failure to the model rather than crash the run
            if type(e).__name__ == "FailSafeException":  # the person's emergency stop
                raise
            self._log(event="error", action=name, input=inp, error=str(e))
            return self._result(block, f"Action failed: {e}", is_error=True), True, None

        self._log(event="action", action=name, input=inp)
        return self._result(block, content), False, None

    # -- the loop ----------------------------------------------------------
    def run(self, task: str) -> str:
        """Run until the model finishes, the person stops it, or max_steps. Returns why it ended."""
        self.messages = [{"role": "user", "content": task}]
        self._log(event="task", task=task)

        for step in range(1, self.max_steps + 1):
            if self.console.stop_requested:
                return "stopped"

            turn = self.brain.next_turn(self.messages)
            self.messages.append({"role": "assistant", "content": turn.raw_content})

            for b in turn.blocks:
                if b["type"] == "text" and b.get("text", "").strip():
                    self.console.say(f"\n🤖 {b['text'].strip()}")

            if turn.stop_reason == "refusal":
                cat = (turn.stop_details or {}).get("category")
                self.console.say(f"\nThe model declined to continue (category: {cat}).")
                return "refused"
            if turn.stop_reason == "max_tokens":
                self.console.say("\nThe model's reply was cut off; stopping here to stay safe.")
                return "truncated"

            calls = [b for b in turn.blocks if b["type"] == "tool_use"]

            if not calls:
                if turn.stop_reason == "pause_turn":
                    continue
                if not self.interactive:
                    return "done"
                nxt = self.console.ask("\n✔ Done. Type the next instruction, or 'stop' to finish:")
                if not nxt:
                    return "done"
                self.messages.append({"role": "user", "content": nxt})
                self._log(event="instruction", text=nxt)
                continue

            results, notes, failed = [], [], False
            for block in calls:
                if self.console.stop_requested:
                    failed = True
                if failed:
                    results.append(self._result(block, HALT_TEXT, is_error=True))
                    continue
                self.console.say(f"   · step {step}: {_describe(block)}")
                res, failed, note = self._run_block(block)
                results.append(res)
                if note:
                    notes.append(note)

            # Anything the person typed while we worked rides along with the results.
            notes += self.console.drain()
            content = results + [
                {"type": "text", "text": f"Instruction from the person: {n}"} for n in notes
            ]
            for n in notes:
                self._log(event="instruction", text=n)
            self.messages.append({"role": "user", "content": content})

        self.console.say(f"\nReached the limit of {self.max_steps} steps.")
        return "max_steps"


def _describe(block: dict) -> str:
    inp = block.get("input") or {}
    shown = {k: (v if len(str(v)) < 60 else str(v)[:57] + "...") for k, v in inp.items()}
    return f"{block['name']} {shown if shown else ''}".strip()
