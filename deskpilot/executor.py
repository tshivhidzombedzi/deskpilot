"""Turns the model's computer-toolset calls into desktop actions.

The model works in the pixel space of the screenshots we send it. Screenshots
are downscaled to fit the API's image limits, so every coordinate is scaled
back to logical screen points before it reaches the desktop.
"""

from __future__ import annotations

import base64
import io
import math
import time

from PIL import Image

from .desktop import Desktop, parse_combo

# API image limits for current models: long edge and visual tokens
# (ceil(w/28) * ceil(h/28)). The toolset does not downscale for us.
MAX_LONG_EDGE = 2576
MAX_VISUAL_TOKENS = 4784
TAKEOVER_TOLERANCE = 12  # points the mouse may drift before we call it a takeover

MOUSE_MEMBERS = {
    "left_click", "right_click", "middle_click", "double_click", "triple_click",
    "left_click_drag", "mouse_move", "left_mouse_down", "left_mouse_up", "scroll",
}
CLICKS = {
    "left_click": ("left", 1),
    "right_click": ("right", 1),
    "middle_click": ("middle", 1),
    "double_click": ("left", 2),
    "triple_click": ("left", 3),
}


class UserTookOver(Exception):
    """The person moved the mouse, so the agent must yield control."""


def visual_tokens(w: int, h: int) -> int:
    return math.ceil(w / 28) * math.ceil(h / 28)


def fit_size(w: int, h: int, long_edge: int = 1568) -> tuple[int, int]:
    """Largest size with the same aspect ratio that fits the image limits."""
    long_edge = min(long_edge, MAX_LONG_EDGE)
    scale = min(1.0, long_edge / max(w, h))
    while True:
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        if visual_tokens(nw, nh) <= MAX_VISUAL_TOKENS:
            return nw, nh
        scale *= 0.97


def encode_png(img: Image.Image) -> dict:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    data = base64.standard_b64encode(buf.getvalue()).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}


class Executor:
    def __init__(self, desktop: Desktop, long_edge: int = 1568, settle: float = 0.4) -> None:
        self.desktop = desktop
        self.long_edge = long_edge
        self.settle = settle  # seconds to let the UI react after an action
        sw, sh = desktop.size()
        self.sent_size = fit_size(sw, sh, long_edge)
        self._expected_pos: tuple[int, int] | None = None

    # -- coordinates -------------------------------------------------------
    def to_screen(self, coord) -> tuple[int, int]:
        if not (isinstance(coord, (list, tuple)) and len(coord) == 2):
            raise ValueError(f"coordinate must be [x, y], got {coord!r}")
        x, y = float(coord[0]), float(coord[1])
        iw, ih = self.sent_size
        if not (0 <= x <= iw and 0 <= y <= ih):
            raise ValueError(f"coordinate {coord} is outside the {iw}x{ih} screenshot")
        sw, sh = self.desktop.size()
        return min(sw - 1, round(x * sw / iw)), min(sh - 1, round(y * sh / ih))

    def _point(self, inp: dict, key: str = "coordinate") -> tuple[int, int]:
        if inp.get(key) is None:
            return self.desktop.position()
        return self.to_screen(inp[key])

    # -- takeover detection ------------------------------------------------
    def check_takeover(self) -> None:
        if self._expected_pos is None:
            return
        x, y = self.desktop.position()
        ex, ey = self._expected_pos
        if abs(x - ex) > TAKEOVER_TOLERANCE or abs(y - ey) > TAKEOVER_TOLERANCE:
            self._expected_pos = None
            raise UserTookOver("The person moved the mouse and took back control.")

    def resync(self) -> None:
        """Accept wherever the mouse is now (after the person hands control back)."""
        self._expected_pos = None

    # -- screenshots -------------------------------------------------------
    def screenshot(self) -> list[dict]:
        shot = self.desktop.screenshot()
        sw, sh = self.desktop.size()
        self.sent_size = fit_size(sw, sh, self.long_edge)
        return [encode_png(shot.resize(self.sent_size, Image.LANCZOS))]

    def zoom(self, region) -> list[dict]:
        if not (isinstance(region, (list, tuple)) and len(region) == 4):
            raise ValueError("region must be [x0, y0, x1, y1]")
        x0, y0, x1, y1 = (float(v) for v in region)
        if x1 <= x0 or y1 <= y0:
            raise ValueError("region must have positive width and height")
        shot = self.desktop.screenshot()
        iw, ih = self.sent_size
        fx, fy = shot.width / iw, shot.height / ih
        crop = shot.crop((int(x0 * fx), int(y0 * fy), int(x1 * fx), int(y1 * fy)))
        return [encode_png(crop.resize(fit_size(crop.width, crop.height, self.long_edge), Image.LANCZOS))]

    # -- dispatch ----------------------------------------------------------
    def run(self, name: str, inp: dict) -> list[dict]:
        """Run one member call. Returns tool_result content blocks; raises on failure."""
        d = self.desktop
        if name == "screenshot":
            return self.screenshot()
        if name == "zoom":
            return self.zoom(inp.get("region"))
        if name == "cursor_position":
            x, y = d.position()
            sw, sh = d.size()
            iw, ih = self.sent_size
            return _text(f"x={round(x * iw / sw)}, y={round(y * ih / sh)}")
        if name == "wait":
            time.sleep(_duration(inp))
            return _text("OK")

        if name in MOUSE_MEMBERS:
            self.check_takeover()

        mods = parse_combo(inp["text"]) if name in MOUSE_MEMBERS and inp.get("text") else []
        if mods:
            d.keys_down(mods)
        try:
            if name in CLICKS:
                button, count = CLICKS[name]
                x, y = self._point(inp)
                d.click(x, y, button=button, count=count)
            elif name == "left_click_drag":
                x0, y0 = self.to_screen(inp.get("start_coordinate"))
                x1, y1 = self.to_screen(inp.get("coordinate"))
                d.drag(x0, y0, x1, y1)
            elif name == "mouse_move":
                d.move(*self.to_screen(inp.get("coordinate")))
            elif name == "left_mouse_down":
                d.mouse_down()
            elif name == "left_mouse_up":
                d.mouse_up()
            elif name == "scroll":
                direction = inp.get("scroll_direction")
                if direction not in ("up", "down", "left", "right"):
                    raise ValueError(f"bad scroll_direction {direction!r}")
                x, y = self._point(inp)
                d.scroll(x, y, direction, int(inp.get("scroll_amount", 3)))
            elif name == "type":
                d.type_text(_required_text(inp))
            elif name == "key":
                repeat = int(inp.get("repeat", 1))
                if not 1 <= repeat <= 100:
                    raise ValueError("repeat must be 1-100")
                d.key(_required_text(inp), repeat)
            elif name == "hold_key":
                d.hold_key(_required_text(inp), _duration(inp))
            else:
                raise ValueError(f"unknown computer action {name!r}")
        finally:
            if mods:
                d.keys_up(mods)

        if name in MOUSE_MEMBERS:
            self._expected_pos = d.position()
        if self.settle:
            time.sleep(self.settle)
        return _text("OK")


def _text(s: str) -> list[dict]:
    return [{"type": "text", "text": s}]


def _required_text(inp: dict) -> str:
    text = inp.get("text")
    if not isinstance(text, str) or text == "":
        raise ValueError("this action needs a non-empty 'text'")
    return text


def _duration(inp: dict) -> float:
    dur = float(inp.get("duration", 1))
    if not 0 <= dur <= 300:
        raise ValueError("duration must be 0-300 seconds")
    return dur
