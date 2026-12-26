// Light is accumulated in a small square texture first. The second pass colors
// the exposure, so even many overlapping threads keep their fine blue edges.
const Orb = (() => {
  let canvas = document.getElementById("orb");
  const ring = document.getElementById("ring");
  const want = { listen: 0, think: 0, speak: 0, dive: 0, level: 0 };
  const now = { ...want };
  let moving = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  let time = 0, pulse = 1, birth = 0, last = 0, queued = false;
  let aimX = 0, aimY = 0, leanX = 0, leanY = 0;
  const TAU = 2 * Math.PI;
  const extent = 1.24; // Space for the outer glow, in orb radii.

  // Seed once so the constellations never jump with a resize or redraw.
  let seed = 32191;
  function random() {
    seed = seed * 16807 % 2147483647;
    return seed / 2147483647;
  }
  const samples = [];
  function thread(lat, density, layer, jitter) {
    const n = Math.round(density * Math.cos(lat));
    const start = random();
    for (let i = 0; i < n; i++) {
      const fraction = (i + start + random() * jitter) / n;
      const angle = layer === 3 ? (fraction - .5) * 3.8 : TAU * fraction;
      samples.push(angle, lat + (random() - .5) * jitter * .022, layer, random());
    }
  }
  // Fine, evenly spaced rows define the outer skin. A second set gathers in
  // narrow pleats, with sparse floating grains scattered between the layers.
  for (let i = 0; i < 148; i++) thread(Math.PI * ((i + .5) / 148 - .5), 356, 0, .55);
  for (const latitude of [-.76, -.08, .61]) {
    for (let i = -12; i <= 12; i++) thread(latitude + i * .013, 604, 1, .15);
  }
  for (let i = 0; i < 6200; i++) samples.push(random() * TAU, Math.asin(random() * 2 - 1), 2, random());
  // Give the front of the orb a distinct rolling crest, even when the
  // rotating pleats are edge-on. Only sample the arc facing the viewer.
  for (let i = -20; i <= 20; i++) thread(i * .015, 546, 3, .44);

  function renderer(gl) {
    function build(vertex, fragment) {
      const program = gl.createProgram();
      for (const [kind, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
        const shader = gl.createShader(kind);
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
        gl.attachShader(program, shader);
        gl.deleteShader(shader);
      }
      gl.bindAttribLocation(program, 0, "at");
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
      const uniforms = {};
      const count = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS);
      for (let i = 0; i < count; i++) {
        const name = gl.getActiveUniform(program, i).name;
        uniforms[name] = gl.getUniformLocation(program, name);
      }
      return { program, ...uniforms };
    }

    const cloud = build(`
      precision highp float;
      attribute vec4 at;
      uniform float t, voice, energy, birth, pulse;
      uniform vec2 lean;
      varying float light;
      mat2 turn(float a) { float c = cos(a), s = sin(a); return mat2(c, s, -s, c); }
      void main() {
        float noise = at.w;
        float thread = step(.5, at.z) - step(1.5, at.z);
        float crest = step(2.5, at.z);
        float dust = step(1.5, at.z) - crest;
        float v = at.y;
        float u = at.x + t * (.052 + .022 * cos(5. * v) + .06 * dust);
        float drift = .37 * sin(.32 * t);
        float flow = u + 1.42 * v + drift;
        float pleat = 3. * u + 6. * v - .27 * t;
        // Fold parallel latitudes back over one another. Taper the displacement
        // at both poles to keep the silhouette solid through the whole cycle.
        float wave = .32 * sin(2. * flow + .55 * sin(pleat)) + .14 * sin(pleat + .9);
        wave += .075 * cos(4. * u - 6. * v + .41 * t);
        float lat = v + cos(v) * (wave * (.85 + .31 * thread + .24 * energy)
          + voice * .075 * sin(6. * u + 4. * v + 3. * t));
        float lon = u + .32 * sin(v * 3.7 + .42 * cos(t * .31)) + lean.x;
        float ripple = sin(3. * u - 4. * v + t * .29 + 1.5 * sin(pleat));
        float radius = .924 + .043 * ripple + .027 * cos(pleat) + .026 * thread;
        if (crest > .5) {
          u = at.x;
          lon = u + lean.x;
          lat = v - .48 * sin(2.9 * u - .23 + .5 * drift + 1.6 * v)
            + .10 * sin(5. * u + .25 * t + 10. * v + .7)
            + (.045 + voice * .064) * sin(8. * u + 24. * v + t * .44)
            - .16 * sin(12. * v - .23 * t + 2. * u);
          radius = .83 + .10 * sin(2. * u + 8. * v + .4 * t);
        }
        radius += .01 * sin(11. * v + 7. * u + t * .65) + .03 * voice;
        radius += dust * (.29 * noise - .16 + .055 * sin(t + 32. * noise));
        radius += (1. - birth) * (.22 * noise - .12);
        vec3 q = radius * vec3(sin(lon) * cos(lat), sin(lat), cos(lon) * cos(lat));
        q.yz = turn(.12 + .14 * sin(.24 * t) + lean.y) * q.yz;
        q.xy = turn(.37 + .10 * sin(.33 * t)) * q.xy;
        vec2 p = q.xy * (.982 / (1. - .19 * q.z));
        float r = length(p);
        float front = smoothstep(-.28, .72, q.z);
        float rim = smoothstep(.64, .96, r);
        float glint = .5 + .5 * cos(4. * flow - .41 * t + 2. * sin(pleat));
        float twinkle = .65 + .35 * sin(t * (1. + 2. * noise) + 78. * noise);
        float spark = smoothstep(.94, 1., noise) * twinkle;
        float strength = (.28 + .72 * front) * (.52 + .98 * glint * glint);
        strength += rim * (.22 + .34 * glint);
        strength *= .5 + .72 * noise + 1.2 * spark;
        strength *= mix(1., .63, thread);
        strength = mix(strength, .24 + .53 * twinkle + spark, dust);
        strength = mix(strength, (.83 + 1.15 * noise) * front * (1. - smoothstep(.1, .31, abs(v))), crest);
        float signal = (r - pulse * 1.18) * 14.;
        strength *= 1. + .23 * energy + 1.6 * exp(-signal * signal) * (1. - pulse);
        light = .21 * strength * (.70 + .30 * birth) * (1. - smoothstep(1.025, 1.13, r));
        gl_Position = vec4(p / ${extent}, 0., 1.);
        gl_PointSize = 1.85 - .4 * thread - .20 * crest + .52 * dust + 1.38 * spark;
      }`, `
      precision highp float;
      varying float light;
      void main() {
        vec2 p = (gl_PointCoord - .5) * 2.;
        float kernel = max(0., 1. - dot(p, p));
        gl_FragColor = vec4(light * kernel * kernel);
      }`);

    const develop = build(`
      precision highp float;
      attribute vec4 at;
      uniform vec2 scale, center;
      varying vec2 p;
      void main() {
        p = at.xy;
        gl_Position = vec4(p * scale + center, 0., 1.);
      }`, `
      precision highp float;
      uniform sampler2D field;
      uniform float dive, energy;
      varying vec2 p;
      void main() {
        vec2 uv = .5 + .5 * p;
        float r = length(p) * ${extent};
        // Sample progressively wider footprints to bloom only the bright folds.
        float detail = texture2D(field, uv, -2.).r;
        float silk = texture2D(field, uv, 1.5).r;
        float mist = texture2D(field, uv, 3.6).r;
        float key = .5 + .5 * dot(p, vec2(-.65, .76));
        float rim = smoothstep(.56, .96, r);
        float glow = .040 + .133 * rim + .033 * energy;
        glow *= 1. - smoothstep(.9, 1.15, r);
        float value = glow + (detail * 2.2 + silk * .86 + mist * 1.1) * (.77 + .42 * key);
        vec3 cold = vec3(.033, .25, .83) * (1. - exp(-value * 2.2));
        cold += vec3(.10, .64, .17) * smoothstep(.17, .98, value);
        cold += vec3(.86, .11, 0.) * smoothstep(.70, 2.10, value);
        vec3 hot = vec3(.89, .15, .017) * (1. - exp(-value * 2.3));
        hot += vec3(.11, .44, .055) * smoothstep(.14, .93, value);
        hot += vec3(0., .37, .62) * smoothstep(.68, 2.04, value);
        vec3 rgb = mix(cold, hot, dive) * (1. - smoothstep(1.11, 1.22, r));
        gl_FragColor = vec4(rgb, max(rgb.r, max(rgb.g, rgb.b)));
      }`);

    const resolution = 512;
    const field = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, field);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, resolution, resolution, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    const buffer = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, buffer);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, field, 0);
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) throw Error("No render target");
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    const corners = [-1, -1, 0, 0, 1, -1, 0, 0, -1, 1, 0, 0, 1, 1, 0, 0];
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(corners.concat(samples)), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0);
    gl.blendFunc(gl.ONE, gl.ONE);

    return (x, y, radius) => {
      const voice = Math.min(1, now.level + now.speak * (.55 + .37 * Math.sin(5 * time)));
      const energy = Math.min(1, .58 * now.listen + .7 * now.think + voice);
      gl.bindFramebuffer(gl.FRAMEBUFFER, buffer);
      gl.viewport(0, 0, resolution, resolution);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.BLEND);
      gl.useProgram(cloud.program);
      gl.uniform1f(cloud.t, time);
      gl.uniform1f(cloud.energy, energy);
      gl.uniform1f(cloud.voice, voice);
      gl.uniform1f(cloud.pulse, pulse);
      gl.uniform1f(cloud.birth, birth);
      gl.uniform2f(cloud.lean, leanX, leanY);
      gl.drawArrays(gl.POINTS, 4, samples.length / 4);

      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.disable(gl.BLEND);
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.useProgram(develop.program);
      gl.uniform1i(develop.field, 0);
      gl.uniform1f(develop.dive, now.dive);
      gl.uniform1f(develop.energy, energy);
      gl.uniform2f(develop.scale, radius * extent * 2 / innerWidth, radius * extent * 2 / innerHeight);
      gl.uniform2f(develop.center, x * 2 / innerWidth - 1, 1 - y * 2 / innerHeight);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };
  }

  // A static version uses the same particle rows if GPU rendering is disabled
  // or the device loses its WebGL context. Cache the two color variants so
  // resizing the window doesn't require plotting every particle again.
  function fallback() {
    const target = canvas.getContext("2d");
    const images = [];
    function paint(hot) {
      const image = document.createElement("canvas");
      image.width = image.height = 512;
      const ctx = image.getContext("2d");
      const radius = 256 / extent;
      ctx.translate(256, 256);
      const gradient = ctx.createRadialGradient(0, 0, 0, 0, 0, radius * 1.15);
      gradient.addColorStop(0, hot ? "#491909" : "#03204a");
      gradient.addColorStop(.77, hot ? "#b2350d" : "#08479e");
      gradient.addColorStop(1, "transparent");
      ctx.fillStyle = gradient;
      ctx.fillRect(-radius * 1.15, -radius * 1.15, radius * 2.3, radius * 2.3);
      ctx.globalCompositeOperation = "lighter";
      ctx.rotate(-.37);
      for (let i = 0; i < samples.length; i += 4) {
        const u = samples[i], v = samples[i + 1], layer = samples[i + 2], grain = samples[i + 3];
        const fold = 3 * u + 6 * v;
        const wave = .32 * Math.sin(2 * u + 2.84 * v + .55 * Math.sin(fold)) + .14 * Math.sin(fold + .9);
        const lat = layer === 3
          ? v - .48 * Math.sin(2.9 * u - .23 + 1.6 * v) - .16 * Math.sin(12 * v + 2 * u)
          : v + Math.cos(v) * wave * (layer === 1 ? 1.16 : .85);
        const lon = layer === 3 ? u : u + .32 * Math.sin(3.7 * v + .42);
        const z = Math.cos(lon) * Math.cos(lat);
        const r = radius * (.92 + .05 * Math.cos(fold) + (layer === 2 ? grain * .18 : 0)) / (1 - z * .19);
        const size = radius * (.006 + .005 * grain);
        ctx.globalAlpha = (.11 + .42 * grain) * (.32 + .68 * Math.max(0, z));
        ctx.fillStyle = hot ? (grain > .9 ? "#fff5a7" : "#ff892a") : (grain > .9 ? "#afffff" : "#28c8ff");
        ctx.fillRect(r * Math.sin(lon) * Math.cos(lat), -r * Math.sin(lat), size, size);
      }
      return image;
    }
    return (x, y, radius) => {
      if (!target) return;
      const mode = now.dive > .5 ? 1 : 0;
      const image = images[mode] ??= paint(mode);
      const size = radius * extent;
      target.setTransform(canvas.width / innerWidth, 0, 0, canvas.height / innerHeight, 0, 0);
      target.clearRect(0, 0, innerWidth, innerHeight);
      target.drawImage(image, x - size, y - size, 2 * size, 2 * size);
    };
  }

  let draw, staticImage = false;
  function useFallback() {
    if (staticImage) return;
    staticImage = true;
    const replacement = canvas.cloneNode(false);
    canvas.replaceWith(replacement);
    canvas = replacement;
    draw = fallback();
    requestDraw();
  }
  try {
    const gl = canvas.getContext("webgl", { alpha: true, antialias: false, depth: false, premultipliedAlpha: true });
    if (gl) {
      canvas.addEventListener("webglcontextlost", useFallback, { once: true });
      draw = renderer(gl);
    } else useFallback();
  } catch (error) {
    console.warn("Using static orb", error);
    useFallback();
  }

  function requestDraw() {
    if (!queued) {
      queued = true;
      requestAnimationFrame(frame);
    }
  }
  function frame(stamp) {
    queued = false;
    // Expanding chat hides the dial. Its ResizeObserver restarts rendering.
    const box = ring.getBoundingClientRect();
    if (!box.width) return;
    const animate = moving && !staticImage;
    if (animate && stamp - last < 14) return requestDraw();
    const dt = Math.min(.06, (stamp - last) / 1000);
    last = stamp;
    for (const key in now) {
      const rate = key === "level" ? 19 : 5;
      now[key] += (want[key] - now[key]) * (animate ? 1 - Math.exp(-dt * rate) : 1);
    }
    if (animate) {
      time += dt * (1 + 1.35 * now.think + .45 * now.speak + .85 * now.dive);
      pulse = Math.min(1, pulse + dt / .76);
      birth = Math.min(1, birth + dt / .85);
      leanX += (aimX - leanX) * (1 - Math.exp(-dt * 4));
      leanY += (aimY - leanY) * (1 - Math.exp(-dt * 4));
      want.level *= Math.exp(-dt * 6);
      requestDraw();
    } else {
      pulse = birth = 1;
      now.level = want.level = 0;
    }
    const ratio = Math.min(devicePixelRatio, 1.5);
    const w = Math.round(innerWidth * ratio), h = Math.round(innerHeight * ratio);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    if (w && h) draw(box.left + box.width / 2, box.top + box.height / 2, box.width * .345);
  }

  addEventListener("pointermove", e => {
    aimX = .34 * (2 * e.clientX / innerWidth - 1);
    aimY = .24 * (2 * e.clientY / innerHeight - 1);
  });
  addEventListener("resize", requestDraw);
  new ResizeObserver(requestDraw).observe(ring);
  requestDraw();
  return {
    set(values) {
      for (const key in values) {
        if (key === "level" && (!moving || staticImage)) continue;
        if (want[key] !== values[key]) {
          want[key] = values[key];
          if (!staticImage || key === "dive") requestDraw();
        }
      }
    },
    motion(on) { moving = on; requestDraw(); },
    pulse() { if (moving) pulse = 0; },
  };
})();
