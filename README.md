# Jarvis Local Assistant

Jarvis is a Windows desktop assistant for quick tasks such as opening a known app, setting a reminder, checking system readings and looking up information. You can type requests or use the microphone. The built-in commands work with AI services turned off.

## Run

Use Windows with Python 3.13 and the WebView2 runtime. In a fresh checkout, open PowerShell in the repository root and set up the project environment.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Double-click **Start Jarvis.cmd** to launch the app, then try a built-in request such as **Open Calculator**. The launcher uses the Python environment you just created.

The wake word and speech models, about 150 MB, are kept in `models`. Jarvis downloads them on first use if they are missing.

## Using the desktop app

- When Jarvis opens, six cursors build the window while Jarvis says “Welcome back, sir. Loading all the systems. Systems are ready to use.” Click or press any key to skip this. Change the words in `WELCOME` in `jarvis_web.py`. Turn it off with **Opening animation** in Settings.
- Click the **sphere** to toggle the microphone. The sphere responds to voice activity, thinking and spoken replies. The four gauges show live CPU, RAM, storage and battery readings. Missing readings show N/A.
- Choose a **Quick action** or search **Skills** with Ctrl+K. Use the arrow keys and Enter to insert an example, edit the selected words, then press Enter to send. Jarvis asks before replacing an unsent draft.
- Expand **Conversation** to read longer replies. Hover over a message or tab to its copy button. **Latest** returns to the newest message after you scroll up. **New chat** resets the conversation and its permissions. Saved memories and reminders stay available.
- Open **Reminders** or **Memory** to review saved items. Use the plus button to draft a reminder.
- **Settings** controls spoken replies, listening on startup, the wake word, Private SkyDive, animation and the opening animation. Windows reduced motion takes priority. Preferences are stored in `%LOCALAPPDATA%\Jarvis\preferences.json`. Click the current service beside the Jarvis logo to open AI settings.

The default desktop window uses WebView2. To use the classic window, run `.\.venv\Scripts\python.exe jarvis.py --classic`.

| Shortcut | Action |
| --- | --- |
| Enter in the message box | Send |
| Ctrl+L | Return to the message box |
| Ctrl+K | Search skills |
| Ctrl+M | Start or stop listening |
| Ctrl+D | Toggle SkyDive for the next task |
| Ctrl+N | Start a new chat |
| Escape | Close a dialog, decline a permission request or collapse the conversation |
| Tab or Shift+Tab | Move between controls |
| Space or Enter on a button | Activate the button |

## Voice and privacy

**Jarvis starts listening after its greeting by default.** The microphone button cancels startup or stops listening. Saying “goodbye” also stops the listener and keeps the window open. Turn off **Listen on startup** in Settings to start future sessions with the microphone off. The speaker button controls spoken replies independently.

**Say “Hey Jarvis”, then your request.** You can say both in one breath. Say it while Jarvis is talking to interrupt. The wake word (openWakeWord) and speech-to-text (Whisper, through faster-whisper) both run on this PC, so voice works offline. Set `JARVIS_SPEECH_LANGUAGE`, such as `hi-IN`, for another language; that downloads a larger model. `JARVIS_SPEECH_MODEL` picks a specific Whisper model.

If you turn off **Wake word** in Settings, Jarvis treats everything it hears as a request and sends the audio to Google for transcription. If Google is unreachable, Jarvis shows **OFFLINE** and stops listening. Speech output runs locally. Jarvis uses the Kokoro British voice when `kokoro-onnx` is installed and `kokoro-v1.0.onnx` and `voices-v1.0.bin` are in `models\voice` (get both from https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1); otherwise it uses the Windows voice through `pyttsx3`. Web search, weather, news and Wikipedia require a connection. The main assistant uses Open-Meteo for weather and Google News RSS for headlines without API keys.

## Desktop permissions and optional AI

The normal assistant uses fixed skills. If you configure a cloud provider or local Ollama model, it can request the supported skills through the app. Screen capture requires confirmation. Screen questions, local SkyDive, provider-backed SkyDive and Pilot have separate permission prompts. Read the prompt to see what is being requested, use Escape to decline, and start a new chat to clear conversation permissions.

SkyDive can operate supported Windows controls after you start a task and grant the permissions it requests. Use the mouse or keyboard to take over. For screen data handling, see [SkyDive](#skydive) below.

### Cloud AI

Open **Settings**, choose **AI service**, pick a service, paste its API key and save. Leave **Model** blank to use the default.

| Service | Key variable | Default model |
| --- | --- | --- |
| Google Gemini | `GEMINI_API_KEY` | `gemini-3.8-flash`, or `gemini-3.5-flash-lite` while it is overloaded or its free daily limit is used up |
| OpenAI | `OPENAI_API_KEY` | `gpt-6-luna` |
| Anthropic Claude | `ANTHROPIC_API_KEY` | `claude-haiku-5-5` |
| OpenRouter | `OPENROUTER_API_KEY` | `nvidia/nemotron-3.5-lightning:free` |
| NVIDIA | `NVIDIA_API_KEY` | `nvidia/nemotron-3.5-lightning-30b-a3b` |
| Custom service | `JARVIS_AI_KEY` | None; enter one |

**Custom service** accepts any service with OpenAI-style chat completions and tool calling, such as Groq or DeepSeek.

Jarvis encrypts the key for your Windows account and saves it in `%LOCALAPPDATA%\Jarvis\ai.json`. You can leave the key blank in Settings and set the key variable instead.

While cloud AI is on, your messages, this session's recent conversation and skill results go to the service you chose. Facts you asked Jarvis to remember are included too. **If Wake word is off, this includes anything the microphone transcribes.** The service may charge for use.

To choose the service with environment variables, set `JARVIS_AI_PROVIDER` to `gemini`, `openai`, `claude`, `openrouter`, `nvidia` or `custom`. `JARVIS_AI_MODEL` and, for a custom service, `JARVIS_AI_URL` are also read. When `JARVIS_AI_PROVIDER` is set, it overrides Settings. An empty value turns AI off.

### Ollama

To enable the Ollama provider, install and start Ollama yourself, obtain a model separately, then set the environment variables before launching Jarvis:

```powershell
$env:JARVIS_AI_PROVIDER = "ollama"
$env:JARVIS_OLLAMA_MODEL = "llama3.2"
py jarvis.py
```

`JARVIS_OLLAMA_URL` can override the default local endpoint `http://127.0.0.1:11434`. If Ollama is unreachable or the model is missing, Jarvis explains what is missing and continues to use its built-in skills. No model is downloaded by this project. The tool interface is constrained to registered skills; it cannot run arbitrary Python or shell commands.

For screen questions with Ollama, set `JARVIS_OLLAMA_VISION_MODEL` to a model that reads pictures.

## Memory, PC controls and Pilot

These work by typing or voice. Screen questions and desktop automation need a compatible AI model.

| Say | What happens |
| --- | --- |
| “Remember that I park on level 3”, “What do you remember?”, “Forget parking” | Saved in `%LOCALAPPDATA%\Jarvis\jarvis.db` on this PC. Passwords and card numbers are refused. |
| “Remind me to call Mom in 20 minutes”, “My reminders”, “Cancel reminder call Mom” | Jarvis speaks the reminder. It must be open; missed reminders appear the next time you start it. |
| “Volume 40”, “Mute”, “Brightness up”, “Next song”, “Pause”, “Battery” | Runs at once, without AI. |
| “Lock my PC”, “Shut down”, “Restart”, “Cancel shutdown” | Power actions ask first and wait 20 seconds. |
| “List workflows”, “Run workflow Backup” | Controls n8n. Set `N8N_API_KEY`, and `N8N_URL` if it isn't `http://localhost:5678`. Running a workflow needs a Webhook trigger in it. |
| “What's on my screen?” | Sends one picture of your screen to your AI service. It isn't saved by Jarvis. |
| “SkyDive: add 12 and 30 in Calculator” | Requests permission to use your mouse and keyboard. See [SkyDive](#skydive). |

**Pilot safety.** Press **Esc twice** or move the mouse to stop. Pilot asks before pressing buttons such as Send, Buy or Delete, before pressing Enter in a message box, and before opening a website you didn't name. It refuses password boxes, terminals, code editors, password managers and windows whose title mentions banking or payment. The AI service receives the names and text of controls in the windows Pilot uses. Pilot can still make mistakes, so watch it work.

Screen questions, local SkyDive, provider-backed SkyDive and Pilot each require separate permission. Start a new chat to clear those permissions.

## Skills and safety

Built-in skills include time/date, arithmetic, web search, a small allowlist of sites and Windows apps, current weather, headlines, Wikipedia summaries, jokes, and screenshots. Office apps and Spotify can be opened if installed. Screenshot capture requires an explicit confirmation and saves under `Pictures\Jarvis Screenshots`. Broad file hiding, arbitrary shell access, and force-killing processes are not available in the local GUI assistant.

The supported launch path is `jarvis.py`. The older `jarvis2.0.py` launcher also includes legacy commands. Its weather and news commands require `OPENWEATHER_API_KEY` and `NEWS_API_KEY` respectively.

To launch the older `jarvis2.0.py` dashboard explicitly, run it from the project root with the project environment:

```powershell
.\.venv\Scripts\python.exe .\jarvis2.0.py
```

`jarvis2.0.py` uses the shared desktop interface through `New folder\files\ai_assistant_ui.py`. It has broader system controls than the main assistant. The **Legacy commands** label identifies this window. If the dashboard import fails, `jarvis2.0.py` reports the import error and falls back to voice-only mode.

## Optional legacy modules

Install these additional packages only if you run a legacy launcher. They include the legacy command libraries and optional brightness and recording support.

```powershell
py -m pip install -r requirements-legacy.txt
```

The workspace selects `.venv` and adds `New folder\files` as a Python analysis path so Pylance can resolve the existing `ai_assistant_ui.py`. `jarvis2.0.py` adds that same local folder to its import path when it starts from the project root. Screen recording with loopback audio depends on a working Windows audio device/loopback support; brightness controls depend on monitor and driver support. MoviePy is pinned below version 2 because the legacy recording code uses the MoviePy 1.x `moviepy.editor` API.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## SkyDive

Choose **SkyDive** (Ctrl+D) to turn the console amber, or choose **Try Calculator** to draft a sample task. Review the privacy notice below the message box before pressing **Start**. You can also say or type `SkyDive: <task>`. Move the mouse or press a key to take over. Say or type `continue` to resume an interrupted task.

The SkyDive engine uses the configured AI service for screenshots unless **Private SkyDive** is on or no AI service is configured. Local operation needs `qwen3.5:4b` in Ollama. If the engine is missing, Private SkyDive stops. With that option off, the Pilot fallback can share window names and text with the configured service after permission.

The engine is a copy. After changing the SkyDive project, run `.venv\Scripts\python.exe skydive\sync.py` (needs Rust).
It only reads from that project, and keeps the previous engine if the new one doesn't build or pass its tests.
