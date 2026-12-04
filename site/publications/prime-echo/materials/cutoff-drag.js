/* Lets a reader take hold of the bar on the "Listen to the count" chart and move it.
   It adds no mathematics of its own: it sets the chart's own slider and lets the page's own script redraw, so every
   number shown is still the page's number. Pairs with lab-drag.css. Same-origin, no dependencies, no inline style. */
(() => {
  "use strict";
  const svg = document.getElementById("ef-graph"), slider = document.getElementById("ef-slider");
  const paths = document.getElementById("ef-paths"), tabs = document.getElementById("ef-tabs");
  const wrap = document.getElementById("ef-slider-wrap");
  if (!svg || !slider || !paths) return;
  const NS = "http://www.w3.org/2000/svg";
  const make = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
  const still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const layer = make("g", { id: "lab-layer", "aria-hidden": "true" });
  const veil = make("rect", { class: "lab-veil" });
  const grip = make("circle", { class: "lab-grip", r: 7 });
  const hint = make("text", { class: "lab-hint" });
  hint.textContent = "drag";
  layer.append(veil, grip, hint);
  svg.append(layer);

  let badKey = "";
  let scale = null, key = "", last = null, lastMode = "", dragging = false, probing = false, used = false;
  const marker = () => paths.querySelector(".ef-marker");
  const active = () => !!marker() && !(wrap && wrap.hidden);
  const mode = () => { const b = tabs && tabs.querySelector('[aria-pressed="true"]'); return b ? (b.dataset.mode || b.textContent.trim()) : ""; };
  const fire = () => slider.dispatchEvent(new Event("input", { bubbles: true }));
  const markerX = () => { const m = marker(); return m ? Number(m.getAttribute("x1")) : NaN; };

  /* Where the two ends of the slider fall on the chart, read from the page's own drawing, once for each view. */
  function calibrate() {
    const d = svg.dataset, pMin = Number(d.cutoffMin), pMax = Number(d.cutoffMax), pL = Number(d.plotLeft), pR = Number(d.plotRight);
    const pLog = d.cutoffScale === "log";
    if (d.cutoffScale && pMax > pMin && pR > pL && (!pLog || pMin > 0)) {
      /* the page states its own axis: use it, read fresh on every move because a view can change its range */
      const snaps = [];
      for (const t of svg.querySelectorAll("text[data-cutoff]")) {
        const x = Number(t.getAttribute("x")), v = Number(t.dataset.cutoff);
        if (isFinite(x) && isFinite(v)) snaps.push({ x, v });
      }
      return { L: pL, R: pR, lo: pMin, hi: pMax, snaps,
        inv: x => { const part = (x - pL) / (pR - pL); return pLog ? pMin * Math.pow(pMax / pMin, part) : pMin + part * (pMax - pMin); } };
    }
    const k = mode() + "|" + slider.min + "|" + slider.max;
    if (scale && k === key) return scale;
    if (k === badKey) return null;
    const keep = slider.value, lo = Number(slider.min), hi = Number(slider.max);
    const h = Math.round(hi / 2), q = Math.round(hi / 4), c = Math.round(hi * .6);
    const probe = v => { slider.value = String(v); fire(); return markerX(); };
    probing = true;
    const L = probe(lo), R = probe(hi), A = probe(h), B = probe(q), C = probe(c);
    slider.value = keep; fire();
    probing = false;
    /* The axis is straight on one view and logarithmic on another, and a view may start above the slider's own
       minimum. Fit each shape through two probes and keep the one that also predicts the other two, or stand aside. */
    const near = (a, b) => Math.abs(a - b) <= 1;
    let fit = null;
    const bs = (R - A) / (hi - h), as = R - bs * hi;
    if (bs > 0 && near(as + bs * q, B) && near(as + bs * c, C)) fit = { a: as, b: bs, log: false };
    const bl = (R - A) / Math.log(hi / h), al = R - bl * Math.log(hi);
    if (!fit && bl > 0 && near(al + bl * Math.log(q), B) && near(al + bl * Math.log(c), C)) fit = { a: al, b: bl, log: true };
    if (!fit || !(R > L)) { badKey = k; return null; }
    const inv = x => fit.log ? Math.exp((x - fit.a) / fit.b) : (x - fit.a) / fit.b;
    const floor = Math.max(lo, Math.round(inv(L)));   /* the smallest value this view's axis shows */
    const snaps = [];   /* the values the chart itself labels on its axis: the bar settles on them exactly */
    for (const t of svg.querySelectorAll("text.ef-tick")) {
      const label = t.textContent.trim(), x = Number(t.getAttribute("x"));
      if (/^[\d,]+$/.test(label) && x >= L - .5 && x <= R + .5) snaps.push({ x, v: Number(label.replace(/,/g, "")) });
    }
    key = k; scale = { L, R, lo: floor, hi, snaps, inv };
    return scale;
  }

  function ring(x, y) {
    if (still) return;
    const r = make("circle", { class: "lab-ring", cx: x, cy: y, r: 6 });
    layer.append(r);
    r.addEventListener("animationend", () => r.remove());
  }

  function place() {
    const m = marker(), on = active();
    layer.classList.toggle("is-off", !on);
    if (!m || !on) return;
    const now = mode();
    if (now !== lastMode) { last = null; lastMode = now; }
    const x = Number(m.getAttribute("x1")), top = Number(m.getAttribute("y1")), bottom = Number(m.getAttribute("y2"));
    const right = Number(svg.dataset.plotRight) || (scale ? scale.R : 701);
    grip.setAttribute("cx", x); grip.setAttribute("cy", top);
    const flip = x > right - 64;
    hint.setAttribute("x", flip ? x - 13 : x + 13); hint.setAttribute("y", top + 4);
    hint.setAttribute("text-anchor", flip ? "end" : "start");
    veil.setAttribute("x", x); veil.setAttribute("y", top - 3);
    veil.setAttribute("width", Math.max(0, right - x + 8)); veil.setAttribute("height", bottom - top + 3);
    layer.classList.toggle("has-veil", now === "silence");   /* beyond the cutoff nothing has been counted yet */
    const guide = svg.querySelector("#ef-guides .ef-marker");   /* the value the page itself marks, the first prime */
    let say = "";
    if (guide) {
      const gx = Number(guide.getAttribute("x1"));
      if (used && last !== null && last !== x && (last - gx) * (x - gx) <= 0) ring(gx, bottom);
      if (now === "silence" && used) {   /* the page's own statement: the sum is exactly zero until this prime enters */
        const tick = Array.from(svg.querySelectorAll("text.ef-tick")).find(t => Math.abs(Number(t.getAttribute("x")) - gx) < .01);
        const name = tick ? tick.textContent.trim() : "the prime";
        say = Math.abs(x - gx) < .01 ? name + " arrives" : x < gx ? "silence" : name + " heard";
      }
    }
    if (used) hint.textContent = say;
    last = x;
  }

  function valueAt(ev) {
    const s = calibrate();
    if (!s) return null;
    const p = svg.createSVGPoint();
    p.x = ev.clientX; p.y = ev.clientY;
    const x = Math.min(s.R, Math.max(s.L, p.matrixTransform(svg.getScreenCTM().inverse()).x));
    for (const t of s.snaps) if (Math.abs(t.x - x) < 6) return t.v;
    const step = Number(slider.step) || 1;
    return Math.min(s.hi, Math.max(s.lo, Math.round(s.inv(x) / step) * step));
  }
  function move(ev) {
    const v = valueAt(ev);
    if (v === null || String(v) === slider.value) return;
    slider.value = String(v);
    fire();
  }

  svg.addEventListener("pointerdown", ev => {
    if (!active() || ev.button > 0) return;
    dragging = true; used = true;
    layer.classList.add("is-used"); svg.classList.add("lab-dragging");
    try { svg.setPointerCapture(ev.pointerId); } catch (error) { /* capture is a convenience */ }
    move(ev);
    ev.preventDefault();
  });
  svg.addEventListener("pointermove", ev => { if (dragging) move(ev); });
  const release = () => { dragging = false; svg.classList.remove("lab-dragging"); };
  svg.addEventListener("pointerup", release);
  svg.addEventListener("pointercancel", release);

  /* the page redraws the chart for many reasons (slider, tabs, anchors); follow every redraw */
  new MutationObserver(() => { if (!probing) place(); }).observe(paths, { childList: true });
  svg.classList.add("lab-ready");
  place();
})();
