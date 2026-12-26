// All artwork is local. The sky is painted once per size and palette, behind the live orb.
const $ = (id) => document.getElementById(id);
const make = (tag, className, text) => {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text !== undefined) e.textContent = text;
  return e;
};
const paths = {
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  chat: "M7 18H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v9a3 3 0 0 1-3 3h-6l-5 4zM8 9h8M8 13h5",
  edit: "M12 4H6a3 3 0 0 0-3 3v11a3 3 0 0 0 3 3h11a3 3 0 0 0 3-3v-6M10 11l8-8a2.1 2.1 0 0 1 3 3l-8 8-4 1z",
  expand: "M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6",
  shrink: "M4 10h6V4m4 0v6h6m0 4h-6v6m-4 0v-6H4",
  settings: "M10 2h4l.6 2.4 2.5 1.5 2.4-.6 2 3.4-1.8 1.9v2.8l1.8 1.9-2 3.4-2.4-.6-2.5 1.5L14 22h-4l-.6-2.4-2.5-1.5-2.4.6-2-3.4 1.8-1.9v-2.8L2.5 8.7l2-3.4 2.4.6 2.5-1.5zM15.4 12a3.4 3.4 0 1 1-6.8 0 3.4 3.4 0 1 1 6.8 0",
  mic: "M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0zM5 11v1a7 7 0 1 0 14 0v-1M12 19v3",
  sound: "M3 9h4l5-4v14l-5-4H3zM16 8a6 6 0 0 1 0 8M19 5a10 10 0 0 1 0 14",
  mute: "M3 9h4l5-4v14l-5-4H3zM16 10l5 5m0-5-5 5",
  dive: "M2 11a10 8 0 0 1 20 0zM2 11l10 10 10-10M8 11q0-6 4-8 4 2 4 8l-4 10-4-10",
  send: "M12 20V4m-7 7 7-7 7 7", down: "M6 9l6 6 6-6", right: "M9 6l6 6-6 6",
  arrow: "M5 19 18 6M6 6h12v12", plus: "M5 12h14M12 5v14", close: "M6 6l12 12M6 18 18 6",
  clock: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2",
  bell: "M4 17h16l-2-4V9a6 6 0 0 0-12 0v4zM10 20a2 2 0 0 0 4 0M12 3V2",
  memory: "M12 6a4 4 0 0 0-8 1v1a4.8 4.8 0 0 0 0 8 4 4 0 0 0 8 2V6a4 4 0 0 1 8 1v1a4.8 4.8 0 0 1 0 8 4 4 0 0 1-8 2M4 8h2M20 8h-2M8 14q4 0 4-4m4 4q-4 0-4-4",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6",
  weather: "M7 18a4 4 0 0 1 0-8 5 5 0 0 1 10 2 3 3 0 1 1 1 6zM14 6a4 4 0 0 1 6 4M17 2v1m5 2-1 1M12 3l1 1",
  news: "M4 4h14v14a2 2 0 0 0 4 0V8h-4M4 4v14a2 2 0 0 0 2 2h14M8 8h6M8 12h6M8 16h3",
  app: "M3 5h18v14H3zM3 9h18M7 13l2 2-2 2m5 0h4",
  calc: "M5 3h14v18H5zM8 7h8m-8 5h1m3 0h.1m3 0h1m-8 4h1m3 0h.1m3 0h1",
  copy: "M8 8h12v13H8zM15 4H4v12", check: "M4 12l5 5L20 6",
  stop: "M5 5h14v14H5z",
};
function icon(key) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true"); s.setAttribute("class", "symbol");
  const p = document.createElementNS(s.namespaceURI, "path");
  p.setAttribute("d", paths[key]); s.append(p); return s;
}
document.querySelectorAll("[data-icon]").forEach((e) => e.replaceWith(icon(e.dataset.icon)));

const sky = $("sky"), ctx = sky.getContext("2d");
let painted = "";
function paintSky() {
  const w = innerWidth, h = innerHeight, ratio = Math.min(2, devicePixelRatio);
  const hot = document.body.classList.contains("diving");
  const version = [w,h,ratio,hot].join();
  if (painted === version || !ctx) return;
  painted = version;
  sky.width = Math.round(w * ratio); sky.height = Math.round(h * ratio);
  ctx.scale(ratio, ratio);
  let seed = 8143;
  const rand = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
  const glow = (x, y, radius, color) => {
    const g = ctx.createRadialGradient(x,y,0,x,y,radius);
    g.addColorStop(0, color); g.addColorStop(1, "transparent");
    ctx.fillStyle = g; ctx.fillRect(x-radius,y-radius,2*radius,2*radius);
  };
  glow(w*.5,h*.46,h*.72,hot ? "#9d330e55" : "#08469366");
  const horizon = x => h * (.614 + .68 * (x / w - .5) ** 2);
  for (let i=0; i<w*h/570; i++) {
    const x = rand()*w, y = rand()*h;
    if (y > horizon(x)) continue;
    const strength = rand()**4;
    ctx.fillStyle = hot ? "#ffe1c0" : "#d1edff";
    ctx.globalAlpha = .13 + strength*.7;
    ctx.beginPath(); ctx.arc(x,y,.22+strength*.72,0,2*Math.PI); ctx.fill();
    if (strength > .97) {
      glow(x, y, 5, hot ? "#ffa254aa" : "#64c6ffaa");
      ctx.fillRect(x-2.5,y-.25,5,.5); ctx.fillRect(x-.25,y-3,.5,6);
    }
  }
  ctx.globalAlpha = 1;
  // The atmosphere follows the arc of the planet. Faint pinpoints below the limb
  // cluster into bands, becoming sparse as the surface turns away from the light.
  const limb = new Path2D();
  limb.moveTo(0,horizon(0)); limb.quadraticCurveTo(w/2,h*.444,w,horizon(w));
  const surface = new Path2D(limb); surface.lineTo(w,h); surface.lineTo(0,h); surface.closePath();
  ctx.save();
  ctx.clip(surface);
  ctx.fillStyle = hot ? "#0e090a" : "#040a14"; ctx.fillRect(0,0,w,h);
  ctx.restore();
  ctx.globalCompositeOperation = "lighter";
  // Reuse a continuous vertical light falloff along the parabola. Layering
  // wide translucent strokes here creates visible concentric stripes.
  const band = document.createElement("canvas");
  const height = Math.ceil(h * .22);
  band.width = 1; band.height = 2 * height * ratio;
  const air = band.getContext("2d");
  const light = air.createLinearGradient(0, 0, 0, band.height);
  for (const [offset, opacity] of [[0,0],[.25,.055],[.4,.18],[.47,.34],[.49,.58],
                                  [.5,.95],[.51,.52],[.53,.24],[.59,.13],[.78,.03],[1,0]]) {
    light.addColorStop(offset,"rgba("+(hot ? "255,103,35" : "23,126,255")+","+opacity+")");
  }
  air.fillStyle = light; air.fillRect(0,0,1,band.height);
  ctx.save(); ctx.resetTransform();
  for (let x = 0; x < sky.width; x++) ctx.drawImage(band, x, Math.round((horizon(x/ratio)-height)*ratio));
  ctx.restore();
  ctx.lineWidth = .85; ctx.globalAlpha = .8;
  ctx.strokeStyle = hot ? "#ffca86" : "#90ecff"; ctx.stroke(limb);
  ctx.save(); ctx.clip(surface);
  for (let i=0; i<w*1.7; i++) {
    const x=rand()*w, d=rand()**2, y=horizon(x)+d*h*.16;
    const strength=rand()**3 * (1-d);
    ctx.globalAlpha = strength*.62;
    ctx.fillStyle = hot ? "#ff9d4d" : "#4b9bff";
    for (let j=0; j<8; j++) {
      const px = x+(rand()-.5)*26;
      ctx.fillRect(px,y+(rand()-.5)*h*.02*d+horizon(px)-horizon(x),.6+rand()*1.8,.4+rand()*.48);
    }
  }
  ctx.restore();
  ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
  const edge = ctx.createLinearGradient(0,0,w,0);
  for(const [where,alpha] of [[0,.96],[.19,.78],[.32,.04],[.39,.26],[.45,.9],[.55,.9],[.61,.26],[.68,.04],[.81,.78],[1,.96]]) {
    edge.addColorStop(where, "rgba(3,8,17,"+alpha+")");
  }
  ctx.fillStyle = edge; ctx.fillRect(0,0,w,h);
}
let resizing = 0;
addEventListener("resize", () => {
  cancelAnimationFrame(resizing); resizing = requestAnimationFrame(paintSky);
});
paintSky();

// Each quadrant is a live meter. Keep the numerals horizontal and in HTML so
// they stay legible when the dial scales down or display scaling changes.
const gauges = {};
const point = (a,r) => [r*Math.sin(a*Math.PI/180),-r*Math.cos(a*Math.PI/180)].map(n => n.toFixed(2)).join(" ");
const arc = (a,b,r) => "M"+point(a,r)+"A"+r+" "+r+" 0 0 1 "+point(b,r);
function stroke(d, style, parent = $("ring")) {
  const p = document.createElementNS(parent.namespaceURI,"path");
  p.setAttribute("d",d); p.setAttribute("class",style); parent.append(p); return p;
}
const RINGS = [["cpu","CPU"], ["memory","RAM"], ["disk","Storage"], ["battery","Battery"]];
const major = [], minor = [], marks = [];
for (let i=0; i<240; i++) {
  const a = i*1.5;
  (i%5 ? minor : major).push("M"+point(a,247)+"L"+point(a,i%5 ? 252 : 258));
  if (i%60 === 0) marks.push("M"+point(a-1,270)+"L"+point(a,262)+"L"+point(a+1,270)+"Z");
}
stroke(minor.join(""), "minor"); stroke(major.join(""), "major"); stroke(marks.join(""), "markers");
RINGS.forEach(([key, name], i) => {
  const start = [270,0,180,90][i];
  stroke(arc(start+3,start+87,222), "inner");
  stroke(arc(start+13,start+37,228)+arc(start+53,start+77,228), "minor");
  stroke(arc(start+3,start+87,239), "track");
  const meter = stroke(arc(start+3,start+87,239), "meter");
  meter.setAttribute("pathLength",100); meter.setAttribute("stroke-dasharray","100 200");
  meter.style.strokeDashoffset = 100;
  const x=i%2===0?-1:1, y=i<2?-1:1;
  stroke("M"+183*x+" "+183*y+"L"+217*x+" "+217*y+"H"+279*x, "leader");
  stroke("M"+181*x+" "+181*y+"l"+4*x+" "+4*y,"dot");
  stroke(arc(start+42,start+48,262),"index");
  const row = make("div"), value = make("dd","", "–");
  row.append(make("dt","",name), value); $("usage").append(row); gauges[key] = {meter, value};
});
function showUsage(data) {
  for (const [key] of RINGS) {
    const n = data[key], known = Number.isFinite(n), g = gauges[key];
    g.value.textContent = known ? Math.round(n)+"%" : "N/A";
    g.meter.style.strokeDashoffset = 100-(known ? Math.min(100,Math.max(n,0)) : 0);
    const alert = known && (key === "battery" ? n<15 : n>90);
    g.meter.classList.toggle("high",alert); g.value.classList.toggle("high",alert);
  }
}

for (const side of document.querySelectorAll(".signal i")) {
  [3,5,9,15,6,12,22,11,5,10,6,4].forEach((height,i) => {
    const bar = make("b");
    bar.style.setProperty("--h",height+"px"); bar.style.animationDelay = -(i*17%11)/9+"s"; side.append(bar);
  });
}
