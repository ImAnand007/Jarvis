import sys
import threading
import types
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from jarvis_gui import COLORS, JarvisApp


class ImmediateThread:
    def __init__(self, target, daemon=True):
        self.target = target

    def start(self):
        self.target()


class RecordingEvent(threading.Event):
    def __init__(self):
        super().__init__()
        self.clear_count = 0

    def clear(self):
        self.clear_count += 1
        super().clear()


class StartupLifecycleTests(unittest.TestCase):
    def test_launch_greets_once_then_schedules_voice_start(self):
        app = JarvisApp.__new__(JarvisApp)
        app.closed = False
        app._greeted = False
        app._greeting = "Hello, Jarvis."
        app._append = Mock()
        app._speak = Mock(return_value=None)
        app._schedule = Mock(return_value=True)
        app.start_voice = Mock()

        with patch("jarvis_gui.threading.Thread", ImmediateThread):
            app._launch_session()
            app._launch_session()

        app._append.assert_called_once_with("Jarvis", "Hello, Jarvis.")
        app._speak.assert_called_once_with("Hello, Jarvis.")
        app._schedule.assert_called_once_with(0, app.start_voice)
        app.start_voice.assert_not_called()

    def test_explicit_start_clears_stop_event_and_never_duplicates_listener(self):
        class HeldThread:
            def __init__(self, target, daemon=True):
                self.target = target
                self.daemon = daemon
                self.started = False

            def start(self):
                self.started = True

            def is_alive(self):
                return self.started

        app = JarvisApp.__new__(JarvisApp)
        app.voice_stop = RecordingEvent()
        app.voice_stop.set()
        app.voice_thread = None
        app.voice_button = Mock()
        app._append = Mock()
        app._schedule = Mock(return_value=True)
        app._set_voice_state = Mock()
        app._voice_loop = Mock()
        created_threads = []

        def create_thread(target, daemon=True):
            thread = HeldThread(target, daemon)
            created_threads.append(thread)
            return thread

        with patch("jarvis_gui.threading.Thread", side_effect=create_thread):
            app.start_voice()
            self.assertFalse(app.voice_stop.is_set())
            app.start_voice()

        self.assertEqual(app.voice_stop.clear_count, 1)
        app._voice_loop.assert_not_called()
        self.assertEqual(len(created_threads), 1)
        self.assertTrue(app.voice_stop.is_set())
        self.assertTrue(app.voice_thread.daemon)


class GoodbyeLifecycleTests(unittest.TestCase):
    def test_goodbye_is_spoken_before_stop_and_does_not_restart_listener(self):
        app = JarvisApp.__new__(JarvisApp)
        app.assistant = Mock()
        app.assistant.handle.return_value = "Goodbye! I'll stop listening now."
        app.assistant.is_goodbye.return_value = True
        app.voice_stop = RecordingEvent()
        app._schedule = Mock(return_value=True)
        app._speak = Mock(side_effect=lambda _text: self.assertFalse(app.voice_stop.is_set()))
        app.ai_status = Mock()
        app.send_button = Mock()
        app._confirm = Mock()

        app._answer("goodbye", stop_after_response=True)

        self.assertTrue(app.voice_stop.is_set())
        self.assertEqual(app.voice_stop.clear_count, 0)
        app._speak.assert_called_once_with("Goodbye! I'll stop listening now.")
        scheduled_callbacks = [call.args[1] for call in app._schedule.call_args_list]
        self.assertNotIn(app.start_voice, scheduled_callbacks)

    def test_voice_loop_exits_after_goodbye_without_another_listen(self):
        class FakeRecognizer:
            def __init__(self):
                self.listen_count = 0
                self.pause_threshold = 0

            def adjust_for_ambient_noise(self, _source, duration):
                pass

            def listen(self, _source, timeout, phrase_time_limit):
                self.listen_count += 1
                return object()

            def recognize_google(self, _audio, language):
                return "goodbye"

        class FakeMicrophone:
            def __enter__(self):
                return object()

            def __exit__(self, *_args):
                return False

        recognizer = FakeRecognizer()
        fake_sr = types.SimpleNamespace(
            Recognizer=lambda: recognizer,
            Microphone=FakeMicrophone,
            WaitTimeoutError=type("WaitTimeoutError", (Exception,), {}),
            UnknownValueError=type("UnknownValueError", (Exception,), {}),
            RequestError=type("RequestError", (Exception,), {}),
        )
        app = JarvisApp.__new__(JarvisApp)
        app.voice_stop = RecordingEvent()
        app.closed = False
        app._schedule = Mock(return_value=True)
        app._answer = Mock(side_effect=lambda _query, stop_after_response: app.voice_stop.set())

        with patch.dict(sys.modules, {"speech_recognition": fake_sr}):
            app._voice_loop()

        self.assertEqual(recognizer.listen_count, 1)
        app._answer.assert_called_once_with("goodbye", stop_after_response=True)
        self.assertTrue(app.voice_stop.is_set())
        scheduled_callbacks = [call.args[1] for call in app._schedule.call_args_list]
        self.assertNotIn(app.start_voice, scheduled_callbacks)


class NetworkFailureLifecycleTests(unittest.TestCase):
    def test_offline_state_is_visible_in_voice_status(self):
        app = JarvisApp.__new__(JarvisApp)
        app.voice_state_label = Mock()
        app.state_dot = Mock()
        app.state_indicator = "state-dot"
        app.visualizer_caption = Mock()
        app._draw_visualizer = Mock()

        app._set_voice_state("OFFLINE")

        self.assertEqual(app.voice_state, "OFFLINE")
        app.voice_state_label.configure.assert_called_once_with(text="OFFLINE", fg=COLORS["warning"])
        app.visualizer_caption.configure.assert_called_once_with(
            text="VOICE CHANNEL  /  OFFLINE",
            fg=COLORS["warning"],
        )

    def test_google_dns_failure_reports_offline_once_and_stops_listening(self):
        request_error = type("RequestError", (Exception,), {})

        class FakeRecognizer:
            def __init__(self):
                self.listen_count = 0

            def adjust_for_ambient_noise(self, _source, duration):
                pass

            def listen(self, _source, timeout, phrase_time_limit):
                self.listen_count += 1
                return object()

            def recognize_google(self, _audio, language):
                raise request_error("[Errno 11001] getaddrinfo failed")

        class FakeMicrophone:
            def __enter__(self):
                return object()

            def __exit__(self, *_args):
                return False

        recognizer = FakeRecognizer()
        fake_sr = types.SimpleNamespace(
            Recognizer=lambda: recognizer,
            Microphone=FakeMicrophone,
            WaitTimeoutError=type("WaitTimeoutError", (Exception,), {}),
            UnknownValueError=type("UnknownValueError", (Exception,), {}),
            RequestError=request_error,
        )
        app = JarvisApp.__new__(JarvisApp)
        app.voice_stop = RecordingEvent()
        app.voice_thread = None
        app.closed = False
        app.voice_button = Mock()
        app._set_voice_state = Mock()
        app._append = Mock()
        callbacks = []
        app._schedule = lambda delay, callback, *args: callbacks.append((callback, args)) or True

        with patch.dict(sys.modules, {"speech_recognition": fake_sr}):
            app._voice_loop()

        failures = [(callback, args) for callback, args in callbacks if callback == app._voice_failed]
        self.assertEqual(len(failures), 1)
        self.assertEqual(recognizer.listen_count, 1)
        failure_callback, failure_args = failures[0]
        failure_callback(*failure_args)

        self.assertTrue(app.voice_stop.is_set())
        self.assertEqual(app._set_voice_state.call_args.args[0], "OFFLINE")
        app.voice_button.configure.assert_any_call(text="VOICE OFFLINE…", state="disabled")
        app.voice_button.configure.assert_any_call(text="START LISTENING", state="normal")
        app._append.assert_called_once()
        self.assertIn("internet or DNS", app._append.call_args.args[1])
        self.assertIn("typed chat remains available", app._append.call_args.args[1])


class ResourceMonitorTests(unittest.TestCase):
    def test_reads_cpu_memory_disk_and_battery_percentages(self):
        memory = SimpleNamespace(percent=46.5, total=16 * 1024 ** 3)
        battery = SimpleNamespace(percent=82.0)
        fake_psutil = SimpleNamespace(
            cpu_percent=lambda interval=None: 23.5,
            virtual_memory=lambda: memory,
            disk_usage=lambda _path: SimpleNamespace(percent=68.2),
            sensors_battery=lambda: battery,
        )
        app = JarvisApp.__new__(JarvisApp)

        with patch("jarvis_gui.psutil", fake_psutil):
            usage = app._read_resource_usage()
            total_memory = app._total_memory_gb()

        self.assertEqual(usage, {"cpu": 23.5, "memory": 46.5, "disk": 68.2, "battery": 82.0})
        self.assertEqual(total_memory, 16.0)

    def test_unavailable_battery_is_reported_without_hiding_other_metrics(self):
        fake_psutil = SimpleNamespace(
            cpu_percent=lambda interval=None: 23,
            virtual_memory=lambda: SimpleNamespace(percent=46),
            disk_usage=lambda _path: SimpleNamespace(percent=68),
            sensors_battery=lambda: None,
        )
        app = JarvisApp.__new__(JarvisApp)

        with patch("jarvis_gui.psutil", fake_psutil):
            usage = app._read_resource_usage()

        self.assertEqual(usage, {"cpu": 23.0, "memory": 46.0, "disk": 68.0, "battery": None})

    def test_close_cancels_the_resource_refresh_callback(self):
        app = JarvisApp.__new__(JarvisApp)
        app.closed = False
        app.voice_stop = threading.Event()
        app._visualizer_job = None
        app._resource_job = "resource-refresh"
        app.confirm_lock = threading.Lock()
        app.pending_confirmations = set()
        app.root = Mock()

        app.close()

        app.root.after_cancel.assert_called_once_with("resource-refresh")
        app.root.destroy.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
