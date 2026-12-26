"""The Jarvis interface: a web page in a desktop window, and the SkyDive display over other apps.

Voice, speech and commands are the same code the classic window uses. This class replaces the parts of
JarvisApp that draw, so both windows behave alike.
"""

from __future__ import annotations

import ctypes
import itertools
import json
import queue
import sqlite3
import threading
import time
import webbrowser
from ctypes import wintypes
from pathlib import Path
from typing import Any

import jarvis_dive
import jarvis_gui
import jarvis_speech
from jarvis_agent import CLOUD_SERVICES, ai_set_by_environment, configure_ai, read_ai_settings
from jarvis_gui import SKILLS, JarvisApp, read_preferences
from jarvis_memory import Memory

UI = Path(__file__).parent / "ui"
WELCOME = ("Welcome back, sir.", "Loading all the systems.", "Systems are ready to use.")


class Channel:
    """Messages waiting for one page, which collects them in batches."""

    def __init__(self) -> None:
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue()

    def put(self, message: dict[str, Any]) -> None:
        self._queue.put(message)

    def take(self, wait: float = 20) -> list[dict[str, Any]]:
        try:
            batch = [self._queue.get(timeout=wait)]
        except queue.Empty:
            return []
        while True:
            try:
                batch.append(self._queue.get_nowait())
            except queue.Empty:
                return batch


class _NoButton:
    def configure(self, **_options: Any) -> None:
        """The page draws its own button from the voice state."""


class WebApp(JarvisApp):
    def __init__(self) -> None:
        self.page, self.hud = Channel(), Channel()
        self.window: Any = None
        self.display: Display | None = None
        self._ids = itertools.count(1)
        self._prompts: dict[int, tuple[threading.Event, list[Any], bool]] = {}
        self._jobs: queue.Queue[tuple[Any, tuple[Any, ...]] | None] = queue.Queue()
        self._timers: dict[Any, threading.Timer] = {}
        self.confirm_lock = threading.Lock()
        self.tts_lock = threading.Lock()
        self.voice_stop = threading.Event()
        self._interrupted = threading.Event()
        self.voice_thread = None
        self.voice_button = _NoButton()
        self.voice_state, self._voice_issue = "STOPPED", ""
        self.closed = self._greeted = self._in_chat = self._sending = False
        self._greeting = " ".join(WELCOME)
        self._cues, self._skipped = threading.Semaphore(0), threading.Event()
        self._last_reply, self._last_level = "", 0.0
        self.prefs = read_preferences()
        self.listen_on_open = self.prefs["autostart"]
        self.memory = Memory()
        self.assistant = self._new_assistant()
        threading.Thread(target=self._run_jobs, daemon=True).start()

    # Running work in order, as the classic window's event loop does

    def _run_jobs(self) -> None:
        while (job := self._jobs.get()) is not None:
            callback, arguments = job
            try:
                callback(*arguments)
            except Exception as exc:  # One failed update must not stop the rest.
                self.emit("notice", text=f"Something went wrong: {exc}")

    def _schedule(self, delay: int, callback: Any, *args: Any) -> bool:
        if self.closed:
            return False
        if delay:
            previous = self._timers.get(callback)
            if previous:
                previous.cancel()
            timer = self._timers[callback] = threading.Timer(delay / 1000, self._jobs.put, [(callback, args)])
            timer.daemon = True
            timer.start()
        else:
            self._jobs.put((callback, args))
        return True

    # Drawing

    def emit(self, kind: str, **data: Any) -> None:
        self.page.put({"type": kind, **data})

    def _append(self, speaker: str, message: str, warning: bool = False) -> None:
        if self.closed:
            return
        if speaker == "You":
            self._in_chat = True
        elif speaker == "Jarvis":
            self._last_reply = message
        self.emit("message", speaker=speaker, text=message, warning=warning)

    def _set_voice_state(self, state: str) -> None:
        self.voice_state = state
        self.emit("voice", state=state)

    def _set_sending(self, busy: bool) -> None:
        self._sending = busy
        self.emit("busy", on=busy)
        if not busy:
            self.show_memory()

    def _hear_level(self, level: float) -> None:
        now = time.monotonic()
        if now - self._last_level > .07:
            self._last_level = now
            self.emit("level", value=min(1, level / 2500))

    def _retry_notice(self) -> None:
        self.emit("notice", text="I couldn't hear that clearly. Please try again.")

    def _layout_voice_detail(self) -> None:
        pass

    def _refresh_ai(self) -> None:
        provider = self.assistant.provider
        self.assistant.local_dive = self.prefs["local_dive"]
        brain = getattr(provider, "service", None)
        self.emit("ai", enabled=provider.enabled, model=provider.model if provider.enabled else "",
                  name=brain.label if brain else "Ollama" if provider.enabled else "Built-in skills",
                  dive="engine" if jarvis_dive.available() else "basic",
                  dive_local=self.prefs["local_dive"] or not provider.enabled)

    def show_memory(self) -> None:
        try:
            self.emit("memory", facts=self.memory.facts(), reminders=self.memory.upcoming())
        except (OSError, sqlite3.Error):
            pass

    # The welcome

    def begin(self, staged: bool) -> None:
        """Greet the user. During the opening animation, the page cues each line."""
        if self.closed or self._greeted:
            return
        self._greeted = True
        self._append("Jarvis", self._greeting)
        threading.Thread(target=self._welcome if staged else self._greet_and_start_voice, daemon=True).start()

    def _welcome(self) -> None:
        problem = None
        for number, line in enumerate(WELCOME):
            self._cues.acquire(timeout=15)
            if self._skipped.is_set() or self.closed:
                break
            problem = self._speak(line)
            self.emit("welcome", line=number)
            if problem:
                self._append("Voice", problem, True)
                break
        if self.listen_on_open:
            self._schedule(0, self.start_voice)

    def cue(self) -> None:
        self._cues.release()

    def skip_welcome(self) -> None:
        self._skipped.set()
        self._interrupted.set()
        self._cues.release()

    def _speak(self, text: str) -> str | None:
        if not self.prefs["speech"]:
            return None
        self.emit("speaking", on=True)
        try:
            return super()._speak(text)
        finally:
            self.emit("speaking", on=False)

    # Asking the user

    def _prompt(self, channel: Channel, message: dict[str, Any], dive: bool = False, wait: float | None = 120) -> Any:
        if self.closed:
            return None
        number, done, answer = next(self._ids), threading.Event(), []
        with self.confirm_lock:
            self._prompts[number] = (done, answer, dive)
        channel.put({**message, "id": number})
        done.wait(wait)
        with self.confirm_lock:
            self._prompts.pop(number, None)
        channel.put({"type": "answered", "id": number})
        return answer[0] if answer else None

    def reply(self, number: int, value: Any) -> None:
        with self.confirm_lock:
            waiting = self._prompts.get(number)
            if waiting and not waiting[1]:
                waiting[1].append(value)
                waiting[0].set()

    def _release_prompts(self, dive_only: bool = False) -> None:
        with self.confirm_lock:
            for done, _, dive in self._prompts.values():
                if dive or not dive_only:
                    done.set()

    def _ask(self, dialog: Any, title: str, prompt: str) -> Any:
        self._restore_window()
        return self._prompt(self.page, {"type": "confirm", "text": prompt})

    def _confirm(self, prompt: str) -> bool:
        return self._ask(None, "", prompt) is True

    # SkyDive

    def _new_assistant(self):
        assistant = super()._new_assistant()
        assistant.hide_window, assistant.show_window = self._hide_window, self._show_window
        assistant.local_dive = self.prefs["local_dive"]
        assistant.watch_dive = self._watch_dive
        assistant.approve_dive = lambda request: self._ask_over_apps({**request, "type": "approval"}) is True
        assistant.answer_dive = lambda question: self._ask_over_apps({"type": "question", "question": question})
        return assistant

    def _hide_window(self) -> None:
        if self.window:
            self.window.minimize()
            time.sleep(.5)

    def _show_window(self) -> None:
        if self.display:
            self.display.hide()
        self._restore_window()

    def _restore_window(self) -> None:
        if self.window:
            self.window.restore()

    def _watch_dive(self, event: dict[str, Any]) -> None:
        self.emit("dive", event=event)
        self.hud.put(event)
        if event["type"] == "started" and self.display:
            self.display.show()
        elif event["type"] == "finished":
            self._release_prompts(dive_only=True)

    def _ask_over_apps(self, message: dict[str, Any]) -> Any:
        if self.display:
            self.display.interactive(True, typing=message["type"] == "question")
        try:
            return self._prompt(self.hud, message, dive=True, wait=None)
        finally:
            if self.display:
                self.display.interactive(False)

    # Commands from the page

    def send(self, text: str, dive: bool = False) -> None:
        text = text.strip()
        if not text or self.closed:
            return
        flying = self.assistant.dive
        if flying:  # SkyDive is running, so this changes its instructions.
            self._append("You", text)
            flying.correct(text)
            return
        if self._sending or self.voice_state == "PROCESSING":
            return
        self._append("You", text)
        self._set_sending(True)
        message = f"SkyDive: {text}" if dive else text
        threading.Thread(target=self._answer, args=(message, True), daemon=True).start()

    def toggle_mic(self) -> None:
        if self.voice_thread and self.voice_thread.is_alive():
            if not self.voice_stop.is_set():
                self.stop_voice()
        else:
            self.start_voice()

    def set_preference(self, key: str, value: bool) -> None:
        if key not in self.prefs or not isinstance(value, bool):
            return
        if key == "local_dive" and (self._sending or self.assistant.dive or self.voice_state == "PROCESSING"):
            self.emit("notice", text="Finish the current task before changing Private SkyDive.")
            return
        self.prefs[key] = value
        try:
            jarvis_gui.SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            jarvis_gui.SETTINGS_PATH.write_text(json.dumps(self.prefs), encoding="utf-8")
        except OSError:
            self.emit("notice", text="Jarvis couldn't save this setting. It lasts until you close Jarvis.")
        if key == "wake" and self.voice_thread and not self.voice_stop.is_set():
            self.stop_voice()  # The next start uses the new choice.
        self.emit("prefs", prefs=self.prefs)
        self._refresh_ai()

    def new_chat(self) -> bool:
        if self._sending or self.assistant.dive or self.voice_state == "PROCESSING":
            return False
        self.assistant = self._new_assistant()
        self._last_reply, self._in_chat = "", False
        self.emit("cleared")
        return True

    def save_ai(self, provider: str, key: str, model: str, url: str) -> str | None:
        if ai_set_by_environment():
            return "The JARVIS_AI_PROVIDER environment variable controls this. Remove it and restart Jarvis."
        if self._sending or self.assistant.dive:
            return "Wait for the current task to finish."
        problem = configure_ai(provider, key, model, url)
        if problem is None:
            self.assistant = self._new_assistant()
            self._refresh_ai()
        return problem

    def page_ready(self) -> dict[str, Any]:
        self._refresh_ai()
        self.show_memory()
        self.emit("voice", state=self.voice_state)
        if not self._greeted:
            threading.Thread(target=self._send_usage, daemon=True).start()
            self._schedule(4000, self._check_reminders)
        saved = read_ai_settings()
        return {
            "prefs": self.prefs,
            "skills": [{"name": name, "example": example} for _, name, example, _ in SKILLS],
            "services": [{"id": k, "name": s.label, "model": s.model, "variable": s.key_variable}
                         for k, s in CLOUD_SERVICES.items()],
            "ai": {k: saved[k] for k in ("provider", "model", "url")} | {"has_key": bool(saved["key"])},
        }

    def _send_usage(self) -> None:
        while not self.closed:
            self.emit("usage", **self._read_resource_usage())
            time.sleep(2)

    def _check_reminders(self) -> None:
        try:
            messages = self.memory.take_due()
        except (OSError, sqlite3.Error):
            messages = []
        for message in messages:
            self._append("Jarvis", message)
        if messages:
            if not self.assistant.dive:  # Never cover the app SkyDive is using.
                self._restore_window()
            self.show_memory()
            threading.Thread(target=self._speak, args=(". ".join(messages),), daemon=True).start()
        self._schedule(4000, self._check_reminders)

    def close(self) -> None:
        self.closed = True
        self.voice_stop.set()
        self._interrupted.set()
        if self.assistant.dive:
            self.assistant.dive.stop()
        for timer in self._timers.values():
            timer.cancel()
        self._release_prompts()
        self._jobs.put(None)


class Display:
    """SkyDive's window over other apps. Clicks fall through it, and it is left out of screenshots."""

    WIDTH, HEIGHT = 480, 236

    def __init__(self, window: Any) -> None:
        self.window = window
        self._handle = 0
        self._shown = False
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        self.user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        self.user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]

    def _style(self, passive: bool, typing: bool = False) -> None:
        through, tool, no_focus, layered = 0x20, 0x80, 0x08000000, 0x80000
        style = self.user32.GetWindowLongPtrW(self._handle, -20) | tool | layered
        style = style & ~0x40000  # Not in the taskbar.
        style = style | through if passive else style & ~through
        style = style & ~no_focus if typing else style | no_focus
        self.user32.SetWindowLongPtrW(self._handle, -20, style)
        self.user32.SetLayeredWindowAttributes(wintypes.HWND(self._handle), 0, 255, 2)

    def show(self) -> None:
        if not self._handle:
            self._handle = self.window.native.Handle.ToInt64()
            self.user32.SetWindowDisplayAffinity(wintypes.HWND(self._handle), 0x11)
            corners = ctypes.c_int(2)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(self._handle), 33, ctypes.byref(corners), 4)
        self.window.show()  # Through the toolkit, or the page inside is never drawn.
        self._style(passive=True)
        scale = self.user32.GetDpiForWindow(wintypes.HWND(self._handle)) / 96
        width, height = int(self.WIDTH * scale), int(self.HEIGHT * scale)
        left = (self.user32.GetSystemMetrics(0) - width) // 2
        # Above everything, shown without taking the keyboard.
        self.user32.SetWindowPos(self._handle, -1, left, int(14 * scale), width, height, 0x10 | 0x40)
        self._shown = True

    def interactive(self, on: bool, typing: bool = False) -> None:
        if self._shown:
            self._style(passive=not on, typing=on and typing)

    def hide(self) -> None:
        if self._shown:
            self._shown = False
            self.window.hide()


class PageApi:
    """Everything the main page may call."""

    def __init__(self, app: WebApp) -> None:
        self._app = app

    def ready(self):
        return self._app.page_ready()

    def poll(self):
        return self._app.page.take()

    def send(self, text, dive=False):
        self._app.send(str(text)[:4000], dive is True)

    def reply(self, number, value):
        self._app.reply(number, value)

    def stop_dive(self):
        if self._app.assistant.dive:
            self._app.assistant.dive.stop()

    def toggle_mic(self):
        self._app.toggle_mic()

    def begin(self, staged):
        self._app.begin(staged is True)

    def cue(self):
        self._app.cue()

    def skip_welcome(self):
        self._app.skip_welcome()

    def set_preference(self, key, value):
        self._app.set_preference(key, value)

    def new_chat(self):
        return self._app.new_chat()

    def save_ai(self, provider, key, model, url):
        return self._app.save_ai(str(provider), str(key), str(model), str(url))

    def open_link(self, url):
        if str(url).startswith("https://"):
            webbrowser.open(str(url))


class HudApi:
    """SkyDive's display can only collect messages and answer questions."""

    def __init__(self, app: WebApp) -> None:
        self._app = app

    def poll(self):
        return self._app.hud.take()

    def reply(self, number, value):
        self._app.reply(number, value)


def _dark_title_bar(window: Any) -> None:
    handle = wintypes.HWND(window.native.Handle.ToInt64())
    for attribute, value in ((20, 1), (35, 0x120B06), (36, 0xE8DFD8)):
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attribute, ctypes.byref(ctypes.c_int(value)), 4)


def _warm_voice() -> None:
    try:
        for line in WELCOME:
            jarvis_speech.make(line)
    except Exception:
        pass  # Speaking tries again, then uses the Windows voice.


def main() -> None:
    import webview

    app = WebApp()
    if app.prefs["speech"] and jarvis_speech.available():  # Made early, so the welcome isn't late.
        threading.Thread(target=_warm_voice, daemon=True).start()
    app.window = webview.create_window(
        "Jarvis", str(UI / "index.html"), js_api=PageApi(app), width=1400, height=800, min_size=(760, 600),
        background_color="#05080f", text_select=True)
    hud = webview.create_window(
        "SkyDive", str(UI / "hud.html"), js_api=HudApi(app), width=Display.WIDTH, height=Display.HEIGHT,
        frameless=True, easy_drag=False, hidden=True, focus=False, background_color="#0d1b26")
    app.display = Display(hud)
    app.window.events.shown += lambda: _dark_title_bar(app.window)

    def closing() -> None:
        app.close()
        hud.destroy()

    app.window.events.closing += closing
    webview.start()


if __name__ == "__main__":
    main()
