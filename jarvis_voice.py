"""Offline voice input: the “Hey Jarvis” wake word and speech-to-text, both on this PC."""

from __future__ import annotations

import os
import re
from collections import deque
from pathlib import Path
from typing import Callable

RATE, CHUNK = 16000, 1280  # 80 ms pieces, the size the wake word model expects.
MODELS = Path(__file__).parent / "models"
THRESHOLD = .5
_WAKE_WORDS = re.compile(r"^\W*(?:(?:hey|hi|hay|okay|ok)\W+)?(?:jarvis|jervis|travis)\b\W*", re.I)


class VoiceSetupError(Exception):
    """Offline voice can't start; the message says what to do."""


def strip_wake_word(text: str) -> str:
    return _WAKE_WORDS.sub("", text).strip()


class OfflineVoice:
    """Loads both models once. The first use downloads them, about 150 MB."""

    def __init__(self) -> None:
        try:
            import numpy
            import openwakeword.utils
            from faster_whisper import WhisperModel
            from openwakeword.model import Model
        except ImportError as exc:
            raise VoiceSetupError(
                "The wake word needs more packages. Start Jarvis with Start Jarvis.cmd, install requirements.txt, "
                "or turn off Wake word in Settings.") from exc
        self.numpy = numpy
        language = os.getenv("JARVIS_SPEECH_LANGUAGE", "en-in").split("-")[0].lower()
        self.language = language
        size = os.getenv("JARVIS_SPEECH_MODEL") or ("base.en" if language == "en" else "small")
        wake = MODELS / "wake"
        try:
            path = next(wake.glob("hey_jarvis*.onnx"), None)
            if path is None or not (wake / "melspectrogram.onnx").is_file() or not (wake / "embedding_model.onnx").is_file():
                wake.mkdir(parents=True, exist_ok=True)
                openwakeword.utils.download_models(["hey_jarvis"], str(wake))
                path = next(wake.glob("hey_jarvis*.onnx"))
            self.wake = Model(
                wakeword_models=[str(path)], inference_framework="onnx",
                melspec_model_path=str(wake / "melspectrogram.onnx"),
                embedding_model_path=str(wake / "embedding_model.onnx"))
            options = dict(device="cpu", compute_type="int8", download_root=str(MODELS / "speech"),
                           cpu_threads=max(2, min(6, (os.cpu_count() or 4) // 2)))
            try:
                self.speech = WhisperModel(size, local_files_only=True, **options)
            except Exception:  # Not downloaded yet.
                self.speech = WhisperModel(size, **options)
        except Exception as exc:
            raise VoiceSetupError(
                "The speech models couldn't be loaded. Connect to the internet for the first download, "
                f"then try again. Details: {exc}") from exc

    def heard_wake_word(self, chunk: bytes) -> bool:
        scores = self.wake.predict(self.numpy.frombuffer(chunk, self.numpy.int16))
        if max(scores.values()) < THRESHOLD:
            return False
        self.reset()
        return True

    def reset(self) -> None:
        self.wake.reset()

    def loudness(self, chunk: bytes) -> float:
        samples = self.numpy.frombuffer(chunk, self.numpy.int16).astype(self.numpy.float32)
        return float(self.numpy.sqrt((samples ** 2).mean())) if len(samples) else 0.0

    def transcribe(self, audio: bytes) -> str:
        samples = self.numpy.frombuffer(audio, self.numpy.int16).astype(self.numpy.float32) / 32768
        segments, _ = self.speech.transcribe(
            samples, language=self.language, beam_size=3, vad_filter=True, condition_on_previous_text=False,
            initial_prompt="Hey Jarvis," if self.language == "en" else None)
        return strip_wake_word(" ".join(s.text.strip() for s in segments if s.no_speech_prob < .8))


def record_command(
    read: Callable[[], bytes],
    loudness: Callable[[bytes], float],
    noise: float,
    stopped: Callable[[], bool],
    before: list[bytes] | None = None,
) -> bytes:
    """Record until the speaker pauses. Return nothing if no one speaks."""
    level = max(noise * 2.2, 180)
    chunks, quiet, spoke = list(before or []), 0, 0
    for i in range(int(14 * RATE / CHUNK)):
        if stopped():
            return b""
        chunk = read()
        chunks.append(chunk)
        if loudness(chunk) > level:
            spoke, quiet = spoke + 1, 0
        else:
            quiet += 1
        if spoke >= 3 and quiet * CHUNK > RATE:
            break
        if spoke < 3 and i * CHUNK > 5 * RATE:
            return b""
    return b"".join(chunks)


class NoiseMeter:
    """Tracks the quiet level of the room from the last few seconds."""

    def __init__(self) -> None:
        self.levels: deque[float] = deque(maxlen=60)

    def add(self, level: float) -> None:
        self.levels.append(level)

    @property
    def level(self) -> float:
        ordered = sorted(self.levels)
        return ordered[len(ordered) // 3] if ordered else 0.0
