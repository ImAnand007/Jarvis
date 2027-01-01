import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "jarvis2.0.py"
SPEC = importlib.util.spec_from_file_location("jarvis2_legacy_test", SCRIPT_PATH)
legacy = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = legacy
SPEC.loader.exec_module(legacy)


class LegacyVoiceLifecycleTests(unittest.TestCase):
    def setUp(self):
        legacy._voice_stop_event.clear()

    def test_goodbye_exits_main_loop_before_another_listen(self):
        with (
            patch.object(legacy, "wish"),
            patch.object(legacy, "takecommand", return_value="go to sleep") as takecommand,
            patch.object(legacy, "speak") as speak,
        ):
            legacy.main()

        takecommand.assert_called_once_with()
        speak.assert_called_once_with("Goodbye sir. Have a great day. Jarvis going offline.")
        self.assertTrue(legacy._voice_stop_event.is_set())

    def test_set_stop_event_prevents_microphone_setup(self):
        legacy._voice_stop_event.set()
        with patch.object(legacy.sr, "Recognizer") as recognizer:
            self.assertEqual(legacy.takecommand(), "none")
        recognizer.assert_not_called()


def small_pdf(*texts):
    """A tiny PDF with one line of text on each page."""
    count = len(texts)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(count))
    parts = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(texts):
        stream = f"BT /F1 18 Tf 40 100 Td ({text}) Tj ET"
        parts.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents {5 + 2 * i} 0 R "
                     "/Resources << /Font << /F1 3 0 R >> >> >>")
        parts.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    data, places = b"%PDF-1.4\n", []
    for number, part in enumerate(parts, 1):
        places.append(len(data))
        data += f"{number} 0 obj\n{part}\nendobj\n".encode()
    table = "".join(f"{place:010d} 00000 n \n" for place in places)
    end = (f"xref\n0 {len(parts) + 1}\n0000000000 65535 f \n{table}"
           f"trailer\n<< /Size {len(parts) + 1} /Root 1 0 R >>\nstartxref\n{len(data)}\n%%EOF\n")
    return data + end.encode()


class LegacyPdfTests(unittest.TestCase):
    def read(self, content, answer):
        with tempfile.TemporaryDirectory() as folder:
            before = os.getcwd()
            os.chdir(folder)
            try:
                if content is not None:
                    Path("py3.pdf").write_bytes(content)
                with patch.object(legacy, "speak") as speak, patch("builtins.input", return_value=answer):
                    legacy.pdf_reader()
            finally:
                os.chdir(before)
        return [call.args[0].strip() for call in speak.call_args_list]

    def test_reads_the_page_that_was_asked_for(self):
        book = small_pdf("First page", "Second page")
        self.assertEqual(self.read(book, "1")[-1], "First page")
        self.assertEqual(self.read(book, "2")[-1], "Second page")

    def test_dashboard_asks_for_the_pdf_page_in_the_window(self):
        book = small_pdf("First page", "Second page")
        with patch.object(legacy, "_active_ui") as ui:
            ui.ask_follow_up.return_value = "2"
            self.assertEqual(self.read(book, "1")[-1], "Second page")
            ui.ask_follow_up.assert_called_once_with("Total pages: 2. Please enter the page number.")

    def test_a_page_outside_the_book_is_explained(self):
        book = small_pdf("Only page")
        for answer in ("0", "-1", "2"):
            self.assertEqual(self.read(book, answer)[-1], "Please choose a page from 1 to 1.")

    def test_a_missing_or_broken_file_is_reported(self):
        for content in (None, b"not a pdf"):
            self.assertEqual(self.read(content, "1"), ["Sorry sir, I could not read the PDF."])


class LegacyUiResolutionTests(unittest.TestCase):
    def test_ui_import_resolves_to_existing_local_source(self):
        expected = PROJECT_ROOT / "New folder" / "files" / "ai_assistant_ui.py"
        resolved = Path(sys.modules["ai_assistant_ui"].__file__).resolve()

        self.assertTrue(legacy.UI_AVAILABLE)
        self.assertTrue(expected.is_file())
        self.assertEqual(resolved, expected.resolve())
        self.assertIsNotNone(legacy.AIAssistantUI)


if __name__ == "__main__":
    unittest.main()
