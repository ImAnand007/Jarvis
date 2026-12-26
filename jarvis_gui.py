"""Local Windows interface for Jarvis."""

from __future__ import annotations

import json
import os
import platform
import sqlite3
import sys
import threading
import time
import tkinter as tk
from collections import deque
from datetime import datetime
from pathlib import Path
from tkinter import messagebox
from typing import Any

import jarvis_speech
from jarvis_agent import (CLOUD_SERVICES, JarvisAssistant, OllamaProvider, ToolError, ai_set_by_environment,
                          configure_ai, read_ai_settings)
from jarvis_memory import Memory
from jarvis_widgets import BG, COLORS, Action, Surface, VoiceArt, font, glyph, label, rounded

try:
    import psutil
except ImportError:
    psutil = None


_tcl_root = Path(sys.base_prefix) / "tcl"
for name, version, script in (("tcl", tk.TclVersion, "init.tcl"), ("tk", tk.TkVersion, "tk.tcl")):
    library = _tcl_root / f"{name}{version}"
    if (library / script).is_file():
        os.environ.setdefault(f"{name.upper()}_LIBRARY", str(library))

C = COLORS
SETTINGS_PATH = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Jarvis" / "preferences.json"
DEFAULTS = {"speech": True, "autostart": True, "wake": True, "motion": True, "intro": True, "local_dive": False}
RESOURCES = (
    ("cpu", "CPU", "accent"), ("memory", "Memory", "purple"),
    ("disk", "Storage", "blue"), ("battery", "Battery", "warning"),
)
# The part in brackets is selected for editing when a command is inserted.
SKILLS = (
    ("weather", "Weather", "Weather in [Mumbai]", "blue"),
    ("calculate", "Calculate", "Calculate [24 * 7]", "purple"),
    ("search", "Web search", "Search for [solar eclipses]", "accent"),
    ("news", "Latest news", "Latest news about [technology]", "warning"),
    ("clock", "Date and time", "What time is it?", "accent"),
    ("book", "Wikipedia", "Wikipedia [Milky Way]", "blue"),
    ("app", "Open an app", "Open [notepad]", "warning"),
    ("smile", "Tell a joke", "Tell me a joke", "purple"),
    ("globe", "Open a website", "Open [GitHub]", "blue"),
    ("photo", "Screenshot", "Take a screenshot", "accent"),
    ("calendar", "Reminder", "Remind me to [stretch] in 20 minutes", "purple"),
    ("motion", "SkyDive", "SkyDive: [add 12 and 30 in Calculator]", "warning"),
)
LEGACY_SKILLS = (
    ("weather", "Weather", "Weather", "blue"),
    ("clock", "Time", "What time is it?", "purple"),
    SKILLS[2], ("news", "Latest news", "Latest news", "warning"),
    ("calendar", "Date", "What date is it?", "accent"),
    *SKILLS[5:8],
    ("device", "Device details", "System information", "blue"),
    ("battery", "Battery level", "Battery level", "accent"),
)


def read_preferences() -> dict[str, bool]:
    prefs = DEFAULTS.copy()
    try:
        saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return prefs
    if isinstance(saved, dict):
        prefs.update({k: v for k, v in saved.items() if k in prefs and isinstance(v, bool)})
    return prefs


def processor_name() -> str:
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    return platform.processor() or platform.machine() or "Unknown"


class AISetup(tk.Toplevel):
    """Choose a cloud AI service. Nothing changes until the choice is saved."""

    OFF = "Off (local skills only)"

    def __init__(self, parent, on_save):
        super().__init__(parent, bg=BG, padx=26, pady=22)
        self.on_save = on_save
        self.saved = read_ai_settings()
        self.title("AI setup")
        self.resizable(False, False)
        self.transient(parent)
        self.names = {self.OFF: "", **{s.label: key for key, s in CLOUD_SERVICES.items()}}
        current = next((n for n, key in self.names.items() if key == self.saved["provider"]), self.OFF)
        self.service = tk.StringVar(self, current)
        self.key = tk.StringVar(self)
        self.model = tk.StringVar(self, self.saved["model"])
        self.url = tk.StringVar(self, self.saved["url"])

        label(self, "AI service", 14, C["muted"]).pack(anchor="w")
        menu = tk.OptionMenu(self, self.service, *self.names)
        colors = dict(bg=C["card"], fg=C["text"], activebackground=C["hover"], activeforeground=C["text"])
        menu.configure(font=font(15), anchor="w", relief="flat", highlightthickness=1,
                       highlightbackground=C["border"], highlightcolor=C["accent"], **colors)
        menu["menu"].configure(font=font(15), **colors)
        menu.pack(fill="x", pady=(4, 12))
        self.fields = tk.Frame(self, bg=BG)
        self.fields.pack(fill="x")
        self.url_box = self._field("Service address", self.url)
        self.key_box = self._field("API key", self.key, show="•")
        self.key_hint = label(self.key_box, "", 13, C["subtle"])
        self.key_hint.pack(anchor="w", pady=(4, 0))
        self.model_box = self._field("Model", self.model)
        self.model_hint = label(self.model_box, "", 13, C["subtle"])
        self.model_hint.pack(anchor="w", pady=(4, 0))
        self.privacy = label(
            self, "Your messages, voice commands, saved memories and skill results are sent to this "
            "service. With Wake word off, that includes anything the microphone hears. It may charge for use.", 13, C["warning"], wraplength=440, justify="left")
        self.error = label(self, "", 13, C["warning"], True, wraplength=440, justify="left")
        self.buttons = tk.Frame(self, bg=BG)
        self.buttons.pack(side="bottom", fill="x", pady=(14, 0))
        self.save_button = Action(self.buttons, "Save", self.save, width=96, height=40,
                                  fill=C["accent"], hover="#88f5e3", ink=BG)
        self.save_button.pack(side="right")
        Action(self.buttons, "Cancel", self.destroy, width=96, height=40,
               fill=C["card"], border=C["border"], ink=C["text"]).pack(side="right", padx=(0, 8))
        self.service.trace_add("write", self._service_changed)
        self._layout()
        self.bind("<Escape>", lambda _: self.destroy())
        self.update_idletasks()
        self.geometry(f"+{parent.winfo_rootx() + max(0, (parent.winfo_width()-self.winfo_reqwidth())//2)}"
                      f"+{parent.winfo_rooty() + 60}")
        self.wait_visibility()
        self.grab_set()
        menu.focus_set()

    def _field(self, name, variable, **options):
        box = tk.Frame(self.fields, bg=BG)
        label(box, name, 14, C["muted"]).pack(anchor="w")
        entry = tk.Entry(box, textvariable=variable, font=font(15), width=46, bg=C["card"], fg=C["text"],
                         insertbackground=C["accent"], relief="flat", highlightthickness=1,
                         highlightbackground=C["border"], highlightcolor=C["accent"], **options)
        entry.bind("<Return>", lambda _: self.save())
        entry.pack(fill="x", ipady=6, pady=(4, 0))
        return box

    def _service_changed(self, *_args):
        # A key or model name for one service is meaningless, and unsafe to send, to another.
        same = self.names[self.service.get()] == self.saved["provider"]
        self.key.set("")
        self.model.set(self.saved["model"] if same else "")
        self._layout()

    def _layout(self):
        provider = self.names[self.service.get()]
        for box in (self.url_box, self.key_box, self.model_box, self.privacy, self.error):
            box.pack_forget()
        if not provider:
            return
        service = CLOUD_SERVICES[provider]
        if provider == "custom":
            self.url_box.pack(fill="x", pady=(0, 12))
        self.key_box.pack(fill="x", pady=(0, 12))
        self.model_box.pack(fill="x", pady=(0, 12))
        saved = provider == self.saved["provider"] and self.saved["key"]
        self.key_hint.configure(text="Leave blank to keep your saved key." if saved else
                                f"Encrypted on this PC. Leave blank to use {service.key_variable}.")
        self.model_hint.configure(text=f"Leave blank for {service.model}." if service.model else
                                  "Enter the model name your service uses.")
        self.privacy.pack(anchor="w")

    def _fail(self, text):
        self.error.configure(text=text)
        self.error.pack(anchor="w", pady=(10, 0))

    def save(self):
        problem = configure_ai(self.names[self.service.get()], self.key.get(), self.model.get(), self.url.get())
        if problem:
            return self._fail(problem)
        self.destroy()
        self.on_save()


class JarvisApp:
    legacy = False
    listen_on_open = True
    _speaking = False
    _offline_voice = None  # Loaded once and shared; it takes a few seconds.
    _speech_count = 0

    def __init__(self, root: tk.Tk, width=1180, height=760) -> None:
        self.root = root
        self.assistant = self._new_assistant()
        self.memory = Memory()
        self.prefs = read_preferences()
        self._interrupted = threading.Event()
        self.listen_on_open = self.prefs["autostart"]
        self.voice_stop = threading.Event()
        self.voice_thread: threading.Thread | None = None
        self.tts_lock = threading.Lock()
        self.confirm_lock = threading.Lock()
        self.pending_confirmations: set[threading.Event] = set()
        self.closed = self._greeted = self._in_chat = self._sending = False
        self._greeting = "Hello! I'm Jarvis. How can I help you today?"
        self.voice_state = "STARTING"
        self._visualizer_job = self._resource_job = None
        self._resource_widgets = {}
        self._last_reply = ""
        self._voice_issue = ""
        self._compact = self._collapsed = self._short = False
        self.skills = LEGACY_SKILLS if self.legacy else SKILLS
        root.title("Jarvis · Desktop assistant")
        root.minsize(720, 560)
        root.configure(bg=BG)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(width, sw-40), min(height, sh-106)
        root.geometry(f"{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//2-8)}")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build_ui()
        self._show("assistant")
        self._set_voice_state("STARTING")
        if self.listen_on_open:
            self.voice_button.configure(text="Cancel automatic listening")
        else:
            self._voice_stopped()
        root.bind("<Control-m>", lambda _: self.voice_button.invoke())
        root.bind("<Control-l>", lambda _: self._focus_message())
        root.bind("<Control-n>", lambda _: self._new_chat())
        root.bind("<Escape>", lambda _: self._show("assistant"))
        self._timers = {self._launch_session: root.after_idle(self._launch_session)}
        if not self.legacy:
            self._schedule(4000, self._check_reminders)

    def _new_assistant(self):
        assistant = JarvisAssistant()
        assistant.hide_window = lambda: self._from_worker(self.root.iconify)
        assistant.show_window = lambda: self._from_worker(self._restore_window)
        return assistant

    def _restore_window(self):
        self.root.deiconify()
        self.root.lift()

    def _from_worker(self, action):
        """Change the window from a command thread, then give Windows time to redraw."""
        done = threading.Event()

        def run():
            try:
                action()
            finally:
                done.set()

        if self._schedule(0, run) and done.wait(3):
            time.sleep(.4)

    def _check_reminders(self):
        try:
            messages = self.memory.take_due()
        except (OSError, sqlite3.Error):
            messages = []  # Try again on the next check.
        for message in messages:
            self._append("Jarvis", message)
            self.root.bell()
            if self.root.state() == "iconic":
                self._restore_window()
        if messages:
            threading.Thread(target=self._speak, args=(". ".join(messages),), daemon=True).start()
        self._schedule(4000, self._check_reminders)

    def _build_ui(self):
        self.sidebar = tk.Frame(self.root, bg=C["panel"], width=236)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self._build_sidebar()
        tk.Frame(self.root, width=1, bg=C["line"]).pack(side="left", fill="y")
        self.main = tk.Frame(self.root, bg=BG)
        self.main.pack(side="left", expand=True, fill="both")
        self._build_header()
        self.content = tk.Frame(self.main, bg=BG)
        self.main.bind("<Configure>", self._resize)
        self.root.bind("<Configure>", self._window_resize)
        self._build_composer()
        self.pages = {key: tk.Frame(self.content, bg=BG) for key in self.nav}
        self._build_assistant(self.pages["assistant"])
        self._build_skills(self.pages["skills"])
        self._build_device(self.pages["device"])
        self._build_settings(self.pages["settings"])
        self._sync_preferences()
        self._resource_job = self.root.after(80, self._refresh_resources)
        self._animate_visualizer()

    def _window_resize(self, event):
        if event.widget is self.root:
            compact = event.width < 960
            if self._compact != compact:
                self._compact = compact
                self._layout_sidebar()
            short = event.height < 635
            if self._short != short:
                self._short = short
                for row in self.usage_rows:
                    row.pack_configure(pady=(4, 4) if short else (16, 8))
                for btn in self.toggles.values():
                    btn.configure(height=44 if short else 58)
                self._layout_voice_detail()

    def _resize(self, event):
        width = min(event.width-56, 880)
        self.content.place(relx=.5, anchor="n", width=width, y=68, relheight=1, height=-68)

    def _toggle_nav(self):
        self._collapsed = not self._collapsed
        self._layout_sidebar()

    def _layout_sidebar(self):
        icons = self._compact or self._collapsed
        self.sidebar.configure(width=78 if icons else 236)
        if icons:
            self.wordmark.pack_forget()
            self.usage.pack_forget()
        else:
            self.wordmark.pack(side="left", padx=(10, 0))
            self.usage.pack(fill="x", padx=25, pady=(30, 0))
        for btn in self.nav.values():
            btn.layout = "icon" if icons else "nav"
            btn.draw()
        if self._compact:
            self.menu.pack_forget()
        elif not self.menu.winfo_manager():
            self.menu.pack(side="left", before=self.mode, padx=(0, 15))

    def _build_sidebar(self):
        bg = C["panel"]
        brand = tk.Frame(self.sidebar, bg=bg)
        brand.pack(anchor="w", padx=22, pady=(24, 35))
        logo = tk.Canvas(brand, width=34, height=36, bg=bg, bd=0, highlightthickness=0)
        logo.pack(side="left")
        mark = tk.PhotoImage(width=36, height=36)
        for i, (length, color) in enumerate(zip((10, 21, 30, 18, 9),
                ("#62f4c9", "#57ead5", "#59dfea", "#68c5ff", "#9fa7ff"))):
            x = 5+i*6
            y = 18-length//2
            logo.create_line(x, y, x, 36-y, width=4, fill=color, capstyle="round")
            mark.put(color, to=(x-2, y, x+2, 36-y))
        self.root.iconphoto(True, mark)
        self.wordmark = label(brand, "Jarvis", 26, bold=True)
        self.wordmark.pack(side="left", padx=(10, 0))
        self.nav = {}
        for key, text in (("assistant", "Assistant"), ("skills", "Skills"),
                          ("device", "My device"), ("settings", "Settings")):
            btn = Action(self.sidebar, text, lambda k=key: self._show(k), icon=key,
                         layout="nav", height=46, size=19)
            if key == "settings":
                btn.pack(side="bottom", fill="x", padx=14, pady=(12, 20))
            else:
                btn.pack(fill="x", padx=14, pady=2)
            self.nav[key] = btn
        tk.Frame(self.sidebar, bg=C["border"], height=1).pack(side="bottom", fill="x", padx=24)
        usage = self.usage = tk.Frame(self.sidebar, bg=bg)
        usage.pack(fill="x", padx=25, pady=(30, 0))
        tk.Frame(usage, bg=C["border"], height=1).pack(fill="x", pady=(0, 24))
        label(usage, "System usage", 15, bold=True).pack(anchor="w", pady=(0, 7))
        self.usage_rows = []
        for key, name, color in RESOURCES:
            row = tk.Frame(usage, bg=bg)
            self.usage_rows.append(row)
            row.pack(fill="x", pady=(16, 8))
            glyph(row, key, 16).pack(side="left", padx=(0, 9))
            label(row, name, 14, C["muted"]).pack(side="left")
            value = label(row, "—", 14, bold=True)
            value.pack(side="right")
            bar = tk.Canvas(usage, height=6, bg=bg, highlightthickness=0, bd=0, width=1)
            bar.pack(fill="x")
            self._resource_widgets[key] = (value, bar, C[color])

    def _build_header(self):
        header = tk.Frame(self.main, bg=BG, height=68, padx=22)
        header.pack(fill="x")
        header.pack_propagate(False)
        self.menu = Action(header, "Toggle sidebar", self._toggle_nav, layout="icon", icon="menu")
        self.menu.pack(side="left", padx=(0, 15))
        self.mode = tk.Frame(header, bg=BG)
        self.mode.pack(side="left")
        dot = tk.Canvas(self.mode, width=13, height=14, bg=BG, highlightthickness=0)
        dot.create_oval(2, 3, 10, 11, fill=C["accent"], outline="")
        dot.pack(side="left", padx=(0, 6))
        self.mode_label = label(self.mode, "", 14, C["muted"], True)
        self.mode_label.pack(side="left")
        self.speaker = Action(header, "Mute spoken replies", lambda: self._toggle("speech"),
                              icon="speaker", layout="icon", size=20)
        self.speaker.pack(side="right")
        tk.Frame(header, bg=C["border"], width=1, height=21).pack(side="right", padx=15)
        self.clock = label(header, "", 14, C["muted"])
        self.clock.pack(side="right")
        glyph(header, "calendar", 16).pack(side="right", padx=(0, 10))

    def _build_composer(self):
        footer = tk.Frame(self.content, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(17, 0))
        box = self.input_box = Surface(footer, 68, radius=20, border="#37485f")
        box.pack(fill="x")
        inner = tk.Frame(box, bg=box.fill)
        inner.place(x=18, y=8, relwidth=1, relheight=1, width=-30, height=-16)
        self.send_button = Action(inner, "Send message", self.send_message, layout="icon", icon="send",
                                  width=46, height=46, fill=C["accent"], hover="#88f5e3", ink=BG,
                                  size=21, radius=15)
        self.send_button.pack(side="right")
        self.voice_button = Action(inner, "Start listening", self._toggle_mic, layout="icon",
                                   icon="mic", ink=C["text"], size=21)
        self.voice_button.pack(side="right", padx=(0, 8))
        self.entry = tk.Entry(inner, font=font(16), fg=C["text"], bg=box.fill,
                              insertbackground=C["accent"], relief="flat", bd=0,
                              selectbackground="#225967", selectforeground=C["text"], width=1)
        self.entry.pack(side="left", fill="x", expand=True, padx=(5, 10), ipady=8)
        self._placeholder = label(self.entry, "Ask Jarvis anything…", 16, C["subtle"], cursor="xterm")
        self._placeholder.bind("<Button-1>", lambda _: self.entry.focus_set())
        self.draft = tk.StringVar()
        self.entry.configure(textvariable=self.draft)
        self.draft.trace_add("write", self._draft_changed)
        self._draft_changed()
        self.entry.bind("<Return>", self._on_enter)
        self.entry.bind("<FocusIn>", lambda _: self._focus_border("#438a92"))
        self.entry.bind("<FocusOut>", lambda _: self._focus_border("#37485f"))
        notice = tk.Frame(footer, bg=BG)
        notice.pack(pady=(13, 19))
        glyph(notice, "info", 13, C["subtle"]).pack(side="left", padx=(0, 7))
        self.notice = label(notice, "", 13, C["subtle"])
        self.notice.pack(side="left")

    def _draft_changed(self, *_args):
        if self.draft.get():
            self._placeholder.place_forget()
        else:
            self._placeholder.place(x=3, rely=.5, anchor="w")

    def _focus_border(self, color):
        self.input_box.border = color
        self.input_box.draw()

    def _focus_message(self):
        self._show("assistant")
        self.entry.focus_set()
        return "break"

    def _build_assistant(self, parent):
        self.home = tk.Frame(parent, bg=BG)
        self.home.pack(fill="both", expand=True)
        tiles = tk.Frame(self.home, bg=BG)
        tiles.pack(side="bottom", fill="x")
        self.quick_actions = []
        for i, (icon, title, template, color) in enumerate(self.skills[:4]):
            tiles.columnconfigure(i, weight=1, uniform="tiles")
            btn = Action(tiles, title, lambda t=template: self._prefill(t), icon=icon, size=21,
                         layout="tile", ink=C[color], height=86, fill=C["card"],
                         border=C["border"], radius=15, hint=template.replace("[", "").replace("]", ""))
            btn.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0 if i == 3 else 6))
            self.quick_actions.append(btn)
        label(self.home, "How can I help you today?", 32, bold=True).pack(side="bottom", pady=(10, 32))
        self.status_row = tk.Frame(self.home, bg=BG)
        self.status_row.pack(side="bottom")
        self.state_dot = tk.Canvas(self.status_row, width=14, height=16, bg=BG, bd=0, highlightthickness=0)
        self.state_dot.pack(side="left", padx=(0, 6))
        self.state_indicator = self.state_dot.create_oval(3, 4, 11, 12, fill=C["accent"], outline="")
        self.voice_state_label = label(self.status_row, "", 13, C["accent"], True)
        self.voice_state_label.pack(side="left")
        self.visualizer = VoiceArt(self.home)
        self.visualizer.pack(fill="both", expand=True)
        self._build_chat(parent)

    def _build_chat(self, parent):
        self.thread = tk.Frame(parent, bg=BG)
        header = tk.Frame(self.thread, bg=BG)
        header.pack(fill="x", pady=(10, 20))
        label(header, "Conversation", 24, bold=True).pack(side="left")
        self.reset_button = Action(header, "New chat", self._new_chat, icon="new", width=116,
                                   size=15, fill=C["card"], border=C["border"], ink=C["text"])
        self.reset_button.pack(side="right")
        self.copy_button = Action(header, "Copy last reply", self._copy_reply,
                                  icon="copy", layout="icon", size=17)
        self.copy_button.pack(side="right", padx=8)
        self.progress = label(self.thread, "", 14, C["accent"])
        self.progress.pack(side="bottom", anchor="w")
        self.chat = tk.Text(self.thread, wrap="word", state="disabled", bg=BG,
                            fg=C["text"], font=font(16), height=1, width=1, bd=0,
                            highlightthickness=0, padx=4, pady=4, relief="flat",
                            selectbackground="#225967", selectforeground=C["text"])
        self.scroll = tk.Canvas(self.thread, width=7, bg=BG, bd=0, highlightthickness=0)
        self.scroll.pack(side="right", fill="y")
        self.chat.configure(yscrollcommand=self._position_scroll)
        self.scroll.bind("<Button-1>", self._scroll_to)
        self.scroll.bind("<B1-Motion>", self._scroll_to)
        self.chat.pack(fill="both", expand=True, padx=(0, 10))
        self.chat.tag_configure("jarvis", foreground=C["accent"], font=font(15, True), spacing1=10)
        self.chat.tag_configure("user", foreground=C["blue"], font=font(15, True), spacing1=10)
        self.chat.tag_configure("time", foreground=C["subtle"], font=font(12))
        for tag, color in (("body", C["text"]), ("warning", C["warning"])):
            self.chat.tag_configure(tag, foreground=color, spacing1=5, spacing2=4, spacing3=14)

    def _position_scroll(self, first, last):
        self.scroll.delete("all")
        if float(last)-float(first) < .999:
            h = self.scroll.winfo_height()
            rounded(self.scroll, 0, h*float(first), 6, h*float(last), 3, "#384960")

    def _scroll_to(self, event):
        start, end = self.chat.yview()
        self.chat.yview_moveto(event.y / self.scroll.winfo_height() - (end-start)/2)

    def _section(self, parent, title, subtitle):
        label(parent, title, 27, bold=True).pack(anchor="w", pady=(4, 4))
        label(parent, subtitle, 14, C["muted"]).pack(anchor="w", pady=(0, 16))

    def _build_skills(self, parent):
        self._section(parent, "Skills", "Choose an example to edit before sending.")
        rows = tk.Frame(parent, bg=BG)
        rows.pack(fill="both", expand=True)
        for i, (icon, title, template, color) in enumerate(self.skills):
            row, col = divmod(i, 2)
            rows.columnconfigure(col, weight=1, uniform="skills")
            rows.rowconfigure(row, weight=1, uniform="rows")
            detail = template.replace("[", "").replace("]", "")
            if icon == "photo":
                detail = "Requires confirmation"
            Action(rows, title, lambda t=template: self._prefill(t), icon=icon, size=21,
                   layout="row", detail=detail, ink=C[color], height=1,
                   fill=C["card"], border=C["border"], radius=14).grid(
                       row=row, column=col, sticky="nsew", padx=(6, 0) if col else (0, 6), pady=4)

    def _build_device(self, parent):
        self._section(parent, "My device", "Hardware and resource use on this computer.")
        mem = self._total_memory_gb()
        info = (
            ("Computer", platform.node() or "This device"),
            ("Operating system", f"{platform.system()} {platform.release()}"),
            ("Processor", processor_name()),
            ("Logical cores", str(os.cpu_count() or "Unknown")),
            ("Physical memory", f"{mem:.1f} GB" if mem else "Unavailable"),
        )
        self.readings = {}
        grid = tk.Frame(parent, bg=BG)
        grid.pack(side="bottom", fill="x", pady=(12, 4))
        for i, (key, name, color) in enumerate(RESOURCES):
            grid.columnconfigure(i, weight=1, uniform="usage")
            cell = Surface(grid, 82)
            cell.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0 if i == 3 else 4))
            row = tk.Frame(cell, bg=cell.fill)
            row.place(x=14, y=12)
            label(row, name, 14, C["muted"]).pack(anchor="w")
            self.readings[key] = label(row, "—", 23, C[color], True)
            self.readings[key].pack(anchor="w", pady=(3, 0))
        details = tk.Frame(parent, bg=BG)
        details.pack(fill="both", expand=True)
        for name, value in info:
            row = tk.Frame(details, bg=BG)
            row.pack(fill="both", expand=True)
            label(row, name, 15, C["muted"]).pack(side="left", padx=(0, 12))
            label(row, value, 15, bold=True, wraplength=404, justify="right").pack(side="right")
            tk.Frame(details, height=1, bg=C["line"]).pack(fill="x")

    def _build_settings(self, parent):
        self._section(parent, "Settings", "Your preferences are saved on this device.")
        self.toggles = {}
        for key, icon, name, detail in (
            ("speech", "speaker", "Spoken replies", "Read the greeting and new replies aloud."),
            ("autostart", "mic", "Listen on startup", "Start the microphone after the greeting next time."),
            ("wake", "assistant", "Wake word", "Wait for “Hey Jarvis”. Off: send all speech to Google."),
            ("motion", "motion", "Animate the visualizer", "Show moving lights on the home screen."),
        ):
            btn = Action(parent, name, lambda k=key: self._toggle(k), layout="toggle", icon=icon,
                         ink=C["text"], detail=detail, height=58, fill=C["card"], border=C["border"])
            btn.pack(fill="x", pady=2)
            self.toggles[key] = btn
        status = tk.Frame(parent, bg=BG)
        status.pack(fill="x", pady=(12, 6))
        self.visualizer_caption = label(status, "", 13, C["muted"], True)
        self.visualizer_caption.pack(side="left")
        if not self.legacy:
            self.ai_button = Action(status, "AI setup", self._open_ai_setup, width=92, height=34,
                                    fill=C["card"], border=C["border"], ink=C["text"])
            self.ai_button.pack(side="right", padx=(12, 0))
        self.ai_status = label(status, "", 14, C["muted"])
        self.ai_status.pack(side="right")
        self._refresh_ai()
        self.voice_detail = label(parent, "", 13, C["warning"], wraplength=560, justify="left")
        self.shortcuts = label(parent, "Ctrl+L   Focus message       Ctrl+M   Toggle microphone       Ctrl+N   New chat",
                               13, C["muted"])
        self._layout_voice_detail()

    def _refresh_ai(self):
        provider = self.assistant.provider
        if self.legacy:
            mode = status = "Legacy commands"
        else:
            status = self.assistant.status
            mode = ("Local mode" if not provider.enabled else
                    "Ollama" if isinstance(provider, OllamaProvider) else provider.service.label)
        self.mode_label.configure(text=mode)
        self.ai_status.configure(text=status if len(status) < 35 else status[:32] + "…")

    def _open_ai_setup(self):
        if ai_set_by_environment():
            messagebox.showinfo("AI setup", "AI is controlled by the JARVIS_AI_PROVIDER environment variable. "
                                "Remove it and restart Jarvis to choose a service here.", parent=self.root)
            return
        self.ai_dialog = AISetup(self.root, self._ai_saved)

    def _ai_saved(self):
        self.assistant = self._new_assistant()
        self._refresh_ai()

    def _layout_voice_detail(self):
        if self._voice_issue:
            self.voice_detail.configure(text=self._voice_issue.split("Details:")[0][:165])
            self.voice_detail.pack(anchor="w")
        else:
            self.voice_detail.pack_forget()
        if self._voice_issue and self._short:
            self.shortcuts.pack_forget()
        else:
            self.shortcuts.pack(side="bottom", anchor="w", pady=(4, 0))

    def _sync_preferences(self):
        for key, btn in self.toggles.items():
            btn.configure(active=self.prefs[key])
        voice = self.prefs["speech"]
        self.speaker.configure(icon="speaker" if voice else "muted",
                               text="Mute spoken replies" if voice else "Enable spoken replies")
        self.visualizer.motion = self.prefs["motion"]
        self.visualizer.paint()

    def _toggle(self, key):
        self.prefs[key] = not self.prefs[key]
        self._sync_preferences()
        if key == "wake" and self.voice_thread and not self.voice_stop.is_set():
            self.stop_voice()  # The next start uses the new choice.
        self._update_notice()
        try:
            SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_PATH.write_text(json.dumps(self.prefs), encoding="utf-8")
        except OSError:
            messagebox.showwarning("Jarvis", "This change applies only to this session. "
                                   "Jarvis couldn't save your settings.", parent=self.root)

    def _show(self, page):
        self.current = page
        for key, frame in self.pages.items():
            self.nav[key].configure(active=page == key)
            if key != page:
                frame.pack_forget()
        self.pages[page].pack(fill="both", expand=True)
        self._update_notice()
        if page == "assistant":
            self.entry.focus_set()
        else:
            self.nav[page].focus_set()

    def _prefill(self, template):
        if self.draft.get().strip() and not messagebox.askyesno(
                "Replace draft?", "Replace your unsent message with this example?", parent=self.root):
            return
        value = template.replace("[", "").replace("]", "")
        self._focus_message()
        self.draft.set(value)
        start = template.find("[")
        if start >= 0:
            end = template.index("]") - 1
            self.entry.selection_range(start, end)
            self.entry.icursor(end)
        else:
            self.entry.selection_clear()
            self.entry.icursor("end")

    def _copy_reply(self):
        if not self._last_reply:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self._last_reply)
        self.copy_button.configure(icon="check")
        self._schedule(1300, self.copy_button.configure, {"icon": "copy"})

    def _new_chat(self):
        if self._sending or self.voice_state == "PROCESSING":
            return "break"
        if (self._in_chat or self.draft.get()) and not messagebox.askyesno(
                "New chat", "Clear this conversation and your current draft?", parent=self.root):
            return "break"
        self.assistant = self._new_assistant()
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        self._last_reply = ""
        self.copy_button.configure(state="disabled", icon="copy")
        self._in_chat = False
        self.draft.set("")
        self.thread.pack_forget()
        self.home.pack(fill="both", expand=True)
        self._focus_message()
        return "break"
    @staticmethod
    def _total_memory_gb() -> float | None:
        if psutil is None:
            return None
        try:
            return psutil.virtual_memory().total / (1024 ** 3)
        except (OSError, AttributeError):
            return None

    def _read_resource_usage(self) -> dict[str, float | None]:
        if psutil is None:
            return {"cpu": None, "memory": None, "disk": None, "battery": None}
        try:
            cpu = psutil.cpu_percent(interval=None)
            memory = psutil.virtual_memory().percent
            disk_root = Path.home().anchor or str(Path.home())
            disk = psutil.disk_usage(disk_root).percent
            battery_info = psutil.sensors_battery()
            battery = battery_info.percent if battery_info is not None else None
            return {
                "cpu": float(cpu),
                "memory": float(memory),
                "disk": float(disk),
                "battery": float(battery) if battery is not None else None,
            }
        except (OSError, AttributeError, NotImplementedError):
            return {"cpu": None, "memory": None, "disk": None, "battery": None}

    def _refresh_resources(self):
        if self.closed:
            return
        self.clock.configure(text=datetime.now().strftime("%a, %d %b %Y    %I:%M %p"))
        usage = self._read_resource_usage()
        for key, (label_widget, bar, color) in self._resource_widgets.items():
            value = usage[key]
            text = "N/A" if value is None else f"{value:.0f}%"
            label_widget.configure(text=text)
            self.readings[key].configure(text=text)
            bar.delete("all")
            width = bar.winfo_width() if bar.winfo_ismapped() else 186
            rounded(bar, 0, 0, width, 6, 3, "#283446")
            if value:
                rounded(bar, 0, 0, width*min(max(value, 0), 100)/100, 6, 3, color)
        self._resource_job = self.root.after(1500, self._refresh_resources)

    def _animate_visualizer(self):
        if self.closed:
            return
        moving = self.visualizer.winfo_ismapped() and self.visualizer.motion
        if moving:
            self.visualizer.paint()
        self._visualizer_job = self.root.after(55 if moving else 300, self._animate_visualizer)

    def _draw_visualizer(self):
        self.visualizer.state = self.voice_state
        self.visualizer.paint()
        live = self.voice_state in ("LISTENING", "WAITING", "PROCESSING")
        self.voice_button.configure(active=live)
        self._update_actions()
        self._update_notice()

    def _update_notice(self):
        state = self.voice_state
        if state == "ERROR":
            text = "Microphone unavailable. Check Settings or click the mic to retry."
        elif state == "OFFLINE":
            text = "Voice is offline. Check your connection and click the mic to retry."
        elif state == "STOPPED":
            text = ("Press Ctrl+M to listen for “Hey Jarvis”" if self.prefs["wake"] else
                    "Press Ctrl+M to start online transcription with Google")
            if self.current != "assistant" or self._in_chat:
                text = "Microphone off    ·    " + text
        elif self.prefs["wake"]:
            text = ("Loading offline speech. The first time needs a download." if state == "STARTING" else
                    "Say “Hey Jarvis”. Your speech is transcribed on this PC")
        else:
            text = "Google transcribes voice input online"
            if self.current != "assistant" or self._in_chat:
                text = f"Microphone {state.lower()}    ·    {text}"
            else:
                text += "    ·    Ctrl+M to toggle the mic"
        self.notice.configure(text=text, fg=C["warning"] if state in ("OFFLINE", "ERROR") else C["subtle"])

    def _set_voice_state(self, state: str) -> None:
        self.voice_state = state
        colors = {
            "LISTENING": COLORS["accent"],
            "WAITING": COLORS["accent"],
            "PROCESSING": COLORS["warning"],
            "STOPPED": COLORS["muted"],
            "STOPPING": COLORS["warning"],
            "STARTING": COLORS["warning"],
            "ERROR": COLORS["warning"],
            "OFFLINE": COLORS["warning"],
        }
        color = colors.get(state, COLORS["muted"])
        title = {"ERROR": "MICROPHONE UNAVAILABLE", "STOPPED": "MICROPHONE OFF",
                 "WAITING": "SAY “HEY JARVIS”"}
        self.voice_state_label.configure(text=title.get(state, state), fg=color)
        self.state_dot.itemconfigure(self.state_indicator, fill=color)
        caption = {
            "LISTENING": "VOICE CHANNEL  /  LISTENING",
            "WAITING": "VOICE CHANNEL  /  READY",
            "PROCESSING": "VOICE CHANNEL  /  PROCESSING",
            "STOPPED": "VOICE CHANNEL  /  STANDBY",
            "STOPPING": "VOICE CHANNEL  /  STOPPING",
            "STARTING": "VOICE CHANNEL  /  STARTING",
            "ERROR": "VOICE CHANNEL  /  ATTENTION",
            "OFFLINE": "VOICE CHANNEL  /  OFFLINE",
        }.get(state, "VOICE CHANNEL")
        self.visualizer_caption.configure(text=caption, fg=color)
        self._draw_visualizer()

    def _append(self, speaker: str, message: str, warning: bool = False) -> None:
        if self.closed:
            return
        if speaker == "Voice":
            self._voice_issue = message
            self._layout_voice_detail()
        if not self._in_chat and speaker == "You":
            self._in_chat = True
            self.home.pack_forget()
            self.thread.pack(fill="both", expand=True)
            self._show("assistant")
        if speaker == "Jarvis":
            self._last_reply = message
            self.copy_button.configure(state="normal")
        self.chat.configure(state="normal")
        self.chat.insert("end", speaker, "user" if speaker == "You" else "jarvis")
        self.chat.insert("end", datetime.now().strftime("    %I:%M %p\n"), "time")
        self.chat.insert("end", message + "\n", "warning" if warning else "body")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _on_enter(self, _event: Any) -> str:
        self.send_message()
        return "break"

    def _schedule(self, delay: int, callback: Any, *args: Any) -> bool:
        if self.closed:
            return False
        try:
            if delay:
                # Repeated UI feedback restarts its timer, e.g. two quick copies.
                previous = self._timers.get(callback)
                if previous:
                    self.root.after_cancel(previous)

                def run():
                    self._timers.pop(callback, None)
                    if not self.closed:
                        callback(*args)

                self._timers[callback] = self.root.after(delay, run)
            else:
                self.root.after(0, callback, *args)
        except (tk.TclError, RuntimeError):
            return False
        return True

    def _set_sending(self, busy):
        self._sending = busy
        self._update_actions()

    def _update_actions(self):
        busy = self._sending or self.voice_state == "PROCESSING"
        self.send_button.configure(state="disabled" if busy else "normal")
        self.reset_button.configure(state="disabled" if busy else "normal")
        self.progress.configure(text="Working…" if busy else "")

    def send_message(self) -> None:
        message = self.entry.get().strip()
        if not message or self.send_button.disabled:
            self.entry.focus_set()
            return
        self.draft.set("")
        self._append("You", message)
        self._focus_message()
        self._set_sending(True)
        threading.Thread(target=self._answer, args=(message, True), daemon=True).start()

    def _respond(self, message):
        response = self.assistant.handle(message, self._confirm)
        self.deliver_reply(response)

    def deliver_reply(self, response: str):
        """Publish a response from the command worker and optionally read it aloud."""
        self._schedule(0, self._append, "Jarvis", response)
        speech_error = self._speak(response)
        if speech_error:
            self._schedule(0, self._append, "Voice", speech_error, True)

    def _is_goodbye(self, message):
        return self.assistant.is_goodbye(message)

    def _answer(self, message: str, reenable_send: bool = False, stop_after_response: bool = False):
        try:
            self._respond(message)
            if self._is_goodbye(message):
                self.voice_stop.set()
                if not stop_after_response:
                    self._schedule(0, self.stop_voice)
        except ToolError as exc:
            self._schedule(0, self._append, "Jarvis", str(exc), True)
        except Exception as exc:
            self._schedule(0, self._append, "Jarvis", f"Request failed: {exc}", True)
        finally:
            if stop_after_response and not self.voice_stop.is_set():
                self._schedule(0, self._set_voice_state, "WAITING" if self._uses_wake_word() else "LISTENING")
            if reenable_send:
                self._schedule(0, self._set_sending, False)

    def _speak(self, text: str) -> str | None:
        if not self.prefs["speech"] or self.closed:
            return None
        if jarvis_speech.available():
            try:
                with self.tts_lock:
                    self._interrupted.clear()
                    self._speaking = True
                    self._speech_count += 1
                    try:
                        jarvis_speech.say(text[:1400], lambda: not self.prefs["speech"] or self.closed
                                          or self._interrupted.is_set())
                    finally:
                        self._speaking = False
                return None
            except Exception:
                pass  # The Windows voice below still works.
        try:
            import pyttsx3
        except ImportError:
            return "Speech output is unavailable; install the voice dependencies from requirements.txt."
        try:
            with self.tts_lock:
                if not self.prefs["speech"] or self.closed:
                    return None
                engine = pyttsx3.init()
                voices = engine.getProperty("voices")
                if voices:
                    engine.setProperty("voice", voices[0].id)
                engine.setProperty("rate", 175)

                self._interrupted.clear()

                def check_mute(**_event):
                    if not self.prefs["speech"] or self.closed or self._interrupted.is_set():
                        engine.stop()

                token = engine.connect("started-word", check_mute)
                self._speaking = True
                self._speech_count += 1
                try:
                    engine.say(text[:1400])
                    engine.runAndWait()
                finally:
                    self._speaking = False
                    engine.disconnect(token)
                    engine.stop()
        except Exception as exc:
            return f"Speech output is unavailable: {exc}"
        return None

    def _confirm(self, prompt: str) -> bool:
        return bool(self._ask(messagebox.askyesno, "Confirm Jarvis action", prompt))

    def _ask(self, dialog, title, prompt):
        """Show a dialog on the Tk thread and release its worker if the window closes."""
        if self.closed:
            return None
        completed = threading.Event()
        answer = None
        with self.confirm_lock:
            self.pending_confirmations.add(completed)

        def ask() -> None:
            nonlocal answer
            try:
                if not self.closed:
                    hidden = self.root.state() == "iconic"  # Pilot and screen questions hide Jarvis.
                    if hidden:
                        self._restore_window()
                        self.root.update_idletasks()
                    try:
                        answer = dialog(title, prompt, parent=self.root)
                    finally:
                        if hidden and not self.closed:
                            self.root.iconify()
            finally:
                completed.set()
                with self.confirm_lock:
                    self.pending_confirmations.discard(completed)

        if not self._schedule(0, ask):
            with self.confirm_lock:
                self.pending_confirmations.discard(completed)
            return None
        if not completed.wait(timeout=120):
            with self.confirm_lock:
                self.pending_confirmations.discard(completed)
            return None
        return answer

    def _toggle_mic(self):
        if self.voice_state == "STARTING" and not self.voice_thread:
            self.stop_voice()
        else:
            self.start_voice()

    def start_voice(self) -> None:
        if self.voice_thread and self.voice_thread.is_alive():
            if not self.voice_stop.is_set():
                self.stop_voice()
            return
        self.voice_stop.clear()
        if getattr(self, "_voice_issue", ""):
            self._voice_issue = ""
            self._layout_voice_detail()
        self._set_voice_state("STARTING")
        self.voice_button.configure(text="STOP LISTENING", state="normal")
        self.voice_thread = threading.Thread(target=self._voice_loop, daemon=True)
        self.voice_thread.start()

    def stop_voice(self) -> None:
        self.listen_on_open = False
        self.voice_stop.set()
        if not self.voice_thread:
            self._voice_stopped()
            return
        self._set_voice_state("STOPPING")
        self.voice_button.configure(text="STOPPING…", state="disabled")

    def _uses_wake_word(self) -> bool:
        return getattr(self, "prefs", {}).get("wake", False)

    def _hear_level(self, level: float) -> None:
        """The web interface draws this."""

    def _wake_loop(self) -> None:
        """Wait for “Hey Jarvis”, then transcribe one command. Audio never leaves this PC."""
        from jarvis_voice import CHUNK, RATE, NoiseMeter, OfflineVoice, VoiceSetupError, record_command

        audio = stream = answering = None
        try:
            if JarvisApp._offline_voice is None:
                JarvisApp._offline_voice = OfflineVoice()
            voice = JarvisApp._offline_voice
            voice.reset()
            import pyaudio

            audio = pyaudio.PyAudio()
            stream = audio.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True, frames_per_buffer=CHUNK)

            def read():
                return stream.read(CHUNK, exception_on_overflow=False)

            noise, recent = NoiseMeter(), deque(maxlen=4)
            if not self.voice_stop.is_set():
                self._schedule(0, self._set_voice_state, "WAITING")
            while not self.voice_stop.is_set():
                chunk = read()
                recent.append(chunk)
                level = voice.loudness(chunk)
                noise.add(level)
                self._hear_level(level)
                if not voice.heard_wake_word(chunk):
                    continue
                dive = self.assistant.dive
                if dive:  # The quickest way to stop SkyDive by voice.
                    dive.stop()
                if self._speaking:  # Saying the wake word talks over a reply.
                    self._interrupted.set()
                if answering and answering.is_alive():
                    answering.join(3)
                    if answering.is_alive():
                        continue  # Still working on the last request.
                self._schedule(0, self._set_voice_state, "LISTENING")

                def loudness(chunk):
                    level = voice.loudness(chunk)
                    self._hear_level(level)
                    return level

                command = record_command(read, loudness, noise.level, self.voice_stop.is_set, list(recent))
                if self.voice_stop.is_set():
                    break
                self._schedule(0, self._set_voice_state, "PROCESSING")
                query = voice.transcribe(command) if command else ""
                voice.reset()
                if not query:
                    self._schedule(0, self._set_voice_state, "WAITING")
                    self._schedule(0, self._retry_notice)
                    continue
                self._schedule(0, self._append, "You", query)
                answering = threading.Thread(target=self._answer, args=(query, False, True), daemon=True)
                answering.start()
        except VoiceSetupError as exc:
            self._schedule(0, self._voice_failed, str(exc))
            return
        except Exception as exc:
            self._schedule(0, self._voice_failed, f"Voice input could not start: {exc}")
            return
        finally:
            if stream is not None:
                stream.close()
            if audio is not None:
                audio.terminate()
        self._schedule(0, self._voice_stopped)

    def _voice_loop(self) -> None:
        if self._uses_wake_word():
            self._wake_loop()
            return
        try:
            import speech_recognition as sr
        except ImportError:
            self._schedule(
                0,
                self._voice_failed,
                "Voice input is unavailable; install the voice dependencies from requirements.txt.",
            )
            return

        recognizer = sr.Recognizer()
        recognizer.pause_threshold = 0.8
        recognizer.operation_timeout = 10
        try:
            with sr.Microphone() as source:
                recognizer.adjust_for_ambient_noise(source, duration=0.4)
                if not self.voice_stop.is_set():
                    self._schedule(0, self._set_voice_state, "LISTENING")
                while not self.voice_stop.is_set():
                    if self._speaking:
                        self.voice_stop.wait(.1)
                        continue
                    speech_count = self._speech_count
                    try:
                        audio = recognizer.listen(source, timeout=1, phrase_time_limit=10)
                    except sr.WaitTimeoutError:
                        continue
                    if self.voice_stop.is_set():
                        break
                    # Never transcribe audio that overlaps a spoken reply to typed chat.
                    if speech_count != self._speech_count:
                        continue
                    try:
                        query = recognizer.recognize_google(
                            audio,
                            language=os.getenv("JARVIS_SPEECH_LANGUAGE", "en-in"),
                        )
                    except sr.UnknownValueError:
                        self._schedule(0, self._retry_notice)
                        continue
                    except sr.RequestError as exc:
                        if self.voice_stop.is_set():
                            break
                        self._schedule(
                            0,
                            self._voice_failed,
                            (
                                "Online speech recognition is unavailable. Check your internet "
                                "or DNS connection. Voice listening has stopped; typed chat "
                                f"remains available. Details: {exc}"
                            ),
                            "OFFLINE",
                        )
                        return
                    if query.strip() and not self.voice_stop.is_set():
                        self._schedule(0, self._set_voice_state, "PROCESSING")
                        self._schedule(0, self._append, "You", query)
                        self._answer(query, stop_after_response=True)
        except Exception as exc:
            self._schedule(0, self._voice_failed, f"Voice input could not start: {exc}")
            return

        self._schedule(0, self._voice_stopped)

    def _retry_notice(self):
        if self.voice_state in ("LISTENING", "WAITING"):
            self.notice.configure(text="I couldn't hear that clearly. Please try again.", fg=C["warning"])
            self._schedule(3000, self._update_notice)

    def _voice_failed(self, message: str, state: str = "ERROR") -> None:
        if self.closed:
            return
        self.voice_stop.set()
        self._set_voice_state(state)
        self.voice_button.configure(text="VOICE OFFLINE…" if state == "OFFLINE" else "VOICE ERROR", state="disabled")
        self._append("Voice", message, True)
        self._voice_stopped(state)

    def _voice_stopped(self, final_state: str = "STOPPED") -> None:
        if self.closed:
            return
        if self.voice_thread and self.voice_thread.is_alive():
            self._schedule(50, self._voice_stopped, final_state)
            return
        self.voice_thread = None
        self._set_voice_state(final_state)
        self.voice_button.configure(text="START LISTENING", state="normal")

    def _launch_session(self) -> None:
        if self.closed or self._greeted:
            return
        self._greeted = True
        self._append("Jarvis", self._greeting)
        threading.Thread(target=self._greet_and_start_voice, daemon=True).start()

    def _greet_and_start_voice(self) -> None:
        speech_error = self._speak(self._greeting)
        if speech_error:
            self._schedule(0, self._append, "Voice", speech_error, True)
        if self.listen_on_open:
            self._schedule(0, self.start_voice)

    def close(self) -> None:
        self.closed = True
        self.voice_stop.set()
        for job in (self._visualizer_job, self._resource_job, *getattr(self, "_timers", {}).values()):
            if job is None:
                continue
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        with self.confirm_lock:
            pending = tuple(self.pending_confirmations)
            self.pending_confirmations.clear()
        for event in pending:
            event.set()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    JarvisApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

