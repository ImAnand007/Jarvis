import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import jarvis_memory
from jarvis_agent import JarvisAssistant, OllamaProvider, ToolError, build_tool_registry


def setUpModule():
    temp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temp.cleanup)
    isolated = patch.object(jarvis_memory, "DB_PATH", Path(temp.name) / "jarvis.db")
    isolated.start()
    unittest.addModuleCleanup(isolated.stop)


class ArithmeticTests(unittest.TestCase):
    def setUp(self):
        self.registry = build_tool_registry()

    def test_calculates_only_basic_arithmetic(self):
        self.assertEqual(self.registry.execute("calculate", {"expression": "3 * (4 + 2)"}), "18")

    def test_rejects_python_expressions(self):
        with self.assertRaises(ToolError):
            self.registry.execute(
                "calculate",
                {"expression": "__import__('os').system('whoami')"},
            )

    def test_rejects_unbounded_exponents(self):
        with self.assertRaises(ToolError):
            self.registry.execute("calculate", {"expression": "2 ** 100"})


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = build_tool_registry()

    def test_rejects_unregistered_tools_and_extra_arguments(self):
        with self.assertRaises(ToolError):
            self.registry.execute("run_shell", {"command": "whoami"})
        with self.assertRaises(ToolError):
            self.registry.execute("open_app", {"app": "notepad", "path": "arbitrary.exe"})

    def test_screenshot_is_cancelled_without_confirmation(self):
        result = self.registry.execute("take_screenshot", {}, lambda _prompt: False)
        self.assertEqual(result, "Cancelled; no change was made.")

    def test_screenshot_requires_a_confirmation_callback(self):
        result = self.registry.execute("take_screenshot", {})
        self.assertEqual(result, "Cancelled; no change was made.")

    def test_search_returns_parsed_results_without_opening_a_browser(self):
        html = (
            '<a class="result__a" href="https://example.com">Example <b>result</b></a>'
            '<a class="result__snippet">A useful summary.</a>'
        )
        with patch("jarvis_agent._http_text", return_value=html):
            result = self.registry.execute("search_web", {"query": "example"})
        self.assertIn("https://example.com", result)
        self.assertIn("A useful summary.", result)

    def test_command_prompt_is_not_an_approved_app(self):
        with self.assertRaises(ToolError):
            self.registry.execute("open_app", {"app": "command prompt"})


class LocalAssistantTests(unittest.TestCase):
    def test_greeting_and_local_fallback_work_without_ai(self):
        with patch.dict(os.environ, {"JARVIS_AI_PROVIDER": ""}):
            assistant = JarvisAssistant()
            self.assertEqual(assistant.handle("hello"), "Hello! I'm ready to help. Ask for help to see my built-in skills.")
            self.assertIn("AI is optional", assistant.handle("tell me about quantum computing"))

    def test_help_lists_available_local_skills(self):
        with patch.dict(os.environ, {"JARVIS_AI_PROVIDER": ""}):
            response = JarvisAssistant().handle("help")
        self.assertIn("weather/news", response)
        self.assertIn("confirmed screenshot", response)

    def test_goodbye_is_deterministic_and_does_not_call_ai(self):
        with patch.dict(
            os.environ,
            {"JARVIS_AI_PROVIDER": "ollama", "JARVIS_OLLAMA_MODEL": "test-model"},
        ):
            assistant = JarvisAssistant()
            with patch.object(assistant.provider, "respond") as respond:
                self.assertEqual(
                    assistant.handle("Goodbye, Jarvis!"),
                    "Goodbye! I'll stop listening now.",
                )
        respond.assert_not_called()


class OptionalProviderTests(unittest.TestCase):
    def test_ollama_can_call_only_registered_tools(self):
        responses = [
            {"message": {"role": "assistant", "tool_calls": [
                {"function": {"name": "calculate", "arguments": {"expression": "3 * 3"}}}
            ]}},
            {"message": {"role": "assistant", "content": "The result is 9."}},
        ]
        encoded_responses = [
            io.BytesIO(json.dumps(response).encode("utf-8"))
            for response in responses
        ]
        with patch.dict(
            os.environ,
            {"JARVIS_AI_PROVIDER": "ollama", "JARVIS_OLLAMA_MODEL": "test-model"},
        ):
            provider = OllamaProvider()
            with patch("jarvis_agent.urllib.request.urlopen", side_effect=encoded_responses):
                result = provider.respond("What is 3 times 3?", build_tool_registry(), None)
        self.assertEqual(result, "The result is 9.")

    def test_unavailable_ollama_falls_back_to_local_skills(self):
        with patch.dict(
            os.environ,
            {"JARVIS_AI_PROVIDER": "ollama", "JARVIS_OLLAMA_MODEL": "test-model"},
        ):
            assistant = JarvisAssistant()
            with patch(
                "jarvis_agent.urllib.request.urlopen",
                side_effect=urllib.error.URLError("connection refused"),
            ):
                response = assistant.handle("hello")
        self.assertIn("AI unavailable", response)
        self.assertIn("Hello!", response)


if __name__ == "__main__":
    unittest.main()
