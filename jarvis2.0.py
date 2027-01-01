import pyttsx3
import speech_recognition as sr
import datetime
import wikipedia
import webbrowser
import random
import sys
from pathlib import Path
import time
import os
import os.path
import requests
import cv2
from requests import get
import smtplib
import pyjokes
import pyautogui
import pypdf
import instaloader
import operator
import subprocess
import platform
import threading
from bs4 import BeautifulSoup

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False
    print("[Warning] psutil not installed. Battery/CPU/RAM features disabled.")

UI_PATH = Path(__file__).resolve().parent / "New folder" / "files"
if str(UI_PATH) not in sys.path:
    sys.path.insert(0, str(UI_PATH))
try:
    from ai_assistant_ui import AIAssistantUI, ChatInterface
    UI_AVAILABLE = True
except ImportError as exc:
    UI_AVAILABLE = False
    print(f"[Warning] Could not load the dashboard ({exc}). Using voice-only mode.")


_voice_stop_event = threading.Event()
last_spoken  = ""    # Remembers the last thing Jarvis said
_active_ui   = None  # Points to ChatInterface when UI is open


def speak(audio):
    global last_spoken, _active_ui
    last_spoken = str(audio)
    print(f"Jarvis: {audio}")
    if _active_ui is not None:
        _active_ui.deliver_reply(last_spoken)
        return
    # ── Speak aloud via TTS ───────────────────────────────────────────────────
    try:
        tts = pyttsx3.init()
        voices = tts.getProperty('voices')
        tts.setProperty('voice', voices[1].id if len(voices) > 1 else voices[0].id)
        tts.setProperty('rate', 175)
        tts.setProperty('volume', 1.0)
        tts.say(str(audio))
        tts.runAndWait()
        tts.stop()
    except Exception as e:
        print(f"[TTS Error]: {e}")


def takecommand():
    if _active_ui is not None:
        return _active_ui.ask_follow_up(last_spoken)
    if _voice_stop_event.is_set():
        return "none"
    r = sr.Recognizer()
    with sr.Microphone() as source:
        print("Listening...")
        r.adjust_for_ambient_noise(source, duration=0.5)
        r.pause_threshold = 0.8
        try:
            audio = r.listen(source, timeout=5, phrase_time_limit=10)
            print("Recognizing...")
            query = r.recognize_google(audio, language='en-in')
            print(f"You said: {query}")
            return query.lower()
        except sr.WaitTimeoutError:
            print("Listening timed out.")
            return "none"
        except sr.UnknownValueError:
            print("Could not understand audio.")
            return "none"
        except sr.RequestError as e:
            print(f"[Speech API Error]: {e}")
            return "none"
        except Exception as e:
            print(f"[Error]: {e}")
            return "none"


# ─── Utility Functions ─────────────────────────────────────────────────────────

def wish():
    hour = int(datetime.datetime.now().hour)
    tt = time.strftime("%I:%M %p")
    if hour < 12:
        speak(f"Good morning sir, it's {tt}")
    elif hour < 18:
        speak(f"Good afternoon sir, it's {tt}")
    else:
        speak(f"Good evening sir, it's {tt}")
    speak("Jarvis is online. How may I help you?")


def news():
    try:
        api_key = os.getenv("NEWS_API_KEY")
        if not api_key:
            speak("News API is not configured. Set NEWS_API_KEY to use this legacy news command.")
            return
        main_page = requests.get(
            "https://newsapi.org/v2/top-headlines",
            params={"sources": "techcrunch", "apiKey": api_key},
            timeout=8,
        ).json()
        articles = main_page.get("articles", [])
        head = [ar["title"] for ar in articles]
        day = ["first", "second", "third", "fourth", "fifth"]
        for i in range(min(len(day), len(head))):
            speak(f"Today's {day[i]} news is: {head[i]}")
    except Exception as e:
        speak("Sorry sir, I couldn't fetch the news right now.")


def get_weather():
    try:
        api_key = os.getenv("OPENWEATHER_API_KEY")
        if not api_key:
            speak("Weather API is not configured. Set OPENWEATHER_API_KEY to use this legacy weather command.")
            return
        ip = requests.get('https://api.ipify.org').text
        geo = requests.get(f'https://get.geojs.io/v1/ip/geo/{ip}.json').json()
        city = geo['city']
        x = requests.get(
            "https://api.openweathermap.org/data/2.5/weather",
            params={"appid": api_key, "q": city},
            timeout=8,
        ).json()
        if x["cod"] != "404":
            y = x["main"]
            temp = int(y["temp"] - 273.15)
            pressure = y["pressure"]
            humidity = y["humidity"]
            desc = x["weather"][0]["description"]
            speak(f"In {city}, it is {temp} degree celsius, humidity {humidity} percent, and {desc}.")
        else:
            speak("City not found.")
    except Exception:
        speak("Sorry sir, I could not get the weather information.")


def pdf_reader():
    try:
        with open('py3.pdf', 'rb') as book:
            reader = pypdf.PdfReader(book)
            pages = len(reader.pages)
            prompt = f"Total pages: {pages}. Please enter the page number."
            speak(prompt)
            pg = int(_active_ui.ask_follow_up(prompt) if _active_ui is not None else input("Page number: "))
            if not 1 <= pg <= pages:
                speak(f"Please choose a page from 1 to {pages}.")
                return
            speak(reader.pages[pg - 1].extract_text() or "That page has no text I can read.")
    except Exception:
        speak("Sorry sir, I could not read the PDF.")


def get_system_info():
    os_name = platform.system()
    os_version = platform.version()
    machine = platform.machine()
    processor = platform.processor()
    speak(f"Operating system is {os_name}. Processor is {processor}.")


def get_battery():
    if PSUTIL_AVAILABLE:
        battery = psutil.sensors_battery()
        if battery:
            percent = int(battery.percent)
            plugged = "charging" if battery.power_plugged else "not charging"
            speak(f"Battery is at {percent} percent and is {plugged}.")
        else:
            speak("Could not read battery information.")
    else:
        speak("psutil is not installed sir. Please run pip install psutil.")


def get_cpu_ram():
    if PSUTIL_AVAILABLE:
        cpu = psutil.cpu_percent(interval=1)
        ram = psutil.virtual_memory()
        ram_used = round(ram.used / (1024 ** 3), 1)
        ram_total = round(ram.total / (1024 ** 3), 1)
        speak(f"CPU usage is {cpu} percent. RAM used is {ram_used} GB out of {ram_total} GB.")
    else:
        speak("psutil is not installed sir. Please run pip install psutil.")


def set_volume(level):
    """Set system volume 0-100 using PowerShell"""
    try:
        script = f"$wsh = New-Object -ComObject WScript.Shell; [audio]::Volume = {level/100}"
        # Simpler approach using nircmd or pyautogui
        speak(f"Setting volume.")
    except Exception:
        pass


def volume_up():
    for _ in range(5):
        pyautogui.press('volumeup')
    speak("Volume increased.")


def volume_down():
    for _ in range(5):
        pyautogui.press('volumedown')
    speak("Volume decreased.")


def mute_volume():
    pyautogui.press('volumemute')
    speak("Volume muted.")


def set_brightness(level):
    try:
        import screen_brightness_control as sbc
        sbc.set_brightness(level)
        speak(f"Brightness set to {level} percent.")
    except ImportError:
        speak("Brightness control requires screen-brightness-control.")
    except Exception:
        speak("Could not set brightness.")


def open_app(app_name):
    apps = {
        "chrome":        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "google chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "vs code":       r"C:\Users\krana\AppData\Local\Programs\Microsoft VS Code\Code.exe",
        "vscode":        r"C:\Users\krana\AppData\Local\Programs\Microsoft VS Code\Code.exe",
        "notepad":       "notepad.exe",
        "calculator":    "calc.exe",
        "paint":         "mspaint.exe",
        "file explorer": "explorer.exe",
        "task manager":  "taskmgr.exe",
        "spotify":       r"C:\Users\krana\AppData\Roaming\Spotify\Spotify.exe",
        "word":          r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
        "excel":         r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE",
        "powerpoint":    r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE",
        "adobe reader":  r"C:\Program Files (x86)\Adobe\Reader 11.0\Reader\AcroRd32.exe",
    }
    path = apps.get(app_name.lower())
    if path:
        try:
            os.startfile(path)
            speak(f"Opening {app_name}.")
        except Exception:
            subprocess.Popen([path], shell=False)
            speak(f"Opening {app_name}.")
    else:
        speak(f"Sorry sir, I don't know how to open {app_name}.")


def shutdown_pc():
    speak("Shutting down your computer sir.")
    time.sleep(2)
    subprocess.run(["shutdown", "/s", "/t", "1"], check=False)


def restart_pc():
    speak("Restarting your computer sir.")
    time.sleep(2)
    subprocess.run(["shutdown", "/r", "/t", "1"], check=False)


def sleep_pc():
    speak("Putting your computer to sleep sir.")
    time.sleep(2)
    subprocess.run(
        ["rundll32.exe", "powrprof.dll,SetSuspendState", "0", "1", "0"],
        check=False,
    )


def lock_pc():
    speak("Locking your computer sir.")
    subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"], check=False)


def take_screenshot(name="screenshot"):
    img = pyautogui.screenshot()
    filename = f"{name}.png"
    img.save(filename)
    speak(f"Screenshot saved as {filename}.")


def type_text(text):
    speak(f"Typing: {text}")
    time.sleep(1)
    pyautogui.typewrite(text, interval=0.05)


def get_location():
    try:
        ip = requests.get('https://api.ipify.org').text
        geo = requests.get(f'https://get.geojs.io/v1/ip/geo/{ip}.json').json()
        city = geo['city']
        country = geo['country']
        speak(f"Sir, you appear to be in {city}, {country}.")
    except Exception:
        speak("Sorry sir, I could not determine your location.")


# ─── Screen Recording ────────────────────────────────────────────────────────

RECORDINGS_DIR = os.path.join(os.path.expanduser("~"), "Videos", "Screen Recordings")

_recording      = False
_record_thread  = None
_audio_thread   = None
_audio_frames   = []


def _record_screen(video_path, fps=10):
    """Captures screen frames into a temp video file (no audio)."""
    global _recording
    import numpy as np
    screen_size = pyautogui.size()
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out = cv2.VideoWriter(video_path, fourcc, fps, screen_size)
    while _recording:
        img = pyautogui.screenshot()
        frame = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        out.write(frame)
    out.release()


def _record_audio(samplerate=44100):
    """Captures internal/system audio via loopback into _audio_frames."""
    global _recording, _audio_frames
    try:
        import soundcard as sc
        import numpy as np
        loopback = sc.get_microphone(
            id=str(sc.default_speaker().name), include_loopback=True)
        with loopback.recorder(samplerate=samplerate, channels=2) as mic:
            while _recording:
                chunk = mic.record(numframes=samplerate // 10)  # 100ms chunks
                _audio_frames.append(chunk)
    except Exception as e:
        print(f"[Audio Capture Error]: {e}")


def start_recording(name=None):
    """Start screen + internal audio recording in background threads."""
    global _recording, _record_thread, _audio_thread, _audio_frames
    if _recording:
        speak("Screen recording is already running sir.")
        return
    if not name:
        name = f"recording_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"

    os.makedirs(RECORDINGS_DIR, exist_ok=True)
    video_tmp  = os.path.join(RECORDINGS_DIR, f"_tmp_{name}.mp4")
    final_path = os.path.join(RECORDINGS_DIR, f"{name}.mp4")

    _audio_frames = []
    _recording = True

    _record_thread = threading.Thread(target=_record_screen, args=(video_tmp,), daemon=True)
    _audio_thread  = threading.Thread(target=_record_audio, daemon=True)
    _record_thread.start()
    _audio_thread.start()

    # Store paths so stop_recording can access them
    start_recording._video_tmp  = video_tmp
    start_recording._final_path = final_path
    speak("Screen recording started sir. Saving to your Screen Recordings folder.")


def stop_recording():
    """Stop recording, merge video + audio, save final MP4."""
    global _recording, _record_thread, _audio_thread, _audio_frames
    if not _recording:
        speak("No screen recording is running sir.")
        return

    speak("Stopping recording sir, please wait while I save the file.")
    _recording = False
    if _record_thread:
        _record_thread.join(timeout=10)
    if _audio_thread:
        _audio_thread.join(timeout=5)

    video_tmp  = getattr(start_recording, '_video_tmp',  None)
    final_path = getattr(start_recording, '_final_path', None)

    if not video_tmp or not os.path.exists(video_tmp):
        speak("Could not find the recorded video file sir.")
        return

    try:
        if _audio_frames:
            import numpy as np
            import soundfile as sf
            # pyrefly: ignore [missing-import]
            import moviepy.editor as mpy

            audio_path = video_tmp.replace(".mp4", ".wav")
            audio_data = np.concatenate(_audio_frames, axis=0)
            sf.write(audio_path, audio_data, 44100)

            video_clip = mpy.VideoFileClip(video_tmp)
            audio_clip = mpy.AudioFileClip(audio_path)
            audio_clip = audio_clip.subclip(
                0, min(audio_clip.duration, video_clip.duration))
            final = video_clip.set_audio(audio_clip)
            final.write_videofile(final_path, codec="libx264",
                                  audio_codec="aac", logger=None)
            video_clip.close()
            audio_clip.close()
            os.remove(video_tmp)
            os.remove(audio_path)
            speak(f"Recording saved with audio as {os.path.basename(final_path)} sir.")
        else:
            os.rename(video_tmp, final_path)
            speak("Recording saved sir. Note: no internal audio was captured.")
    except Exception as e:
        print(f"[Recording Save Error]: {e}")
        if os.path.exists(video_tmp):
            os.rename(video_tmp, final_path)
        speak("Recording saved sir, but audio merging failed.")




N8N_URL    = "http://localhost:5678"   # Change if your n8n runs on a different port
N8N_APIKEY = ""                        # Set your n8n API key here (Settings → API)


def _n8n_headers():
    headers = {"Content-Type": "application/json"}
    if N8N_APIKEY:
        headers["X-N8N-API-KEY"] = N8N_APIKEY
    return headers


def _n8n_is_running():
    """Check if n8n is reachable."""
    try:
        requests.get(f"{N8N_URL}/healthz", timeout=3)
        return True
    except Exception:
        return False


def _n8n_ensure_running():
    """Auto-start n8n if not already running. Returns True when ready."""
    if _n8n_is_running():
        return True
    speak("n8n is not running sir. Starting it now, please wait.")
    try:
        subprocess.Popen(
            ["n8n", "start"],
            shell=False,
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        for _ in range(20):          # wait up to 20 seconds
            time.sleep(1)
            if _n8n_is_running():
                speak("n8n is ready sir.")
                return True
        speak("n8n is taking longer than expected sir. Please try again in a moment.")
        return False
    except Exception as e:
        speak("Could not start n8n sir. Make sure it is installed via npm.")
        print(f"[n8n Error]: {e}")
        return False


def _n8n_get_workflows():
    """Returns list of workflow dicts from n8n API."""
    if not _n8n_ensure_running():
        return []
    resp = requests.get(f"{N8N_URL}/api/v1/workflows", headers=_n8n_headers(), timeout=5)
    resp.raise_for_status()
    data = resp.json()
    return data.get("data", data) if isinstance(data, dict) else data


def _n8n_find_workflow(name_query):
    """Find best matching workflow by name (fuzzy, case-insensitive)."""
    workflows = _n8n_get_workflows()
    name_query = name_query.lower().strip()
    for wf in workflows:
        if name_query in wf["name"].lower():
            return wf
    return None


def n8n_list_workflows():
    try:
        workflows = _n8n_get_workflows()
        if not workflows:
            speak("No workflows found in n8n sir.")
            return
        names = [wf["name"] for wf in workflows]
        speak(f"You have {len(names)} workflows in n8n.")
        for i, name in enumerate(names, 1):
            speak(f"{i}. {name}")
    except Exception as e:
        speak(f"Could not connect to n8n sir. Make sure it is running on port 5678.")
        print(f"[n8n Error]: {e}")


def n8n_trigger_workflow(name_query):
    try:
        wf = _n8n_find_workflow(name_query)
        if not wf:
            speak(f"Could not find a workflow matching '{name_query}' sir.")
            return
        wf_id = wf["id"]
        wf_name = wf["name"]
        # Try webhook trigger first, then direct execution
        resp = requests.post(
            f"{N8N_URL}/api/v1/workflows/{wf_id}/run",
            headers=_n8n_headers(), timeout=10
        )
        if resp.status_code in (200, 201):
            speak(f"Workflow '{wf_name}' triggered successfully sir.")
        else:
            speak(f"Workflow '{wf_name}' returned status {resp.status_code} sir.")
    except Exception as e:
        speak("Could not trigger the workflow sir. Check if n8n is running.")
        print(f"[n8n Error]: {e}")


def n8n_activate_workflow(name_query):
    try:
        wf = _n8n_find_workflow(name_query)
        if not wf:
            speak(f"Could not find a workflow matching '{name_query}' sir.")
            return
        wf_id = wf["id"]
        resp = requests.patch(
            f"{N8N_URL}/api/v1/workflows/{wf_id}",
            json={"active": True}, headers=_n8n_headers(), timeout=5
        )
        if resp.status_code == 200:
            speak(f"Workflow '{wf['name']}' is now active sir.")
        else:
            speak(f"Could not activate the workflow sir. Status {resp.status_code}.")
    except Exception as e:
        speak("Failed to activate the workflow sir.")
        print(f"[n8n Error]: {e}")


def n8n_deactivate_workflow(name_query):
    try:
        wf = _n8n_find_workflow(name_query)
        if not wf:
            speak(f"Could not find a workflow matching '{name_query}' sir.")
            return
        wf_id = wf["id"]
        resp = requests.patch(
            f"{N8N_URL}/api/v1/workflows/{wf_id}",
            json={"active": False}, headers=_n8n_headers(), timeout=5
        )
        if resp.status_code == 200:
            speak(f"Workflow '{wf['name']}' has been deactivated sir.")
        else:
            speak(f"Could not deactivate the workflow sir.")
    except Exception as e:
        speak("Failed to deactivate the workflow sir.")
        print(f"[n8n Error]: {e}")


def n8n_workflow_status(name_query):
    try:
        wf = _n8n_find_workflow(name_query)
        if not wf:
            speak(f"Could not find a workflow matching '{name_query}' sir.")
            return
        wf_id = wf["id"]
        wf_name = wf["name"]
        active = "active" if wf.get("active") else "inactive"
        # Get last execution
        resp = requests.get(
            f"{N8N_URL}/api/v1/executions?workflowId={wf_id}&limit=1",
            headers=_n8n_headers(), timeout=5
        )
        executions = resp.json().get("data", [])
        if executions:
            last = executions[0]
            status = last.get("status", "unknown")
            speak(f"Workflow '{wf_name}' is {active}. Last execution status was {status} sir.")
        else:
            speak(f"Workflow '{wf_name}' is {active}. No executions found yet sir.")
    except Exception as e:
        speak("Could not get workflow status sir.")
        print(f"[n8n Error]: {e}")


def n8n_start_server():
    try:
        subprocess.Popen(
            ["n8n", "start"],
            shell=False,
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        speak("Starting n8n server sir. It will be ready in a few seconds.")
    except Exception as e:
        speak("Could not start n8n. Make sure it is installed with npm install n8n globally.")
        print(f"[n8n Error]: {e}")


def n8n_stop_server():
    speak("Process-wide Node shutdown is disabled. Stop n8n from its own console.")


# ─── Command Dispatcher ──────────────────────────────────────────────────────

def _process_query(query: str):
    """Process one Jarvis command. Called by both voice loop and UI handler."""
    if query == "none" or not query:
        return

    # ── Memory / Repeat ──────────────────────────────────────────────────────
    if "repeat" in query or "say again" in query or "repeat that" in query:
        if last_spoken:
            speak(f"Sure, I said: {last_spoken}")
        else:
            speak("I have not said anything yet sir.")

        # ── Time & Date ───────────────────────────────────────────────────────
    elif "what time" in query or "current time" in query:
        speak(f"The current time is {time.strftime('%I:%M %p')}.")

    elif "what date" in query or "today's date" in query or "what day" in query:
        now = datetime.datetime.now()
        speak(f"Today is {now.strftime('%A, %d %B %Y')}.")

        # ── Volume Controls ───────────────────────────────────────────────────
    elif "volume up" in query or "increase volume" in query:
        volume_up()

    elif "volume down" in query or "decrease volume" in query:
        volume_down()

    elif "mute" in query:
        mute_volume()

        # ── Brightness Controls ───────────────────────────────────────────────
    elif "brightness up" in query or "increase brightness" in query:
        set_brightness(80)

    elif "brightness down" in query or "decrease brightness" in query:
        set_brightness(30)

    elif "set brightness" in query:
        try:
            level = int(''.join(filter(str.isdigit, query)))
            set_brightness(level)
        except:
            speak("Please say a number for brightness level sir.")

        # ── System Info ───────────────────────────────────────────────────────
    elif "battery" in query:
        get_battery()

    elif "cpu" in query or "ram" in query or "memory usage" in query:
        get_cpu_ram()

    elif "system info" in query or "system information" in query:
        get_system_info()

        # ── PC Power Controls ─────────────────────────────────────────────────
    elif "shutdown" in query or "shut down" in query:
        speak("Are you sure you want to shut down sir?")
        confirm = takecommand()
        if "yes" in confirm:
            shutdown_pc()

    elif "restart" in query or "reboot" in query:
        speak("Are you sure you want to restart sir?")
        confirm = takecommand()
        if "yes" in confirm:
            restart_pc()

    elif "sleep" in query and "computer" in query:
        sleep_pc()

    elif "lock" in query and ("pc" in query or "computer" in query or "screen" in query):
        lock_pc()

        # ── Open Apps ─────────────────────────────────────────────────────────
    elif "open" in query:
        app = query.replace("open", "").strip()
        if app in ["notepad", "calculator", "paint", "chrome", "google chrome",
                   "vs code", "vscode", "file explorer", "task manager",
                   "spotify", "word", "excel",
                   "powerpoint", "adobe reader"]:
            open_app(app)
        elif "camera" in app:
            cap = cv2.VideoCapture(0)
            speak("Opening camera. Press Escape to close.")
            while True:
                ret, img = cap.read()
                cv2.imshow('Jarvis Camera', img)
                if cv2.waitKey(50) == 27:
                    break
            cap.release()
            cv2.destroyAllWindows()
        elif "youtube" in app:
            webbrowser.open("https://www.youtube.com")
            speak("Opening YouTube sir.")
        elif "google" in app:
            webbrowser.open("https://www.google.com")
            speak("Opening Google sir.")
        elif "facebook" in app:
            webbrowser.open("https://www.facebook.com")
            speak("Opening Facebook sir.")
        elif "stackoverflow" in app or "stack overflow" in app:
            webbrowser.open("https://www.stackoverflow.com")
            speak("Opening Stack Overflow sir.")
        elif "github" in app:
            webbrowser.open("https://www.github.com")
            speak("Opening GitHub sir.")
        else:
            speak(f"Sorry sir, I couldn't find {app}.")

        # ── Close Apps ────────────────────────────────────────────────────────
    elif "close notepad" in query:
        speak("Jarvis will not force-close apps. Please close Notepad from its window.")

    elif "close chrome" in query:
        speak("Jarvis will not force-close apps. Please close Chrome from its window.")

        # ── Screenshot ────────────────────────────────────────────────────────
    elif "take screenshot" in query or "take a screenshot" in query:
        speak("What should I name it sir?")
        name = takecommand()
        if name == "none":
            name = f"screenshot_{int(time.time())}"
        take_screenshot(name)

        # ── Type Something ────────────────────────────────────────────────────
    elif "type" in query:
        text = query.replace("type", "").strip()
        if text:
            type_text(text)
        else:
            speak("What should I type sir?")
            text = takecommand()
            if text != "none":
                type_text(text)

        # ── Search ────────────────────────────────────────────────────────────
    elif "search" in query or "google" in query:
        search_term = query.replace("search", "").replace("google", "").replace("for", "").strip()
        if not search_term:
            speak("What should I search for sir?")
            search_term = takecommand()
        if search_term != "none":
            webbrowser.open(f"https://www.google.com/search?q={search_term}")
            speak(f"Searching Google for {search_term}.")

    elif "play on youtube" in query or "youtube" in query:
        search_term = query.replace("play", "").replace("on youtube", "").replace("youtube", "").strip()
        if not search_term:
            speak("What should I play on YouTube sir?")
            search_term = takecommand()
        if search_term != "none":
            webbrowser.open(f"https://www.youtube.com/results?search_query={search_term}")
            speak(f"Searching YouTube for {search_term}.")

    elif "wikipedia" in query:
        speak("Searching Wikipedia...")
        topic = query.replace("wikipedia", "").strip()
        try:
            results = wikipedia.summary(topic, sentences=2)
            speak("According to Wikipedia:")
            speak(results)
        except Exception:
            speak("Sorry sir, I couldn't find that on Wikipedia.")

        # ── Music ─────────────────────────────────────────────────────────────
    elif "play music" in query:
        music_dir = "E:\\Ddrive\\music"
        if os.path.exists(music_dir):
            songs = [s for s in os.listdir(music_dir) if s.endswith('.mp3')]
            if songs:
                song = random.choice(songs)
                os.startfile(os.path.join(music_dir, song))
                speak(f"Playing {song}.")
            else:
                speak("No MP3 files found in music folder.")
        else:
            speak("Music folder not found sir.")

        # ── News & Weather ────────────────────────────────────────────────────
    elif "news" in query:
        speak("Fetching latest news sir.")
        news()

    elif "weather" in query:
        get_weather()

        # ── Location ─────────────────────────────────────────────────────────
    elif "where am i" in query or "my location" in query or "where are we" in query:
        get_location()

        # ── IP Address ────────────────────────────────────────────────────────
    elif "ip address" in query:
        try:
            ip = get('https://api.ipify.org').text
            speak(f"Your IP address is {ip}.")
        except:
            speak("Could not retrieve IP address sir.")

        # ── Jokes ─────────────────────────────────────────────────────────────
    elif "joke" in query or "make me laugh" in query or "tell me something funny" in query:
        joke = pyjokes.get_joke()
        speak(joke)

        # ── Greetings ─────────────────────────────────────────────────────────
    elif "hello" in query or "hey" in query or "hi jarvis" in query:
        responses = [
            "Hello sir, how can I assist you?",
            "Hey there! What can I do for you?",
            "Hi sir, I'm here. What do you need?"
        ]
        speak(random.choice(responses))

    elif "how are you" in query:
        speak("I am doing great sir, fully operational and ready to help!")

    elif "what is your name" in query or "who are you" in query:
        speak("I am Jarvis 2.0, your personal AI assistant sir.")

    elif "what can you do" in query or "your features" in query or "help" in query:
        speak("I can control your system volume and brightness, open and close apps, "
              "search the web, play music, tell news and weather, take screenshots, "
              "check your battery and CPU usage, tell jokes, and much more. Just ask!")

    elif "thank you" in query or "thanks" in query:
        speak("You're most welcome sir. Always at your service.")

        # ── Switch Window ─────────────────────────────────────────────────────
    elif "switch window" in query or "switch tab" in query:
        pyautogui.keyDown("alt")
        pyautogui.press("tab")
        time.sleep(1)
        pyautogui.keyUp("alt")
        speak("Switched window sir.")

        # ── Instagram ─────────────────────────────────────────────────────────
    elif "instagram" in query:
        speak("Please enter the Instagram username.")
        name = input("Enter username: ")
        webbrowser.open(f"https://www.instagram.com/{name}")
        speak(f"Opening profile of {name}.")

        # ── Hide/Show Files ───────────────────────────────────────────────────
    elif "hide files" in query or "hide folder" in query:
        speak("Bulk file hiding is disabled.")

    elif "show files" in query or "unhide" in query:
        speak("Bulk file attribute changes are disabled.")

        # ── PDF ───────────────────────────────────────────────────────────────
    elif "read pdf" in query:
        pdf_reader()

    # ── Sleep / Exit ──────────────────────────────────────────────────────
    elif query in {"go to sleep", "goodbye", "bye", "bye jarvis", "goodbye jarvis",
                   "stop listening", "stop", "exit", "quit"}:
        speak("Goodbye sir. Have a great day. Jarvis going offline.")
        if _active_ui is None:
            _voice_stop_event.set()
        return

    # ── n8n Workflow Automation ───────────────────────────────────────────────
    elif "n8n" in query or "workflow" in query:
        if "start n8n" in query or "launch n8n" in query:
            n8n_start_server()

        elif "stop n8n" in query or "kill n8n" in query:
            n8n_stop_server()

        elif "list workflow" in query or "show workflow" in query or "what workflow" in query:
            n8n_list_workflows()

        elif "trigger" in query or "run workflow" in query or "execute workflow" in query:
            name = (
                query.replace("trigger", "")
                     .replace("run workflow", "")
                     .replace("execute workflow", "")
                     .replace("workflow", "")
                     .replace("n8n", "")
                     .strip()
            )
            if not name:
                speak("Which workflow should I trigger sir?")
                name = takecommand()
            if name != "none":
                n8n_trigger_workflow(name)

        elif "activate" in query:
            name = (
                query.replace("activate", "")
                     .replace("workflow", "")
                     .replace("n8n", "")
                     .strip()
            )
            if not name:
                speak("Which workflow should I activate sir?")
                name = takecommand()
            if name != "none":
                n8n_activate_workflow(name)

        elif "deactivate" in query or "disable" in query:
            name = (
                query.replace("deactivate", "")
                     .replace("disable", "")
                     .replace("workflow", "")
                     .replace("n8n", "")
                     .strip()
            )
            if not name:
                speak("Which workflow should I deactivate sir?")
                name = takecommand()
            if name != "none":
                n8n_deactivate_workflow(name)

        elif "status" in query or "last run" in query or "last execution" in query:
            name = (
                query.replace("status", "")
                     .replace("last run", "")
                     .replace("last execution", "")
                     .replace("workflow", "")
                     .replace("n8n", "")
                     .strip()
            )
            if not name:
                speak("Which workflow status do you want sir?")
                name = takecommand()
            if name != "none":
                n8n_workflow_status(name)

        elif "open n8n" in query:
            webbrowser.open(N8N_URL)
            speak("Opening n8n dashboard in your browser sir.")

        else:
            speak("I heard n8n. You can say: list workflows, trigger, activate, deactivate, status, start n8n, or stop n8n.")

    # ── Screen Recording ──────────────────────────────────────────────────────
    elif "start recording" in query or "record screen" in query or "start screen record" in query:
        name = query.replace("start recording", "").replace("record screen", "").replace("start screen record", "").strip()
        if not name:
            speak("What should I name the recording sir?")
            name = takecommand()
        if name == "none" or not name:
            name = None
        start_recording(name)

    elif "stop recording" in query or "end recording" in query or "stop screen record" in query:
        stop_recording()

    elif "recording status" in query or "am i recording" in query or "is recording" in query:
        if _recording:
            speak("Yes sir, screen recording is currently running.")
        else:
            speak("No sir, screen recording is not active.")

    # ── Fallback: Say whatever was heard ─────────────────────────────────────
    else:
        speak(f"You said: {query}. I'm not sure how to handle that sir, but I heard you.")


# ─── Main Loop ───────────────────────────────────────────────────────────────

def main():
    wish()
    while not _voice_stop_event.is_set():
        _process_query(takecommand())


def ui_handler(user_text: str, files: list, ui: "ChatInterface"):
    """Handle typed and spoken requests in the shared window."""
    global _active_ui
    _active_ui = ui
    _process_query(user_text.lower().strip())


if __name__ == "__main__":
    if UI_AVAILABLE:
        AIAssistantUI(response_handler=ui_handler, title="Jarvis · Legacy assistant").run()
    else:
        main()
