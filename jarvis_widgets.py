"""Small Tk components shared by the Jarvis desktop windows."""

from __future__ import annotations

import math
import tkinter as tk
from pathlib import Path
from typing import Callable

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None


COLORS = {
    "background": "#0a0e17",
    "panel": "#101620",
    "card": "#141c29",
    "hover": "#1c2939",
    "border": "#263244",
    "line": "#202a39",
    "text": "#f3f7ff",
    "muted": "#a4b1c5",
    "subtle": "#8999b2",
    "accent": "#5ce5d0",
    "selected": "#163337",
    "warning": "#ffc182",
    "blue": "#83baff",
    "purple": "#b29bff",
}
C = COLORS
BG = C["background"]
ICON_FONT = "Segoe Fluent Icons" if (Path("C:/Windows/Fonts") / "SegoeIcons.ttf").exists() else "Segoe MDL2 Assets"
ICONS = {
    "assistant": "\ue8bd", "skills": "\ue80a", "device": "\ue7f4", "settings": "\ue713",
    "menu": "\ue700", "calendar": "\ue787", "speaker": "\ue767", "muted": "\ue74f",
    "cpu": "\ue950", "memory": "\ue964", "disk": "\ueda2", "battery": "\ue83f",
    "weather": "\ue706", "search": "\ue721", "calculate": "\ue8ef", "news": "\ue8a1",
    "clock": "\ue823", "smile": "\ue76e", "app": "\ue737", "book": "\ue82d",
    "mic": "\ue720", "send": "\ue74a", "new": "\ue710",
    "copy": "\ue8c8", "info": "\ue946", "photo": "\ue722", "check": "\ue73e",
    "globe": "\ue774", "motion": "\ue9d9",
}


def font(size: int, bold: bool = False) -> tuple[str, int]:
    return ("Segoe UI Semibold" if bold else "Segoe UI", -size)


def label(parent, text="", size=14, color=C["text"], bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=font(size, bold),
                    bd=0, padx=0, pady=0, **kw)


def glyph(parent, icon, size=18, color=C["muted"]):
    return tk.Label(parent, text=ICONS[icon], bg=parent["bg"], fg=color,
                    font=(ICON_FONT, -size), bd=0, padx=0, pady=0)


def rounded(canvas, x, y, right, bottom, radius, fill, border=""):
    """A closed quadratic path with straight edges and circular corners."""
    r = min(radius, (right - x) / 2, (bottom - y) / 2)
    canvas.create_polygon(
        x+r, y, right-r, y, right, y, right, y+r, right, bottom-r,
        right, bottom, right-r, bottom, x+r, bottom, x, bottom, x, bottom-r,
        x, y+r, x, y, smooth=True, splinesteps=16, fill=fill, outline=border,
    )


class Surface(tk.Canvas):
    def __init__(self, parent, height, fill=C["card"], border=C["border"], radius=14, **kw):
        super().__init__(parent, width=1, height=height, bg=parent["bg"], highlightthickness=0,
                         bd=0, **kw)
        self.fill, self.border, self.radius = fill, border, radius
        self.bind("<Configure>", self.draw)

    def draw(self, _event=None):
        self.delete("all")
        rounded(self, 1, 1, self.winfo_width()-2, self.winfo_height()-2,
                self.radius, self.fill, self.border)


class Action(Surface):
    """A focusable command with consistent pointer, keyboard and busy states."""

    def __init__(self, parent, text: str, command: Callable, *, icon="", width=42, height=42,
                 layout="center", fill=None, ink=C["muted"], border="", hover=C["hover"],
                 size=18, radius=11, detail="", hint="", **kw):
        super().__init__(parent, height, fill or parent["bg"], border, radius,
                         cursor="hand2", takefocus=1, **kw)
        self.configure(width=width)
        self.text, self.command, self.icon = text, command, icon
        self.layout, self.ink, self.hover = layout, ink, hover
        self.size, self.detail, self.hint = size, detail, hint
        self.active = self.over = self.pressed = self.disabled = False
        self._tip = self._tip_job = None
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Return>", self.invoke)
        self.bind("<space>", self.invoke)
        self.bind("<FocusIn>", self.draw)
        self.bind("<FocusOut>", self.draw)
        self.bind("<Unmap>", self._leave)
        self.bind("<Destroy>", self._hide_hint)

    def configure(self, cnf=None, **kw):
        options = dict(cnf or {}, **kw)
        for key in ("text", "icon", "ink", "fill", "active", "hint", "detail", "border"):
            if key in options:
                setattr(self, key, options.pop(key))
        if "state" in options:
            self.disabled = options.pop("state") == "disabled"
            options.update(cursor="" if self.disabled else "hand2", takefocus=int(not self.disabled))
        if options:
            super().configure(**options)
        if hasattr(self, "disabled"):
            self.draw()

    def _enter(self, _event):
        self.over = True
        self.draw()
        if self.hint or self.layout == "icon":
            self._tip_job = self.after(500, self._show_hint)

    def _show_hint(self):
        self._tip_job = None
        if not self.over or self.disabled:
            return
        self._tip = tip = tk.Toplevel(self)
        tip.overrideredirect(True)
        tip.configure(bg=C["border"])
        tk.Label(tip, text=self.hint or self.text.capitalize(), bg=C["hover"], fg=C["text"],
                 padx=10, pady=5, font=font(13), wraplength=330, justify="left").pack(padx=1, pady=1)
        tip.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - tip.winfo_reqwidth()) // 2
        x = max(0, min(x, self.winfo_screenwidth() - tip.winfo_reqwidth()))
        y = self.winfo_rooty() + self.winfo_height() + 4
        if y + tip.winfo_reqheight() > self.winfo_screenheight() - 45:
            y = self.winfo_rooty() - tip.winfo_reqheight() - 4
        tip.geometry(f"+{x}+{y}")

    def _hide_hint(self, _event=None):
        if self._tip_job:
            self.after_cancel(self._tip_job)
            self._tip_job = None
        if self._tip:
            self._tip.destroy()
            self._tip = None

    def _leave(self, _event):
        self.over = self.pressed = False
        self._hide_hint()
        self.draw()

    def _press(self, _event):
        self._hide_hint()
        self.pressed = True
        self.draw()

    def _release(self, event):
        pressed, self.pressed = self.pressed, False
        self.draw()
        if pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self, _event=None):
        if not self.disabled:
            self._hide_hint()
            self.command()
        return "break"

    def draw(self, _event=None):
        if not hasattr(self, "disabled"):
            return
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        hot = self.over and not self.disabled
        selected = self.active and self.layout != "toggle"
        fill = C["selected"] if selected else self.hover if hot else self.fill
        ink = C["accent"] if self.active else self.ink
        border = self.border
        if self.disabled:
            ink, fill = C["subtle"], C["line"]
        elif self.focus_get() is self or self.pressed:
            border = C["text"] if self.pressed else C["accent"]
        elif hot and border:
            border = "#486178"
        rounded(self, 1, 1, w-2, h-2, self.radius, fill, border)
        y = h/2 + int(self.pressed)
        x = w/2
        if self.layout == "nav":
            x = 26
            self.create_text(50, y, anchor="w", text=self.text, fill=ink, font=font(15, True))
        elif self.layout == "tile":
            x, y = 26, 25
            self.create_text(16, h-22, text=self.text, anchor="w", font=font(15, True), fill=C["text"])
            ax = w-20
            self.create_line(ax-4, 25, ax+4, 17, ax-3, 17, fill=ink if hot else C["subtle"], width=1.5)
            self.create_line(ax+4, 17, ax+4, 24, fill=ink if hot else C["subtle"], width=1.5)
        elif self.layout in ("row", "toggle"):
            x = 28
            offset = min(11, int(h/5))
            self.create_text(53, y-offset, text=self.text, anchor="w", font=font(15, True), fill=C["text"])
            self.create_text(53, y+offset, text=self.detail, anchor="w", font=font(13), fill=C["muted"])
            if self.layout == "toggle":
                on = self.active
                self.create_line(w-49, y, w-29, y, width=22, capstyle="round",
                                 fill=C["accent"] if on else "#405066")
                knob = w-29 if on else w-49
                self.create_oval(knob-8, y-8, knob+8, y+8, fill=BG if on else C["text"], outline="")
        elif self.layout != "icon":
            x = 21
            self.create_text(w/2 + (11 if self.icon else 0), y, text=self.text, font=font(14, True), fill=ink)
        if self.icon:
            self.create_text(x, y, text=ICONS[self.icon], fill=ink, font=(ICON_FONT, -self.size))


class VoiceArt(tk.Canvas):
    """A local filament texture with moving lights tracing the voice field."""

    def __init__(self, parent):
        super().__init__(parent, bg=BG, bd=0, highlightthickness=0, width=1, height=1)
        path = Path(__file__).parent / "assets" / "voice.png"
        if Image is not None:
            self.source = Image.open(path).convert("RGB")
        else:
            self.source = tk.PhotoImage(file=str(path))
        self.texture = self._size = None
        self.bind("<Configure>", self._resize)
        self.phase = 0.0
        self.motion = True
        self.state = "STARTING"
        self.pointer = None
        self.bind("<Motion>", self._track)
        self.bind("<Leave>", self._track)

    def _track(self, event):
        self.pointer = None if event.type == tk.EventType.Leave else (event.x, event.y)

    def _resize(self, event):
        w, h = event.width, event.height
        self.cx, self.cy = w/2, h/2
        size = max(40, min(int(w*1.04), int(h*2.42), 1140))
        if size != self._size:
            self._size = size
            if Image is not None:
                self.texture = ImageTk.PhotoImage(self.source.resize(
                    (size, round(size*420/900)), Image.Resampling.BILINEAR))
            else:
                self.texture = self.source.subsample(max(1, round(1800/size)))
        self.delete("all")
        self.create_image(self.cx, self.cy, image=self.texture)
        self.paint()

    def paint(self):
        self.delete("lights")
        if not self.motion or self.texture is None:
            return
        radius = self.texture.width() * .135
        busy = self.state == "PROCESSING"
        active = self.state == "LISTENING"
        self.phase += .058 if busy else .031 if active else .011
        for i in range(48 if active or busy else 18):
            t = self.phase * (1 + i % 5 * .13) + 2.4*i
            ring = 1.04 + (i % 9)*.076 + .085*math.sin(4*t)
            x = self.cx + radius*ring*math.cos(t)
            y = self.cy + radius*ring*math.sin(t)*.79
            color = "#6cffe3" if x < self.cx else "#bfacff"
            r = (1 + math.cos(t*2 + i)) * (.94 if busy else .65)
            if self.pointer is not None:
                dx, dy = self.pointer[0] - x, self.pointer[1] - y
                proximity = max(0, 1 - math.hypot(dx, dy) / 100)
                x += dx * proximity * .55
                y += dy * proximity * .55
                r += 1.4 * proximity
            if r > .35:
                self.create_oval(x-r, y-r, x+r, y+r, fill=color, outline="", tags="lights")
