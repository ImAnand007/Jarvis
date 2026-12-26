"""SkyDive mode: runs the SkyDive engine, with Jarvis's AI choosing each step.

The engine (skydive/, in Rust) looks at the screen, checks every action against the live desktop and
moves the mouse. This file passes its questions to the AI and to the user. The engine's safety rules
are its own: nothing here can approve an action for the user.
"""

from __future__ import annotations

import ctypes
import json
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable

ENGINE = Path(__file__).parent / "skydive" / "bin" / "skydive-bridge.exe"
CHOOSING = """You operate a Windows computer for the user by choosing one action at a time. Each turn you get the
user's request, a log of what has happened, the controls Windows reports, and a screenshot of the screen as it is now.
Reply by calling the act tool exactly once.

- The log lists what you have already done. Work out what is left and do only that. Do not repeat a step that worked,
  and do not clear or undo your own correct work.
- Take the fewest steps. Enter text, numbers and sums all at once with type_text instead of clicking keys one by one.
  For example, with Calculator in front, type 7*8= in one step, then read the result.
- If the app you need is already the active window, use it. Do not open it again.
- Prefer element_id from the controls list. Use x and y only for things that are not listed.
- If the last action did not have the expected result, try something different instead of repeating it.
- To open an app, use open_app with its Start menu name.
- Text goes to the focused control. Click a field first if it is not focused. A line break presses Enter.
- Use wait only when something is visibly loading.
- Use complete only when the screenshot shows the request is done, and say plainly what was done or what the result is.
  If it cannot be done, use give_up and say why.
- Use ask_user when the request is ambiguous in a way that matters, or when a password, a verification code, a CAPTCHA
  or payment details are needed. Never type those yourself.
"""
CLICKS = {"click": "left", "double_click": "double", "right_click": "right"}
_TEXT, _NUMBER = {"type": "string"}, {"type": "integer"}
ACT_TOOL = {"type": "function", "function": {
    "name": "act", "description": "Do one thing on the computer, or tell the user something.",
    "parameters": {"type": "object", "required": ["action", "expected", "sensitive"], "properties": {
        "action": {"type": "string", "enum": [
            *CLICKS, "scroll", "type_text", "press_keys", "open_app", "wait", "say", "ask_user", "complete", "give_up"]},
        "element_id": {**_NUMBER, "description": "Id from the controls list, for clicks and scroll."},
        "x": {**_NUMBER, "description": "Only without element_id."},
        "y": {**_NUMBER, "description": "Only without element_id."},
        "label": {**_TEXT, "description": "What the target is, such as: Save button."},
        "text": {**_TEXT, "description": "Text to type, app name, message, question, summary or reason."},
        "keys": {**_TEXT, "description": "For press_keys, such as ctrl+s."},
        "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
        "amount": {**_NUMBER, "description": "Scroll notches, or milliseconds to wait."},
        "expected": {**_TEXT, "description": "What the screen should show afterwards."},
        "sensitive": {"type": "boolean", "description": (
            "True for anything that sends, publishes, buys, deletes, installs, signs in, shares data or changes settings.")},
    }}}}


class DiveProblem(Exception):
    """SkyDive couldn't run; the message is for the user."""


def available() -> bool:
    return ENGINE.is_file()


def screen_locked() -> bool:
    """Whether Windows shows the lock screen or a sign-in, where nothing may be done or sent to an AI."""
    if not hasattr(ctypes, "windll"):
        return False
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.OpenInputDesktop.restype = user.GetForegroundWindow.restype = kernel.OpenProcess.restype = ctypes.c_void_p
    desktop = user.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not desktop:
        return True  # The secure desktop is in front.
    user.CloseDesktop(ctypes.c_void_p(desktop))
    number = ctypes.c_ulong()
    user.GetWindowThreadProcessId(ctypes.c_void_p(user.GetForegroundWindow()), ctypes.byref(number))
    process = kernel.OpenProcess(0x1000, False, number)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return False
    try:
        path, size = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
        found = kernel.QueryFullProcessImageNameW(ctypes.c_void_p(process), 0, path, ctypes.byref(size))
        return bool(found) and path.value.lower().endswith("\\lockapp.exe")
    finally:
        kernel.CloseHandle(ctypes.c_void_p(process))


def _whole(value: Any) -> int | None:
    try:
        return None if value is None or isinstance(value, bool) else int(value)
    except (TypeError, ValueError):
        return None


def to_engine(arguments: dict[str, Any]) -> dict[str, Any]:
    """Turn the model's flat tool call into the engine's action."""
    kind, text = arguments.get("action"), str(arguments.get("text") or "")
    element = _whole(arguments.get("element_id"))
    target = {"element_id": element, "x": None if element is not None else _whole(arguments.get("x")),
              "y": None if element is not None else _whole(arguments.get("y")),
              "label": str(arguments.get("label") or "")}
    amount = _whole(arguments.get("amount"))
    if kind in CLICKS:
        action = {"type": "click", "target": target, "kind": CLICKS[kind]}
    elif kind == "scroll":
        action = {"type": "scroll", "target": target, "direction": arguments.get("direction") or "down",
                  "notches": max(1, min(20, amount or 3))}
    elif kind == "press_keys":
        action = {"type": "press_keys", "keys": [k for k in str(arguments.get("keys") or "").split("+") if k.strip()]}
    elif kind == "wait":
        action = {"type": "wait", "ms": max(100, min(10_000, amount or 1000))}
    else:
        name = {"type_text": "text", "open_app": "name", "say": "text", "ask_user": "question",
                "complete": "summary", "give_up": "reason"}.get(str(kind))
        if name is None:
            return {"error": "that action does not exist"}
        action = {"type": kind, name: text}
    # Anything but a clear "false" counts as sensitive.
    return {"action": action, "expected": str(arguments.get("expected") or ""),
            "sensitive": arguments.get("sensitive") is not False}


def outcome_text(outcome: dict[str, Any]) -> str:
    status = outcome.get("status")
    if status == "completed":
        return outcome.get("summary") or "Done."
    if status == "gave_up":
        return f"I couldn't finish: {outcome.get('reason')}"
    if status == "limit_reached":
        return f"{outcome.get('reason')}. Say “continue” to go on."
    if status == "stopped":
        return ("You took over, so I stopped. Say “continue” when you want me to go on."
                if outcome.get("reason") == "takeover" else "Stopped. Say “continue” to go on.")
    return str(outcome.get("error") or "SkyDive stopped unexpectedly.")


class Dive:
    """One task. Create a new one to continue, with the history of the last."""

    def __init__(
        self,
        goal: str,
        decide: Callable[[str, str, str], dict[str, Any]] | None,
        approve: Callable[[dict[str, Any]], bool],
        answer: Callable[[str], str | None],
        watch: Callable[[dict[str, Any]], Any] = lambda _event: None,
        grid: bool = True,
        ask_always: bool = False,
        history: list[str] | None = None,
        command: list[str] | None = None,
    ) -> None:
        self.goal, self.decide, self.approve, self.answer, self.watch = goal, decide, approve, answer, watch
        self.grid, self.ask_always = grid, ask_always
        self.history = list(history or [])
        self.outcome: dict[str, Any] = {}
        self._command = command or [str(ENGINE)]
        self._process: subprocess.Popen[str] | None = None
        self._write = threading.Lock()

    def _send(self, message: dict[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None:
            return
        try:
            with self._write:
                process.stdin.write(json.dumps(message) + "\n")
                process.stdin.flush()
        except (OSError, ValueError):
            pass  # It has ended, which run() reports.

    def stop(self) -> None:
        self._send({"type": "stop"})

    def correct(self, text: str) -> None:
        self._send({"type": "correct", "text": text})

    def run(self) -> str:
        try:
            self._process = subprocess.Popen(
                self._command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            raise DiveProblem(f"SkyDive's engine couldn't start: {exc}") from exc
        process = self._process
        try:
            self._send({"type": "start", "goal": self.goal, "local": self.decide is None, "grid": self.grid,
                        "rules": {"autonomy": "ask_always" if self.ask_always else "ask_risky"},
                        "history": self.history})
            for line in process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                self._handle(message)
        finally:
            # Closing stdin tells the engine to let go of the mouse, even if this side failed.
            try:
                process.stdin.close()
            except OSError:
                pass
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            process.stdout.close()
        return outcome_text(self.outcome)

    def _handle(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if kind in ("decide", "approval", "question"):
            # Answered on another thread, so Stop still works while the AI or the user is thinking.
            threading.Thread(target=self._reply, args=(kind, message), daemon=True).start()
            return
        if kind == "history":
            self.history = message["history"]
            return
        if kind == "finished":
            self.outcome = message["outcome"]
        self.watch(message)

    def _reply(self, kind: str, message: dict[str, Any]) -> None:
        value: Any = None
        try:
            if kind == "decide":
                value = self.decide(CHOOSING + "\n" + message["system"], message["prompt"], message["picture"])
            elif kind == "approval":
                value = self.approve(message) is True
            else:
                value = self.answer(message["question"])
        except Exception as exc:
            value = {"error": str(exc), "fatal": True} if kind == "decide" else None
        self._send({"type": "reply", "id": message["id"], "value": value})
