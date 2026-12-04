"use strict";
/*
 * ECHO: an interactive model for "The Primes Remember" (What Still Holds research archive).
 *
 * Every creature's area follows |P(u)|, where P is the explicit periodic function that attains the bound M* for the
 * relaxed problem (supplement, proposition "exactness for the relaxed problem"). Each creature sits at a different
 * point of that one cycle. Seconds, pixels, positions and pursuit are choices made for play. P is not a sum over the
 * zeros of any L-function, and nothing here is computed from the prime count.
 *
 * One file, no dependencies, no inline script, no network, no storage. Runs under script-src 'self'.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module && module.exports) { module.exports = api; return; }
  root.EchoGame = api;
  const doc = root.document;
  if (!doc) return;
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", () => api.boot(doc), { once: true });
  else api.boot(doc);
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  const VERSION = "1.4.0";
  const W = 1000, H = 750, HZ = 60, DT = 1 / HZ, TAU = 2 * Math.PI;
  const CYCLE = 18;                         // seconds of play for one full period 2U of the wave (a choice)
  const P_BASE = 15, P_GAIN = 17, P_RATE = 12;   // the player's radius changes only when it eats
  const GRACE = 0.07, TOUCH = 1.5;
  const V_PLAYER = 340, FOLLOW = 9, KEY_EASE = DT / 0.07, HUNT_EASE = DT / 0.32;
  const ENTER = 66, SPAWN_DELAY = 96, TARGET = 9, HUNTER_REST = 300;
  const EPS = 0.15, MIN_R = 7, R_MAX = 118;
  const SEED = 0x5ec0e11, TRACE_STEP = 6;
  const RULE = "Eat anything smaller than you.";
  const BRIEF = "Eat smaller circles. Avoid larger ones.";   // the same rule in six words, for the pause screen
  // The opening field: index, kind (1 pursues), full radius, starting point in the cycle (wave units), x, y.
  const OPENING = [
    [0, 0, 12, 21.0, 590, 352], [1, 0, 11, 5.0, 392, 462], [2, 0, 13, 31.0, 668, 520],
    [3, 1, 56, 10.9, 838, 236], [4, 0, 88, 17.0, 176, 214], [5, 0, 40, 30.0, 300, 600],
    [6, 0, 62, 2.0, 880, 590], [7, 0, 30, 22.0, 560, 130], [8, 0, 24, 8.0, 110, 520]
  ];
  const clamp = (v, a, b) => v < a ? a : v > b ? b : v;
  const snap = v => Math.round(v * 32) / 32;
  const smooth = f => f * f * (3 - 2 * f);

  /* ---------- the extremal wave of the relaxed problem ---------- */
  function makeWave(h, d) {
    const L = Math.log(d), goal = h * L / 4;
    let t = Math.asinh(goal);
    for (let i = 0; i < 80; i++) {
      const step = (t + Math.sinh(t) - goal) / (1 + Math.cosh(t));
      t -= step;
      if (Math.abs(step) <= 4e-16 * t) break;
    }
    const U = 2 * t, sh = Math.sinh(t), M = (4 / h) * (Math.cosh(t) - 1), gap = L - M;
    // p(r) = -M cosh(r/2) + (L - 2r/h) sinh(r/2), written so that the two large terms never subtract.
    const p = r => { const e = Math.exp(r / 2), s = 2 * r / h; return 0.5 * e * (gap - s) - 0.5 / e * (L + M - s); };
    const fold = u => { let v = u % (2 * U); if (v < 0) v += 2 * U; return v <= U ? v : 2 * U - v; };
    const P = u => p(fold(u));
    // P(u) = c0 + sum c_k cos(k pi u / U); from (d2/du2 - 1/4) P = -(2/h) cosh(r(u)/2) + L * (comb at multiples of 2U).
    const coefficient = k => {
      if (k === 0) return ((16 / h) * sh - 2 * L) / U;
      const w = k * Math.PI / U, den = 0.25 + w * w;
      return -(L / U - (2 / h) * (k % 2 ? -1 : 1) * sh / (U * den)) / den;
    };
    return { h, d, L, t, U, M, p, P, fold, coefficient };
  }

  function rng(seed) {
    let a = (SEED ^ Math.imul(seed + 1, 0x9E3779B1)) >>> 0;
    return () => {
      a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /* ---------- the simulation: fixed 60 Hz steps, no randomness beyond the seeded spawn list ---------- */
  function createSim(wave) {
    const rate = 2 * wave.U / CYCLE, PHI = 2 * wave.U / 65536;
    let S = null;
    const earlierRadius = n => P_BASE + P_GAIN * (1 - Math.exp(-n / P_RATE));
    // Area is measured in initial player-circle areas. Newly spawned circles are sized for
    // the current field of view. Existing circles retain their physical scale when the view widens.
    const fieldScale = (state = S) => !state || state.legacy ? 1 : Math.max(1, (Math.sqrt(state.area) + 3) / 5);
    const radiusOf = state => state.legacy ? earlierRadius(state.n) : P_BASE * Math.sqrt(state.area) / fieldScale(state);
    const playerRadius = n => S && (n === undefined || n === S.n) ? radiusOf(S) : earlierRadius(n || 0);
    const fullRadius = c => c.R * (c.scale || 1) / fieldScale();
    const phaseAt = (c, tick) => c.q * PHI + rate * tick * DT;
    const radiusAt = (c, tick) => fullRadius(c) * Math.sqrt(c.e2 + (1 - c.e2) * Math.abs(wave.P(phaseAt(c, tick))) / wave.M);
    const orbitX = (c, tick) => c.ax + c.ox * Math.sin(TAU * c.f1 * tick * DT + c.w1);
    const orbitY = (c, tick) => c.ay + c.oy * Math.sin(TAU * c.f2 * tick * DT + c.w2);
    const chase = (n, k) => k === 3 ? 90 : Math.min(205, 118 + 5 * n);
    const retreat = (n, k) => k === 3 ? 42 : Math.min(150, 56 + 5 * n);

    function make(k, kind, R, q, x, y, born) {
      const g = rng(k), eps = Math.max(EPS, MIN_R / R);
      return { k, kind, R, q, scale: fieldScale(), e2: eps * eps, ax: x, ay: y, ox: 5 + 11 * g(), oy: 5 + 11 * g(), f1: (1 + Math.floor(2 * g())) / CYCLE,
        f2: (1 + Math.floor(2 * g())) / CYCLE, w1: TAU * g(), w2: TAU * g(), x, y, x0: x, y0: y, vx: 0, vy: 0, born,
        wake: k < OPENING.length ? 0 : born + ENTER + 24, loose: false, seen: false, ed: false, big: -1, r: 0, dead: false };
    }
    function settle() {
      const rp = playerRadius(S.n);
      for (const c of S.creatures) {
        c.r = radiusAt(c, S.tick);
        if (!c.loose) { c.x = orbitX(c, S.tick); c.y = orbitY(c, S.tick); }
        c.x0 = c.x; c.y0 = c.y; c.ed = c.r <= rp; c.seen = S.tick - c.born >= ENTER;
      }
    }
    function reset() {
      S = { tick: 0, n: 0, area: 1, legacy: false, px: 500, py: 400, ppx: 500, ppy: 400, pvx: 0, pvy: 0, alive: true, killer: -1,
        kNext: OPENING.length, spawnAt: -1, hunterAt: 0, creatures: [] };
      for (const row of OPENING) S.creatures.push(make(row[0], row[1], row[0] === 3 ? 70 : row[2], Math.round(row[3] / PHI) & 65535, row[4], row[5], -1e6));
      settle();
      return S;
    }
    function spawn(tick) {
      const s = S, k = s.kNext++, g = rng(k + 7919), rp = playerRadius(s.n);
      let hunters = 0;
      for (const c of s.creatures) hunters += c.kind;
      const hunter = s.n >= 1 && hunters < (s.n >= 7 ? 2 : 1) && tick >= s.hunterAt;
      const u = g();
      let rho = s.n < 2 ? 2.2 + 0.8 * u : u < 0.55 ? 2.2 + 1.2 * (u / 0.55) : u < 0.85 ? 3.4 + 1.2 * ((u - 0.55) / 0.3) : 4.6 + 1.4 * ((u - 0.85) / 0.15);
      if (hunter) rho = 2.6 + 1.2 * g();
      const fullLimit = s.legacy ? R_MAX : Math.max(R_MAX, 3 * rp);
      const R = Math.round(clamp(rp * rho, 26, fullLimit) * 2) / 2, q = Math.floor(g() * 65536) & 65535, far = hunter ? 300 : 170;
      let best = null, bestScore = -Infinity;
      for (let i = 0; i < 24; i++) {
        const x = R + 10 + g() * (W - 2 * R - 20), y = R + 10 + g() * (H - 2 * R - 20);
        let score = Math.hypot(x - s.px, y - s.py) - (R + rp + far);
        for (const c of s.creatures) score = Math.min(score, Math.hypot(x - c.x, y - c.y) - 0.8 * (R + c.R) - 16);
        if (score > bestScore) { bestScore = score; best = [snap(x), snap(y)]; }
        if (score >= 0) break;
      }
      const c = make(k, hunter ? 1 : 0, R, q, best[0], best[1], tick);
      c.r = radiusAt(c, tick);
      s.creatures.push(c);
      return { type: "spawn", k, hunter };
    }
    // input: null (rest), {mode:0,x,y} a point to move toward, {mode:1,x,y} a direction, {mode:2,x,y} a recorded position
    function step(input) {
      const s = S, events = [];
      if (!s.alive) return events;
      const tick = s.tick + 1, rp = playerRadius(s.n);
      s.ppx = s.px; s.ppy = s.py;
      if (input && input.mode === 2) { s.px = input.x; s.py = input.y; s.pvx = s.pvy = 0; }
      else {
        let vx = 0, vy = 0;
        if (input && input.mode === 1) {
          const len = Math.hypot(input.x, input.y);
          vx = s.pvx + ((len ? input.x / len * V_PLAYER : 0) - s.pvx) * KEY_EASE;
          vy = s.pvy + ((len ? input.y / len * V_PLAYER : 0) - s.pvy) * KEY_EASE;
        } else if (input) {
          vx = (input.x - s.px) * FOLLOW; vy = (input.y - s.py) * FOLLOW;
          const sp = Math.hypot(vx, vy);
          if (sp > V_PLAYER) { vx *= V_PLAYER / sp; vy *= V_PLAYER / sp; }
        }
        s.pvx = vx; s.pvy = vy; s.px += vx * DT; s.py += vy * DT;
      }
      const edge = s.legacy ? rp : Math.ceil(rp * 32) / 32;
      s.px = snap(clamp(s.px, edge, W - edge)); s.py = snap(clamp(s.py, edge, H - edge));
      let eaten = 0, addedArea = 0;
      const scaleAtContact = fieldScale(s);
      for (const c of s.creatures) {
        c.x0 = c.x; c.y0 = c.y; c.r = radiusAt(c, tick);
        if (c.kind === 1 && tick >= c.wake) {
          c.loose = true;
          const dx = s.px - c.x, dy = s.py - c.y, dist = Math.hypot(dx, dy) || 1;
          const want = c.r >= rp * (1 + GRACE) ? chase(s.n, c.k) : c.r <= rp ? -retreat(s.n, c.k) : 0;
          c.vx += (dx / dist * want - c.vx) * HUNT_EASE; c.vy += (dy / dist * want - c.vy) * HUNT_EASE;
          c.x = snap(clamp(c.x + c.vx * DT, 24, W - 24)); c.y = snap(clamp(c.y + c.vy * DT, 24, H - 24));
        } else if (!c.loose) { c.x = orbitX(c, tick); c.y = orbitY(c, tick); }
        if (tick - c.born < ENTER) continue;                        // still arriving: no contact yet
        const edible = c.r <= rp;
        if (!edible) c.big = tick;
        if (!c.seen) { c.seen = true; c.ed = edible; }
        else if (edible !== c.ed) { c.ed = edible; events.push({ type: "turn", k: c.k, edible, hunter: c.kind === 1, x: c.x, y: c.y }); }
        const dx = s.px - c.x, dy = s.py - c.y, dist = Math.hypot(dx, dy), overlap = rp + c.r - dist;
        if (overlap <= TOUCH) continue;
        if (edible) {
          c.dead = true; eaten++;
          const physicalRadius = c.r * scaleAtContact;
          addedArea += physicalRadius * physicalRadius / (P_BASE * P_BASE);
          events.push({ type: "eat", k: c.k, x: c.x, y: c.y, r: physicalRadius, screenR: c.r, R: fullRadius(c),
            previousPlayerRadius: rp, q: c.q, e2: c.e2, hunter: c.kind === 1, big: c.big, born: c.born });
          if (c.kind === 1) s.hunterAt = tick + HUNTER_REST;
        } else if (c.r >= rp * (1 + GRACE)) {
          s.alive = false; s.killer = c.k; events.push({ type: "lose", k: c.k }); break;
        } else {                                                    // too close to call: a nudge, never a loss
          const nx = dist ? dx / dist : 1, ny = dist ? dy / dist : 0;
          s.px = snap(clamp(s.px + nx * overlap, rp, W - rp)); s.py = snap(clamp(s.py + ny * overlap, rp, H - rp));
        }
      }
      if (eaten) {
        s.creatures = s.creatures.filter(c => !c.dead); s.n += eaten;
        if (s.legacy) {
          s.area = (earlierRadius(s.n) / P_BASE) ** 2;
        } else {
          s.area += addedArea;
          const edge = Math.ceil(radiusOf(s) * 32) / 32;
          s.px = clamp(s.px, edge, W - edge); s.py = clamp(s.py, edge, H - edge);
          for (const c of s.creatures) c.r = radiusAt(c, tick);
        }
        if (s.spawnAt < 0) s.spawnAt = tick + SPAWN_DELAY;
      }
      if (s.alive && s.spawnAt >= 0 && tick >= s.spawnAt) {
        events.push(spawn(tick));
        s.spawnAt = s.creatures.length < TARGET ? tick + SPAWN_DELAY : -1;
      }
      s.tick = tick;
      return events;
    }
    function snapshot() {
      const s = S;
      return { tick: s.tick, n: s.n, area: s.area, legacy: s.legacy, px: s.px, py: s.py, kNext: s.kNext, spawnIn: s.spawnAt < 0 ? -1 : Math.max(0, s.spawnAt - s.tick),
        hunterIn: Math.max(0, s.hunterAt - s.tick),
        creatures: s.creatures.map(c => ({ k: c.k, kind: c.kind, R: c.R, q: c.q, scale: c.scale, x: c.loose ? c.x : c.ax, y: c.loose ? c.y : c.ay,
          loose: c.loose, enter: Math.max(0, ENTER - (s.tick - c.born)) })) };
    }
    function restore(z) {
      const legacy = z.legacy === true || !Number.isFinite(z.area);
      S = { tick: z.tick, n: z.n, legacy, area: legacy ? (earlierRadius(z.n) / P_BASE) ** 2 : z.area, px: z.px, py: z.py, ppx: z.px, ppy: z.py, pvx: 0, pvy: 0, alive: true, killer: -1,
        kNext: z.kNext, spawnAt: z.spawnIn < 0 ? -1 : z.tick + z.spawnIn, hunterAt: z.tick + z.hunterIn, creatures: [] };
      for (const m of z.creatures) {
        const c = make(m.k, m.kind, m.R, m.q, m.x, m.y, m.enter > 0 ? z.tick - (ENTER - m.enter) : z.tick - ENTER - 1000);
        c.scale = legacy ? 1 : m.scale;
        c.loose = !!m.loose;
        S.creatures.push(c);
      }
      settle();
      return S;
    }
    return { reset, step, snapshot, restore, state: () => S, playerRadius, fullRadius, fieldScale, radiusAt, phaseAt, orbitX, orbitY, rate };
  }

  /* ---------- a shared encounter: one snapshot and the player's path, in a link ---------- */
  function toText(bytes) {
    let s = "";
    for (const v of bytes) s += String.fromCharCode(v);
    const b64 = typeof btoa === "function" ? btoa(s) : Buffer.from(s, "binary").toString("base64");
    return b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  function fromText(text) {
    if (typeof text !== "string" || !/^[A-Za-z0-9_-]{24,1400}$/.test(text) || text.length % 4 === 1) return null;
    const b64 = text.replace(/-/g, "+").replace(/_/g, "/");
    const s = typeof atob === "function" ? atob(b64) : Buffer.from(b64, "base64").toString("binary");
    const out = new Uint8Array(s.length);
    for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
    return out;
  }
  function encode(enc) {
    const b = [], z = enc.snap;
    const u8 = v => b.push(v & 255), u16 = v => b.push(v >>> 8 & 255, v & 255);
    const legacy = z.legacy === true || !Number.isFinite(z.area);
    const f64 = value => { const d = new DataView(new ArrayBuffer(8)); d.setFloat64(0, value); for (const n of new Uint8Array(d.buffer)) u8(n); };
    u8(legacy ? 1 : 2); u8(z.tick >>> 16); u16(z.tick & 65535);
    if (legacy) u8(Math.min(255, z.n));
    else { u16(Math.min(65535, z.n)); f64(z.area); }
    u16(Math.round(z.px * 32)); u16(Math.round(z.py * 32)); u16(z.kNext);
    u8(z.spawnIn < 0 ? 255 : Math.min(254, Math.round(z.spawnIn / 2))); u8(Math.min(255, Math.ceil(z.hunterIn / 4)));
    u16(enc.target); u8(Math.round(enc.hand / TRACE_STEP)); u8(enc.trace.length); u8(z.creatures.length);
    for (const c of z.creatures) {
      u16(c.k); u8((c.kind ? 1 : 0) | (c.loose ? 2 : 0) | Math.min(63, Math.ceil(c.enter / 2)) << 2); if (legacy) u8(Math.round(c.R * 2)); else u16(Math.round(c.R * 2));
      u16(c.q); u16(Math.round(c.x * 32)); u16(Math.round(c.y * 32));
      if (!legacy) f64(c.scale);
    }
    let qx = Math.round(z.px * 2), qy = Math.round(z.py * 2);
    for (const point of enc.trace) {
      const dx = clamp(Math.round(point[0] * 2) - qx, -127, 127), dy = clamp(Math.round(point[1] * 2) - qy, -127, 127);
      u8(dx + 128); u8(dy + 128); qx += dx; qy += dy;
    }
    return toText(b);
  }
  function decode(text) {
    let b;
    try { b = fromText(text); } catch (error) { return null; }
    if (!b || b.length < 18 || (b[0] !== 1 && b[0] !== 2)) return null;
    const legacy = b[0] === 1;
    if (!legacy && b.length < 27) return null;
    let i = 1;
    const stream = new DataView(b.buffer, b.byteOffset, b.byteLength);
    const f64 = () => { const value=stream.getFloat64(i); i+=8; return value; };
    const u8 = () => b[i++], u16 = () => { const v = b[i] << 8 | b[i + 1]; i += 2; return v; };
    const tick = u8() << 16 | u16(), n = legacy ? u8() : u16(), area = legacy ? undefined : f64();
    if (!legacy && (!Number.isFinite(area) || area < 1)) return null;
    const px = u16() / 32, py = u16() / 32, kNext = u16(), sp = u8(), hu = u8();
    const target = u16(), hand = u8() * TRACE_STEP, count = u8(), many = u8();
    if (many < 1 || many > 16 || count < 2 || b.length !== (legacy ? 18 + many * 10 : 27 + many * 19) + count * 2) return null;
    if (px > W || py > H || hand < TRACE_STEP || hand > count * TRACE_STEP) return null;
    const creatures = [];
    let found = false;
    for (let j = 0; j < many; j++) {
      const k = u16(), flags = u8(), R = (legacy ? u8() : u16()) / 2, q = u16(), x = u16() / 32, y = u16() / 32;
      const scale = legacy ? 1 : f64();
      if (R < MIN_R || R > (legacy ? R_MAX : 226) || x > W || y > H || !Number.isFinite(scale) || scale < 1) return null;
      if (k === target) found = true;
      creatures.push({ k, kind: flags & 1, R, q, scale, x, y, loose: !!(flags & 2), enter: Math.min(ENTER, (flags >>> 2) * 2) });
    }
    if (!found) return null;
    const trace = [];
    let qx = Math.round(px * 2), qy = Math.round(py * 2);
    for (let j = 0; j < count; j++) { qx += u8() - 128; qy += u8() - 128; trace.push([clamp(qx / 2, 0, W), clamp(qy / 2, 0, H)]); }
    return { snap: { tick, n, area, legacy, px, py, kNext, spawnIn: sp === 255 ? -1 : sp * 2, hunterIn: hu * 4, creatures }, target, hand, trace };
  }
  function tracePoint(enc, o) {
    const n = enc.trace.length, j = Math.floor(o / TRACE_STEP), f = (o - j * TRACE_STEP) / TRACE_STEP;
    const a = j <= 0 ? [enc.snap.px, enc.snap.py] : enc.trace[Math.min(n, j) - 1], b = enc.trace[Math.min(n - 1, j)];
    return { mode: 2, x: a[0] + (b[0] - a[0]) * f, y: a[1] + (b[1] - a[1]) * f };
  }
  // Replays the recorded path on a fresh simulation. Returns the step at which the target is caught, or -1.
  function verify(wave, enc) {
    const sim = createSim(wave);
    sim.restore(enc.snap);
    for (let o = 1, end = enc.trace.length * TRACE_STEP; o <= end; o++) {
      for (const e of sim.step(tracePoint(enc, o))) {
        if (e.type === "eat" && e.k === enc.target) return o;
        if (e.type === "lose") return -1;
      }
    }
    return -1;
  }
  // From a run's half-second snapshots and its recorded path, cut the short encounter that ends in one catch.
  // p = { k, tick, turn, born }: the creature, the step it was caught, the step it became catchable, the step it arrived.
  function cutEncounter(wave, snaps, trail, p) {
    const start = Math.ceil(Math.max(0, p.turn - 240, p.tick - 660, p.born) / 30) * 30, shot = snaps[start / 30];
    if (!shot || p.turn - start < 90) return null;
    const trace = [];
    for (let t = start + TRACE_STEP; t <= p.tick + 12 && trail[t]; t += TRACE_STEP) trace.push(trail[t]);
    if (trace.length < 4 || trace.length > 255) return null;
    const text = encode({ snap: shot, target: p.k, hand: p.turn - 48 - start, trace });
    const enc = decode(text), at = enc ? verify(wave, enc) : -1;
    return at >= 0 && at >= enc.hand ? { enc, text } : null;        // only a catch that replays exactly is offered
  }

  /* ---------- the page ---------- */
  // Each icon is a list of paths on a 16 by 16 grid; a true second entry marks a stroked line.
  const ICON = {
    pause: [["M4.5 3h2.6v10H4.5zM8.9 3h2.6v10H8.9z"]],
    close: [["M3.6 3.6l8.8 8.8M12.4 3.6l-8.8 8.8", true]],
    quiet: [["M2 6h2.4L8 3v10L4.4 10H2z"], ["M10.6 6.2l3.4 3.6M14 6.2l-3.4 3.6", true]],
    sound: [["M2 6h2.4L8 3v10L4.4 10H2z"], ["M10.2 5.4a3.7 3.7 0 010 5.2M12 3.8a6 6 0 010 8.4", true]],
    message: [["M2.6 3.4h10.8v7.2H7.8l-3.1 2.5v-2.5H2.6z", true]],
    mail: [["M2.2 4h11.6v8.2H2.2z", true], ["M2.7 4.6L8 8.9l5.3-4.3", true]],
    link: [["M6.9 9.1a2.5 2.5 0 003.6 0l2-2a2.5 2.5 0 00-3.6-3.6l-.9.9", true], ["M9.1 6.9a2.5 2.5 0 00-3.6 0l-2 2a2.5 2.5 0 003.6 3.6l.9-.9", true]],
    more: [["M8 9.6V2.4M5.5 4.8L8 2.3l2.5 2.5", true], ["M4.6 7.4H3.2v6.2h9.6V7.4h-1.4", true]],
    linkedin: [["M3.1 6.5h2.1v6.3H3.1zM4.15 3.2a1.2 1.2 0 110 2.4 1.2 1.2 0 010-2.4zM6.9 6.5h2v.9c.4-.7 1.2-1.1 2.1-1.1 1.7 0 2.4 1.1 2.4 2.9v3.6h-2.1V9.6c0-.9-.3-1.5-1.1-1.5-.8 0-1.2.6-1.2 1.6v3.1H6.9z"]],
    x: [["M3 3.1h2.5l7.5 9.8h-2.5z", true], ["M12.6 3.1L8.9 7.3M7.1 9L3.4 12.9", true]],
    whatsapp: [["M8 2.5a5.5 5.5 0 00-4.75 8.27L2.5 13.5l2.8-.73A5.5 5.5 0 108 2.5z", true], ["M6.2 6c.1 2 1.8 3.7 3.8 3.8", true]],
    done: [["M3.4 8.5l3 3 6.2-6.7", true]]
  };
  const MOVE = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1], a: [-1, 0], d: [1, 0], w: [0, -1], s: [0, 1],
    A: [-1, 0], D: [1, 0], W: [0, -1], S: [0, 1] };

  function pageNumbers(doc, rootEl) {
    let h = Number(rootEl.getAttribute("data-echo-h")), d = Number(rootEl.getAttribute("data-echo-d"));
    const node = doc.getElementById("echo-data");
    if (node && !(h > 0 && d > 1)) {
      try { const data = JSON.parse(node.textContent); h = Number(data.h); d = Number(data.d); } catch (error) { h = d = 0; }
    }
    return { h: h > 0 ? h : 3840, d: d > 1 ? d : 9239 };
  }

  function mount(rootEl, doc) {
    const win = doc.defaultView, NS = "http://www.w3.org/2000/svg";
    const stage = rootEl.querySelector(".echo-stage"), svg = rootEl.querySelector(".echo-svg");
    if (!win || !stage || !svg) return null;
    const details = rootEl.querySelector(".echo-why"), heading = doc.querySelector(".ef-paper h1, main h1, h1");
    const origin = (rootEl.getAttribute("data-echo-title") || (heading ? heading.textContent.trim() : doc.title)) + " · " +
      (rootEl.getAttribute("data-echo-site") || "What Still Holds");
    const reduce = win.matchMedia ? win.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
    const numbers = pageNumbers(doc, rootEl), wave = makeWave(numbers.h, numbers.d);
    const sim = createSim(wave), ghost = createSim(wave);
    const manual = rootEl.hasAttribute("data-echo-test") || /[?&]echo-test(=|&|$)/.test(win.location.search);
    const now = () => win.performance.now();
    /* ----- the world record: the page sends the run, the service plays it again ----- */
    const Run = (typeof globalThis !== "undefined" && globalThis.EchoRun) || null;
    const recordUrl = Run && win.fetch && win.location.protocol !== "file:" ? (rootEl.getAttribute("data-echo-record") || "") : "";
    let rec = null, world = null, recordAt = 0, mineBest = 0, recordNote = "", serviceOffline = false;
    const recordKey = "echo-area-best-" + VERSION;
    try { mineBest = Math.max(0, Number(win.localStorage.getItem(recordKey)) || 0); } catch {}
    const recordEl = doc.createElement("p");                        // above the field: this device's best and the shared record
    recordEl.className = "echo-record"; recordEl.setAttribute("role", "status");
    recordEl.setAttribute("aria-live", "off"); recordEl.hidden = true;
    { const intro = rootEl.querySelector(".echo-intro"); if (intro) intro.appendChild(recordEl); else rootEl.insertBefore(recordEl, rootEl.firstChild); }
    const fmt = v => v.toFixed(2);
    const S = (tag, attrs, parent) => { const e = doc.createElementNS(NS, tag); for (const key in attrs) e.setAttribute(key, attrs[key]); if (parent) parent.appendChild(e); return e; };
    const E = (tag, cls, text, parent) => { const e = doc.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; if (parent) parent.appendChild(e); return e; };
    const button = (cls, label, action, parent) => { const b = E("button", cls, label, parent); b.type = "button"; b.dataset.echoAction = action; return b; };
    const icon = (host, shapes) => { host.replaceChildren(); for (const shape of shapes) S("path", shape[1] ? { d: shape[0], class: "echo-stroke" } : { d: shape[0] }, host); };
    const tool = (action, label, shapes, parent) => {
      const b = button("echo-tool", null, action, parent);
      b.setAttribute("aria-label", label); b.title = label;
      icon(S("svg", { viewBox: "0 0 16 16", "aria-hidden": "true", focusable: "false" }, b), shapes);
      return b;
    };
    // The score plate at the top of the field. It names what is counted: area, in starting circles (the first circle is 1.00×).
    const plate = E("div", "echo-plate", null, null);
    const plateMain = E("p", "echo-stat echo-stat-main", null, plate);
    E("span", "echo-stat-k", "Your area", plateMain);
    const nEl = E("output", "echo-n echo-stat-v", "1.00×", plateMain);
    nEl.setAttribute("aria-label", "Your circle's area, counted in starting circles");
    const plateCell = label => { const p = E("p", "echo-stat", null, plate); E("span", "echo-stat-k", label, p); p.hidden = true; return { p, v: E("span", "echo-stat-v", "", p) }; };
    const plateBest = plateCell("Your best"), plateRecord = plateCell("Record");
    const plateShared = E("p", "echo-stat echo-stat-tag", "Shared encounter", plate);
    plateShared.hidden = true;
    const coarse = win.matchMedia ? win.matchMedia("(pointer: coarse)") : { matches: false };
    const apple = /Mac|iPhone|iPad|iPod/.test(win.navigator.platform || win.navigator.userAgent || "");
    const android = /Android/.test(win.navigator.userAgent || "");
    sim.reset();

    let state = "rest", view = sim, scene = null, open = false, tall = false;
    let raf = 0, last = 0, acc = 0, speed = 1, restTime = 0, inView = true, animUntil = 0;
    let target = null, grab = null, keyDriven = false, mouse = false, testInput;
    const keys = new Set();
    let rShown = P_BASE, pop = 1, ruleUntil = 0, cardKind = "", backKind = "paused", shareKind = "score", cardRefs = null;
    let hover = null, best = 0;
    const lean = { x: 0, y: 0 }, wake = [];
    let trail = [], snaps = [], pending = null, lastCatch = null, lastEaten = null;
    let challenge = null, challengeText = "", challengeRun = false, wonAt = 0, replayReturn = "paused", away = 0;
    let wind = null, over = null, why = null, whyPrev = "rest", whyCard = "", audio = null, soundOn = false;

    /* ----- the drawing: one svg, redrawn each frame ----- */
    for (const g of Array.from(svg.querySelectorAll("g"))) g.remove();
    const gField = S("g", { class: "echo-field" }, svg), gFx = S("g", { class: "echo-fx" }, svg);
    const gPlot = S("g", { class: "echo-plot" }, svg), gPlayer = S("g", { class: "echo-player" }, svg);
    const ghosts = [0, 1, 2].map(() => S("circle", { class: "echo-p-ghost", r: 0 }, gFx));
    const aim = S("circle", { class: "echo-aim", r: 5 }, gFx), mark = S("circle", { class: "echo-mark-ring", r: 0 }, gFx);
    const pulse = S("circle", { class: "echo-p-pulse", r: 0 }, gPlayer), pRing = S("circle", { class: "echo-p-ring", r: 0 }, gPlayer);
    const pBody = S("circle", { class: "echo-p-body", r: P_BASE }, gPlayer);
    const nodes = new Map(), effects = [];
    const X = (x, y) => tall ? y : x, Y = (x, y) => tall ? x : y;
    const blend = (r, ref) => clamp((ref * (1 + GRACE) - r) / (ref * GRACE), 0, 1);

    function addNode(k) {
      const g = S("g", { class: "echo-c" }, gField);
      const node = { g, ink: S("circle", { class: "echo-c-ink" }, g), vio: S("circle", { class: "echo-c-vio" }, g) };
      nodes.set(k, node);
      return node;
    }
    function putNode(node, x, y, r, violet, fade) {
      node.g.setAttribute("transform", "translate(" + fmt(X(x, y)) + " " + fmt(Y(x, y)) + ")");
      node.ink.setAttribute("r", fmt(r)); node.vio.setAttribute("r", fmt(r));
      node.vio.style.opacity = violet.toFixed(3);
      node.g.style.opacity = fade >= 1 ? "" : (0.1 + 0.9 * fade * fade).toFixed(3);
    }
    function effect(cls, life, draw) {
      if (reduce.matches) return;
      effects.push({ node: S("circle", { class: cls }, gFx), life, t: 0, draw });
      animUntil = Math.max(animUntil, now() + life * 1000 + 60);
    }
    function gain(e, s) {                                           // each catch names what it added, where it happened: "+0.25×"
      if (reduce.matches || s.legacy) return;
      const node = S("text", { class: "echo-fx-gain", "text-anchor": "middle", "font-size": tall ? 30 : 24 }, gFx);
      node.textContent = "+" + displayArea(e.r * e.r / (P_BASE * P_BASE));
      const y = Math.max(58, Y(e.x, e.y) - e.screenR - 12);
      node.setAttribute("x", fmt(clamp(X(e.x, e.y), 70, (tall ? H : W) - 70)));
      effects.push({ node, life: 1.15, t: 0, draw(n, t) {
        n.setAttribute("y", fmt(y - 30 * (1 - (1 - t) * (1 - t)))); n.style.opacity = Math.min(1, t / 0.12, (1 - t) / 0.5).toFixed(3);
      } });
      animUntil = Math.max(animUntil, now() + 1210);
    }
    function drawField(v, tickF, alpha, dt) {
      const s = v.state(), resting = state === "rest" || state === "wind";
      const ref = v.playerRadius(resting ? 0 : s.n), live = new Set();
      let marked = false;
      for (const c of s.creatures) {
        live.add(c.k);
        const node = nodes.get(c.k) || addNode(c.k);
        const x = c.loose ? c.x0 + (c.x - c.x0) * alpha : v.orbitX(c, tickF), y = c.loose ? c.y0 + (c.y - c.y0) * alpha : v.orbitY(c, tickF);
        const r = v.radiusAt(c, tickF);
        putNode(node, x, y, r, blend(r, ref), clamp((tickF - c.born) / ENTER, 0, 1));
        if ((challengeRun && c.k === challenge.target) || (state === "over" && over && c.k === over.k) || (state === "replay" && c.k === scene.target)) {
          marked = true;
          mark.setAttribute("cx", fmt(X(x, y))); mark.setAttribute("cy", fmt(Y(x, y))); mark.setAttribute("r", fmt(r + 9));
        }
      }
      mark.style.opacity = marked ? "1" : "0";
      for (const [k, node] of nodes) if (!live.has(k)) { node.g.remove(); nodes.delete(k); }
      let px = s.ppx + (s.px - s.ppx) * alpha, py = s.ppy + (s.py - s.ppy) * alpha;
      const goal = v.playerRadius(resting ? 0 : s.n);
      // At rest the dot leans a little toward a hovering pointer: a hint that it will follow. Drawing only.
      const far = state === "rest" && hover ? Math.hypot(hover.x - px, hover.y - py) : 0, pull = far ? Math.min(22, far * 0.08) / far : 0;
      lean.x += ((far ? (hover.x - px) * pull : 0) - lean.x) * Math.min(1, dt * 7);
      lean.y += ((far ? (hover.y - py) * pull : 0) - lean.y) * Math.min(1, dt * 7);
      if (resting) { px += lean.x; py += lean.y; } else lean.x = lean.y = 0;
      rShown += (goal - rShown) * Math.min(1, dt * 16 + (dt ? 0 : 1));
      if (Math.abs(goal - rShown) < 0.05) rShown = goal;             // between captures the drawn edge is the real edge
      if (pop < 1) pop = Math.min(1, pop + dt / 0.28);
      const r = rShown + 5 * Math.sin(Math.PI * pop) * (1 - pop), sx = X(px, py), sy = Y(px, py);
      gPlayer.setAttribute("transform", "translate(" + fmt(sx) + " " + fmt(sy) + ")");
      const stamp = now();                                           // a short fading wake behind the dot while it moves
      if (running() && !reduce.matches) wake.push([sx, sy, stamp]); else wake.length = 0;
      while (wake.length && stamp - wake[0][2] > 220) wake.shift();
      ghosts.forEach((node, i) => {
        const at = wake.find(p => p[2] >= stamp - 60 * (i + 1)), gap = at ? Math.hypot(at[0] - sx, at[1] - sy) : 0;
        if (gap < 3) { node.style.opacity = "0"; return; }
        node.setAttribute("cx", fmt(at[0])); node.setAttribute("cy", fmt(at[1])); node.setAttribute("r", fmt(r * (0.88 - 0.16 * i)));
        node.style.opacity = (Math.min(1, gap / 46) * (0.2 - 0.06 * i)).toFixed(3);
      });
      pBody.setAttribute("r", fmt(r)); pRing.setAttribute("r", fmt(r + 2.4));
      if (state === "rest" && !reduce.matches) {
        const f = (restTime % 4.5) / 1.5;
        pulse.setAttribute("r", fmt(f < 1 ? r + 34 * f : 0)); pulse.style.opacity = f < 1 ? (0.4 * (1 - f)).toFixed(3) : "0";
      } else pulse.style.opacity = "0";
      if (state === "play" && mouse && !keyDriven && target) {
        aim.setAttribute("cx", fmt(X(target.x, target.y))); aim.setAttribute("cy", fmt(Y(target.x, target.y))); aim.style.opacity = "1";
      } else aim.style.opacity = "0";
      for (let i = effects.length - 1; i >= 0; i--) {
        const e = effects[i];
        e.t += dt / e.life;
        if (e.t >= 1) { e.node.remove(); effects.splice(i, 1); } else e.draw(e.node, e.t, sx, sy, r);
      }
    }

    /* ----- the frame loop: runs only while something on screen is changing ----- */
    const running = () => state === "play" || state === "lead" || state === "replay";
    function needsFrames(time) {
      if (doc.hidden) return false;
      if (time < animUntil || effects.length) return true;
      if (state === "rest") return inView && !reduce.matches;
      if (state === "why") return !!(why && why.playing);
      if (state === "over") return !!(over && !over.shown);
      if (state === "wind") return true;
      return running() && !manual;
    }
    function frame(time) {
      raf = 0;
      const dt = clamp((time - last) / 1000, 0, 0.1);
      last = time;
      update(dt, time);
      if (needsFrames(time)) raf = win.requestAnimationFrame(frame);
    }
    function kick(ms) {
      if (ms) animUntil = Math.max(animUntil, now() + ms);
      if (!raf && !doc.hidden) { last = now(); raf = win.requestAnimationFrame(frame); }
    }
    function setState(next) {
      state = next; rootEl.setAttribute("data-echo-state", next);
      stage.setAttribute("aria-label", next === "rest" ? "ECHO field" : "ECHO arena. Arrow keys or the pointer move the blue dot. Space pauses.");
      kick(120);
    }
    function update(dt, time) {
      if (state === "why") { drawWhy(dt, time); return; }
      let alpha = 1, tickF;
      if (state === "rest") { if (!reduce.matches && inView) restTime += dt; tickF = restTime * HZ; }
      else if (state === "wind") {
        const f = wind.ms ? Math.min(1, (time - wind.t0) / wind.ms) : 1;
        restTime = wind.from + (wind.to - wind.from) * smooth(f); tickF = restTime * HZ;
        if (f >= 1) { begin(time); tickF = 0; }
      } else if (running()) {
        if (speed < 1) speed = Math.min(1, speed + dt / 0.4);
        if (!manual) {
          acc += dt * speed;
          let steps = 0;
          while (acc >= DT && steps < 5 && running()) { acc -= DT; steps++; advance(time); }
          if (steps === 5) acc = 0;
        }
        alpha = running() && !manual ? acc / DT : 1; tickF = view.state().tick - 1 + alpha;
      } else tickF = view.state().tick;
      drawField(view, tickF, alpha, dt);
      if (state === "over" && over && !over.shown && time >= over.at) { over.shown = true; showCard("over"); }
      if (wonAt && time >= wonAt) { wonAt = 0; if (state === "play") { setState("paused"); showCard("won"); } }
      if (ruleUntil && time > ruleUntil) hideRule();
      if (away && time >= away) { away = 0; pause(); }
    }
    function showScore() {
      const state = sim.state(), n = state.n;
      const area = state.legacy ? (sim.playerRadius(n) / P_BASE) ** 2 : state.area;
      nEl.textContent = displayArea(area);
      rootEl.setAttribute("data-echo-score", String(area));
      rootEl.setAttribute("data-echo-caught", String(n));
      rootEl.setAttribute("data-echo-player-radius", sim.playerRadius(n).toFixed(3));
      nEl.classList.remove("is-bump");
      if (n && !reduce.matches) { void nEl.offsetWidth; nEl.classList.add("is-bump"); }
    }
    function liveInput() {
      if (testInput !== undefined) return testInput;
      if (keys.size) {
        let x = 0, y = 0;
        for (const key of keys) { x += MOVE[key][0]; y += MOVE[key][1]; }
        return tall ? { mode: 1, x: y, y: x } : { mode: 1, x, y };
      }
      if (keyDriven) return { mode: 1, x: 0, y: 0 };
      return target ? { mode: 0, x: target.x, y: target.y } : null;
    }
    function advance(time) {
      const s = view.state();
      const events = view.step(state === "play" ? (rec && view === sim && !challenge ? rec.step(liveInput()) : liveInput()) : tracePoint(scene, s.tick + 1 - scene.snap.tick));
      if (state === "play" && !challenge) record();
      for (const e of events) on(e, time);
      if (state === "lead" && s.tick - scene.snap.tick >= scene.hand) handover(time);
      else if (state === "replay" && s.tick - scene.snap.tick >= scene.trace.length * TRACE_STEP) endReplay();
      if (pending && state === "play" && s.tick >= pending.tick + 12) settleCatch();
    }
    function on(e, time) {
      const s = view.state();
      if (e.type === "eat") {
        const x0 = X(e.x, e.y), y0 = Y(e.x, e.y), r0 = e.screenR;
        pop = reduce.matches ? 1 : 0;
        effect(e.hunter ? "echo-fx-eat echo-fx-big" : "echo-fx-eat", 0.22, (node, t, px, py) => {
          const f = t * t;
          node.setAttribute("cx", fmt(x0 + (px - x0) * f)); node.setAttribute("cy", fmt(y0 + (py - y0) * f)); node.setAttribute("r", fmt(r0 * (1 - f)));
        });
        const reach = e.hunter ? 280 : 150;                          // each catch sends one echo across the field
        effect(e.hunter ? "echo-fx-echo echo-fx-turned" : "echo-fx-echo", e.hunter ? 1.05 : 0.75, (node, t, px, py, pr) => {
          const f = 1 - (1 - t) * (1 - t);
          node.setAttribute("cx", fmt(px)); node.setAttribute("cy", fmt(py)); node.setAttribute("r", fmt(pr + 2 + reach * f)); node.style.opacity = (0.34 * (1 - t)).toFixed(3);
        });
        chime("eat"); hideRule();
        if (view !== sim) return;
        showScore(); gain(e, s);
        lastEaten = { k: e.k, R: e.R, q: e.q, e2: e.e2, x: e.x, y: e.y, r: e.screenR };
        if (challengeRun) { if (e.k === challenge.target) { challengeRun = false; wonAt = time + 700; live.textContent = "Caught."; } }
        else if (!challenge && e.big >= 0 && e.big > e.born + ENTER && s.tick - e.big <= 420 && e.R >= 2 * e.previousPlayerRadius) {
          pending = { k: e.k, tick: s.tick, turn: e.big + 1, born: e.born };
        }
      } else if (e.type === "lose") {
        chime("lose");
        if (view !== sim) { endReplay(); return; }
        if (pending) settleCatch();
        const before = Math.max(best, mineBest ? 1 + mineBest / 1000 : 0);
        over = { at: time + 850, shown: false, k: e.k, note: !challenge && s.n && s.area > before ? "New personal best" : "" };
        if (!challenge && s.area > best) best = s.area;
        if (Run && !challenge) submitRun(s);
        const killer = nodes.get(e.k);
        if (killer) killer.g.classList.add("is-killer");
        keys.clear(); setState("over");
        live.textContent = "A larger circle caught you. Your circle reached " + displayArea(s.area) + " its starting area.";
      } else if (e.type === "turn" && view === sim && Math.hypot(e.x - s.px, e.y - s.py) < 330) {
        chime(e.edible ? "turn" : "back");
        if (e.hunter && e.edible) {                                  // the pursuer has just become catchable: say so once, quietly
          const cx = X(e.x, e.y), cy = Y(e.x, e.y), from = sim.playerRadius(s.n);
          effect("echo-fx-turn", 0.6, (node, t) => {
            node.setAttribute("cx", fmt(cx)); node.setAttribute("cy", fmt(cy)); node.setAttribute("r", fmt(from + 30 * t)); node.style.opacity = (0.55 * (1 - t)).toFixed(3);
          });
        }
      }
    }

    /* ----- the world record: show it, keep it current, send a finished run ----- */
    function displayArea(area) {
      if (area >= 1e6) return area.toExponential(2) + "×";
      return area.toFixed(2) + "×";
    }
    // What the page knows about scores: this device's best, and the shared record when a record service is connected.
    // A record service may name the holder of the record; a name is shown only if it is a plain display name.
    function standing() {
      const record = world && world.value !== null ? 1 + world.value / 1000 : null;
      const holder = record !== null && typeof world.holder === "string" && /^[A-Za-z0-9_]{3,20}$/.test(world.holder) ? world.holder : "";
      const mine = Math.max(best, mineBest ? 1 + mineBest / 1000 : 0);
      let note = "";
      if (record !== null) note = holder ? "by " + holder : "";
      else if (world) note = "None yet";
      else if (recordUrl) note = serviceOffline ? "Unavailable" : "Checking…";
      return { record, holder, note, best: mine > 1 ? mine : null, words: record !== null ? displayArea(record) : "—" };
    }
    function showRecord() {
      const st = standing();
      // above the field, before play: only what there is to say
      recordEl.replaceChildren();
      const item = (label, value, note) => {
        const span = E("span", "echo-record-item", null, recordEl);
        E("span", "echo-stat-k", label, span); E("span", "echo-stat-v", value, span);
        if (note) E("span", "echo-stat-note", note, span);
      };
      if (st.best !== null) item("Your best", displayArea(st.best));
      if (recordUrl) {
        const stale = st.record !== null && Date.now() - recordAt > 60000;
        item("All-time record", st.words, stale ? "as of " + new Date(recordAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : st.note);
      }
      if (recordNote) E("span", "echo-record-note", recordNote, recordEl);
      recordEl.hidden = !recordEl.childNodes.length;
      // inside the field, while you play
      plateBest.v.textContent = st.best === null ? "" : displayArea(st.best); plateBest.p.hidden = st.best === null || !!challenge;
      plateRecord.v.textContent = st.record === null ? "" : displayArea(st.record); plateRecord.p.hidden = st.record === null || !!challenge;
      plateShared.hidden = !challenge;
      rootEl.setAttribute("data-echo-record-value", st.record === null ? "" : String(st.record));
      fillStats();                                                  // a pause or result card that is open stays current
    }
    function loadRecord() {
      if (!recordUrl) return;
      const stop = new win.AbortController(), timer = win.setTimeout(() => stop.abort(), 4000);
      win.fetch(recordUrl, { cache: "no-store", signal: stop.signal })
        .then(r => r.ok ? r.json() : Promise.reject(new Error("status " + r.status)))
        .then(j => {
          if (!j || j.game !== "echo " + VERSION || !(j.value === null || Number.isInteger(j.value) && j.value >= 0) || !Number.isInteger(j.serial)) throw new Error("Different record edition");
          if (!world || j.serial >= world.serial) world = j;
          serviceOffline = false;
          recordAt = Date.now();
          if (recordNote === "This run is the new record." && world.value !== null && world.value > mineBest) recordNote = "A larger circle has since been recorded.";
        })
        .catch(() => { serviceOffline = true; })
        .then(() => { win.clearTimeout(timer); showRecord(); });
    }
    // A run the record service has measured waits there under a one-time code, so the player can save it to an account.
    let held = null;
    function holdRun(next) {
      held = next;
      const b = cardEl.querySelector('[data-echo-action="savescore"]');
      if (b) b.hidden = !held;
    }
    function submitRun(s) {
      holdRun(null);
      const text = rec && rec.ticks === s.tick ? rec.finish() : null;   // every step went through the recorder, or nothing is sent
      rec = null;
      const own = Math.round((s.area - 1) * 1000);
      if (own > mineBest) {
        mineBest = own;
        try { win.localStorage.setItem(recordKey, String(own)); } catch {}
      }
      if (!recordUrl || serviceOffline || !text) { showRecord(); return; }
      recordNote = "Checking this run\u2026"; showRecord();
      win.fetch(recordUrl + "/runs", { method: "POST", headers: { "content-type": "text/plain" }, body: text })
        .then(r => r.json())
        .then(j => {
          if (!j || !j.accepted || j.current?.game !== "echo " + VERSION) { recordNote = "This run could not be confirmed."; return; }
          if (j.value > mineBest) mineBest = j.value;
          if (j.current && (!world || j.current.serial >= world.serial)) { world = j.current; recordAt = Date.now(); }
          recordNote = j.record ? "This run is the new record." : "Confirmed.";
          if (typeof j.claim === "string" && /^[A-Za-z0-9_-]{43}$/.test(j.claim) && Number.isInteger(j.value)) holdRun({ claim: j.claim, value: j.value });
        })
        .catch(() => { recordNote = "The record service did not answer, so this run was not counted."; })
        .then(showRecord);
    }
    if (recordUrl) {
      loadRecord();
      win.setInterval(() => { if (!doc.hidden) loadRecord(); }, 15000);
      doc.addEventListener("visibilitychange", () => { if (!doc.hidden) loadRecord(); });
    }
    showRecord();

    /* ----- starting, pausing, ending ----- */
    function resetRun() {
      trail = []; snaps = []; pending = null; lastCatch = null; lastEaten = null; over = null; wonAt = 0; challengeRun = false;
      chip.hidden = true; showScore(); wake.length = 0;
      rec = Run ? Run.createRecorder(api) : null; recordNote = ""; showRecord();
      for (const node of nodes.values()) node.g.classList.remove("is-killer");
      rShown = P_BASE; pop = 1; target = null; grab = null; keyDriven = false; keys.clear(); acc = 0; away = 0; hideCard();
    }
    function record() {
      const s = sim.state();
      trail[s.tick] = [s.px, s.py];
      if (s.tick % 30 === 0) snaps[s.tick / 30] = sim.snapshot();
    }
    function focusStage() { if (rootEl.contains(doc.activeElement) || doc.activeElement === doc.body) stage.focus({ preventScroll: true }); }
    function enter() {
      if (state !== "rest") return;
      challenge = null;
      setOpen(true);
      const phase = restTime % CYCLE, forward = (CYCLE - phase) % CYCLE, to = forward <= phase ? restTime + forward : restTime - phase;
      const far = Math.abs(to - restTime);
      wind = { from: restTime, to, t0: now(), ms: reduce.matches || far < 0.02 ? 0 : 450 + 650 * far / (CYCLE / 2) };
      showRule(RULE, 0); setState("wind"); focusStage();
    }
    function begin(time) {
      sim.reset(); view = sim; resetRun(); restTime = 0; speed = 1;
      setState("play"); showRule(RULE, time + 9000); record();
    }
    function pause() {
      if (state !== "play") return;
      keys.clear(); away = 0; setState("paused"); showCard("paused");
    }
    function resume() {
      if (state !== "paused") return;
      hideCard(); speed = 0; acc = 0; setState("play"); focusStage();
    }
    function again() {
      if (state === "why" && details) details.open = false;
      if (challenge) { startChallenge(challenge, true); return; }
      sim.reset(); view = sim; resetRun(); speed = 0;
      setState("play"); showRule(RULE, now() + 5000); record(); focusStage();
    }
    function leave() {
      if (details && details.open) { whyPrev = "rest"; details.open = false; }
      if (why) whyExit();
      sim.reset(); view = sim; resetRun(); challenge = null; restTime = 0; hideRule();
      setState("rest"); setOpen(false);
    }

    /* ----- a catch worth sharing, and a shared catch to attempt ----- */
    function settleCatch() {
      const cut = cutEncounter(wave, snaps, trail, pending);
      pending = null;
      if (!cut) return;
      lastCatch = cut;
      chip.hidden = false;
    }
    function shareUrl() {
      const u = new URL(win.location.href);
      u.search = ""; u.hash = ""; u.searchParams.set("echo", lastCatch.text); u.hash = rootEl.id || "echo";
      return u.href;
    }
    function startChallenge(enc, quick) {
      setOpen(true, true); resetRun();
      challenge = enc; lastCatch = { enc, text: challengeText };
      sim.restore(enc.snap); view = sim; scene = enc; challengeRun = true; showRecord();
      rShown = sim.playerRadius(enc.snap.n); showScore();
      if (quick) {
        for (let o = 1, skip = Math.max(0, enc.hand - 90); o <= skip; o++) sim.step(tracePoint(enc, o));
        speed = 0; setState("lead"); showRule("Watch.", 0); focusStage();
      } else {
        setState("invite"); showCard("invite");
      }
    }
    function playChallenge() {
      if (state !== "invite") return;
      hideCard(); speed = 0; acc = 0; setState("lead"); showRule("Watch.", 0); focusStage();
    }
    function handover(time) {
      target = null; keyDriven = false; pop = reduce.matches ? 1 : 0;
      setState("play"); showRule("Your turn. " + RULE, time + 7000); chime("turn");
      live.textContent = "Your turn.";
    }
    function startReplay() {
      if (!lastCatch) return;
      replayReturn = state === "over" ? "over" : "paused";
      hideCard(); ghost.restore(lastCatch.enc.snap); view = ghost; scene = lastCatch.enc;
      rShown = ghost.playerRadius(scene.snap.n); speed = 0; acc = 0;
      setState("replay"); showRule("Replay", 0);
    }
    function endReplay() {
      if (state !== "replay") return;
      view = sim; rShown = sim.playerRadius(sim.state().n); hideRule();
      setState(replayReturn); showCard("share");
    }

    /* ----- the words and controls laid over the field ----- */
    const hud = E("div", "echo-hud", null, stage);
    const scoreEl = E("p", "echo-score", null, hud);
    E("span", "echo-mark", "ECHO", scoreEl);
    hud.appendChild(plate);                                         // the one score, labelled, at the top of the field
    const tools = E("div", "echo-tools", null, hud);
    const soundBtn = tool("sound", "Turn sound on", ICON.quiet, tools);
    soundBtn.setAttribute("aria-pressed", "false");
    tool("pause", "Pause", ICON.pause, tools);
    tool("leave", "Leave the game", ICON.close, tools);
    const whyChip = button("echo-whychip", "Why does it pulse?", "why", stage);   // beside a pause or a result, top right
    whyChip.hidden = !details;
    const ruleEl = E("p", "echo-rule", RULE, stage);
    ruleEl.hidden = true;
    const chip = button("echo-chip", "Share this catch", "share", stage);
    chip.hidden = true;
    const cardEl = E("div", "echo-card", null, stage);
    cardEl.hidden = true; cardEl.setAttribute("role", "group"); cardEl.setAttribute("aria-label", "ECHO");
    const whyBar = E("div", "echo-whybar", null, stage);
    whyBar.hidden = true;
    const wavePlay = button("echo-linkbtn", "Pause", "wave", whyBar);
    const range = E("input", "echo-range", null, whyBar);
    range.type = "range"; range.min = "0"; range.max = "1000"; range.step = "1"; range.value = "0";
    range.setAttribute("aria-label", "Position in the cycle");
    button("echo-linkbtn", "Close", "close", whyBar);
    const live = E("p", "echo-live", null, rootEl);
    live.setAttribute("aria-live", "polite");

    function showRule(text, until) { ruleEl.textContent = text; ruleEl.hidden = false; ruleUntil = until; }
    function hideRule() { ruleEl.hidden = true; ruleUntil = 0; }
    function hideCard() { cardEl.hidden = true; cardEl.replaceChildren(); cardKind = ""; cardRefs = null; rootEl.removeAttribute("data-echo-card"); }
    // A row of labelled numbers on a card: the label above, the value below, a short note after the value.
    function statRow(cells) {
      const row = E("dl", "echo-stats", null, cardEl), refs = {};
      for (const [key, label] of cells) {
        const group = E("div", "echo-stats-cell", null, row);
        E("dt", "echo-stat-k", label, group);
        refs[key] = E("dd", "echo-stat-v", "", group);
      }
      return refs;
    }
    function fillStats() {
      if (!cardRefs) return;
      const st = standing(), s = sim.state();
      const put = (node, value, note) => { if (!node) return; node.textContent = value; if (note) E("span", "echo-stat-note", note, node); };
      put(cardRefs.area, displayArea(s.area)); put(cardRefs.caught, String(s.n));
      put(cardRefs.best, st.best === null ? "—" : displayArea(st.best)); put(cardRefs.record, st.words, st.note);
      if (cardRefs.status) cardRefs.status.textContent = recordNote;
    }
    // What is handed to a message, a mail or the device's share sheet: a finished score, or a catch another person can attempt.
    function shareData() {
      if (shareKind === "catch") return { title: "ECHO", text: "Can you catch this one?", url: shareUrl() };
      const u = new URL(win.location.href), s = sim.state(), area = displayArea(s.area), st = standing();
      u.search = ""; u.hash = rootEl.id || "echo";
      const mine = st.best !== null && s.area >= st.best - 0.0005 ? "high score" : "score";   // the link follows the words wherever they are sent
      return { title: "Can you beat my ECHO " + mine + "?", text: "Can you beat my " + mine + " in ECHO? I grew my circle to " + area + " its starting area. Hit the link to play:", url: u.href };
    }
    function showCard(kind) {
      const had = rootEl.contains(doc.activeElement);
      cardEl.replaceChildren(); cardKind = kind; cardRefs = null; cardEl.setAttribute("data-kind", kind); rootEl.setAttribute("data-echo-card", kind);
      const actions = () => E("div", "echo-card-actions", null, cardEl);
      let first;
      if (kind === "paused") {
        E("p", "echo-card-eyebrow", "Paused", cardEl);
        E("p", "echo-card-title", BRIEF, cardEl);
        if (!challenge) cardRefs = statRow([["area", "Your area"], ["best", "Your best"], ["record", "All-time record"]]);
        const row = actions();
        first = button("echo-btn", "Resume", "resume", row);
        button("echo-linkbtn", "Leave", "leave", row);
        E("p", "echo-card-hint", "1.00× is the circle you start with. " + (coarse.matches ? "Drag anywhere to steer." : "Steer with the pointer or the arrow keys. Space pauses."), cardEl);
      } else if (kind === "over") {
        if (challenge) E("p", "echo-card-title", "A larger circle caught you.", cardEl);
        else {
          E("p", "echo-card-eyebrow", "Final area", cardEl);
          E("p", "echo-card-figure", displayArea(sim.state().area), cardEl);
          E("p", "echo-card-note", "the area of your starting circle", cardEl);
          if (over && over.note) E("p", "echo-card-flag", over.note, cardEl);
          cardRefs = statRow([["caught", "Circles caught"], ["best", "Your best"], ["record", "All-time record"]]);
          cardRefs.status = E("p", "echo-status", "", cardEl);
          cardRefs.status.setAttribute("aria-live", "polite");
        }
        const row = actions();
        first = button("echo-btn", "Again", "again", row);
        if (!challenge) button("echo-btn echo-btn-quiet", "Share score", "sharescore", row);
        if (!challenge && recordUrl) button("echo-btn echo-btn-quiet", "Save to leaderboard", "savescore", row).hidden = !held;
        if (lastCatch) button("echo-linkbtn", challenge ? "Send it on" : "Share your catch", "share", row);
      } else if (kind === "invite") {
        E("p", "echo-card-eyebrow", "Shared encounter", cardEl);
        E("p", "echo-card-title", "Can you catch this one?", cardEl);
        first = button("echo-btn", "Play", "play", actions());
        E("p", "echo-card-note", origin, cardEl);
      } else if (kind === "won") {
        E("p", "echo-card-eyebrow", "Shared encounter", cardEl);
        E("p", "echo-card-title", "Caught.", cardEl);
        const row = actions();
        first = button("echo-btn", "Keep playing", "resume", row);
        button("echo-linkbtn", "Send it on", "share", row);
      } else if (kind === "share") {
        // The choices a phone offers, one round control each. The card stays plain: the words a friend reads travel in
        // the message each control sends, followed by the link.
        const data = shareData(), catching = shareKind === "catch", words = encodeURIComponent(data.text + " " + data.url);
        E("p", "echo-card-eyebrow", catching ? "Share this catch" : "Share your score", cardEl);
        E("p", "echo-card-title", catching ? "Send this encounter to a friend" : displayArea(sim.state().area) + " your starting area", cardEl);
        const list = E("div", "echo-bubbles", null, cardEl);
        const bubble = (node, label, shapes) => {
          node.classList.add("echo-bubble");
          icon(S("svg", { viewBox: "0 0 16 16", "aria-hidden": "true", focusable: "false" }, E("span", "echo-bubble-disc", null, node)), shapes);
          E("span", "echo-bubble-label", label, node);
          if (!first) first = node;
          return node;
        };
        const linkTo = (href, away) => { const a = E("a", null, null, list); a.href = href; if (away) { a.target = "_blank"; a.rel = "noopener noreferrer"; } return a; };
        if (apple || android) bubble(linkTo("sms:?" + (apple ? "&" : "") + "body=" + words), apple ? "Messages" : "Text", ICON.message);
        bubble(linkTo("mailto:?subject=" + encodeURIComponent(data.title) + "&body=" + encodeURIComponent(data.text + "\n\n" + data.url)), "Email", ICON.mail);
        // LinkedIn documents no way to hand it words in a link. Its composer link usually takes them; they are copied as well, to paste.
        bubble(linkTo("https://www.linkedin.com/feed/?shareActive=true&text=" + words, true), "LinkedIn", ICON.linkedin).dataset.echoAction = "copywords";
        bubble(linkTo("https://x.com/intent/tweet?text=" + encodeURIComponent(data.text) + "&url=" + encodeURIComponent(data.url), true), "X", ICON.x);
        bubble(linkTo("https://wa.me/?text=" + words, true), "WhatsApp", ICON.whatsapp);
        bubble(button(null, null, "copy", list), "Copy link", ICON.link);
        if (win.navigator.share) bubble(button(null, null, "send", list), "More", ICON.more);
        const field = E("input", "echo-link", null, cardEl);
        field.type = "text"; field.readOnly = true; field.value = data.url; field.setAttribute("aria-label", catching ? "Link to this encounter" : "Link to the game");
        E("span", "echo-status", "", cardEl).setAttribute("aria-live", "polite");
        const row = actions();
        if (catching) button("echo-linkbtn", "Watch the replay", "replay", row);
        button("echo-linkbtn", "Back", "back", row);
      }
      fillStats();
      cardEl.hidden = false;
      if (first && had) first.focus({ preventScroll: true });
    }

    /* ----- sound: four short soft tones, off until asked for ----- */
    function note(freq, at, dur, gain, slide) {
      const o = audio.createOscillator(), g = audio.createGain();
      o.type = "sine"; o.frequency.setValueAtTime(freq, at);
      if (slide) o.frequency.exponentialRampToValueAtTime(slide, at + dur);
      g.gain.setValueAtTime(0.0001, at); g.gain.exponentialRampToValueAtTime(gain, at + 0.015); g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      o.connect(g); g.connect(audio.destination); o.start(at); o.stop(at + dur + 0.04);
    }
    function chime(kind) {
      if (!soundOn || state === "replay") return;
      try {
        if (!audio) audio = new (win.AudioContext || win.webkitAudioContext)();
        if (audio.state === "suspended") audio.resume();
        const t = audio.currentTime + 0.005;
        if (kind === "eat") { note(659.25, t, 0.12, 0.07); note(987.77, t + 0.07, 0.18, 0.055); }
        else if (kind === "turn") { note(392, t, 0.3, 0.032); note(587.33, t + 0.06, 0.32, 0.028); }
        else if (kind === "back") note(293.66, t, 0.32, 0.03);
        else if (kind === "lose") note(329.63, t, 0.55, 0.06, 164.81);
      } catch (error) { soundOn = false; }
    }

    /* ----- why does it pulse: the creature unfolds into the wave it follows ----- */
    function layout() {
      return tall ? { cx: 375, cy: 205, Rd: 120, x0: 46, x1: 704, ym: 640, amp: 190, font: 30 } : { cx: 168, cy: 330, Rd: 112, x0: 338, x1: 958, ym: 330, amp: 190, font: 23 };
    }
    function focusCreature() {
      const s = sim.state(), tickF = state === "rest" ? restTime * HZ : s.tick;
      let c = null;
      if (!s.alive) c = s.creatures.find(x => x.k === s.killer) || null;
      if (!c && lastEaten && state !== "rest") {
        return { R: lastEaten.R, e2: lastEaten.e2, u: sim.phaseAt(lastEaten, tickF), from: [X(lastEaten.x, lastEaten.y), Y(lastEaten.x, lastEaten.y), lastEaten.r] };
      }
      if (!c) c = s.creatures.find(x => x.kind === 1) || s.creatures.reduce((a, b) => b.R > a.R ? b : a);
      const x = c.loose ? c.x : sim.orbitX(c, tickF), y = c.loose ? c.y : sim.orbitY(c, tickF);
      return { R: sim.fullRadius(c), e2: c.e2, u: sim.phaseAt(c, tickF), from: [X(x, y), Y(x, y), sim.radiusAt(c, tickF)] };
    }
    function buildPlot() {
      gPlot.replaceChildren();
      const g = layout(), w = why;
      w.geo = g;
      w.top = S("line", { class: "echo-level", x1: g.x0, x2: g.x1, y1: g.ym - g.amp, y2: g.ym - g.amp }, gPlot);
      w.bottom = S("line", { class: "echo-level", x1: g.x0, x2: g.x1, y1: g.ym + g.amp, y2: g.ym + g.amp }, gPlot);
      w.axis = S("line", { class: "echo-axis", x1: g.x0, x2: g.x1, y1: g.ym, y2: g.ym }, gPlot);
      w.path = S("path", { class: "echo-wave" }, gPlot);
      const xn = g.x0 + 0.2 * (g.x1 - g.x0);
      w.now = S("line", { class: "echo-now", x1: xn, x2: xn, y1: g.ym - g.amp - 14, y2: g.ym + g.amp + 14 }, gPlot);
      w.bar = S("line", { class: "echo-bar", x1: xn, x2: xn, y1: g.ym, y2: g.ym }, gPlot);
      w.dot = S("circle", { class: "echo-dot", r: tall ? 9 : 7, cx: xn }, gPlot);
      w.rim = S("circle", { class: "echo-rim", cx: g.cx, cy: g.cy, r: g.Rd }, gPlot);
      w.body = S("circle", { class: "echo-c-ink" }, gPlot);
      const text = (x, y, anchor, words) => { const t = S("text", { class: "echo-t", x, y, "text-anchor": anchor, "font-size": g.font }, gPlot); t.textContent = words; return t; };
      w.labels = [text(g.x1, g.ym - g.amp - 12, "end", "+M* = " + wave.M.toFixed(5)), text(g.x1, g.ym + g.amp + g.font + 6, "end", "−M*"),
        text(g.cx, g.cy + g.Rd + g.font + 10, "middle", "Its area follows"), text(g.cx, g.cy + g.Rd + 2.25 * g.font + 10, "middle", "the size of the wave")];
    }
    function whyEnter() {
      if (state === "why") return;
      if (state === "wind") begin(now());
      if (state === "replay") endReplay();
      if (state === "play" || state === "lead") setState("paused");
      whyPrev = state; whyCard = cardKind || "paused";
      const first = !open;
      hideCard(); hideRule(); setOpen(true, false, true);
      const f = focusCreature();
      why = { R: f.R, e2: f.e2, u: f.u, from: f.from, playing: !reduce.matches, t0: now() + (first ? 120 : 0) };
      buildPlot();
      wavePlay.textContent = why.playing ? "Pause" : "Play";
      whyBar.hidden = false;
      setState("why"); kick(1600);
    }
    function whyExit() {
      if (state !== "why") return;
      gPlot.replaceChildren(); whyBar.hidden = true; why = null;
      if (whyPrev === "rest") { setState("rest"); setOpen(false); }
      else if (whyPrev === "over") { setState("over"); showCard("over"); }
      else if (whyPrev === "invite") { setState("invite"); showCard("invite"); }
      else { setState("paused"); showCard(whyCard === "won" ? "won" : "paused"); }
    }
    function drawWhy(dt, time) {
      const w = why, g = w.geo, span = 3 * wave.U, scale = (g.x1 - g.x0) / span, xn = g.x0 + 0.2 * (g.x1 - g.x0);
      if (w.playing) w.u += sim.rate * dt;
      const still = reduce.matches;
      const move = still ? 1 : smooth(clamp((time - w.t0) / 620, 0, 1)), show = still ? 1 : smooth(clamp((time - w.t0 - 420) / 820, 0, 1));
      const value = wave.P(w.u), rGoal = g.Rd * Math.sqrt(w.e2 + (1 - w.e2) * Math.abs(value) / wave.M);
      w.body.setAttribute("cx", fmt(w.from[0] + (g.cx - w.from[0]) * move)); w.body.setAttribute("cy", fmt(w.from[1] + (g.cy - w.from[1]) * move));
      w.body.setAttribute("r", fmt(w.from[2] + (rGoal - w.from[2]) * move));
      const lo = w.u - 0.2 * span * show, hi = w.u + 0.8 * span * show, points = [];
      for (let i = 0; i <= 260; i++) points.push(lo + (hi - lo) * i / 260);
      for (let m = Math.ceil(lo / (2 * wave.U)); m * 2 * wave.U <= hi; m++) points.push(m * 2 * wave.U);   // keep each corner sharp
      points.sort((a, b) => a - b);
      const line = fn => points.map((v, i) => (i ? "L" : "M") + fmt(xn + (v - w.u) * scale) + " " + fmt(g.ym - g.amp * fn(v) / wave.M)).join("");
      w.path.setAttribute("d", line(wave.P));
      const y = g.ym - g.amp * value / wave.M;
      w.dot.setAttribute("cy", fmt(y)); w.bar.setAttribute("y2", fmt(y));
      for (const node of [w.top, w.bottom, w.axis, w.now, w.bar, w.dot, w.rim, ...w.labels]) node.style.opacity = show.toFixed(3);
      if (w.playing) range.value = String(Math.round(1000 * (((w.u % (2 * wave.U)) + 2 * wave.U) % (2 * wave.U)) / (2 * wave.U)));
    }

    /* ----- the field grows in place when it is entered ----- */
    function measure() {
      const next = open && rootEl.clientWidth < 560;
      if (next !== tall) {
        tall = next; rootEl.classList.toggle("is-tall", tall);
        svg.setAttribute("viewBox", tall ? "0 0 " + H + " " + W : "0 0 " + W + " " + H);
        if (why) buildPlot();
      }
      kick(60);
    }
    function setOpen(on, instant, top) {
      let box = null;
      if (open !== on) {
        const a = stage.getBoundingClientRect(), wasTall = tall;
        open = on; rootEl.classList.toggle("is-open", on);
        if (on) { stage.setAttribute("tabindex", "0"); stage.setAttribute("role", "application"); }
        else { stage.removeAttribute("tabindex"); stage.removeAttribute("role"); }
        measure();
        box = stage.getBoundingClientRect();                         // where it will rest, read before it starts to move
        if (!instant && !reduce.matches && stage.animate && a.width && box.width && wasTall === tall) {
          // one scale for both axes, so round forms stay round; the resting band is a cut through the middle of the arena
          const s = a.width / box.width, cut = Math.max(0, (1 - a.height / (box.height * s)) * 50);
          stage.animate([{ transformOrigin: "0 0", transform: "translate(" + (a.left - box.left) + "px," + (a.top + a.height / 2 - box.top - box.height * s / 2) + "px) scale(" + s + ")", clipPath: "inset(" + cut + "% 0 " + cut + "% 0)" },
            { transformOrigin: "0 0", transform: "none", clipPath: "inset(0 0 0 0)" }], { duration: 420, easing: "cubic-bezier(.2,.7,.2,1)" });
        } else if (!instant && !reduce.matches && svg.animate) svg.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 260 });
      }
      if (on && !instant) {
        const b = box || stage.getBoundingClientRect(), tallView = win.innerHeight || doc.documentElement.clientHeight;
        if (b.top < 8 || b.bottom > tallView - 8) win.scrollBy({ top: b.top - (top ? 12 : Math.max(12, (tallView - b.height) / 2)), behavior: reduce.matches ? "auto" : "smooth" });
      }
    }

    /* ----- input ----- */
    function toField(ev) {
      const b = svg.getBoundingClientRect(), u = (ev.clientX - b.left) / b.width, v = (ev.clientY - b.top) / b.height;
      return tall ? { x: v * W, y: u * H } : { x: u * W, y: v * H };
    }
    function steer(ev) {
      if (state !== "play") return;
      const p = toField(ev);
      keyDriven = false; mouse = ev.pointerType === "mouse";
      if (mouse) target = { x: clamp(p.x, 0, W), y: clamp(p.y, 0, H) };
      else if (grab) target = { x: clamp(grab.bx + (p.x - grab.x) * 1.35, 0, W), y: clamp(grab.by + (p.y - grab.y) * 1.35, 0, H) };
    }
    stage.addEventListener("pointermove", ev => {
      away = 0;
      if (state === "rest" && ev.pointerType === "mouse") hover = toField(ev);
      steer(ev);
    });
    stage.addEventListener("pointerenter", () => { away = 0; });
    // A mouse that slips past the edge keeps steering; the game pauses only if it stays away.
    doc.addEventListener("pointermove", ev => { if (away && ev.pointerType === "mouse") steer(ev); });
    stage.addEventListener("pointerdown", ev => {
      if (state !== "play" || ev.pointerType === "mouse" || ev.target.closest("button,input,label,a")) return;
      const p = toField(ev), s = sim.state();
      grab = { x: p.x, y: p.y, bx: s.px, by: s.py }; keyDriven = false; mouse = false;
      try { stage.setPointerCapture(ev.pointerId); } catch (error) { /* capture is a convenience */ }
    });
    const release = () => { grab = null; };
    stage.addEventListener("pointerup", release);
    stage.addEventListener("pointercancel", release);
    stage.addEventListener("pointerleave", ev => {
      hover = null;
      if (ev.pointerType === "mouse" && state === "play" && !keyDriven && !manual) away = now() + 1500;
    });
    stage.addEventListener("click", ev => {
      if (ev.target.closest("button,a,input,label,summary,.echo-card")) return;   // a card is read and used; only the field itself resumes or restarts
      if (state === "rest") enter(); else if (state === "paused" && cardKind === "paused") resume(); else if (state === "invite") playChallenge();
      else if (state === "over" && over && over.shown && cardKind === "over") again();   // one tap anywhere to go again
    });
    stage.addEventListener("keydown", ev => {
      if (ev.altKey || ev.ctrlKey || ev.metaKey) return;
      const key = ev.key, onControl = ev.target !== stage;
      if (state === "play") {
        if (MOVE[key] && !onControl) { keys.add(key); keyDriven = true; ev.preventDefault(); }
        else if ((key === " " || key === "p" || key === "P" || key === "Escape") && !onControl) { pause(); ev.preventDefault(); }
      } else if (key === "Escape") {
        if (state === "why") { if (details) details.open = false; }
        else if (cardKind === "share") showCard(backKind);          // Escape closes the share choices first, then the game
        else if (state !== "rest") leave();
      }
      else if (!onControl && (key === " " || key === "Enter")) {
        if (state === "paused" && cardKind === "paused") { resume(); ev.preventDefault(); }
        else if (state === "over" && over && over.shown) { again(); ev.preventDefault(); }
        else if (state === "invite") { playChallenge(); ev.preventDefault(); }
      }
    });
    stage.addEventListener("keyup", ev => { for (const key of [ev.key, ev.key.toLowerCase(), ev.key.toUpperCase()]) keys.delete(key); });
    stage.addEventListener("blur", () => keys.clear());

    const ACTIONS = {
      enter, pause, resume, again, leave, play: playChallenge, replay: startReplay,
      why() { if (details) details.open = true; },
      close() { if (details) details.open = false; },
      back() { showCard(backKind); },
      share() {
        if (!lastCatch) return;
        if (state === "play") setState("paused");
        if (state !== "paused" && state !== "over") return;
        backKind = cardKind && cardKind !== "share" ? cardKind : state === "over" ? "over" : "paused";
        shareKind = "catch"; showCard("share");
      },
      // On a phone or tablet a finished score goes to the device's own share sheet. Everywhere else, and if that sheet
      // fails, the card offers the same choices itself.
      savescore() {
        if (!held) return;
        win.location.assign(new URL(recordUrl, win.location.href).origin + "/company/score.html#claim=" + held.claim + "&v=" + held.value);
      },
      sharescore() {
        if (state !== "over" || challenge) return;
        backKind = "over"; shareKind = "score";
        const choices = () => { if (state === "over" && shareKind === "score") showCard("share"); };
        if (win.navigator.share && coarse.matches) win.navigator.share(shareData()).catch(error => { if (!error || error.name !== "AbortError") choices(); });
        else choices();
      },
      copywords() {
        const status = cardEl.querySelector(".echo-status"), data = shareData();
        if (!win.navigator.clipboard || !win.isSecureContext) return;
        win.navigator.clipboard.writeText(data.text + " " + data.url)
          .then(() => { if (status && cardKind === "share") status.textContent = "Your message is copied too. Paste it if the post opens empty."; }, () => {});
      },
      copy() {
        const field = cardEl.querySelector(".echo-link"), status = cardEl.querySelector(".echo-status");
        if (!field) return;
        const done = ok => {
          if (status) status.textContent = ok ? "Copied." : "Select the link and copy it.";
          const b = ok ? cardEl.querySelector('.echo-bubble[data-echo-action="copy"]') : null;
          if (b) { b.classList.add("is-done"); icon(b.querySelector("svg"), ICON.done); b.querySelector(".echo-bubble-label").textContent = "Copied"; }
        };
        const byHand = () => { field.focus(); field.select(); let ok = false; try { ok = doc.execCommand("copy"); } catch (error) { ok = false; } done(ok); };
        if (win.navigator.clipboard && win.isSecureContext) win.navigator.clipboard.writeText(field.value).then(() => done(true), byHand); else byHand();
      },
      send() { if (win.navigator.share && (shareKind === "score" || lastCatch)) win.navigator.share(shareData()).catch(() => {}); },
      sound() {
        soundOn = !soundOn;
        soundBtn.setAttribute("aria-pressed", String(soundOn)); soundBtn.setAttribute("aria-label", soundOn ? "Turn sound off" : "Turn sound on");
        soundBtn.title = soundOn ? "Turn sound off" : "Turn sound on";
        icon(soundBtn.firstChild, soundOn ? ICON.sound : ICON.quiet);
        if (soundOn) chime("turn");
      },
      wave() {
        if (!why) return;
        why.playing = !why.playing; wavePlay.textContent = why.playing ? "Pause" : "Play"; kick(60);
      }
    };
    rootEl.addEventListener("click", ev => {
      const b = ev.target.closest("[data-echo-action]");
      if (b && rootEl.contains(b) && ACTIONS[b.dataset.echoAction]) { ev.stopPropagation(); ACTIONS[b.dataset.echoAction](); }
    });
    range.addEventListener("input", () => {
      if (!why) return;
      why.playing = false; wavePlay.textContent = "Play"; why.u = Number(range.value) / 1000 * 2 * wave.U; kick(60);
    });
    if (details) details.addEventListener("toggle", () => { if (details.open) whyEnter(); else whyExit(); });
    doc.addEventListener("visibilitychange", () => { if (doc.hidden) { if (state === "play") pause(); } else kick(60); });
    win.addEventListener("blur", () => { keys.clear(); if (state === "play" && !manual) pause(); });
    win.addEventListener("resize", measure);
    if (win.ResizeObserver) new win.ResizeObserver(measure).observe(rootEl);
    if (win.IntersectionObserver) {
      new win.IntersectionObserver(list => {
        inView = list[list.length - 1].intersectionRatio > 0.12;
        if (!inView && state === "play" && !manual) pause();
        kick(60);
      }, { threshold: [0, 0.12, 0.5] }).observe(stage);
    }
    if (reduce.addEventListener) reduce.addEventListener("change", () => kick(60));

    rootEl.setAttribute("data-echo-ready", VERSION);
    setState("rest");
    update(0, now());
    const shared = new URLSearchParams(win.location.search).get("echo");
    if (shared) {
      const enc = decode(shared);
      if (enc && verify(wave, enc) >= enc.hand) { challengeText = shared; startChallenge(enc, false); }
    }
    if (details && details.open) whyEnter();
    else if (details && win.location.hash === "#" + details.id) details.open = true;

    return {
      root: rootEl, wave, version: VERSION,
      inspect() {
        const s = view.state();
        return { state, tick: s.tick, score: s.area, caught: s.n, alive: s.alive, open, tall, card: cardKind, manual,
          player: { x: s.px, y: s.py, r: view.playerRadius(s.n) },
          creatures: s.creatures.map(c => ({ k: c.k, hunter: c.kind === 1, x: c.x, y: c.y, r: c.r, full: c.R, phase: view.phaseAt(c, s.tick), edible: c.ed })),
          wave: { h: wave.h, d: wave.d, U: wave.U, M: wave.M, cycleSeconds: CYCLE }, share: lastCatch ? lastCatch.text : null,
          best, why: why ? { u: why.u, playing: why.playing } : null };
      },
      act(name) { if (ACTIONS[name]) ACTIONS[name](); },
      // Test mode only (data-echo-test on the figure, or ?echo-test in the address): advance exact steps with a fixed input.
      drive(ticks, input) {
        if (!manual) throw new Error("ECHO test mode is off");
        if (state === "wind") begin(now());
        testInput = input === undefined ? undefined : input;
        for (let i = 0; i < ticks && running(); i++) advance(now());
        testInput = undefined;
        update(0, now());
        return this.inspect();
      }
    };
  }

  const api = { version: VERSION, constants: { W, H, HZ, CYCLE, P_BASE, GRACE, ENTER, TRACE_STEP, OPENING, RULE, BRIEF }, makeWave, createSim, encode, decode, verify, cutEncounter, tracePoint, instances: [],
    boot(doc) {
      for (const node of doc.querySelectorAll("[data-echo]")) {
        if (node.hasAttribute("data-echo-ready")) continue;
        try { const made = mount(node, doc); if (made) api.instances.push(made); } catch (error) { if (typeof console !== "undefined") console.error("ECHO did not start", error); }
      }
    } };
  return api;
});
