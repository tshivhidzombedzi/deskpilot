"""How the person supervises a run from the terminal.

One background thread reads stdin, so the person can type a new instruction at
any moment while the agent works. Approvals read from the same queue.
"""

from __future__ import annotations

import queue
import sys
import threading

STOP_WORDS = {"stop", "/stop", "quit", "/quit"}


class Console:
    def __init__(self, stream=None, out=None) -> None:
        self._in = stream or sys.stdin
        self._out = out or sys.stdout
        self._lines: queue.Queue[str | None] = queue.Queue()
        self.stop_requested = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        for line in self._in:
            line = line.strip()
            if line.lower() in STOP_WORDS:
                self.stop_requested = True
            self._lines.put(line)
        self._lines.put(None)  # stdin closed

    def say(self, text: str) -> None:
        print(text, file=self._out, flush=True)

    def drain(self) -> list[str]:
        """Instructions typed since the last check (never blocks)."""
        out = []
        while True:
            try:
                line = self._lines.get_nowait()
            except queue.Empty:
                return out
            if line and line.lower() not in STOP_WORDS:
                out.append(line)

    def ask(self, prompt: str) -> str | None:
        """Block for one line. None means stop (stop word or stdin closed)."""
        self.say(prompt)
        line = self._lines.get()
        if line is None or line.lower() in STOP_WORDS:
            self.stop_requested = True
            return None
        return line

    def approve(self, summary: str) -> tuple[bool, str]:
        """Ask before a sensitive action. Returns (approved, person's note)."""
        answer = self.ask(f"\n⚠  APPROVAL NEEDED: {summary}\n   y = go ahead, n = don't, or type what to do instead:")
        if answer is None:
            return False, "The person stopped the session."
        if answer.lower() in ("y", "yes", "ok"):
            return True, ""
        if answer.lower() in ("n", "no"):
            return False, "The person declined. Do not do this; ask what they want instead."
        return False, f"The person declined and said: {answer}"
