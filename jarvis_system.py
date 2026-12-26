"""Volume, brightness, media, power and n8n controls for this PC."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class SystemProblem(ValueError):
    """A control that could not be used, in words the user can read."""


MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
POWER = {
    "shutdown": "shut down this PC", "restart": "restart this PC", "sleep": "put this PC to sleep",
    "cancel": "",
}


def _percent(level: int) -> int:
    if not 0 <= level <= 100:
        raise SystemProblem("Choose a level from 0 to 100.")
    return level


def _speakers():
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()  # Commands run on worker threads.
    return AudioUtilities.GetSpeakers().EndpointVolume


def set_volume(action: str, level: int = 10) -> str:
    """Set the volume, or move it up or down by level."""
    try:
        speakers = _speakers()
        if action in ("mute", "unmute"):
            speakers.SetMute(action == "mute", None)
            return "Sound muted." if action == "mute" else "Sound on."
        if action not in ("set", "up", "down"):
            raise SystemProblem("Volume can be set, up, down, mute or unmute.")
        _percent(level)
        now = round(speakers.GetMasterVolumeLevelScalar() * 100)
        target = {"set": level, "up": min(100, now + level), "down": max(0, now - level)}[action]
        speakers.SetMasterVolumeLevelScalar(target / 100, None)
        if target:
            speakers.SetMute(False, None)
    except ImportError as exc:
        raise SystemProblem("Volume control needs pycaw. Install requirements.txt.") from exc
    except (OSError, AttributeError) as exc:
        raise SystemProblem("I couldn't reach the speakers.") from exc
    return f"Volume is at {target} percent."


def _brightness_control():
    """Return functions that read and set brightness: Windows for laptop screens, else the monitor's own controls."""
    import comtypes

    comtypes.CoInitialize()
    try:
        import wmi

        screens = wmi.WMI(namespace="wmi")
        reading, control = screens.WmiMonitorBrightness()[0], screens.WmiMonitorBrightnessMethods()[0]
        return lambda: reading.CurrentBrightness, lambda level: control.WmiSetBrightness(level, 0)
    except Exception:  # No built-in screen.
        import screen_brightness_control as sbc

        return lambda: sbc.get_brightness()[0], sbc.set_brightness


def set_brightness(action: str, level: int = 10) -> str:
    if action not in ("set", "up", "down"):
        raise SystemProblem("Brightness can be set, up or down.")
    _percent(level)
    try:
        read, write = _brightness_control()
        now = read()
        target = {"set": level, "up": min(100, now + level), "down": max(0, now - level)}[action]
        write(target)
    except ImportError as exc:
        raise SystemProblem("Brightness control needs screen-brightness-control. Install requirements.txt.") from exc
    except Exception as exc:  # The library raises many driver-specific errors.
        raise SystemProblem("This display doesn't allow brightness control.") from exc
    return f"Brightness is at {target} percent."


def media(action: str) -> str:
    if action not in MEDIA_KEYS:
        raise SystemProblem("Media can be play_pause, next, previous or stop.")
    user32 = ctypes.windll.user32
    user32.keybd_event(MEDIA_KEYS[action], 0, 1, 0)
    user32.keybd_event(MEDIA_KEYS[action], 0, 3, 0)
    return {"play_pause": "Play or pause pressed.", "next": "Next track.", "previous": "Previous track.",
            "stop": "Media stopped."}[action]


def lock() -> str:
    if not ctypes.windll.user32.LockWorkStation():
        raise SystemProblem("Windows didn't lock the screen.")
    return "Screen locked."


def power(action: str) -> str:
    if action not in POWER:
        raise SystemProblem("Power can be shutdown, restart, sleep or cancel.")
    if action == "sleep":
        if not ctypes.WinDLL("powrprof").SetSuspendState(False, False, False):
            raise SystemProblem("Windows didn't go to sleep.")
        return "Your PC went to sleep."
    flags = {"shutdown": ["/s", "/t", "20"], "restart": ["/r", "/t", "20"], "cancel": ["/a"]}[action]
    done = subprocess.run(["shutdown", *flags], capture_output=True, check=False)
    if done.returncode:
        raise SystemProblem("There is no shutdown to cancel." if action == "cancel" else "Windows refused that request.")
    if action == "cancel":
        return "Shutdown cancelled."
    return f"Your PC will {action.replace('shutdown', 'shut down')} in 20 seconds. Say “cancel shutdown” to stop it."


def status() -> str:
    try:
        import psutil
    except ImportError as exc:
        raise SystemProblem("System status needs psutil. Install requirements.txt.") from exc
    memory = psutil.virtual_memory()
    parts = [f"CPU {psutil.cpu_percent(interval=.3):.0f} percent",
             f"memory {memory.percent:.0f} percent of {memory.total / 1024**3:.0f} GB",
             f"storage {psutil.disk_usage(os.path.abspath(os.sep)).percent:.0f} percent full"]
    battery = psutil.sensors_battery()
    if battery:
        parts.append(f"battery {battery.percent:.0f} percent, {'charging' if battery.power_plugged else 'on battery'}")
    return "System status: " + "; ".join(parts) + "."


class N8n:
    """The parts of n8n's public API that Jarvis uses."""

    def __init__(self) -> None:
        self.url = os.getenv("N8N_URL", "http://localhost:5678").rstrip("/")
        self.key = os.getenv("N8N_API_KEY", "").strip()

    def _call(self, path: str, method: str = "GET", private: bool = True) -> Any:
        parts = urllib.parse.urlsplit(self.url)
        if parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise SystemProblem("N8N_URL must use https:// unless n8n runs on this PC.")
        if private and not self.key:
            raise SystemProblem("Create an API key in n8n (Settings, n8n API), then set it as N8N_API_KEY.")
        request = urllib.request.Request(self.url + path, method=method, data=b"{}" if method != "GET" else None,
                                         headers={"Content-Type": "application/json"})
        if private:
            request.add_unredirected_header("X-N8N-API-KEY", self.key)
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                body = response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise SystemProblem("n8n did not accept the API key in N8N_API_KEY.") from exc
            raise SystemProblem(f"n8n refused the request (HTTP {exc.code}).") from exc
        except OSError as exc:
            raise SystemProblem(f"n8n is not reachable at {self.url}. Start it, then try again.") from exc
        try:
            return json.loads(body)
        except ValueError:
            return {}

    def _workflows(self) -> list[dict[str, Any]]:
        return self._call("/api/v1/workflows?limit=100").get("data", [])

    def find(self, name: str) -> dict[str, Any]:
        rows, wanted = self._workflows(), name.lower().strip()
        matches = [w for w in rows if w["name"].lower() == wanted] or [w for w in rows if wanted in w["name"].lower()]
        if len(matches) != 1:
            raise SystemProblem(f"I couldn't find a workflow called {name}." if not matches else
                                "More than one workflow matches: " + ", ".join(w["name"] for w in matches[:5]))
        return matches[0]

    def list(self) -> str:
        rows = self._workflows()
        if not rows:
            return "n8n has no workflows."
        return "n8n workflows:\n" + "\n".join(f"- {w['name']} ({'on' if w.get('active') else 'off'})" for w in rows)

    def manage(self, action: str, name: str) -> str:
        if action not in ("run", "activate", "deactivate", "status"):
            raise SystemProblem("A workflow can be run, activated, deactivated or checked.")
        workflow = self.find(name)
        name, path = workflow["name"], f"/api/v1/workflows/{urllib.parse.quote(str(workflow['id']))}"
        if action == "status":
            runs = self._call(f"/api/v1/executions?limit=1&workflowId={urllib.parse.quote(str(workflow['id']))}")
            last = (runs.get("data") or [{}])[0].get("status")
            return f"{name} is {'on' if workflow.get('active') else 'off'}. " + (
                f"Its last run: {last}." if last else "It has no recorded runs.")
        if action != "run":
            self._call(f"{path}/{action}", "POST")
            return f"{name} is now {'on' if action == 'activate' else 'off'}."
        # n8n's API can't start a workflow directly, so use the workflow's own webhook.
        nodes = self._call(path).get("nodes", [])
        hook = next((n for n in nodes if n.get("type") == "n8n-nodes-base.webhook" and not n.get("disabled")), None)
        if hook is None:
            raise SystemProblem(f"{name} has no Webhook trigger, so n8n won't let me start it. Add one to the workflow.")
        if not workflow.get("active"):
            raise SystemProblem(f"{name} is off. Activate it first.")
        settings = hook.get("parameters", {})
        method = settings.get("httpMethod", "GET")
        self._call("/webhook/" + urllib.parse.quote(settings.get("path", "")),
                   method if isinstance(method, str) else method[0], private=False)
        return f"Started {name}."
