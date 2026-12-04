/*
 * ECHO whole-run record, format 1 (2026-12-03). One file for both sides: the page records with it, the
 * record service scores with it. No dependencies; works in a browser (global EchoRun) and in Node (require).
 *
 * A browser never reports a score. It sends the inputs of one run from the first step, and whoever holds this file
 * and the game file computes the score again from those inputs. Two rules make that exact:
 *   1. Quantize first, simulate second. The live game feeds its simulation only the value the recorder returns,
 *      so what was played is what is stored.
 *   2. A run can only steer. The format has pointer targets and key directions; it has no way to place the ball,
 *      so the game's own speed limit applies to every replayed step.
 *
 * Bytes: 'E' 'R' format, length of the game version, the version, steps as 3 bytes, then one entry per change:
 *   0x00..0x7F  the same input for (value + 1) more steps
 *   0x80        pointer target, absolute: x and y in half pixels, 2 bytes each
 *   0x81        pointer target, relative to the last pointer: dx and dy in half pixels, each stored plus 128
 *   0x82        keys: one byte, (dx + 1) * 3 + (dy + 1) with dx and dy in -1, 0, 1
 *   0x83        no input
 * The text form is base64url without padding, and only the one canonical spelling of each run is accepted.
 */
(function (root, factory) {
  "use strict";
  const made = factory();
  if (typeof module === "object" && module && module.exports) module.exports = made;
  else root.EchoRun = made;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const FORMAT = 1;
  const LIMITS = { MAX_TICKS: 60 * 60 * 20, MAX_TEXT: 262144 };
  const NONE = 0, POINTER = 1, KEYS = 2;
  const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  const VALUE = new Int8Array(128).fill(-1);
  for (let i = 0; i < 64; i++) VALUE[ALPHABET.charCodeAt(i)] = i;
  const clampInt = (v, a, b) => v < a ? a : v > b ? b : v;

  function toText(b) {
    const out = [];
    for (let i = 0; i < b.length; i += 3) {
      const n = b[i] << 16 | (i + 1 < b.length ? b[i + 1] : 0) << 8 | (i + 2 < b.length ? b[i + 2] : 0);
      out.push(ALPHABET[n >>> 18], ALPHABET[n >>> 12 & 63]);
      if (i + 1 < b.length) out.push(ALPHABET[n >>> 6 & 63]);
      if (i + 2 < b.length) out.push(ALPHABET[n & 63]);
    }
    return out.join("");
  }
  function fromText(text) {
    if (typeof text !== "string" || text.length % 4 === 1) return null;
    const full = Math.floor(text.length / 4), rest = text.length % 4;
    const out = new Uint8Array(full * 3 + (rest ? rest - 1 : 0));
    let o = 0;
    const at = i => { const c = text.charCodeAt(i); return c < 128 ? VALUE[c] : -1; };
    for (let i = 0; i < full * 4; i += 4) {
      const a = at(i), b = at(i + 1), c = at(i + 2), d = at(i + 3);
      if ((a | b | c | d) < 0) return null;
      out[o++] = a << 2 | b >>> 4; out[o++] = (b & 15) << 4 | c >>> 2; out[o++] = (c & 3) << 6 | d;
    }
    if (rest) {
      const a = at(full * 4), b = at(full * 4 + 1), c = rest === 3 ? at(full * 4 + 2) : 0;
      if ((a | b | c) < 0) return null;
      if (rest === 2 ? (b & 15) : (c & 3)) return null;            // spare bits must be zero: one spelling per run
      out[o++] = a << 2 | b >>> 4;
      if (rest === 3) out[o++] = (b & 15) << 4 | c >>> 2;
    }
    return out;
  }

  // Records a run as it is played. step(input) returns the input to hand to sim.step: nothing else may be used.
  function createRecorder(api) {
    const W = api.constants.W, H = api.constants.H, ops = [];
    let ticks = 0, rep = 0, last = null, lastQ = null, overflow = false;
    const flush = () => { if (rep) { ops.push(rep - 1); rep = 0; } };
    function step(input) {
      let key, quant;
      if (!input) { key = "n"; quant = null; }
      else if (input.mode === 1) {
        const dx = Math.sign(input.x) || 0, dy = Math.sign(input.y) || 0;
        key = "k" + dx + "," + dy; quant = { mode: 1, x: dx, y: dy };
      } else {
        const qx = clampInt(Math.round(input.x * 2), 0, 2 * W), qy = clampInt(Math.round(input.y * 2), 0, 2 * H);
        key = "p" + qx + "," + qy; quant = { x: qx / 2, y: qy / 2, qx, qy };
      }
      if (ticks >= LIMITS.MAX_TICKS) { overflow = true; return quant; }   // too long to record: finish() gives null
      ticks++;
      if (key === last) { if (++rep === 128) flush(); return quant; }
      flush(); last = key;
      if (!quant) ops.push(0x83);
      else if (quant.mode === 1) ops.push(0x82, (quant.x + 1) * 3 + (quant.y + 1));
      else {
        const dx = lastQ ? quant.qx - lastQ[0] : 999, dy = lastQ ? quant.qy - lastQ[1] : 999;
        if (Math.abs(dx) <= 127 && Math.abs(dy) <= 127) ops.push(0x81, dx + 128, dy + 128);
        else ops.push(0x80, quant.qx >>> 8, quant.qx & 255, quant.qy >>> 8, quant.qy & 255);
        lastQ = [quant.qx, quant.qy];
      }
      return quant;
    }
    function finish() {
      if (overflow || !ticks) return null;
      flush();
      const version = String(api.version), head = [0x45, 0x52, FORMAT, version.length];
      for (let i = 0; i < version.length; i++) head.push(version.charCodeAt(i) & 127);
      head.push(ticks >>> 16 & 255, ticks >>> 8 & 255, ticks & 255);
      return toText(head.concat(ops));
    }
    return { step, finish, get ticks() { return ticks; } };
  }

  // Reads a run. Every malformed text gets { ok: false, reason }; nothing is guessed or repaired.
  function decodeRun(api, text) {
    const bad = reason => ({ ok: false, reason });
    if (typeof text !== "string" || text.length > LIMITS.MAX_TEXT) return bad("size");
    const b = fromText(text);
    if (!b || b.length < 8 || b[0] !== 0x45 || b[1] !== 0x52) return bad("not a run");
    if (b[2] !== FORMAT) return bad("format");
    const version = String(api.version), vlen = b[3];
    if (vlen !== version.length || b.length < 7 + vlen) return bad("game version");
    for (let j = 0; j < vlen; j++) if (b[4 + j] !== (version.charCodeAt(j) & 127)) return bad("game version");
    let i = 4 + vlen;
    const ticks = b[i] << 16 | b[i + 1] << 8 | b[i + 2]; i += 3;
    if (ticks < 1 || ticks > LIMITS.MAX_TICKS) return bad("length");
    const W = api.constants.W, H = api.constants.H;
    const mode = new Uint8Array(ticks), x = new Int16Array(ticks), y = new Int16Array(ticks);
    let t = 0, have = false, m = NONE, vx = 0, vy = 0, px = -1, py = -1;
    while (i < b.length) {
      const op = b[i++];
      let count = 1;
      if (op < 0x80) { if (!have) return bad("repeat before input"); count = op + 1; }
      else if (op === 0x80) {
        if (i + 4 > b.length) return bad("short");
        px = b[i] << 8 | b[i + 1]; py = b[i + 2] << 8 | b[i + 3]; i += 4;
        if (px > 2 * W || py > 2 * H) return bad("outside the board");
        m = POINTER; vx = px; vy = py;
      } else if (op === 0x81) {
        if (i + 2 > b.length || px < 0) return bad("relative before absolute");
        px += b[i] - 128; py += b[i + 1] - 128; i += 2;
        if (px < 0 || py < 0 || px > 2 * W || py > 2 * H) return bad("outside the board");
        m = POINTER; vx = px; vy = py;
      } else if (op === 0x82) {
        if (i + 1 > b.length || b[i] > 8) return bad("keys");
        m = KEYS; vx = Math.floor(b[i] / 3) - 1; vy = b[i] % 3 - 1; i += 1;
      } else if (op === 0x83) m = NONE;
      else return bad("unknown entry");
      have = true;
      if (t + count > ticks) return bad("more steps than declared");
      for (let j = 0; j < count; j++, t++) { mode[t] = m; x[t] = vx; y[t] = vy; }
    }
    if (t !== ticks) return bad("fewer steps than declared");
    return { ok: true, ticks, mode, x, y };
  }

  // The measure of one catch: the area eaten, in units of the ball's starting area.
  const areaOf = (api, event) => event.r * event.r / (api.constants.P_BASE * api.constants.P_BASE);

  // Plays the run again on a fresh simulation and measures it. The value is the area eaten times 1000, rounded:
  // an integer, so two records compare exactly.
  function scoreRun(api, wave, text) {
    const run = decodeRun(api, text);
    if (!run.ok) return run;
    const sim = api.createSim(wave);
    sim.reset();
    let eaten = 0, area = 0, lost = false, t = 0;
    while (t < run.ticks && !lost) {
      const m = run.mode[t];
      const input = m === NONE ? null : m === POINTER ? { x: run.x[t] / 2, y: run.y[t] / 2 } : { mode: 1, x: run.x[t], y: run.y[t] };
      t++;
      const events = sim.step(input);
      for (let j = 0; j < events.length; j++) {
        if (events[j].type === "eat") { eaten++; area += areaOf(api, events[j]); }
        else if (events[j].type === "lose") lost = true;
      }
    }
    if (t !== run.ticks) return { ok: false, reason: "steps after the run ended" };
    if (!Number.isFinite(area)) return { ok: false, reason: "measure" };
    return { ok: true, ticks: run.ticks, eaten, value: Math.round(area * 1000), lost };
  }

  return { FORMAT, LIMITS, createRecorder, decodeRun, scoreRun, areaOf, toText, fromText };
});
