import io
import json
import os
import platform
import tempfile
import tkinter as tk
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import jarvis_agent as agent
import jarvis_gui as gui
import jarvis_memory


def reply(message):
    return io.BytesIO(json.dumps({"choices": [{"message": message}]}).encode("utf-8"))


def tool_call(name, arguments, **extra):
    return {"id": "call-1", "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)}, **extra}


class IsolatedSettings(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "Jarvis" / "ai.json"
        for p in (patch.object(agent, "AI_SETTINGS_PATH", self.path),
                  patch.object(jarvis_memory, "DB_PATH", Path(temp.name) / "jarvis.db"), patch.dict(os.environ)):
            p.start()
            self.addCleanup(p.stop)
        for name in ("JARVIS_AI_PROVIDER", "JARVIS_AI_MODEL", "JARVIS_AI_URL",
                     *(s.key_variable for s in agent.CLOUD_SERVICES.values())):
            os.environ.pop(name, None)


class CloudProviderTests(IsolatedSettings):
    def ask(self, responses, provider=None, query="What is 3 times 3?", confirm=None):
        provider = provider or agent.CloudProvider("gemini", key="secret")
        self.requests = []

        def send(request, timeout):
            self.requests.append(request)
            response = responses[len(self.requests) - 1]
            if isinstance(response, Exception):
                raise response
            return response

        with patch("jarvis_agent.urllib.request.urlopen", side_effect=send):
            return provider.respond(query, agent.build_tool_registry(), confirm)

    def bodies(self):
        return [json.loads(request.data) for request in self.requests]

    def test_runs_a_tool_and_returns_the_call_unchanged(self):
        call = tool_call("calculate", {"expression": "3 * 3"},
                         extra_content={"google": {"thought_signature": "abc"}})
        answer = self.ask([reply({"content": None, "tool_calls": [call]}), reply({"content": "It is 9."})])
        self.assertEqual(answer, "It is 9.")
        sent = self.bodies()[1]["messages"]
        self.assertEqual(sent[-2]["tool_calls"], [call])
        self.assertEqual(sent[-1], {"role": "tool", "tool_call_id": "call-1", "content": "9"})

    def test_key_is_sent_only_in_an_unredirected_header(self):
        self.ask([reply({"content": "Hi"})])
        request = self.requests[0]
        self.assertEqual(request.unredirected_hdrs["Authorization"], "Bearer secret")
        self.assertNotIn("Authorization", request.headers)
        self.assertNotIn("secret", request.full_url + request.data.decode())

    def test_unregistered_tools_and_bad_arguments_are_refused(self):
        bad = {"id": "call-2", "function": {"name": "calculate", "arguments": "{oops"}}
        self.ask([reply({"tool_calls": [tool_call("run_shell", {"command": "whoami"}), bad]}),
                  reply({"content": "I can't."})])
        results = [m["content"] for m in self.bodies()[1]["messages"] if m["role"] == "tool"]
        self.assertIn("not available", results[0])
        self.assertIn("not valid JSON", results[1])

    def test_screenshot_still_needs_confirmation(self):
        with patch("jarvis_agent._take_screenshot") as capture:
            self.ask([reply({"tool_calls": [tool_call("take_screenshot", {})]}), reply({"content": "OK"})],
                     confirm=lambda _prompt: False)
        capture.assert_not_called()

    def test_every_extra_tool_call_gets_a_result(self):
        calls = [dict(tool_call("tell_joke", {}), id=str(i)) for i in range(7)]
        self.ask([reply({"tool_calls": calls}), reply({"content": "Done"})])
        results = [m for m in self.bodies()[1]["messages"] if m["role"] == "tool"]
        self.assertEqual([m["tool_call_id"] for m in results], [str(i) for i in range(7)])
        self.assertIn("Skipped", results[-1]["content"])

    def test_long_history_never_starts_with_an_orphaned_tool_result(self):
        provider = agent.CloudProvider("gemini", key="secret")
        for _ in range(9):
            self.ask([reply({"tool_calls": [tool_call("tell_joke", {})]}), reply({"content": "Ha"})], provider)
        self.assertEqual([m["role"] for m in provider._messages[:2]], ["system", "user"])
        self.assertLessEqual(len(provider._messages), 19)

    def test_errors_are_explained_without_leaking_the_key(self):
        for code, body, expected in ((401, "bad key secret", "did not accept"),
                                     (400, "Please pass a valid API key", "did not accept"),
                                     (404, "", "could not find the model"), (429, "", "usage limit"),
                                     (503, "", "having problems"), (400, "secret", "HTTP 400")):
            with self.subTest(code=code, body=body):
                errors = [urllib.error.HTTPError("https://x", code, "", {}, io.BytesIO(body.encode())) for _ in range(3)]
                with patch("jarvis_agent.time.sleep"), self.assertRaises(agent.ProviderUnavailable) as caught:
                    self.ask(errors)
                self.assertIn(expected, str(caught.exception))
                self.assertNotIn("secret", str(caught.exception))

    def test_a_busy_service_is_retried_but_a_refusal_is_not(self):
        def error(code):
            return urllib.error.HTTPError("https://x", code, "", {}, io.BytesIO(b""))

        with patch("jarvis_agent.time.sleep"):
            self.assertEqual(self.ask([error(503), error(500), reply({"content": "Nine"})]), "Nine")
            self.assertEqual([b["model"] for b in self.bodies()],
                             ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash"])
            with self.assertRaises(agent.ProviderUnavailable):
                self.ask([error(401)])
            self.assertEqual(len(self.requests), 1)

    def test_used_up_default_model_hands_over_once(self):
        limit = lambda: urllib.error.HTTPError("https://x", 429, "limit", None, io.BytesIO(b"{}"))
        with patch("jarvis_agent.time.sleep"):
            provider = agent.CloudProvider("gemini", key="secret")
            self.assertEqual(self.ask([limit(), reply({"content": "Nine"})], provider), "Nine")
            self.assertEqual(self.bodies()[1]["model"], "gemini-3.5-flash-lite")
            with self.assertRaisesRegex(agent.ProviderUnavailable, "usage limit"):
                self.ask([limit(), limit()], agent.CloudProvider("gemini", key="secret"))
            self.assertEqual(len(self.requests), 2)
            with self.assertRaisesRegex(agent.ProviderUnavailable, "usage limit"):
                self.ask([limit()], agent.CloudProvider("gemini", "gemini-2.5-pro", key="secret"))

    def test_slow_default_model_hands_over_but_a_chosen_model_is_kept(self):
        with patch("jarvis_agent.time.sleep"):
            provider = agent.CloudProvider("gemini", key="secret")
            self.assertEqual(self.ask([TimeoutError(), reply({"content": "Nine"})], provider), "Nine")
            self.ask([reply({"content": "Nine"})], provider)  # Still busy, so don't wait for it again.
            self.assertEqual(self.bodies()[0]["model"], "gemini-3.5-flash-lite")
            chosen = agent.CloudProvider("gemini", "gemini-2.5-pro", key="secret")
            with self.assertRaisesRegex(agent.ProviderUnavailable, "too long"):
                self.ask([TimeoutError()], chosen)

    def test_failure_after_an_action_does_not_repeat_it_locally(self):
        agent.save_ai_settings("custom", "m", "https://example.com/v1", "")
        os.environ["JARVIS_AI_KEY"] = "secret"
        assistant = agent.JarvisAssistant()
        responses = [reply({"tool_calls": [tool_call("open_app", {"app": "notepad"})]}),
                     urllib.error.URLError("offline")]
        with patch("jarvis_agent.urllib.request.urlopen", side_effect=responses), \
                patch("jarvis_agent.subprocess.Popen") as popen:
            answer = assistant.handle("open notepad")
        popen.assert_called_once()
        self.assertIn("Opened notepad.", answer)
        self.assertIn("stopped before it finished", answer)

    def test_offline_service_falls_back_to_local_skills(self):
        os.environ.update(JARVIS_AI_PROVIDER="gemini", GEMINI_API_KEY="secret")
        with patch("jarvis_agent.urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            answer = agent.JarvisAssistant().handle("calculate 2 + 2")
        self.assertIn("not reachable", answer)
        self.assertTrue(answer.endswith("4"))

    def test_key_is_not_sent_over_plain_http(self):
        provider = agent.CloudProvider("custom", "m", "http://example.com/v1", "secret")
        with self.assertRaises(agent.ProviderUnavailable):
            self.ask([], provider)
        self.assertEqual(self.requests, [])
        self.assertIsNone(agent.check_ai_url("http://127.0.0.1:1234/v1"))


class SettingsTests(IsolatedSettings):
    @unittest.skipUnless(platform.system() == "Windows", "keys are encrypted by Windows")
    def test_saved_key_is_encrypted_and_loads_again(self):
        agent.save_ai_settings("openai", "", "", "sk-secret")
        self.assertNotIn("sk-secret", self.path.read_text(encoding="utf-8"))
        provider = agent.load_provider()
        self.assertEqual((provider._key, provider.model), ("sk-secret", "gpt-6-luna"))

    def test_environment_overrides_saved_choice(self):
        os.environ["OPENAI_API_KEY"] = "k"
        agent.save_ai_settings("openai")
        self.assertIsInstance(agent.load_provider(), agent.CloudProvider)
        os.environ["JARVIS_AI_PROVIDER"] = ""
        self.assertFalse(agent.load_provider().enabled)

    def test_damaged_settings_turn_ai_off(self):
        self.path.parent.mkdir(parents=True)
        for text in ("{", "[]", '{"provider": 3}', '{"provider": "openai", "key": "junk"}'):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(agent.read_ai_settings()["key"], "")
            agent.load_provider()


@unittest.skipUnless(platform.system() == "Windows", "keys are encrypted by Windows")
class SetupDialogTests(IsolatedSettings):
    def setUp(self):
        super().setUp()
        try:
            root = self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable ({exc})")
        root.attributes("-alpha", 0)
        prefs = self.path.parent.parent / "preferences.json"
        prefs.write_text('{"speech":false,"autostart":false}', encoding="utf-8")
        for p in (patch.object(gui, "SETTINGS_PATH", prefs), patch.object(gui.JarvisApp, "_launch_session")):
            p.start()
            self.addCleanup(p.stop)
        self.app = gui.JarvisApp(root)
        self.addCleanup(self.app.close)
        root.update()

    def open(self):
        self.app._show("settings")
        self.root.update()
        self.app.ai_button.invoke()
        self.root.update()
        return self.app.ai_dialog

    def test_choose_change_and_turn_off_a_service(self):
        app = self.app
        self.assertEqual(app.mode_label["text"], "Local mode")
        dialog = self.open()
        dialog.service.set("Google Gemini")
        dialog.save_button.invoke()
        self.assertEqual(dialog.error["text"], "Enter your API key.")
        dialog.key.set("secret")
        dialog.save_button.invoke()
        self.assertEqual(app.mode_label["text"], "Google Gemini")
        self.assertEqual(app.assistant.provider._key, "secret")

        dialog = self.open()
        self.assertEqual(dialog.key.get(), "")
        dialog.model.set("other-model")
        dialog.save_button.invoke()
        self.assertEqual((app.assistant.provider._key, app.assistant.provider.model), ("secret", "other-model"))

        dialog = self.open()
        dialog.service.set("OpenAI")
        self.assertEqual(dialog.model.get(), "")
        dialog.save_button.invoke()
        self.assertEqual(dialog.error["text"], "Enter your API key.")
        dialog.service.set(dialog.OFF)
        dialog.save_button.invoke()
        self.assertEqual(app.mode_label["text"], "Local mode")
        self.assertEqual(agent.read_ai_settings()["key"], "")

    def test_saved_key_is_not_reused_for_a_new_custom_address(self):
        agent.save_ai_settings("custom", "m", "https://one.example/v1", "secret")
        dialog = self.open()
        dialog.url.set("https://two.example/v1")
        dialog.save_button.invoke()
        self.assertIn("key again", dialog.error["text"])
        self.assertEqual(agent.read_ai_settings()["url"], "https://one.example/v1")

    def test_setup_fits_the_smallest_window(self):
        self.app._show("settings")
        self.root.geometry("720x560")
        self.root.update()
        app = self.app
        app.assistant.provider = agent.CloudProvider("openrouter", key="k")
        app._refresh_ai()
        app._set_voice_state("PROCESSING")
        self.root.update()
        for widget in (app.ai_button, app.ai_status, app.visualizer_caption, app.shortcuts):
            self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth(), widget)
            self.assertGreaterEqual(widget.winfo_height(), 15, widget)


if __name__ == "__main__":
    unittest.main()
