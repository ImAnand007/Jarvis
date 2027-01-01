"""Desktop window and command callbacks for the older Jarvis launchers."""

from pathlib import Path
import sys
import tkinter as tk
from tkinter import simpledialog


# jarvis_main.py can be launched directly from this subdirectory.
PROJECT = Path(__file__).resolve().parents[2]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

from jarvis_agent import ToolError
from jarvis_gui import JarvisApp


class ChatInterface(JarvisApp):
    def __init__(self, master, response_handler=None, width=1180, height=760):
        self._handler = response_handler
        self.legacy = response_handler is not None
        self._streaming = False
        super().__init__(master, width, height)

    def _respond(self, message):
        if self._handler is None:
            return super()._respond(message)
        self._handler("goodbye" if self._is_goodbye(message) else message, [], self)

    def _is_goodbye(self, message):
        return super()._is_goodbye(message) or (
            self.legacy and message.lower().strip() in {"go to sleep", "exit", "quit", "stop"}
        )

    def ask_follow_up(self, question):
        # A command may need a name or confirmation. Never start a second microphone.
        answer = self._ask(simpledialog.askstring, "Jarvis", question)
        if not answer or not answer.strip():
            raise ToolError("Request cancelled.")
        self.add_user_message(answer.strip())
        return answer.strip().lower()

    def add_user_message(self, text):
        self._schedule(0, self._append, "You", str(text))

    def add_assistant_message(self, text):
        self._schedule(0, self._append, "Jarvis", str(text))

    def start_stream(self):
        self._schedule(0, self._start_stream_ui)

    def _start_stream_ui(self):
        self._append("Jarvis", "")
        self.chat.mark_set("reply", "end-2c")
        self._streaming = True

    def stream_assistant_token(self, token):
        self._schedule(0, self._insert_token, token)

    def _insert_token(self, token):
        if self._streaming:
            self.chat.configure(state="normal")
            self.chat.insert("reply", token, "body")
            self.chat.configure(state="disabled")
            self.chat.see("end")
            self._last_reply += token

    def finalize_stream(self):
        self._schedule(0, self._end_stream_ui)

    def _end_stream_ui(self):
        self._streaming = False
        self.chat.mark_unset("reply")


class AIAssistantUI:
    def __init__(self, response_handler=None, title="Jarvis · Desktop assistant",
                 width=1180, height=760):
        self._handler = response_handler
        self._title = title
        self._win_w, self._win_h = width, height

    def run(self):
        self._root = tk.Tk()
        self.chat = ChatInterface(self._root, self._handler, self._win_w, self._win_h)
        self._root.title(self._title)
        self._root.mainloop()


if __name__ == "__main__":
    AIAssistantUI().run()
