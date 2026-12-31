"""Memory, reminders, PC controls, n8n, screen questions, Pilot and voice, without touching the real PC."""

import io
import json
import os
import tempfile
import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import jarvis_agent as agent
import jarvis_memory
import jarvis_pilot as pilot
import jarvis_skills as skills
import jarvis_system as system
import jarvis_voice as voice

NOW = datetime(2026, 12, 24, 15, 0)


class Isolated(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "Jarvis" / "jarvis.db"
        for p in (patch.object(jarvis_memory, "DB_PATH", self.db),
                  patch.object(agent, "AI_SETTINGS_PATH", Path(temp.name) / "ai.json"),
                  patch.dict(os.environ, {"JARVIS_AI_PROVIDER": ""})):
            p.start()
            self.addCleanup(p.stop)


class TimeTests(unittest.TestCase):
    def test_understands_common_times(self):
        for text, expected in (
            ("in 20 minutes", (24, 15, 20)), ("in an hour", (24, 16, 0)), ("in half an hour", (24, 15, 30)),
            ("at 7", (24, 19, 0)), ("at 7:30 pm", (24, 19, 30)), ("at 7 am", (25, 7, 0)), ("at 2", (25, 2, 0)),
            ("tomorrow at 9", (25, 9, 0)), ("at 9 am tomorrow", (25, 9, 0)), ("tonight at 8", (24, 20, 0)),
            ("at 12 am", (25, 0, 0)), ("2026-12-25 09:00", (25, 9, 0)), ("at 18:15", (24, 18, 15)),
        ):
            with self.subTest(text=text):
                due = jarvis_memory.parse_when(text, NOW)
                self.assertEqual((due.day, due.hour, due.minute), expected)

    def test_rejects_past_and_unclear_times(self):
        for text in ("2020-01-01 09:00", "at 25", "at 13 pm", "later", "today at 9 am", ""):
            with self.subTest(text=text), self.assertRaises(jarvis_memory.MemoryProblem):
                jarvis_memory.parse_when(text, NOW)


class MemoryTests(Isolated):
    def test_reading_creates_no_file(self):
        memory = jarvis_memory.Memory()
        self.assertEqual((memory.facts(), memory.take_due()), ([], []))
        self.assertFalse(self.db.exists())

    def test_facts_survive_a_restart_and_can_be_forgotten(self):
        jarvis_memory.Memory().remember("I park on level 3")
        memory = jarvis_memory.Memory()
        self.assertEqual(memory.facts(), ["I park on level 3"])
        memory.forget("park")
        self.assertEqual(memory.facts(), [])

    def test_secrets_are_not_stored(self):
        for text in ("my password is hunter2", "card 4111 1111 1111 1111"):
            with self.assertRaises(jarvis_memory.MemoryProblem):
                jarvis_memory.Memory().remember(text)

    def test_reminder_is_delivered_once(self):
        memory = jarvis_memory.Memory()
        memory.add_reminder("stretch", "in 20 minutes")
        self.assertEqual(memory.take_due(), [])
        later = datetime.now() + timedelta(hours=2)
        self.assertIn("Reminder: stretch (it was due", memory.take_due(later)[0])
        self.assertEqual(memory.take_due(later), [])

    def test_poll_skips_reminders_another_session_finished_after_the_read(self):
        poller, other = jarvis_memory.Memory(), jarvis_memory.Memory()
        poller.add_reminder("stretch", "in 1 minute")
        poller.add_reminder("walk", "in 2 minutes")
        poller.add_reminder("call home", "in 3 minutes")
        snapshot = poller._pending()
        now = datetime.now()
        self.assertEqual(other.take_due(now + timedelta(minutes=1)), ["Reminder: stretch"])
        other.cancel_reminder("walk")

        # Resume the first poll with the rows it read before the other session ran.
        with patch.object(poller, "_pending", return_value=snapshot):
            self.assertEqual(poller.take_due(now + timedelta(minutes=3)), ["Reminder: call home"])

    def test_cancellation_does_not_report_success_if_delivery_won(self):
        commands, poller = jarvis_memory.Memory(), jarvis_memory.Memory()
        commands.add_reminder("stretch", "in 1 minute")
        snapshot = commands._pending()
        self.assertEqual(poller.take_due(datetime.now() + timedelta(minutes=1)), ["Reminder: stretch"])
        with patch.object(commands, "_pending", return_value=snapshot):
            with self.assertRaises(jarvis_memory.MemoryProblem):
                commands.cancel_reminder("stretch")


class CommandTests(Isolated):
    def test_plain_commands_reach_the_right_skill(self):
        for query, expected in {
            "Remind me to call Mom in 20 minutes.": ("set_reminder", {"text": "call Mom", "when": "in 20 minutes"}),
            "remind me at 7 pm to check the weather": ("set_reminder", {"when": "at 7 pm", "text": "check the weather"}),
            "remember that I like tea": ("remember", {"fact": "I like tea"}),
            "volume 40%": ("set_volume", {"action": "set", "level": 40}),
            "turn the volume down": ("set_volume", {"action": "down"}),
            "increase brightness": ("set_brightness", {"action": "up"}),
            "unmute": ("set_volume", {"action": "unmute"}), "next song": ("media_control", {"action": "next"}),
            "lock my pc": ("lock_pc", {}), "shutdown": ("power", {"action": "shutdown"}),
            "cancel shutdown": ("power", {"action": "cancel"}), "battery level": ("system_status", {}),
            "run workflow Daily report": ("manage_workflow", {"action": "run", "name": "Daily report"}),
            "What's on my screen?": ("look_at_screen", {"question": "What's on my screen"}),
            "Pilot mode. Open Notepad": ("use_computer", {"task": "Open Notepad"}),
        }.items():
            with self.subTest(query=query):
                self.assertEqual(skills.match(query), expected)

    def test_ordinary_sentences_are_left_alone(self):
        for query in ("play chess with me", "what is memory foam", "why did my pc restart yesterday",
                      "tell me about volume pricing", "lock picking history", "what time is it"):
            self.assertIsNone(skills.match(query), query)

    def test_reminder_words_do_not_trigger_help_or_weather(self):
        answer = agent.JarvisAssistant().handle("remind me to help check the weather in 5 minutes")
        self.assertIn("I'll remind you to help check the weather", answer)

    def test_power_needs_a_yes_but_cancel_does_not(self):
        assistant = agent.JarvisAssistant()
        with patch.object(system.subprocess, "run", return_value=Mock(returncode=0)) as run:
            self.assertIn("Cancelled", assistant.handle("shut down", lambda _p: False))
            run.assert_not_called()
            assistant.handle("shut down", lambda _p: True)
            self.assertEqual(run.call_args.args[0], ["shutdown", "/s", "/t", "20"])
            assistant.handle("cancel shutdown")
            self.assertEqual(run.call_args.args[0], ["shutdown", "/a"])

    def test_instant_commands_skip_the_ai(self):
        os.environ.update(JARVIS_AI_PROVIDER="gemini", GEMINI_API_KEY="k")
        assistant = agent.JarvisAssistant()
        assistant.provider.respond = Mock(return_value="AI")
        with patch.object(system, "_speakers") as speakers:
            speakers.return_value.GetMasterVolumeLevelScalar.return_value = .95
            self.assertEqual(assistant.handle("volume up"), "Volume is at 100 percent.")
        assistant.provider.respond.assert_not_called()
        self.assertEqual(assistant.handle("remember that I like tea"), "AI")

    def test_ai_receives_saved_facts_but_history_does_not_repeat_them(self):
        jarvis_memory.Memory().remember("I like tea")
        os.environ.update(JARVIS_AI_PROVIDER="gemini", GEMINI_API_KEY="k")
        assistant = agent.JarvisAssistant()
        response = io.BytesIO(b'{"choices":[{"message":{"content":"Hi"}}]}')
        with patch("jarvis_agent.urllib.request.urlopen", return_value=response) as send:
            assistant.handle("hello")
        self.assertIn("I like tea", json.loads(send.call_args.args[0].data)["messages"][0]["content"])
        self.assertNotIn("I like tea", assistant.provider._messages[0]["content"])


class ScreenTests(Isolated):
    def test_private_skydive_never_falls_back_to_sharing_window_text(self):
        os.environ.update(JARVIS_AI_PROVIDER="gemini", GEMINI_API_KEY="k")
        assistant = agent.JarvisAssistant()
        assistant.local_dive = True
        confirm = Mock(return_value=True)
        with patch.object(skills.jarvis_dive, "available", return_value=False), patch.object(skills, "Pilot") as pilot:
            with self.assertRaisesRegex(agent.ToolError, "Private SkyDive"):
                assistant.handle("SkyDive: add two numbers", confirm)
            pilot.assert_not_called()
            confirm.assert_not_called()

    def test_a_locked_pc_is_never_shown_to_the_ai(self):
        os.environ.update(JARVIS_AI_PROVIDER="gemini", GEMINI_API_KEY="k")
        with patch.object(skills.jarvis_dive, "available", return_value=True), \
                patch.object(skills.jarvis_dive, "screen_locked", return_value=True), \
                patch.object(skills.jarvis_dive, "Dive") as dive:
            with self.assertRaisesRegex(agent.ToolError, "locked"):
                agent.JarvisAssistant().handle("SkyDive: add two numbers", Mock(return_value=True))
        dive.assert_not_called()

    def test_private_approval_does_not_grant_cloud_screenshots(self):
        os.environ.update(JARVIS_AI_PROVIDER="gemini", GEMINI_API_KEY="k")
        assistant = agent.JarvisAssistant()
        assistant.local_dive = True
        confirm = Mock(side_effect=[True, False])
        with patch.object(skills.jarvis_dive, "available", return_value=True), \
                patch.object(skills.jarvis_dive, "screen_locked", return_value=False), \
                patch.object(skills.jarvis_dive, "Dive") as dive:
            dive.return_value.run.return_value = "Done"
            assistant.handle("SkyDive: add two numbers", confirm)
            assistant.local_dive = False
            assistant.handle("SkyDive: add two numbers", confirm)
            self.assertEqual(dive.call_count, 1)
        self.assertIn("stay on this PC", confirm.call_args_list[0].args[0])
        self.assertIn("Gemini", confirm.call_args_list[1].args[0])

    def test_needs_ai(self):
        with self.assertRaisesRegex(agent.ToolError, "needs AI"):
            agent.JarvisAssistant().handle("what's on my screen", lambda _p: True)

    def test_cloud_picture_is_approved_once_and_window_is_restored(self):
        os.environ.update(JARVIS_AI_PROVIDER="openrouter", OPENROUTER_API_KEY="k")
        assistant = agent.JarvisAssistant()
        assistant.hide_window, assistant.show_window = Mock(), Mock()
        confirm = Mock(return_value=False)
        run = lambda: assistant.registry.execute("look_at_screen", {"question": "What is this?"}, confirm)
        reply = lambda *a, **k: io.BytesIO(b'{"choices":[{"message":{"content":"A cat"}}]}')
        with patch.object(skills, "capture_screen", return_value=b"jpeg") as capture, \
                patch("jarvis_agent.urllib.request.urlopen", side_effect=reply) as send:
            run()
            capture.assert_not_called()
            confirm.return_value = True
            self.assertEqual((run(), run()), ("A cat", "A cat"))
        self.assertEqual(confirm.call_count, 2)
        self.assertIn("OpenRouter", confirm.call_args.args[0])
        self.assertEqual(assistant.show_window.call_count, 2)
        body = json.loads(send.call_args.args[0].data)
        self.assertEqual(body["model"], "nvidia/nemotron-3.5-super-vl:free")
        self.assertNotIn("tools", body)


class FakeDesktop:
    def __init__(self, screen, focused=None):
        self.screen, self.focus, self.done, self.stop = screen, focused, [], False

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        pass

    def check_stop(self):
        if self.stop:
            raise pilot.Stopped

    def snapshot(self):
        return self.screen

    def front(self):
        return self.screen.handle

    def activate(self, _handle):
        return True

    def launch(self, _app, start):
        return start()

    def focused(self):
        return self.focus

    def pause_watch(self):
        self.done.append("pause")

    def resume_watch(self):
        self.done.append("resume")

    def click(self, element, _handle, double=False):
        self.done.append(("click", element.name))

    def press(self, combo):
        self.done.append(("press", combo))

    def paste(self, text):
        self.done.append(("paste", text))

    def scroll(self, _screen, down):
        self.done.append(("scroll", down))


class PilotTests(unittest.TestCase):
    def fly(self, steps, elements=(), title="App", process="app.exe", focused=None, allow=False, task="task"):
        self.desktop = FakeDesktop(pilot.Screen(1, title, process, list(elements)), focused)
        self.asked, self.seen, self.opened = [], [], []
        steps = iter([*steps, {"action": "done", "text": "Finished."}])

        def ask(messages, _tools):
            self.seen.append(messages[1]["content"])
            return [("step", next(steps))]

        def confirm(prompt):
            self.asked.append(prompt)
            return allow

        return pilot.Pilot(ask, confirm, lambda app: f"Opened {app}.", self.opened.append, self.desktop, 0).run(task)

    def test_clicks_harmless_controls_without_asking(self):
        self.assertEqual(self.fly([{"action": "click", "element": 1}], [pilot.Element("Seven", "button")]), "Finished.")
        self.assertEqual((self.desktop.done, self.asked), ([("click", "Seven")], []))

    def test_risky_button_needs_a_yes(self):
        for name in ("Send", "Delete file", "Buy now", "Don't save", "Sign out"):
            for allow in (False, True):
                with self.subTest(name=name, allow=allow):
                    self.fly([{"action": "click", "element": 1}], [pilot.Element(name, "button")], allow=allow)
                    self.assertEqual(len(self.asked), 1)
                    self.assertEqual(("click", name) in self.desktop.done, allow)

    def test_never_types_in_password_boxes(self):
        box = pilot.Element("Password", "text box", password=True)
        self.fly([{"action": "type", "element": 1, "text": "x"}, {"action": "type", "text": "x"}], [box], focused=box,
                 allow=True)
        self.assertEqual(self.desktop.done, [])

    def test_enter_asks_in_a_message_box_but_not_in_search(self):
        for name, asks in (("Message Sam", 1), ("Address and search bar", 0)):
            self.fly([{"action": "press", "text": "enter"}], focused=pilot.Element(name, "text box"))
            self.assertEqual(len(self.asked), asks)
            self.assertEqual(("press", "enter") in self.desktop.done, not asks)

    def test_blocked_windows_are_neither_described_nor_operated(self):
        for title, process in (("x", "powershell.exe"), ("x", "WindowsTerminal.exe"), ("My Bank - Chrome", "chrome.exe")):
            self.fly([{"action": "click", "element": 1}, {"action": "press", "text": "enter"}],
                     [pilot.Element("Balance 500", "button")], title, process, allow=True)
            self.assertEqual(self.desktop.done, [])
            self.assertNotIn("Balance 500", "".join(self.seen))

    def test_nothing_is_typed_if_another_window_takes_over(self):
        box = pilot.Element("Search", "text box")
        with patch.object(FakeDesktop, "front", side_effect=[1, 2]):
            self.fly([{"action": "type", "element": 1, "text": "hello"}], [box], focused=box)
        self.assertEqual(self.desktop.done, [("click", "Search")])

    def test_dangerous_keys_and_bad_numbers_are_refused(self):
        self.fly([{"action": "press", "text": "alt+f4"}, {"action": "press", "text": "ctrl+enter"},
                  {"action": "click", "element": 9}, {"action": "click"}, {"action": "explode"}], allow=True)
        self.assertEqual(self.desktop.done, [])
        self.assertIn("NOT DONE", self.seen[-1])

    def test_unfamiliar_sites_need_a_yes(self):
        self.fly([{"action": "open_url", "text": "https://youtube.com"},
                  {"action": "open_url", "text": "https://evil.example/?q=secret"},
                  {"action": "open_url", "text": "file:///C:/x"}], task="open youtube")
        self.assertEqual(self.opened, ["https://youtube.com"])
        self.assertEqual(len(self.asked), 1)

    def test_user_can_stop_and_runs_are_limited(self):
        steps = [{"action": "scroll", "text": "down"}] * 50
        self.assertIn("20 steps", self.fly(steps))
        self.desktop.stop = True
        flight = pilot.Pilot(lambda *_a: [("step", steps[0])], Mock(), Mock(), Mock(), self.desktop, 0)
        self.assertIn("You have control", flight.run("x"))


class N8nTests(unittest.TestCase):
    FLOWS = [{"id": "a1", "name": "Daily report", "active": True}, {"id": "b2", "name": "Backup", "active": False}]

    def call(self, *arguments, nodes=()):
        self.requests = []

        def send(request, timeout):
            self.requests.append((request.get_method(), request.selector, request.unredirected_hdrs))
            body = ({"data": self.FLOWS} if "?limit=100" in request.selector else
                    {"nodes": list(nodes)} if request.selector.endswith("/a1") else {})
            return nullcontext(io.BytesIO(json.dumps(body).encode()))

        with patch.dict(os.environ, {"N8N_API_KEY": "key", "N8N_URL": "http://localhost:5678"}), \
                patch.object(system.urllib.request, "urlopen", side_effect=send):
            return system.N8n().manage(*arguments)

    def test_activate_uses_the_public_endpoint(self):
        self.assertEqual(self.call("activate", "backup"), "Backup is now on.")
        self.assertEqual(self.requests[-1][:2], ("POST", "/api/v1/workflows/b2/activate"))

    def test_run_uses_the_webhook_without_the_api_key(self):
        hook = {"type": "n8n-nodes-base.webhook", "parameters": {"path": "daily", "httpMethod": "POST"}}
        self.assertEqual(self.call("run", "daily", nodes=[hook]), "Started Daily report.")
        self.assertEqual(self.requests[-1], ("POST", "/webhook/daily", {}))
        with self.assertRaisesRegex(system.SystemProblem, "no Webhook trigger"):
            self.call("run", "daily")


class VoiceTests(unittest.TestCase):
    def test_wake_word_is_removed_from_the_command(self):
        for text in ("Hey Jarvis, what time is it?", "jarvis what time is it?", "what time is it?"):
            self.assertEqual(voice.strip_wake_word(text), "what time is it?")

    def record(self, levels):
        source = iter(levels)
        return voice.record_command(lambda: bytes([next(source, 0)]), lambda c: c[0] * 10, 50, lambda: False)

    def test_recording_ends_after_a_pause(self):
        self.assertEqual(len(self.record([0] * 5 + [100] * 10 + [0] * 100)), 28)

    def test_silence_records_nothing(self):
        self.assertEqual(self.record([]), b"")


if __name__ == "__main__":
    unittest.main()
