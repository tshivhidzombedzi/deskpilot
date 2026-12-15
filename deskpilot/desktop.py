"""The desktop the agent controls.

`Desktop` is the small interface the rest of the code depends on.
`PyAutoGuiDesktop` drives the real mouse and keyboard; `FakeDesktop` records
what it was asked to do, for dry runs and tests.

All coordinates here are *logical screen points* (what the OS mouse API uses).
"""

from __future__ import annotations

import time
from typing import Protocol

from PIL import Image

# Key names the model may send (xdotool style) -> pyautogui names.
KEY_ALIASES = {
    "return": "enter",
    "kp_enter": "enter",
    "escape": "esc",
    "super": "win",
    "super_l": "win",
    "meta": "win",
    "cmd": "command",
    "control": "ctrl",
    "control_l": "ctrl",
    "shift_l": "shift",
    "alt_l": "alt",
    "option": "option",
    "page_up": "pageup",
    "page_down": "pagedown",
    "prior": "pageup",
    "next": "pagedown",
    "backspace": "backspace",
    "delete": "delete",
    "space": "space",
    "tab": "tab",
}


def parse_combo(combo: str) -> list[str]:
    """'ctrl+shift+s' -> ['ctrl', 'shift', 's'], normalising key names."""
    keys = []
    combo = combo.replace(" ", "")
    plus = combo == "+" or combo.endswith("++")  # a literal '+' key, as in 'ctrl++'
    parts = [p for p in combo.split("+") if p] + (["+"] if plus else [])
    for part in parts:
        low = part.lower()
        keys.append(KEY_ALIASES.get(low, low))
    if not keys:
        raise ValueError("empty key combination")
    return keys


class Desktop(Protocol):
    def size(self) -> tuple[int, int]: ...
    def screenshot(self) -> Image.Image: ...
    def position(self) -> tuple[int, int]: ...
    def move(self, x: int, y: int) -> None: ...
    def click(self, x: int, y: int, button: str = "left", count: int = 1) -> None: ...
    def mouse_down(self) -> None: ...
    def mouse_up(self) -> None: ...
    def drag(self, x0: int, y0: int, x1: int, y1: int) -> None: ...
    def scroll(self, x: int, y: int, direction: str, amount: int) -> None: ...
    def type_text(self, text: str) -> None: ...
    def key(self, combo: str, repeat: int = 1) -> None: ...
    def hold_key(self, combo: str, duration: float) -> None: ...
    def keys_down(self, keys: list[str]) -> None: ...
    def keys_up(self, keys: list[str]) -> None: ...


class PyAutoGuiDesktop:
    """Controls the real desktop. Needs the `desktop` extra and OS permissions
    (macOS: Screen Recording + Accessibility for your terminal)."""

    def __init__(self, move_duration: float = 0.15) -> None:
        import pyautogui  # imported lazily: it needs a display

        self._gui = pyautogui
        # Slamming the mouse into a screen corner aborts the run.
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.05
        self.move_duration = move_duration

    def size(self):
        w, h = self._gui.size()
        return int(w), int(h)

    def screenshot(self):
        try:
            import mss

            with mss.mss() as sct:
                shot = sct.grab(sct.monitors[1])
                return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        except ImportError:
            return self._gui.screenshot().convert("RGB")

    def position(self):
        x, y = self._gui.position()
        return int(x), int(y)

    def move(self, x, y):
        self._gui.moveTo(x, y, duration=self.move_duration)

    def click(self, x, y, button="left", count=1):
        self._gui.moveTo(x, y, duration=self.move_duration)
        self._gui.click(x=x, y=y, button=button, clicks=count, interval=0.08)

    def mouse_down(self):
        self._gui.mouseDown()

    def mouse_up(self):
        self._gui.mouseUp()

    def drag(self, x0, y0, x1, y1):
        self._gui.moveTo(x0, y0, duration=self.move_duration)
        self._gui.dragTo(x1, y1, duration=max(0.3, self.move_duration * 2), button="left")

    def scroll(self, x, y, direction, amount):
        self._gui.moveTo(x, y, duration=self.move_duration)
        if direction in ("up", "down"):
            self._gui.scroll(amount if direction == "up" else -amount)
        else:
            self._gui.hscroll(amount if direction == "right" else -amount)

    def type_text(self, text):
        self._gui.write(text, interval=0.01)

    def key(self, combo, repeat=1):
        keys = parse_combo(combo)
        for _ in range(repeat):
            self._gui.hotkey(*keys)

    def hold_key(self, combo, duration):
        keys = parse_combo(combo)
        self.keys_down(keys)
        try:
            time.sleep(duration)
        finally:
            self.keys_up(keys)

    def keys_down(self, keys):
        for k in keys:
            self._gui.keyDown(k)

    def keys_up(self, keys):
        for k in reversed(keys):
            self._gui.keyUp(k)


class FakeDesktop:
    """Records actions instead of performing them (dry runs and tests)."""

    def __init__(self, width: int = 1920, height: int = 1080, pixel_ratio: int = 1) -> None:
        self._size = (width, height)
        self.pixel_ratio = pixel_ratio
        self.pos = (0, 0)
        self.log: list[tuple] = []

    def size(self):
        return self._size

    def screenshot(self):
        w, h = self._size
        return Image.new("RGB", (w * self.pixel_ratio, h * self.pixel_ratio), (32, 34, 40))

    def position(self):
        return self.pos

    def move(self, x, y):
        self.pos = (x, y)
        self.log.append(("move", x, y))

    def click(self, x, y, button="left", count=1):
        self.pos = (x, y)
        self.log.append(("click", x, y, button, count))

    def mouse_down(self):
        self.log.append(("mouse_down",))

    def mouse_up(self):
        self.log.append(("mouse_up",))

    def drag(self, x0, y0, x1, y1):
        self.pos = (x1, y1)
        self.log.append(("drag", x0, y0, x1, y1))

    def scroll(self, x, y, direction, amount):
        self.pos = (x, y)
        self.log.append(("scroll", x, y, direction, amount))

    def type_text(self, text):
        self.log.append(("type", text))

    def key(self, combo, repeat=1):
        self.log.append(("key", "+".join(parse_combo(combo)), repeat))

    def hold_key(self, combo, duration):
        self.log.append(("hold_key", "+".join(parse_combo(combo)), duration))

    def keys_down(self, keys):
        self.log.append(("keys_down", tuple(keys)))

    def keys_up(self, keys):
        self.log.append(("keys_up", tuple(keys)))
