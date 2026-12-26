const $ = (id) => document.getElementById(id);
let api, open = 0;
const say = (text, why = "") => {
  $("doing").textContent = text; $("why").textContent = why;
  $("now").scrollTop = 0;
};
const rest = () => { open = 0; $("foot").textContent = "Move your mouse or press a key to take over"; };
function button(text, value, plain) {
  const id = open, b = document.createElement("button");
  b.type = "button"; b.textContent = text; b.className = plain ? "plain" : "primary";
  b.onclick = () => {
    if (!id || id !== open) return;
    const answer = typeof value === "function" ? value() : value;
    rest(); api.reply(id, answer);
  };
  return b;
}
const HANDLERS = {
  started: (m) => { $("goal").textContent = $("goal").title = m.goal; $("step").textContent = "0"; $("of").textContent = ""; $("mark").style.transform = "translate(0, 10px)"; say("Getting ready"); rest(); },
  looking: () => { if (!open) say("Looking at the screen"); }, thinking: () => { if (!open) say("Deciding what to do"); },
  acting: (m) => say(m.description), action_done: (m) => say(m.description, m.result),
  rejected: (m) => say(`Skipped: ${m.description}`, m.reason), said: (m) => say(m.text),
  usage: (m) => { $("step").textContent = m.step; $("of").textContent = `of ${m.max_steps}`; $("mark").style.transform = `translate(0, ${10 + 170 * m.step / m.max_steps}px)`; },
  approval: (m) => {
    open = m.id; say(m.description, `${m.reason}. In: ${m.window}`);
    const yes = button("Allow", true); $("foot").replaceChildren(button("Don't allow", false, true), yes);
    // Money, deletion and security get a pause, so a click meant for something else can't approve them.
    if (m.risk === "critical") { yes.disabled = true; setTimeout(() => { yes.disabled = false; }, 1500); }
  },
  question: (m) => {
    open = m.id; say(m.question);
    const box = document.createElement("input"); box.setAttribute("aria-label", "Your answer"); box.placeholder = "Your answer";
    const go = button("Answer", () => box.value); box.onkeydown = (e) => { if (e.key === "Enter") go.click(); };
    $("foot").replaceChildren(box, go); box.focus();
  },
  answered: (m) => { if (m.id === open) rest(); }, finished: () => { rest(); say("Finished"); },
};
async function start() {
  if (api) return;
  api = window.pywebview.api; rest();
  for (;;) for (const m of await api.poll()) HANDLERS[m.type]?.(m);
}
if (window.pywebview?.api?.poll) start(); else addEventListener("pywebviewready", start);
