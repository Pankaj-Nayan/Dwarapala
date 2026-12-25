/* Dwarapala landing page: the 3D security gateway.
   One fixed WebGL canvas (#gate-gl) draws the gate into the most visible element carrying
   [data-gate-slot] (the hero, and the sticky visual in "How it works"), so the scene is built once.
   A slot with data-gate-mode="story" replays the step set by setStory() instead of live verdicts. three.js (vendored r128) is loaded lazily, only when:
   WebGL works, the user has not asked for reduced motion, the device is not low-power, and the slot
   is near the screen. Otherwise, or if rendering is too slow, the static SVG gate in the slot stays.
   Packets replay the real recent verdicts from live.js (window.DWARAPALA_GATE_EVENTS):
   allowed ones pass the shield to the payment rail, blocked ones stop at the shield, pending ones hold. */
(function () {
  "use strict";
  var root = document.documentElement;
  var canvas = document.getElementById("gate-gl");
  var slots = Array.prototype.slice.call(document.querySelectorAll("[data-gate-slot]"));
  var slot = slots[0];
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  var THREE_SRC = "landing/vendor/three.min.js";

  var events = { verdicts: ["BLOCKED", "AUTHORIZED", "BLOCKED"], demo: true };
  // "How it works" steps 1-7: requests arrive, get checked, then one outcome per step
  var STORY = { 1: "REQUEST", 2: "REQUEST", 3: "REQUEST", 4: "CHECK", 5: "BLOCKED", 6: "PENDING_APPROVAL", 7: "AUTHORIZED" };
  var storyStep = 1;
  var boundsFn = null;
  var api = {
    setEvents: function (verdicts, demo) {
      if (Array.isArray(verdicts) && verdicts.length) events = { verdicts: verdicts.slice(-24), demo: !!demo };
    },
    setStory: function (step) { if (STORY[step]) storyStep = step; },
    state: function () { return root.dataset.gate; },
    // screen rectangle of the drawn gate (QA: nothing may sit on top of it)
    bounds: function () { return boundsFn ? boundsFn() : null; }
  };
  window.DWARAPALA_GATE = api;
  if (window.DWARAPALA_GATE_EVENTS) api.setEvents(window.DWARAPALA_GATE_EVENTS.verdicts, window.DWARAPALA_GATE_EVENTS.demo);

  function setState(state, reason) {
    root.dataset.gate = state;
    if (reason) root.dataset.gateReason = reason; else delete root.dataset.gateReason;
  }
  setState("static", "not-started");
  if (!canvas || !slots.length) return;

  function tier() { var w = window.innerWidth; return w < 700 ? "phone" : (w < 1100 ? "tablet" : "desktop"); }
  function lowPower() {
    var c = navigator.connection;
    return !!((c && c.saveData) || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 2) || (navigator.deviceMemory && navigator.deviceMemory <= 2));
  }
  function webglAvailable() {
    try {
      var t = document.createElement("canvas");
      return !!(window.WebGLRenderingContext && (t.getContext("webgl2") || t.getContext("webgl")));
    } catch (e) { return false; }
  }

  if (reduce.matches) { setState("static", "reduced-motion"); return; }
  if (lowPower()) { setState("static", "low-power"); return; }
  if (!webglAvailable()) { setState("static", "no-webgl"); return; }

  function whenIdle(fn) {
    if ("requestIdleCallback" in window) window.requestIdleCallback(fn, { timeout: 1200 }); else setTimeout(fn, 200);
  }
  function loadThree(cb) {
    if (window.THREE) { cb(); return; }
    var s = document.createElement("script");
    s.src = THREE_SRC;
    s.async = true;
    s.onload = cb;
    s.onerror = function () { setState("static", "three-load-failed"); };
    document.head.appendChild(s);
  }
  var lazy = new IntersectionObserver(function (es) {
    if (es.some(function (e) { return e.isIntersecting; })) {
      lazy.disconnect();
      var go = function () { whenIdle(function () { loadThree(start); }); };
      if (document.readyState === "complete") go(); else window.addEventListener("load", go, { once: true });
    }
  }, { rootMargin: "300px" });
  slots.forEach(function (s) { lazy.observe(s); });

  function start() {
    try { build(); } catch (e) {
      if (window.console) console.warn("Dwarapala gate: falling back to the static gate.", e);
      setState("static", "build-error");
    }
  }

  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }
  function lerp(a, b, t) { return a + (b - a) * t; }

  function build() {
    var T = window.THREE;
    var TIER = tier();
    var CYAN = 0x22d3ee, CYAN_SOFT = 0x8be9f7, EMERALD = 0x10b981, CORAL = 0xf25f5c, AMBER = 0xf59e0b, BRASS = 0xd9b26a;

    // Glow materials add light onto the page without making the transparent canvas opaque:
    // colour is added (src alpha, one), the canvas alpha channel is left alone.
    function glow(mat) {
      mat.transparent = true; mat.depthWrite = false; mat.blending = T.CustomBlending; mat.blendEquation = T.AddEquation;
      mat.blendSrc = T.SrcAlphaFactor; mat.blendDst = T.OneFactor; mat.blendSrcAlpha = T.ZeroFactor; mat.blendDstAlpha = T.OneFactor;
      return mat;
    }
    var renderer = new T.WebGLRenderer({ canvas: canvas, antialias: TIER === "desktop", alpha: true, powerPreference: "high-performance" });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, TIER === "desktop" ? 1.5 : (TIER === "tablet" ? 1.25 : 1)));
    renderer.setClearColor(0x000000, 0);
    var scene = new T.Scene();
    scene.fog = new T.Fog(0x070d1a, 10, 30);
    var camera = new T.PerspectiveCamera(30, 1, 0.1, 100);
    var TARGET = new T.Vector3(0, 2.55, 0);

    // ---- lights ----
    scene.add(new T.HemisphereLight(0x9cc3ff, 0x050a14, 0.75));
    var key = new T.DirectionalLight(0xd6ebff, 0.85); key.position.set(4, 8, 7); scene.add(key);
    var rim = new T.DirectionalLight(0x22d3ee, 0.45); rim.position.set(-6, 4, -5); scene.add(rim);
    var core = new T.PointLight(CYAN, 1.2, 9, 2); core.position.set(0, 1.9, -1.1); scene.add(core);

    // ---- the gate: navy stone with cyan edges ----
    var gate = new T.Group(); scene.add(gate);
    var stone = new T.MeshStandardMaterial({ color: 0x0f1c34, metalness: 0.55, roughness: 0.42 });
    var edgeMat = new T.LineBasicMaterial({ color: CYAN, transparent: true, opacity: 0.4 });
    function block(w, h, d, x, y, z) {
      var g = new T.BoxGeometry(w, h, d);
      var m = new T.Mesh(g, stone); m.position.set(x, y, z); gate.add(m);
      var e = new T.LineSegments(new T.EdgesGeometry(g), edgeMat); e.position.copy(m.position); gate.add(e);
      return m;
    }
    block(4.6, 0.16, 1.5, 0, 0.08, 0); block(4.2, 0.16, 1.3, 0, 0.24, 0); block(3.8, 0.16, 1.1, 0, 0.40, 0);
    [-1.42, 1.42].forEach(function (x) {
      block(0.66, 0.22, 0.66, x, 0.59, 0);
      block(0.46, 2.72, 0.46, x, 2.06, 0);
      block(0.56, 0.06, 0.56, x, 1.25, 0);
      block(0.56, 0.06, 0.56, x, 2.95, 0);
      block(0.72, 0.2, 0.72, x, 3.52, 0);
    });
    block(3.72, 0.3, 0.74, 0, 3.77, 0);
    block(4.02, 0.12, 0.84, 0, 3.98, 0);
    var glowLine = new T.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.75 });
    var crown = new T.Mesh(new T.TorusGeometry(1.25, 0.045, 8, 72, Math.PI), glowLine); crown.position.set(0, 4.04, 0); gate.add(crown);
    var inner = new T.Mesh(new T.TorusGeometry(1.12, 0.035, 8, 72, Math.PI), glowLine); inner.position.set(0, 2.35, 0.24); gate.add(inner);
    var brass = new T.MeshStandardMaterial({ color: BRASS, metalness: 0.25, roughness: 0.45, emissive: BRASS, emissiveIntensity: 0.28 });
    var finial = new T.Mesh(new T.SphereGeometry(0.11, 20, 14), brass); finial.position.set(0, 5.45, 0); gate.add(finial);
    var finialBase = new T.Mesh(new T.ConeGeometry(0.13, 0.2, 20), brass); finialBase.position.set(0, 5.28, 0); finialBase.rotation.x = Math.PI; gate.add(finialBase);

    // ---- the shield membrane in the doorway (arched) ----
    var shape = new T.Shape();
    shape.moveTo(-1.12, 0.48); shape.lineTo(-1.12, 2.35); shape.absarc(0, 2.35, 1.12, Math.PI, 0, true); shape.lineTo(1.12, 0.48); shape.lineTo(-1.12, 0.48);
    var shieldU = {
      uTime: { value: 0 }, uFlash: { value: 0 }, uHit: { value: new T.Vector2(0, 1.8) },
      uFlashColor: { value: new T.Color(CORAL) }, uPass: { value: 0 }, uCyan: { value: new T.Color(CYAN) }, uEmerald: { value: new T.Color(EMERALD) }
    };
    var shield = new T.Mesh(new T.ShapeGeometry(shape, 24), new T.ShaderMaterial({
      uniforms: shieldU, side: T.DoubleSide,
      vertexShader: "varying vec2 vP; void main(){ vP = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: [
        "uniform float uTime; uniform float uFlash; uniform vec2 uHit; uniform vec3 uFlashColor; uniform float uPass; uniform vec3 uCyan; uniform vec3 uEmerald;",
        "varying vec2 vP;",
        "float lattice(vec2 p){ float a = abs(fract(p.y * 3.2) - 0.5); float b = abs(fract((p.x * 0.866 + p.y * 0.5) * 3.2) - 0.5); float c = abs(fract((-p.x * 0.866 + p.y * 0.5) * 3.2) - 0.5); return smoothstep(0.43, 0.5, max(a, max(b, c))); }",
        "void main(){",
        "  float edgeX = smoothstep(0.80, 1.0, abs(vP.x) / 1.12);",
        "  float r = length(vP - vec2(0.0, 2.35));",
        "  float edgeA = vP.y > 2.35 ? smoothstep(0.80, 1.0, r / 1.12) : 0.0;",
        "  float edge = max(edgeX, edgeA);",
        "  float scanY = mod(uTime * 0.55, 4.6) - 0.3;",
        "  float scan = exp(-pow((vP.y - scanY) * 3.2, 2.0));",
        "  float d = length(vP - uHit);",
        "  float ring = uFlash * (smoothstep(0.10, 0.0, abs(d - (1.0 - uFlash) * 1.5)) + 0.6 * exp(-d * 3.0));",
        "  float a = 0.045 + lattice(vP) * 0.11 + scan * 0.10 + edge * 0.30;",
        "  vec3 col = uCyan * a + uFlashColor * ring * 0.9 + uEmerald * uPass * 0.25 * exp(-d * 1.5);",
        "  gl_FragColor = vec4(col, 1.0);",
        "}"
      ].join("\n")
    }));
    glow(shield.material);
    shield.position.z = 0.02; gate.add(shield);

    // ---- floor glow ----
    var floor = new T.Mesh(new T.CircleGeometry(4.6, 64), glow(new T.ShaderMaterial({
      uniforms: { uC: { value: new T.Color(CYAN) } },
      vertexShader: "varying vec2 vU; void main(){ vU = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: "uniform vec3 uC; varying vec2 vU; void main(){ float d = length(vU) / 4.6; float a = pow(1.0 - clamp(d, 0.0, 1.0), 2.2) * 0.22; gl_FragColor = vec4(uC * a, 1.0); }"
    })));
    floor.rotation.x = -Math.PI / 2; floor.position.y = 0.005; scene.add(floor);

    // ---- agent nodes (left) and the payment rail (right) ----
    var NODE_BASE = [[-5.2, 3.7, -1.4], [-6.1, 1.7, 0.6], [-4.4, 0.9, 2.2], [-3.9, 4.8, 1.0], [-6.6, 3.1, -3.0]];
    if (TIER === "phone") NODE_BASE = NODE_BASE.slice(0, 3);
    var RAIL_BASE = [5.0, 1.3, 0.6];
    var nodeMat = new T.MeshStandardMaterial({ color: 0x0f1c34, emissive: CYAN, emissiveIntensity: 0.55, metalness: 0.4, roughness: 0.4 });
    var nodes = NODE_BASE.map(function () { var m = new T.Mesh(new T.OctahedronGeometry(0.17, 0), nodeMat); scene.add(m); return m; });
    var rail = new T.Group(); scene.add(rail);
    rail.add(new T.Mesh(new T.TorusGeometry(0.3, 0.03, 8, 48), new T.MeshBasicMaterial({ color: EMERALD, transparent: true, opacity: 0.85 })));
    rail.add(new T.Mesh(new T.SphereGeometry(0.1, 16, 12), new T.MeshBasicMaterial({ color: EMERALD, transparent: true, opacity: 0.6 })));
    var lineMat = new T.LineBasicMaterial({ color: CYAN_SOFT, transparent: true, opacity: 0.16 });
    var railLineMat = new T.LineBasicMaterial({ color: EMERALD, transparent: true, opacity: 0.24 });
    var links = [];
    var ENTRY = new T.Vector3(0, 1.9, 0.12);
    function curveFrom(a, b, lift) {
      var mid = new T.Vector3().addVectors(a, b).multiplyScalar(0.5); mid.y = Math.max(a.y, b.y) + lift;
      return new T.QuadraticBezierCurve3(a.clone(), mid, b.clone());
    }
    function layoutNodes(k) {
      links.forEach(function (l) { scene.remove(l); l.geometry.dispose(); });
      links = [];
      nodes.forEach(function (m, i) {
        var b = NODE_BASE[i];
        m.position.set(b[0] * k, b[1], b[2] * Math.max(0.6, k));
        m.userData.base = m.position.clone();
        var line = new T.Line(new T.BufferGeometry().setFromPoints(curveFrom(m.position, ENTRY, 0.8).getPoints(40)), lineMat);
        scene.add(line); links.push(line);
      });
      rail.position.set(RAIL_BASE[0] * k, RAIL_BASE[1], RAIL_BASE[2]);
      var rl = new T.Line(new T.BufferGeometry().setFromPoints(curveFrom(new T.Vector3(0, 1.9, -0.1), rail.position, 0.6).getPoints(40)), railLineMat);
      scene.add(rl); links.push(rl);
    }

    // ---- sparse dust ----
    var DUST = TIER === "desktop" ? 600 : (TIER === "tablet" ? 250 : 70);
    var dpos = new Float32Array(DUST * 3);
    for (var i = 0; i < DUST; i++) { dpos[i * 3] = (Math.random() - 0.5) * 20; dpos[i * 3 + 1] = Math.random() * 8 - 0.5; dpos[i * 3 + 2] = (Math.random() - 0.5) * 12 - 1; }
    var dgeo = new T.BufferGeometry(); dgeo.setAttribute("position", new T.BufferAttribute(dpos, 3));
    var dust = new T.Points(dgeo, glow(new T.PointsMaterial({ color: CYAN_SOFT, size: 0.035, opacity: 0.45 })));
    scene.add(dust);

    // ---- packets ----
    var glowTex = (function () {
      var c = document.createElement("canvas"); c.width = c.height = 64;
      var x = c.getContext("2d"); var g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
      g.addColorStop(0, "rgba(255,255,255,1)"); g.addColorStop(0.25, "rgba(255,255,255,0.6)"); g.addColorStop(1, "rgba(255,255,255,0)");
      x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new T.CanvasTexture(c);
    })();
    var TONE = { AUTHORIZED: EMERALD, BLOCKED: CORAL, PENDING_APPROVAL: AMBER, REQUEST: CYAN_SOFT, CHECK: CYAN };
    var pool = [];
    for (var p = 0; p < 10; p++) {
      var spr = new T.Sprite(glow(new T.SpriteMaterial({ map: glowTex, color: CYAN })));
      spr.visible = false; spr.scale.setScalar(0.34); scene.add(spr);
      pool.push({ s: spr, live: false });
    }
    var seq = 0, nextSpawn = 0.6;
    var SPAWN_EVERY = TIER === "phone" ? 2.2 : 1.5;
    function spawn() {
      var pk = null;
      for (var j = 0; j < pool.length; j++) if (!pool[j].live) { pk = pool[j]; break; }
      if (!pk) return;
      var verdict = slot.getAttribute("data-gate-mode") === "story" ? STORY[storyStep] : (events.verdicts[seq % events.verdicts.length] || "BLOCKED");
      seq++;
      var node = nodes[Math.floor(Math.random() * nodes.length)];
      var hit = new T.Vector3((Math.random() - 0.5) * 1.0, 1.15 + Math.random() * 1.5, 0.12);
      pk.verdict = verdict; pk.phase = "in"; pk.t = 0; pk.live = true;
      pk.inC = curveFrom(node.position, hit, 0.9);
      pk.outC = curveFrom(new T.Vector3(hit.x, hit.y, -0.1), rail.position, 0.7);
      pk.hit = hit;
      pk.s.material.color.setHex(TONE[verdict] || CYAN);
      pk.s.material.opacity = 1; pk.s.scale.setScalar(0.34); pk.s.visible = true;
    }
    function stepPackets(dt) {
      pool.forEach(function (pk) {
        if (!pk.live) return;
        if (pk.phase === "in") {
          pk.t += dt / 1.7;
          var e = Math.min(1, pk.t);
          pk.s.position.copy(pk.inC.getPoint(e * e * (3 - 2 * e)));
          if (pk.t >= 1) {
            pk.t = 0;
            shieldU.uHit.value.set(pk.hit.x, pk.hit.y);
            if (pk.verdict === "AUTHORIZED") { pk.phase = "out"; shieldU.uPass.value = 1; }
            else if (pk.verdict === "BLOCKED") { pk.phase = "stop"; shieldU.uFlashColor.value.setHex(CORAL); shieldU.uFlash.value = 1; core.color.setHex(CORAL); }
            else { pk.phase = "hold"; shieldU.uFlashColor.value.setHex(pk.verdict === "PENDING_APPROVAL" ? AMBER : CYAN); shieldU.uFlash.value = pk.verdict === "PENDING_APPROVAL" ? 0.7 : 0.45; }
          }
        } else if (pk.phase === "out") {
          pk.t += dt / 1.3;
          pk.s.position.copy(pk.outC.getPoint(Math.min(1, pk.t)));
          if (pk.t >= 1) { pk.phase = "fade"; pk.t = 0; }
        } else if (pk.phase === "stop") {
          pk.t += dt / 0.6;
          pk.s.scale.setScalar(0.34 + pk.t * 0.5); pk.s.material.opacity = 1 - pk.t;
          if (pk.t >= 1) { pk.live = false; pk.s.visible = false; }
        } else if (pk.phase === "hold") {
          pk.t += dt / 1.6;
          pk.s.material.opacity = 0.55 + 0.45 * Math.cos(pk.t * 12.0) * (1 - pk.t);
          if (pk.t >= 1) { pk.phase = "fade"; pk.t = 0; }
        } else {
          pk.t += dt / 0.4;
          pk.s.material.opacity = 1 - pk.t;
          if (pk.t >= 1) { pk.live = false; pk.s.visible = false; }
        }
      });
    }

    // ---- framing: put the gate in the slot's box on screen ----
    var W = 1, H = 1, nodeScale = -1, dist = 12, lastW = -1, lastH = -1;
    var FIT_H = 7.4; // world units that should fill the slot height
    var FIT_W = 6.2; // ...and at least this many must fit across it (plinth 4.6 + margin)
    var TAN = Math.tan((camera.fov * Math.PI / 180) / 2);
    function resize() {
      W = window.innerWidth; H = window.innerHeight;
      renderer.setSize(W, H, false);
      camera.aspect = W / H;
      lastW = -1;
    }
    // distance and node spread follow the active slot's size (cheap; geometry only rebuilt on change)
    function frameSlot(r) {
      var sh = Math.max(160, r.height), sw = Math.max(160, r.width);
      if (Math.abs(sw - lastW) < 2 && Math.abs(sh - lastH) < 2) return;
      lastW = sw; lastH = sh;
      dist = Math.max(FIT_H * H / (0.92 * sh * 2 * TAN), FIT_W * H / (sw * 2 * TAN));
      // fog depends on how far the camera sits, so the gate reads the same at every size
      scene.fog.near = dist * 0.85; scene.fog.far = dist * 2.4;
      var unitsAcross = sw * 2 * dist * TAN / H;
      var k = clamp(unitsAcross / 13.6, 0.42, 1);
      if (Math.abs(k - nodeScale) > 0.02) { nodeScale = k; layoutNodes(k); }
    }
    window.addEventListener("resize", resize);
    resize();
    frameSlot(slot.getBoundingClientRect());
    var box = new T.Box3(), corner = new T.Vector3();
    boundsFn = function () {
      if (root.dataset.gate !== "webgl") return null;
      box.setFromObject(gate);
      var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (var c = 0; c < 8; c++) {
        corner.set(c & 1 ? box.max.x : box.min.x, c & 2 ? box.max.y : box.min.y, c & 4 ? box.max.z : box.min.z).project(camera);
        var sx = (corner.x + 1) / 2 * W, sy = (1 - corner.y) / 2 * H;
        x0 = Math.min(x0, sx); x1 = Math.max(x1, sx); y0 = Math.min(y0, sy); y1 = Math.max(y1, sy);
      }
      return { left: x0, top: y0, right: x1, bottom: y1 };
    };

    var yaw = 0, pitch = 0, tYaw = 0, tPitch = 0;
    if (window.matchMedia("(pointer: fine)").matches) {
      window.addEventListener("pointermove", function (e) {
        tYaw = (e.clientX / W - 0.5) * 0.16;
        tPitch = (e.clientY / H - 0.5) * 0.05;
      }, { passive: true });
    }

    function place() {
      var r = slot.getBoundingClientRect();
      frameSlot(r);
      var cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      camera.setViewOffset(W, H, W / 2 - cx, H / 2 - cy, W, H);
      var prog = clamp((H * 0.5 - cy) / (H * 0.9), 0, 1);
      yaw = lerp(yaw, tYaw, 0.05); pitch = lerp(pitch, tPitch, 0.05);
      var a = -0.32 + yaw + prog * 0.28, el = 0.07 + pitch + prog * 0.05, d = dist * (1 - prog * 0.14);
      camera.position.set(TARGET.x + Math.sin(a) * Math.cos(el) * d, TARGET.y + Math.sin(el) * d, TARGET.z + Math.cos(a) * Math.cos(el) * d);
      camera.lookAt(TARGET);
      camera.updateProjectionMatrix();
    }

    // ---- loop: runs only while the slot is on screen and the tab is visible ----
    var running = false, inView = true, last = 0, clock = 0;
    var guard = { n: 0, sum: 0, done: false };
    function frame(now) {
      if (!running) return;
      var dt = last ? Math.min(0.05, (now - last) / 1000) : 0.016;
      var raw = last ? now - last : 16;
      last = now; clock += dt;
      if (!guard.done) {
        guard.n++;
        if (guard.n > 30) guard.sum += raw;
        if (guard.n === 150) {
          guard.done = true;
          if (guard.sum / 120 > 50) { fallback("too-slow"); return; }
        }
      }
      shieldU.uTime.value = clock;
      shieldU.uFlash.value = Math.max(0, shieldU.uFlash.value - dt * 1.4);
      shieldU.uPass.value = Math.max(0, shieldU.uPass.value - dt * 1.8);
      core.intensity = 1.2 + shieldU.uFlash.value * 2.2;
      if (shieldU.uFlash.value < 0.05) core.color.setHex(CYAN);
      nodes.forEach(function (m, k) { m.rotation.y += dt * 0.6; m.position.y = m.userData.base.y + Math.sin(clock * 0.9 + k) * 0.08; });
      rail.rotation.y += dt * 0.5;
      dust.rotation.y += dt * 0.012;
      nextSpawn -= dt;
      if (nextSpawn <= 0) { spawn(); nextSpawn = SPAWN_EVERY; }
      stepPackets(dt);
      place();
      renderer.render(scene, camera);
      requestAnimationFrame(frame);
    }
    function update() {
      slots.forEach(function (s) { s.classList.toggle("gl-active", s === slot && root.dataset.gate === "webgl"); });
      var want = inView && !document.hidden && root.dataset.gate === "webgl";
      canvas.classList.toggle("is-visible", inView);
      if (want && !running) { running = true; last = 0; requestAnimationFrame(frame); }
      else if (!want) { running = false; }
    }
    var ratios = slots.map(function () { return 0; });
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { ratios[slots.indexOf(e.target)] = e.isIntersecting ? e.intersectionRatio || 0.001 : 0; });
      var best = -1;
      ratios.forEach(function (v, i) { if (v > 0 && (best < 0 || v > ratios[best])) best = i; });
      inView = best >= 0;
      if (inView && slots[best] !== slot) { slot = slots[best]; lastW = -1; }
      update();
    }, { threshold: [0, 0.1, 0.25, 0.5, 0.75, 1] });
    slots.forEach(function (s) { io.observe(s); });
    document.addEventListener("visibilitychange", update);

    function fallback(reason) {
      running = false;
      canvas.classList.remove("is-visible");
      slots.forEach(function (s) { s.classList.remove("gl-active"); });
      setState("static", reason);
      try { renderer.dispose(); } catch (e) { /* ignore */ }
    }
    canvas.addEventListener("webglcontextlost", function (e) { e.preventDefault(); fallback("context-lost"); });
    var onReduce = function () { if (reduce.matches) fallback("reduced-motion"); };
    if (reduce.addEventListener) reduce.addEventListener("change", onReduce); else if (reduce.addListener) reduce.addListener(onReduce);

    place();
    renderer.render(scene, camera);
    setState("webgl", TIER);
    update();
  }
})();
