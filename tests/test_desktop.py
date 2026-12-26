"""Exercise the real Tk controls without starting audio or contacting a provider."""

import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

import jarvis_gui as gui
import jarvis_memory


class DesktopTests(unittest.TestCase):
    def setUp(self):
        try:
            root = self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable ({exc})")
        root.attributes("-alpha", 0)
        self.errors = []
        root.report_callback_exception = lambda *args: self.errors.append(args)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.settings = Path(temp.name) / "preferences.json"
        self.settings.write_text('{"speech":false,"autostart":false}', encoding="utf-8")
        for p in (patch.object(gui, "SETTINGS_PATH", self.settings),
                  patch.object(jarvis_memory, "DB_PATH", Path(temp.name) / "jarvis.db"),
                  patch.dict(os.environ, {"JARVIS_AI_PROVIDER": ""}),
                  patch.object(gui.JarvisApp, "_launch_session")):
            p.start()
            self.addCleanup(p.stop)
        self.app = gui.JarvisApp(root)
        self.addCleanup(self.app.close)
        root.update()
        self.app._voice_stopped()

    def tearDown(self):
        self.root.update()
        self.assertEqual(self.errors, [])

    def assert_visible(self, widget):
        self.assertTrue(widget.winfo_ismapped(), widget)
        for axis, extent in (("x", "width"), ("y", "height")):
            pos = getattr(widget, "winfo_root" + axis)() - getattr(self.root, "winfo_root" + axis)()
            size = getattr(widget, "winfo_" + extent)()
            self.assertGreaterEqual(pos, 0)
            self.assertGreaterEqual(size, widget.winfo_reqwidth() if extent == "width" else 15)
            self.assertLessEqual(pos + size, getattr(self.root, "winfo_" + extent)())

    def test_composer_and_page_controls_fit_short_and_wide_windows(self):
        app = self.app
        for width, height in ((720, 560), (960, 560), (1180, 760)):
            self.root.geometry(f"{width}x{height}")
            for page, nav in app.nav.items():
                with self.subTest(width=width, page=page):
                    nav.invoke()
                    self.root.update()
                    self.assertTrue(nav.active)
                    self.assertEqual(app.current, page)
                    self.assertEqual(app._compact, width < 960)
                    for control in (app.entry, app.voice_button, app.send_button, app.notice):
                        self.assert_visible(control)
                    if page == "assistant":
                        for action in app.quick_actions:
                            self.assert_visible(action)
                    if page == "settings":
                        self.assert_visible(app.shortcuts)
                    if width >= 960:
                        self.assert_visible(app._resource_widgets["battery"][0])

    def test_shortcut_selects_example_and_asks_before_replacing_draft(self):
        app = self.app
        app.quick_actions[1].invoke()
        self.assertEqual(app.entry.get(), "Calculate 24 * 7")
        self.assertEqual(app.entry.index("sel.first"), len("Calculate "))
        self.assertEqual(app.entry.index("sel.last"), len(app.entry.get()))
        self.assertFalse(app._in_chat)
        app.nav["device"].invoke()
        app.nav["assistant"].invoke()
        with patch.object(gui.messagebox, "askyesno", return_value=False) as replace:
            app.quick_actions[0].invoke()
        replace.assert_called_once()
        self.assertEqual(app.entry.get(), "Calculate 24 * 7")

    def test_all_skill_examples_route_to_their_intended_commands(self):
        app = self.app
        tools = ("get_weather", "calculate", "search_web", "get_news", "get_time",
                 "wikipedia_summary", "open_app", "tell_joke", "open_site", "take_screenshot",
                 "set_reminder", "use_computer")
        calls = []

        def execute(name, arguments, *args):
            if name == "open_site" and arguments["site"] == "notepad":
                raise gui.ToolError("Not a site")
            calls.append(name)
            return "OK"

        with patch.object(app.assistant.registry, "execute", side_effect=execute):
            for _, _, template, _ in app.skills:
                app.draft.set("")
                app._prefill(template)
                app.assistant.handle(app.entry.get())
        self.assertEqual(calls, list(tools))

    def test_pointer_click_collapses_and_restores_sidebar_and_preserves_draft(self):
        app = self.app
        self.root.geometry("1060x700")
        self.root.update()
        app.draft.set("My message")
        for expected in (78, 236):
            app.menu.event_generate("<ButtonPress-1>", x=12, y=10)
            app.menu.event_generate("<ButtonRelease-1>", x=12, y=10)
            self.root.update()
            self.assertEqual(app.sidebar.winfo_width(), expected)
            self.assertEqual(app.draft.get(), "My message")

    def test_keyboard_navigation_and_send_use_the_local_worker(self):
        app = self.app
        app.nav["skills"].invoke()
        # Consecutive transparent Tk roots do not automatically inherit key focus.
        app.nav["skills"].focus_force()
        self.root.update()
        app.nav["skills"].event_generate("<Control-l>")
        self.root.update()
        self.assertEqual(app.current, "assistant")
        app.draft.set("Calculate 24 * 7")
        app.entry.event_generate("<Return>")
        self.assertTrue(app._sending)
        self.assertTrue(app.send_button.disabled)
        app.draft.set("Unsent")
        app.send_button.invoke()

        def finished():
            if app._sending:
                self.root.after(20, finished)
            else:
                self.root.quit()

        timeout = self.root.after(3000, self.root.quit)
        self.root.after(20, finished)
        self.root.mainloop()
        self.root.after_cancel(timeout)
        self.assertFalse(app._sending)
        self.assertEqual(app._last_reply, "168")
        self.assertEqual(app.chat.get("1.0", "end").count("Calculate 24 * 7"), 1)
        self.assertTrue(app.thread.winfo_ismapped())
        self.assertEqual(app.draft.get(), "Unsent")
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as copy:
            app.copy_button.invoke()
            copy.assert_called_once_with("168")
        with patch.object(gui.messagebox, "askyesno", side_effect=[False, True]):
            app.reset_button.invoke()
            self.assertTrue(app._in_chat)
            app.reset_button.invoke()
        self.root.update()
        self.assertTrue(app.home.winfo_ismapped())
        self.assertEqual(app.draft.get(), "")
        self.assertEqual(app._last_reply, "")
        self.assertTrue(app.copy_button.disabled)

    def test_preferences_sync_header_and_settings_and_skip_audio(self):
        app = self.app
        with patch.object(app, "_schedule") as schedule, patch.object(app, "start_voice") as start:
            app._greet_and_start_voice()
        schedule.assert_not_called()
        start.assert_not_called()
        app.speaker.invoke()
        self.assertTrue(app.toggles["speech"].active)
        app.toggles["motion"].invoke()
        self.assertFalse(app.visualizer.motion)
        self.assertEqual(gui.read_preferences(), {"speech": True, "motion": False, "intro": True, "autostart": False, "wake": True, "local_dive": False})
        self.settings.write_text('{"motion": "no", "speech": false, "unused": true}', encoding="utf-8")
        self.assertEqual(gui.read_preferences(), {"speech": False, "motion": True, "intro": True, "autostart": True, "wake": True, "local_dive": False})

    def test_offline_retry_is_available_without_losing_typed_message(self):
        app = self.app
        app.draft.set("A draft")
        app._voice_failed("Transcription is unavailable.", "OFFLINE")
        self.assertIn("offline", app.notice["text"])
        self.assertFalse(app.voice_button.disabled)
        self.assertEqual(app.draft.get(), "A draft")
        with patch.object(gui.threading, "Thread") as worker:
            app.voice_button.invoke()
            worker.assert_called_once_with(target=app._voice_loop, daemon=True)
            worker.return_value.start.assert_called_once()
        self.assertFalse(app.voice_stop.is_set())
        self.assertEqual(app._voice_issue, "")

    def test_cancel_during_greeting_prevents_automatic_listening(self):
        app = self.app
        app.listen_on_open = True
        app._set_voice_state("STARTING")
        with patch.object(app, "start_voice") as start:
            app.voice_button.invoke()
            app._greet_and_start_voice()
            self.root.update()
            start.assert_not_called()
        self.assertEqual(app.voice_state, "STOPPED")

    def test_mute_halts_playback_and_disconnects_the_speech_callback(self):
        app = self.app
        app.prefs["speech"] = True
        fake_tts = Mock()
        engine = fake_tts.init.return_value
        engine.getProperty.return_value = []

        def playback():
            app.prefs["speech"] = False
            on_word = engine.connect.call_args.args[1]
            on_word(name="test", location=2, length=4)
            engine.stop.assert_called_once()

        engine.runAndWait.side_effect = playback
        with patch.dict(sys.modules, {"pyttsx3": fake_tts}), patch("jarvis_speech.available", return_value=False):
            self.assertIsNone(app._speak("A simulated reply"))
        engine.disconnect.assert_called_once_with(engine.connect.return_value)
        self.assertFalse(app._speaking)


if __name__ == "__main__":
    unittest.main()
