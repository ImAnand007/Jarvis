"""The spoken welcome and Jarvis's own voice, without sound."""

import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import jarvis_gui
import jarvis_speech as speech
import jarvis_web as web


def bare_app():
    app = web.WebApp.__new__(web.WebApp)
    app.closed = app._greeted = False
    app._greeting = " ".join(web.WELCOME)
    app._cues, app._skipped, app._interrupted = threading.Semaphore(0), threading.Event(), threading.Event()
    app._append, app._schedule, app.emit, app.start_voice = Mock(), Mock(), Mock(), Mock()
    app._speak = Mock(return_value=None)
    app.listen_on_open = True
    return app


class WelcomeTests(unittest.TestCase):
    def test_each_line_waits_for_its_cue_then_the_microphone_starts(self):
        app = bare_app()
        worker = threading.Thread(target=app._welcome)
        worker.start()
        app._schedule.assert_not_called()
        for _ in web.WELCOME:
            app.cue()
        worker.join(5)
        self.assertEqual([c.args[0] for c in app._speak.call_args_list], list(web.WELCOME))
        self.assertEqual([c.kwargs["line"] for c in app.emit.call_args_list], [0, 1, 2])
        app._schedule.assert_called_once_with(0, app.start_voice)

    def test_skipping_stops_speech_but_still_starts_the_microphone(self):
        app = bare_app()
        app.cue()
        app._speak.side_effect = lambda _line: app.skip_welcome()
        app._welcome()
        self.assertEqual(app._speak.call_count, 1)
        self.assertTrue(app._interrupted.is_set())
        app._schedule.assert_called_once_with(0, app.start_voice)

    def test_greets_once(self):
        app = bare_app()
        with patch("jarvis_web.threading.Thread") as thread:
            app.begin(True)
            app.begin(False)
        thread.assert_called_once()
        app._append.assert_called_once_with("Jarvis", app._greeting)


class VoiceTests(unittest.TestCase):
    def speaker(self):
        app = jarvis_gui.JarvisApp.__new__(jarvis_gui.JarvisApp)
        app.prefs, app.closed, app._speech_count = {"speech": True}, False, 0
        app.tts_lock, app._interrupted = threading.Lock(), threading.Event()
        return app

    def test_uses_jarvis_voice_and_falls_back_to_windows(self):
        app, windows = self.speaker(), Mock()
        windows.init.return_value.getProperty.return_value = []
        with patch.dict(sys.modules, {"pyttsx3": windows}), patch.object(speech, "available", return_value=True):
            with patch.object(speech, "say") as say:
                self.assertIsNone(app._speak("Hello"))
                say.assert_called_once()
                windows.init.assert_not_called()
            with patch.object(speech, "say", side_effect=OSError("no device")):
                self.assertIsNone(app._speak("Hello"))
                windows.init.return_value.say.assert_called_once_with("Hello")
        self.assertFalse(app._speaking)

    def test_long_replies_are_split_without_losing_words(self):
        text = "First one. " + "word " * 200 + "end! See https://example.com/a?b=c now"
        parts = speech.sentences(text)
        self.assertTrue(all(len(p) <= 240 for p in parts))
        self.assertEqual(" ".join(parts).count("word"), 200)
        self.assertNotIn("https", " ".join(parts))
        self.assertEqual(speech.sentences("It is 11:40 AM on Friday, December 25, 2026."),
                         ["It is 11:40 AM on Friday,", "December 25, 2026."])
        self.assertEqual(speech.sentences("It costs ₹1,500 crore."), ["It costs 1,500 crore rupees."])

    def test_playback_stops_when_interrupted_and_closes_the_device(self):
        audio, stopped = Mock(), threading.Event()
        stream = audio.PyAudio.return_value.open.return_value
        stream.write.side_effect = lambda _data: stopped.set()
        with patch.dict(sys.modules, {"pyaudio": audio}), patch.object(speech, "make", return_value=(b"\0" * 48000, 24000)):
            self.assertTrue(speech.say("One. Two. Three.", stopped.is_set))
        self.assertEqual(stream.write.call_count, 1)
        stream.close.assert_called_once()
        audio.PyAudio.return_value.terminate.assert_called_once()


if __name__ == "__main__":
    unittest.main()
