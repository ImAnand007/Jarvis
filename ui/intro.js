// Opening animation: six cursors fly out of the centre, build the window, then
// return and become the sphere, while Jarvis says the welcome. It only covers a working window. Any click, key
// or dialog ends it, and a timer reveals the window if anything goes wrong.
const Intro = (() => {
  const LENGTH = 5300, ARROW = "M3 3 27.5 12.5 16.5 16.5 12.5 27.5Z";
  // name, colour, two jobs: elements to reveal, the label, and how they appear
  const CREW = [
    ["Maya", "#ff4d6d", [["header"], "Rectangle"], [["#state"], "Type"]],
    ["Dev", "#3d8dff", [["#today"], "Type"], [["#ring", "#usage"], "Ellipse"]],
    ["Sora", "#22c58b", [["#launch-box"], "Rectangle"], [["#hints", "#privacy"], "Type"]],
    ["Leo", "#ffa62b", [["#talk"], "Rectangle"]],
    ["Ines", "#e65cf0", [["#organizer"], "Rectangle"]],
    ["Kai", "#25c5e0", [["#composer"], "Rectangle"]],
  ];
  const find = s => document.querySelector(s);
  const body = document.body, orb = find("#orb"), dial = find("#ring");
  const parts = CREW.flatMap(c => c.slice(2)).flatMap(job => job[0]).map(find);
  const clamp = v => Math.max(0, Math.min(1, v));
  const span = (t, a, b) => clamp((t - a) / (b - a));
  const soft = u => u * u * (3 - 2 * u);
  const mix = (a, b, u) => a + (b - a) * u;
  // When each line starts, on the animation's clock. The crew waits for the first to be said.
  const LINES = [[0, "Welcome back, sir"], [860, "Loading all the systems"], [3950, "Systems are ready to use"]];
  const HOLD = 850;
  let layer = null, workers = [], chief = null, over = false, words = null;
  let clock = 0, real = 0, last = 0, line = -1, said = -1, cue = null, skipped = null;

  // Everything is hidden from the first paint, so the finished window never flashes first.
  body.classList.add("opening");
  let rescue = setTimeout(end, 6000);

  function end(done) {
    if (over) return;
    over = true;
    if (layer && done !== true) skipped?.();
    clearTimeout(rescue);
    removeEventListener("keydown", end, true);
    body.classList.remove("opening");
    for (const e of [...parts, orb]) e.style.opacity = e.style.clipPath = "";
    layer?.remove();
  }

  function node(name, parent, text) {
    const e = document.createElement("div");
    e.className = name; if (text) e.textContent = text;
    parent.append(e);
    return e;
  }
  function cursor(color, size) {
    const e = node("crew", layer);
    e.style.setProperty("--c", color);
    e.innerHTML = `<svg viewBox="0 0 32 32" width="${size}" height="${size}"><path d="${ARROW}"/></svg>`;
    return e;
  }

  // Returns whether the animation runs, so Jarvis knows to wait for its cues.
  function play(wanted, onCue, onSkip) {
    if (over || layer) return false;
    if (!wanted || document.hidden) { end(); return false; }
    cue = onCue; skipped = onSkip;
    layer = node("", body); layer.id = "intro"; layer.setAttribute("aria-hidden", "true");
    chief = cursor("#67e5ff", 84); chief.classList.add("chief");
    workers = CREW.map(([name, color, ...jobs]) => {
      const frame = node("frame", layer), e = cursor(color, 30), tag = node("tag", e);
      node("name", tag, name);
      const act = node("act", tag);
      // A part hidden by the current window size has no job to do.
      return { e, frame, act, jobs: jobs.map(([names, label]) => ({ names: names.map(find), label })).filter(j => j.names[0].getBoundingClientRect().width) };
    });
    words = node("words", layer); node("line", words); node("load", words);
    node("skip", layer, "Click to skip");
    layer.onpointerdown = event => { event.preventDefault(); end(); };
    addEventListener("keydown", end, true);
    for (const e of parts) e.style.opacity = 0;
    orb.style.opacity = 0;
    body.classList.remove("opening");
    clearTimeout(rescue); rescue = setTimeout(end, LENGTH + 14000);
    requestAnimationFrame(t => { last = t; step(t); });
    return true;
  }

  const place = (e, x, y, s = 1) => { e.style.transform = `translate3d(${x.toFixed(1)}px,${y.toFixed(1)}px,0) scale(${s.toFixed(3)})`; };
  function arc(a, b, u, bend) {
    const x = (a[0] + b[0]) / 2 - (b[1] - a[1]) * bend, y = (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend, v = 1 - u;
    return [v * v * a[0] + 2 * v * u * x + u * u * b[0], v * v * a[1] + 2 * v * u * y + u * u * b[1]];
  }
  function reveal(job, u) {
    const [w, h] = [job.box.width, job.box.height], s = soft(u), spare = 40 * s ** 12; // room for glows, once drawn
    // Words appear left to right; shapes are dragged out from their corner.
    const right = (1 - s) * w - spare, bottom = job.label === "Type" ? -40 : (1 - s) * h - spare;
    for (const e of job.names) {
      e.style.opacity = u > 0 ? "" : 0;
      e.style.clipPath = u < 1 ? `inset(-40px ${right.toFixed(1)}px ${bottom.toFixed(1)}px -40px)` : "";
    }
    return [job.box.left + w * s, job.box.top + h * (job.label === "Type" ? .55 : s)];
  }

  function step(now) {
    if (over) return;
    const dt = Math.min(now - last, 60);
    last = now; real += dt; clock += dt;
    if (clock > HOLD && line < 1 && real < 9000 && (said < 0 || real < 1900)) clock = HOLD;
    const t = clock;
    if (document.querySelector("dialog[open]")) return end();
    if (t >= LENGTH) return end(true);
    while (LINES[line + 1]?.[0] <= t) { line++; words.firstChild.textContent = LINES[line][1]; cue?.(); }
    const d = dial.getBoundingClientRect(), cx = d.width ? d.left + d.width / 2 : innerWidth / 2, cy = d.width ? d.top + d.height / 2 : innerHeight / 2;
    const reach = Math.min(d.width * .62 || 200, innerWidth * .3);
    layer.style.setProperty("--skip", 1 - span(t, 900, 1200));

    const small = d.width < 380;
    words.classList.toggle("small", small);
    words.style.transform = `translate(${cx.toFixed(1)}px,${(cy + (small ? 40 : 66)).toFixed(1)}px)`;
    words.style.opacity = span(real, 150, 600) * (1 - span(t, LENGTH - 450, LENGTH));
    words.lastChild.style.opacity = span(t, 860, 1100);
    words.lastChild.style.setProperty("--done", soft(span(t, 860, 3950)));

    const merge = span(t, 3950, 4450);
    place(chief, cx, cy, mix(.5, 1, soft(span(real, 0, 450))) * mix(1, .25, soft(merge)));
    chief.style.opacity = span(real, 0, 350) * (1 - merge);
    orb.style.opacity = soft(span(t, 3950, 4700));
    if (merge && !step.pulsed) { step.pulsed = true; Orb.pulse(); }

    workers.forEach((k, i) => {
      const turn = i * Math.PI / 3 + real * .0016 + .25 * Math.sin(real * .0011 * (1 + i * .15) + i * 2);
      const close = 1 - soft(span(t, 3650, 4350));             // the last orbit tightens into the centre
      const ring = [cx + Math.cos(turn) * reach * close, cy + Math.sin(turn) * reach * .56 * close];
      const late = i * 45;
      let at = ring, busy = null, drawn = 0;
      for (const j of k.jobs) j.box = j.names[0].getBoundingClientRect();
      const [one, two] = k.jobs;
      if (one) {
        const a = span(t, 1500 + late, two ? 2250 + late : 2700 + late), b = two ? span(t, 2620 + late, 3280 + late) : 0;
        const p = reveal(one, a), q = two && reveal(two, b);
        const start = [one.box.left, one.box.top + (one.label === "Type" ? one.box.height * .55 : 0)];
        const next = two && [two.box.left, two.box.top + (two.label === "Type" ? two.box.height * .55 : 0)];
        at = a ? p : arc(ring, start, soft(span(t, 850 + late, 1500 + late)), i % 2 ? .25 : -.25);
        if (a > 0 && a < 1) { busy = one; drawn = a; }
        if (two && a === 1) at = b ? q : arc(p, next, soft(span(t, 2250 + late, 2620 + late)), .18);
        if (b > 0 && b < 1) { busy = two; drawn = b; }
        at = arc(at, ring, soft(span(t, 3300 + late, 3980 + late)), i % 2 ? .25 : -.25);
      }
      place(k.e, at[0], at[1], mix(1, .4, soft(span(t, 4000, 4400))));
      k.e.style.opacity = span(real, 120 + late, 420 + late) * (1 - span(t, 4100, 4420));
      k.e.classList.toggle("left", at[0] > innerWidth - 150);
      k.act.parentNode.style.opacity = 1 - span(t, 3750, 4000);
      k.act.style.opacity = busy ? 1 : 0;
      if (busy && k.act.textContent !== busy.label) k.act.textContent = busy.label;
      const box = busy && busy.label !== "Type";
      k.frame.style.opacity = box ? 1 : 0;
      if (box) {
        const s = soft(drawn);
        Object.assign(k.frame.style, { left: busy.box.left + "px", top: busy.box.top + "px", width: busy.box.width * s + "px", height: busy.box.height * s + "px" });
      }
    });
    requestAnimationFrame(step);
  }
  return { play, end, spoken(n) { said = Math.max(said, n); } };
})();
