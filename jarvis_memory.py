"""Facts and reminders, kept in a small SQLite file on this PC."""

from __future__ import annotations

import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Jarvis" / "jarvis.db"
_SECRET = re.compile(r"\b(password|passcode|pin code|pin is|otp|cvv|api key|secret key)\b|(?:\d[ -]?){13,19}", re.I)
_NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10,
                 "fifteen": 15, "twenty": 20, "thirty": 30, "half an": .5}
_AMOUNT = r"(\d+(?:\.\d+)?|half an|an|a|one|two|three|four|five|ten|fifteen|twenty|thirty)"
_RELATIVE = re.compile(rf"in {_AMOUNT} ?(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?)", re.I)
_CLOCK = re.compile(
    r"(?:(today|tomorrow|tonight) ?)?(?:at )?(\d{1,2})(?:[:.](\d{2}))? ?(a\.?m\.?|p\.?m\.?)?(?: ?(today|tomorrow|tonight))?",
    re.I,
)


class MemoryProblem(ValueError):
    """Something the user can correct, in words they can read."""


def parse_when(text: str, now: datetime | None = None) -> datetime:
    """Understand 'in 20 minutes', 'at 7', 'tomorrow at 9:30 am' and '2026-12-25 09:00'."""
    now = now or datetime.now()
    text = " ".join(text.lower().split())
    try:
        due = datetime.fromisoformat(text)
        due = due.astimezone().replace(tzinfo=None) if due.tzinfo else due
    except ValueError:
        due = _spoken_time(text, now)
    if due <= now:
        raise MemoryProblem("That time has already passed.")
    return due


def _spoken_time(text: str, now: datetime) -> datetime:
    unclear = MemoryProblem("I didn't understand the time. Try “in 20 minutes” or “tomorrow at 9 am”.")
    match = _RELATIVE.fullmatch(text)
    if match:
        amount = _NUMBER_WORDS.get(match[1]) or float(match[1])
        unit = next(unit for prefix, unit in (("s", "seconds"), ("m", "minutes"), ("h", "hours"),
                                              ("d", "days"), ("w", "weeks")) if match[2].startswith(prefix))
        try:
            return now + timedelta(**{unit: amount})
        except OverflowError:
            raise unclear from None
    match = _CLOCK.fullmatch(text)
    if not match:
        raise unclear
    day = match[1] or match[5]
    hour, minute, half = int(match[2]), int(match[3] or 0), (match[4] or "").replace(".", "")
    if hour > 23 or minute > 59 or (half and not 1 <= hour <= 12):
        raise unclear
    if half:
        hour = hour % 12 + (12 if half == "pm" else 0)
    elif day == "tonight" and hour < 12:
        hour += 12
    due = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=hour, minutes=minute)
    if day == "tomorrow":
        return due + timedelta(days=1)
    if day is None and due <= now:
        # "At 7" said in the afternoon means this evening; "at 7 am" means tomorrow.
        due += timedelta(hours=12 if not half and 1 <= hour < 12 and due + timedelta(hours=12) > now else 24)
    return due


def describe(due: datetime, now: datetime | None = None) -> str:
    now = now or datetime.now()
    clock = due.strftime("%I:%M %p").lstrip("0")
    days = (due.date() - now.date()).days
    return clock + {0: " today", 1: " tomorrow"}.get(days, due.strftime(" on %A, %d %B"))


class Memory:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or DB_PATH
        self._lock = threading.Lock()

    def _run(self, sql: str, values: tuple = (), write: bool = False) -> list[tuple]:
        # Nothing is created until there is something to save.
        if not write and not self.path.is_file():
            return []
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS facts (id INTEGER PRIMARY KEY, text TEXT UNIQUE COLLATE NOCASE)")
                db.execute("CREATE TABLE IF NOT EXISTS reminders "
                           "(id INTEGER PRIMARY KEY, text TEXT, due TEXT, done INTEGER DEFAULT 0)")
                return db.execute(sql, values).fetchall()

    @staticmethod
    def _one_match(rows: list[tuple], text: str, kind: str) -> tuple:
        wanted = text.lower().strip()
        matches = [r for r in rows if r[1].lower() == wanted] or [r for r in rows if wanted in r[1].lower()]
        if not matches:
            raise MemoryProblem(f"I couldn't find a {kind} about {text}.")
        if len(matches) > 1:
            raise MemoryProblem(f"More than one {kind} matches: " + "; ".join(r[1] for r in matches[:5]))
        return matches[0]

    def facts(self) -> list[str]:
        return [row[0] for row in self._run("SELECT text FROM facts ORDER BY id DESC LIMIT 60")]

    def remember(self, text: str) -> str:
        if _SECRET.search(text):
            raise MemoryProblem("I don't store passwords, codes or card numbers. Use a password manager for those.")
        self._run("INSERT OR IGNORE INTO facts (text) VALUES (?)", (text,), write=True)
        return f"I'll remember: {text}"

    def recall(self) -> str:
        facts = self.facts()
        return "I remember:\n" + "\n".join(f"- {f}" for f in facts) if facts else "I haven't saved anything yet."

    def forget(self, text: str) -> str:
        fact = self._one_match(self._run("SELECT id, text FROM facts"), text, "memory")
        self._run("DELETE FROM facts WHERE id = ?", (fact[0],), write=True)
        return f"Forgotten: {fact[1]}"

    def add_reminder(self, text: str, when: str) -> str:
        due = parse_when(when)
        self._run("INSERT INTO reminders (text, due) VALUES (?, ?)",
                  (text, due.isoformat(sep=" ", timespec="seconds")), write=True)
        return f"I'll remind you to {text} at {describe(due)}. Keep Jarvis open to hear it on time."

    def _pending(self) -> list[tuple]:
        return self._run("SELECT id, text, due FROM reminders WHERE done = 0 ORDER BY due")

    def upcoming(self) -> list[tuple[str, str]]:
        return [(text, describe(datetime.fromisoformat(due))) for _, text, due in self._pending()]

    def list_reminders(self) -> str:
        rows = self.upcoming()
        if not rows:
            return "You have no reminders."
        return "Your reminders:\n" + "\n".join(f"- {text}, {when}" for text, when in rows)

    def _finish_reminder(self, row_id: int) -> bool:
        # A different session may have delivered or cancelled it since _pending().
        return bool(self._run("UPDATE reminders SET done = 1 WHERE id = ? AND done = 0 RETURNING id",
                              (row_id,), write=True))

    def cancel_reminder(self, text: str) -> str:
        row = self._one_match(self._pending(), text, "reminder")
        if not self._finish_reminder(row[0]):
            raise MemoryProblem(f"The reminder to {row[1]} is no longer pending.")
        return f"Cancelled the reminder to {row[1]}."

    def take_due(self, now: datetime | None = None) -> list[str]:
        """Return reminders that are due and mark them as delivered."""
        now = now or datetime.now()
        messages = []
        for row_id, text, due in self._pending():
            when = datetime.fromisoformat(due)
            if when > now:
                break
            if not self._finish_reminder(row_id):
                continue
            late = f" (it was due at {describe(when, now)})" if now - when > timedelta(minutes=2) else ""
            messages.append(f"Reminder: {text}{late}")
        return messages
