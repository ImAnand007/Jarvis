"""Jarvis's own voice: a calm British male voice, made on this PC by the Kokoro speech model.

It is a stock synthetic voice in the style of a film butler, not a copy of any actor. Without the model
files, Jarvis uses the voices built into Windows.
"""

from __future__ import annotations

import importlib.util
import queue
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterator

FOLDER = Path(__file__).parent / "models" / "voice"
MODEL, VOICES = FOLDER / "kokoro-v1.0.onnx", FOLDER / "voices-v1.0.bin"
VOICE, SPEED = "bm_george", .97
_engine: Any = None
_lock = threading.Lock()


def available() -> bool:
    return MODEL.is_file() and VOICES.is_file() and importlib.util.find_spec("kokoro_onnx") is not None


def load() -> Any:
    global _engine
    with _lock:
        if _engine is None:
            import onnxruntime
            import psutil
            from kokoro_onnx import Kokoro

            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = min(6, psutil.cpu_count(logical=False) or 4)
            options.enable_mem_pattern = False  # Every sentence has a new length.
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # Idle threads rest.
            session = onnxruntime.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])
            _engine = Kokoro.from_session(session, str(VOICES))
        return _engine


def sentences(text: str) -> list[str]:
    """Short pieces, so the first words are heard while the rest is still being made."""
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"[*_`#|]+", " ", text)
    text = re.sub(r"₹\s?([\d,.]*\d(?: (?:lakh|crore|million|billion))?)", r"\1 rupees", text)
    pieces: list[str] = []
    for part in re.split(r"(?<=[.!?;:])\s+|\n+", text):
        part = " ".join(part.split())
        while len(part) > 240:
            cut = max(part.rfind(", ", 60, 240) + 1, 0) or max(part.rfind(" ", 60, 240), 0) or 240
            pieces.append(part[:cut].strip())
            part = part[cut:].strip()
        if re.search(r"\w", part):
            pieces.append(part)
    if pieces and len(pieces[0]) > 40 and (cut := pieces[0].find(", ", 12)) > 0:  # Start speaking sooner.
        pieces[:1] = [pieces[0][:cut + 1], pieces[0][cut + 2:]]
    return pieces


@lru_cache(maxsize=8)  # The welcome is made before it is needed.
def make(text: str) -> tuple[bytes, int]:
    import numpy

    samples, rate = load().create(text, voice=VOICE, speed=SPEED, lang="en-gb")
    return (numpy.clip(samples, -1, 1) * 32767).astype(numpy.int16).tobytes(), rate


def _ahead(text: str, stopped: Callable[[], bool]) -> Iterator[tuple[bytes, int]]:
    """Make the next sentence while the current one plays."""
    ready: queue.Queue[Any] = queue.Queue(maxsize=2)
    finished = threading.Event()

    def put(item: Any) -> None:
        while not finished.is_set():
            try:
                return ready.put(item, timeout=.1)
            except queue.Full:
                pass

    def work() -> None:
        try:
            for piece in sentences(text):
                if finished.is_set() or stopped():
                    break
                put(make(piece))
            put(None)
        except Exception as exc:  # Raised again where the caller can fall back.
            put(exc)

    threading.Thread(target=work, daemon=True).start()
    try:
        while (item := ready.get()) is not None:
            if isinstance(item, Exception):
                raise item
            yield item
    finally:
        finished.set()


def say(text: str, stopped: Callable[[], bool]) -> bool:
    """Speak until done or stopped. Returns whether anything was heard, even if it then fails."""
    import pyaudio

    audio, stream, heard = pyaudio.PyAudio(), None, False
    try:
        for data, rate in _ahead(text, stopped):
            if stream is None:
                stream = audio.open(format=pyaudio.paInt16, channels=1, rate=rate, output=True)
            step = rate // 20 * 2  # 50 ms, so a mute or interruption is quick
            for start in range(0, len(data), step):
                if stopped():
                    return heard
                stream.write(data[start:start + step])
                heard = True
        return heard
    except Exception:
        if heard:  # Don't repeat the reply in a different voice.
            return True
        raise
    finally:
        if stream is not None:
            stream.stop_stream()
            stream.close()
        audio.terminate()
