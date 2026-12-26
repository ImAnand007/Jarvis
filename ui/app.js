let api, setup, prefs = {}, voice = "STOPPED", busy = false, speaking = false, flying = false, diveMode = false, mission = null, askId = 0, brain = {};

// Status

const VOICE = {
  STARTING: ["Starting", "Loading offline speech"], WAITING: ["Say “Hey Jarvis”", "Wake word active · Local transcription"],
  LISTENING: ["Listening", "Speak now"], PROCESSING: ["Thinking", ""], STOPPING: ["Stopping", ""],
  STOPPED: ["Ready", "Microphone off"], ERROR: ["Mic unavailable", "Click the microphone to try again"],
  OFFLINE: ["Voice is offline", "Check your connection and retry"],
};
function showPrivacy() {
  const explicit = /^\s*(?:(?:start |begin )?(?:a )?sky ?dive|pilot)\b/i.test($("text").value);
  let note = "";
  if (diveMode || flying || explicit) {
    if (brain.dive === "basic") {
      if (prefs.local_dive) note = "Private SkyDive needs the SkyDive engine. Desktop control is unavailable.";
      else if (brain.enabled) note = "Pilot shares window names and text with " + brain.name + ". Move the mouse to stop.";
      else note = "SkyDive engine unavailable. Pilot needs an AI service.";
    } else if (brain.dive === "engine") {
      note = (brain.dive_local ? "SkyDive processes your screen on this PC." : `SkyDive sends screenshots to ${brain.name}.`) + " Move your mouse to take over.";
    }
  }
  $("privacy").textContent = note;
}
$("text").addEventListener("input", showPrivacy);
function showState() {
  let [title, detail] = VOICE[voice] || [voice, ""];
  if (busy || voice === "PROCESSING") [title, detail] = ["Thinking", ""];
  if (speaking) [title, detail] = ["Speaking", voice === "WAITING" ? "Say “Hey Jarvis” to interrupt" : ""];
  if (diveMode && !busy && !speaking && ["STOPPED", "WAITING"].includes(voice)) {
    title = brain.dive === "basic" ? (prefs.local_dive || !brain.enabled ? "Unavailable" : "Pilot mode") : "SkyDive mode";
    detail = voice === "WAITING" ? "Wake word active · Type a task below" : "Microphone off · Type a task below";
  }
  if (flying) [title, detail] = ["SkyDive is flying", "Move your mouse to take over"];
  if (voice === "LISTENING" && !prefs.wake) detail = "Google transcribes your speech";
  $("state-title").textContent = title; $("state-detail").textContent = detail;
  $("chat-status").textContent = [title, detail].filter(Boolean).join(" · ");
  const thinking = busy || voice === "PROCESSING";
  Orb.set({ listen: voice === "LISTENING" ? 1 : 0, think: thinking && !speaking ? 1 : 0, speak: speaking ? 1 : 0, dive: flying || diveMode ? 1 : 0 });
  document.body.classList.toggle("diving", flying || diveMode);
  paintSky();
  document.body.classList.toggle("busy", thinking || speaking || flying || voice === "LISTENING");
  $("mic").setAttribute("aria-pressed", ["WAITING", "LISTENING", "PROCESSING", "STARTING"].includes(voice));
  $("mic").disabled = voice === "STOPPING";
  $("send").disabled = thinking && !flying;
  $("touch").disabled = $("mic").disabled;
  $("touch").setAttribute("aria-pressed", $("mic").getAttribute("aria-pressed"));
  const micLabel = $("mic").getAttribute("aria-pressed") === "true" ? "Turn off microphone" : "Turn on microphone";
  $("touch").title = $("mic").title = micLabel + " (Ctrl M)";
  $("dive").disabled = flying;
  $("dive").querySelector("span").textContent = flying ? "Flying" : "SkyDive";
  const action = flying ? "Redirect" : diveMode ? "Start" : "Send";
  $("send").querySelector("span").textContent = action;
  $("send").setAttribute("aria-label", action);
  $("send").title = action + " (Enter)";
  $("text").placeholder = flying ? "Change its instructions" : diveMode ? "What should SkyDive do on your screen?" : "Ask Jarvis anything";
  showPrivacy();
}
let noticeTimer = 0;
function notice(text) {
  clearTimeout(noticeTimer); $("notice").textContent = text;
  noticeTimer = setTimeout(() => { noticeTimer = 0; $("notice").textContent = ""; }, 6000);
}

// Conversation

function latest() {
  const log = $("log");
  log.scrollTop = log.scrollHeight;
  atEnd = true; $("latest").hidden = true;
}
let atEnd = true;
$("latest").onclick = latest;
$("log").addEventListener("scroll", () => {
  const log = $("log");
  atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 45;
  $("latest").hidden = atEnd;
});
new ResizeObserver(() => { if (atEnd) latest(); }).observe($("log"));
function add(element) {
  if (!element.isConnected) $("log").append(element);
  if (atEnd) latest();
}
function expandChat(expanded) {
  document.body.classList.toggle("expanded", expanded);
  const btn = $("expand");
  btn.title = expanded ? "Collapse conversation (Esc)" : "Expand conversation";
  btn.setAttribute("aria-label",btn.title);
  btn.replaceChildren(icon(expanded ? "shrink" : "expand"));
}
$("expand").onclick = () => expandChat(!document.body.classList.contains("expanded"));
function message(speaker, text, warning) {
  const e = make("div", `message ${speaker === "You" ? "you" : "jarvis"}${warning ? " warning" : ""}`);
  const meta = make("div","meta"), body = make("p");
  const time = new Date().toLocaleTimeString([], {hour:"numeric",minute:"2-digit"});
  const copy = make("button","icon");
  copy.type = "button"; copy.title = "Copy message"; copy.setAttribute("aria-label",copy.title); copy.append(icon("copy"));
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(text); copy.replaceChildren(icon("check"));
      setTimeout(() => copy.replaceChildren(icon("copy")),1500);
    } catch { notice("Select the message and press Ctrl C to copy it."); }
  };
  meta.append(make("strong","",speaker), make("time","",time), copy);
  e.append(meta,body);
  for (const part of text.split(/(https:\/\/[^\s<>"]+)/)) {
    if (!part.startsWith("https://")) { body.append(part); continue; }
    const link = make("a", "", part); link.tabIndex = 0; link.setAttribute("role", "link");
    link.onclick = () => api.open_link(part); link.onkeydown = (k) => k.key === "Enter" && link.click();
    body.append(link);
  }
  Orb.pulse(); add(e); if (speaker === "You") latest();
}
function dive(event) {
  if (event.type === "started") {
    flying = true; mission = make("section", "mission"); mission.steps = make("ol"); mission.count = 0;
    const stop = make("button", "", "Stop SkyDive"), row = make("div", "row");
    stop.onclick = () => api.stop_dive(); row.append(stop); mission.stop = row;
    mission.append(make("h2", "", event.goal), mission.steps, row); add(mission);
  }
  if (!mission) return;
  const step = (text, kind, mark) => { const li = make("li", kind, text); li.dataset.step = mark; mission.steps.append(li); add(mission); };
  if (event.type === "action_done") step(event.description, "", ++mission.count);
  if (event.type === "rejected") step(`${event.description}: ${event.reason}`, "refused", "×");
  if (event.type === "said") step(event.text, "said", "›");
  if (event.type === "finished") { flying = false; mission.stop.remove(); mission = null; setDive(false); }
  showState();
}
function showMemory({ facts, reminders }) {
  $("next").replaceChildren(...reminders.map(([text, when]) => {
    const li = make("li", "", text); li.append(make("small","",when)); return li;
  }));
  if (!reminders.length) $("next").append(make("li","","No reminders set"));
  $("facts").replaceChildren(...facts.map((fact) => make("li", "", fact)));
  if (!facts.length) $("facts").append(make("li","","No saved memories"));
  $("count").textContent = facts.length;
  $("summary").replaceChildren();
  if (reminders.length) {
    const [first, when] = reminders[0];
    $("summary").append(make("span","",first), make("small","",when + (reminders.length>1 ? "  ·  +" + (reminders.length-1) : "")));
  } else $("summary").append(make("span","empty","No reminders set"));
}
for (const id of ["memory-open","summary","remember"]) $(id).onclick = () => $("memory").showModal();
$("remind").onclick = $("add-reminder").onclick = () => {
  $("memory").close(); useExample(setup.skills.find(s => s.name === "Reminder").example);
};

const HANDLERS = {
  welcome: (m) => Intro.spoken(m.line),
  message: (m) => message(m.speaker, m.text, m.warning), voice: (m) => { voice = m.state; if (!["WAITING", "LISTENING"].includes(voice)) document.documentElement.style.setProperty("--glow", 0); showState(); },
  busy: (m) => { busy = m.on; showState(); }, speaking: (m) => { speaking = m.on; showState(); },
  level: (m) => { Orb.set({ level: m.value }); document.documentElement.style.setProperty("--glow", m.value.toFixed(2)); }, usage: showUsage, notice: (m) => notice(m.text), dive: (m) => dive(m.event),
  memory: showMemory, prefs: (m) => showPrefs(m.prefs), cleared: () => { $("log").replaceChildren(); $("text").focus(); },
  ai: (m) => { brain = m; $("brain-name").textContent = m.name + (m.model ? ` · ${m.model.split("/").pop()}` : ""); $("brain").title = $("brain-name").textContent + " · Change AI service"; showState(); },
  confirm: (m) => { askId = m.id; $("confirm-text").textContent = m.text; document.querySelectorAll("dialog[open]").forEach((d) => d.close()); $("confirm").showModal(); $("confirm-no").focus(); },
  answered: (m) => { if (m.id === askId) { askId = 0; $("confirm").close(); } },
};
function answer(value) { if (askId) { const id = askId; askId = 0; api.reply(id, value); } $("confirm").close(); }
$("confirm-yes").onclick = () => answer(true); $("confirm-no").onclick = () => answer(false);
$("confirm").addEventListener("cancel", () => answer(false));

// Composer

function setDive(on) { if (flying) return; diveMode = on; $("dive").setAttribute("aria-pressed", on); showState(); }
$("dive").onclick = () => { setDive(!diveMode); $("text").focus(); };
$("mic").onclick = () => api.toggle_mic();
$("touch").onclick = () => { Orb.pulse(); if (!$("mic").disabled) api.toggle_mic(); };
$("composer").onsubmit = (e) => {
  e.preventDefault();
  const text = $("text").value.trim();
  if (!text || $("send").disabled) return;
  $("text").value = ""; showPrivacy(); $("text").focus(); api.send(text, diveMode && !flying);
};
function choose(title,detail,button,accept) {
  $("choice-title").textContent = title; $("choice-detail").textContent = detail;
  $("choice-yes").textContent = button;
  $("choice-yes").onclick = () => { $("choice").close(); accept(); };
  $("choice").showModal();
}
$("new-chat").onclick = () => {
  const clear = async () => { if (!await api.new_chat()) notice("Wait for the current task to finish."); };
  if ($("log").querySelector(".you, .mission")) {
    choose("Start a new chat?", "This clears the conversation. Reminders and saved memories will stay.", "New chat", clear);
  } else clear();
};
function useExample(example) {
  if (flying) return notice("Finish SkyDive before starting another task.");
  const apply = () => {
    const jump = example.startsWith("SkyDive: ");
    const value = jump ? example.slice("SkyDive: ".length) : example;
    const box = $("text"), start = value.indexOf("[");
    box.value = value.replace(/[[\]]/g, ""); setDive(jump); box.focus();
    if (start >= 0) box.setSelectionRange(start, value.indexOf("]") - 1);
  };
  if ($("text").value.trim()) choose("Replace your draft?", "Your current message will be replaced with this example.", "Replace", apply);
  else apply();
}
const skillIcons = {"Weather":"weather","Latest news":"news","Open an app":"app","Reminder":"bell",
  "SkyDive":"dive","Calculate":"calc","Date and time":"clock"};
function showPalette() {
  const wanted = $("palette-text").value.trim().toLowerCase();
  const results = setup.skills.filter(s => (s.name+" "+s.example).toLowerCase().includes(wanted));
  $("palette-list").replaceChildren(...results.map(s => {
    const b = make("button"), words = make("span","",s.name);
    words.append(make("small","",s.example.replace(/[[\]]/g, "")));
    b.append(icon(skillIcons[s.name] || "search"),words,icon("arrow"));
    b.onclick = () => { $("palette").close(); useExample(s.example); }; return b;
  }));
  if (!results.length) $("palette-list").append(make("p","note","No matching skills. Try a different search."));
  $("palette-list").scrollTop = 0;
}
const openPalette = () => { $("palette-text").value = ""; showPalette(); $("palette").showModal(); };
$("palette-open").onclick = openPalette; $("palette-text").oninput = showPalette;
$("palette").onkeydown = (e) => {
  const all = [...$("palette-list").querySelectorAll("button")], i = all.indexOf(document.activeElement);
  if (e.key === "Enter" && e.target === $("palette-text")) { e.preventDefault(); all[0]?.click(); }
  const next = e.key === "ArrowDown" ? all[i + 1] : e.key === "ArrowUp" ? all[i - 1] || $("palette-text") : null;
  if (next) { e.preventDefault(); next.focus(); }
};

// Settings

const TOGGLES = [
  ["speech", "Spoken replies", "Read replies aloud."], ["autostart", "Listen on startup", "Turn on the microphone after the greeting."],
  ["wake", "Wake word", "Wait for “Hey Jarvis”. When off, everything the microphone hears goes to Google."],
  ["local_dive", "Private SkyDive", "Keep screenshots on this PC. Requires the SkyDive engine and qwen3.5:4b in Ollama."],
  ["motion", "Animation", "Animate the sphere and instruments. Windows reduced motion takes priority."],
  ["intro", "Opening animation", "Six cursors build the window when Jarvis opens. Needs Animation on."],
];
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
function syncMotion() {
  const enabled = prefs.motion && !reduced.matches;
  Orb.motion(enabled); document.body.classList.toggle("still", !enabled);
}
reduced.addEventListener("change",syncMotion);
for (const [key,name,detail] of TOGGLES) {
  const b = make("button","toggle"), words = make("span","",name);
  words.append(make("small","",detail)); b.type = "button"; b.id = "toggle-"+key;
  b.setAttribute("role","switch"); b.append(words,make("i"));
  b.onclick = () => api.set_preference(key,!prefs[key]);
  $("toggles").append(b);
}
$("speech").onclick = () => $("toggle-speech").click();
function showPrefs(values) {
  prefs = values;
  for (const [key] of TOGGLES) $("toggle-"+key).setAttribute("aria-checked",prefs[key]);
  $("speech").replaceChildren(icon(prefs.speech ? "sound" : "mute"));
  $("speech").setAttribute("aria-pressed",prefs.speech);
  $("speech").title = prefs.speech ? "Turn off spoken replies" : "Turn on spoken replies";
  syncMotion(); showState();
}
function showService() {
  const service = setup.services.find((s) => s.id === $("ai-service").value), saved = setup.ai.provider === service?.id;
  $("ai-fields").hidden = !service; $("ai-error").textContent = ""; $("ai-key").value = "";
  if (!service) return;
  $("ai-url-row").hidden = service.id !== "custom";
  $("ai-url").value = saved ? setup.ai.url : ""; $("ai-model").value = saved ? setup.ai.model : "";
  $("ai-model").placeholder = service.model || "Model name";
  $("ai-key").placeholder = saved && setup.ai.has_key ? "Saved. Leave blank to keep it" : `Paste your key, or set ${service.variable}`;
}
function settingsTab(id) {
  for (const tab of document.querySelectorAll("#tabs button")) {
    const target = tab.getAttribute("aria-controls");
    tab.setAttribute("aria-pressed", id === target);
    $(target).hidden = id !== target;
  }
}
for (const tab of document.querySelectorAll("#tabs button")) tab.onclick = () => settingsTab(tab.getAttribute("aria-controls"));
function openSettings(tab) {
  $("ai-service").value = setup.ai.provider; showService(); settingsTab(tab);
  $("settings").showModal(); $("settings").scrollTop = 0;
}
$("settings-open").onclick = () => openSettings("toggles");
$("brain").onclick = () => openSettings("ai");
$("settings").onclose = () => { $("ai-key").value = ""; };
$("ai-service").onchange = showService;
$("ai").onsubmit = async (e) => {
  e.preventDefault();
  const [provider, key, model, url] = ["ai-service", "ai-key", "ai-model", "ai-url"].map((id) => $(id).value.trim());
  const problem = await api.save_ai(provider, key, model, url);
  $("ai-error").textContent = problem || "";
  if (problem) return;
  setup.ai = { provider, model, url, has_key: Boolean(key) || (setup.ai.provider === provider && setup.ai.has_key) };
  $("ai-key").value = ""; $("settings").close(); notice("AI service saved.");
};
document.querySelectorAll("[data-close]").forEach((b) => b.onclick = () => b.closest("dialog").close());

addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !document.querySelector("dialog[open]")) expandChat(false);
  if (!e.ctrlKey || e.altKey || document.querySelector("dialog[open]")) return;
  const action = { k: openPalette, m: () => $("mic").click(), n: () => $("new-chat").click(), d: () => $("dive").click(), l: () => $("text").focus() }[e.key.toLowerCase()];
  if (action) { e.preventDefault(); action(); }
});
const localClock = new Intl.DateTimeFormat([], {hour:"numeric",minute:"2-digit",second:"2-digit"});
function tick() {
  const now = new Date(), parts = localClock.formatToParts(now);
  const part = type => parts.find(p => p.type === type)?.value || "";
  $("hour").textContent = part("hour")+":"+part("minute");
  $("seconds").textContent = ":"+part("second");
  $("period").textContent = part("dayPeriod");
  $("date").textContent = now.toLocaleDateString([], { weekday:"long",day:"numeric",month:"long" });
}
tick(); setInterval(tick,1000);

async function start() {
  if (api) return;
  api = window.pywebview.api; setup = await api.ready();
  $("ai-service").append(new Option("Off: built-in skills only", ""), ...setup.services.map((s) => new Option(s.name, s.id)));
  const actions = ["Weather","Latest news","Open an app","Reminder","SkyDive"];
  for (const name of actions) {
    const skill = setup.skills.find(s => s.name === name);
    if (!skill) continue;
    const b = make("button"), label = make("span","",name);
    if (name === "SkyDive") { b.className = "example"; label.append(make("small","","Try Calculator")); }
    b.title = skill.example.replace(/[[\]]/g,"");
    b.append(icon(skillIcons[name]),label,icon("arrow")); b.onclick = () => useExample(skill.example);
    $("launch").append(b);
  }
  showPrefs(setup.prefs); $("text").focus();
  api.begin(Intro.play(prefs.intro && prefs.motion && !reduced.matches, () => api.cue(), () => api.skip_welcome()));
  for (;;) for (const m of await api.poll()) HANDLERS[m.type]?.(m);
}
if (window.pywebview?.api?.ready) start(); else addEventListener("pywebviewready", start);
