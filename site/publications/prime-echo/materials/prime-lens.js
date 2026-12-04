/* A picture for the one-prime test. At full scale the two guarantees are the same point; under a lens one stops just
   short of the target and the other is past it. Every number is read from the page's own text, and the switch is the
   page's own checkbox: this adds no mathematics. Same-origin, no dependencies, no inline style. */
(() => {
  "use strict";
  const box = document.querySelector("#claim-prime-breaks-limit .ef-witness");
  const choice = document.getElementById("ef-one-choice"), base = document.getElementById("ef-one-baseline");
  const readout = box && box.querySelector(".ef-witness-readout");
  if (!box || !choice || !base || !readout) return;
  const num = s => Number(String(s).replace(/[^\d.]/g, ""));
  const strong = base.querySelectorAll("strong"), head = box.querySelector("p");
  const headStrong = head ? head.querySelectorAll("strong") : [];
  if (strong.length < 2 || !headStrong.length) return;
  const lowText = strong[0].textContent.trim(), highText = strong[1].textContent.trim();
  const targetText = headStrong[headStrong.length - 1].textContent.trim();
  const a = num(lowText), b = num(highText), t = num(targetText);
  if (!(a < t && t < b)) return;   /* the picture tells one story only: short without the prime, across with it */
  const label = choice.closest("label"), named = label ? /([\d,]+)\s*$/.exec(label.textContent.trim()) : null;
  const prime = named ? named[1] : "";

  const NS = "http://www.w3.org/2000/svg";
  const make = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text !== undefined) e.textContent = text; return e; };
  const still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const L = 40, R = 680, TOP = 46, BT = 112, BB = 196, MID = 160;
  const d = b - a, lo = a - .9 * d, hi = b + .9 * d;
  const fx = v => L + v / 10 * (R - L), zx = v => L + (v - lo) / (hi - lo) * (R - L);
  const f = v => v.toFixed(1);
  const times = Math.round(10 / (hi - lo) / 1000) * 1000;

  const wrap = document.createElement("div");
  wrap.className = "ins-lens";
  const svg = make("svg", { viewBox: "0 0 720 262", role: "img" });
  svg.setAttribute("aria-label", "Without the prime the guarantee is " + lowText + ", just short of " + targetText + ". With the prime it is above " + highText + ", past " + targetText + ".");

  /* the whole scale: the two answers cannot be told apart */
  const scale = make("g", { class: "lens-scale" });
  scale.append(make("line", { x1: L, y1: TOP, x2: R, y2: TOP }));
  for (let v = 0; v <= 10; v++) scale.append(make("line", { x1: f(fx(v)), y1: TOP - 4, x2: f(fx(v)), y2: TOP + 4 }));
  for (const v of [0, 5, 10]) scale.append(make("text", { x: f(fx(v)), y: TOP + 22, "text-anchor": "middle" }, String(v)));
  scale.append(make("text", { x: L, y: 16, class: "lens-note" }, "The whole scale"));
  scale.append(make("text", { x: f(fx(t)), y: TOP - 14, "text-anchor": "middle", class: "lens-strong" }, "target " + targetText));
  const far = make("circle", { class: "lens-dot", cx: f(fx(a)), cy: TOP, r: 5 });
  scale.append(far);

  /* the lens */
  const fan = make("path", { class: "lens-fan", d: "M" + f(fx(t) - 5) + " " + (TOP + 8) + "L" + L + " " + BT + "H" + R + "L" + f(fx(t) + 5) + " " + (TOP + 8) + "Z" });
  const band = make("rect", { class: "lens-band", x: L, y: BT, width: R - L, height: BB - BT, rx: 6 });
  const yes = make("rect", { class: "lens-yes", x: f(zx(t)), y: BT, width: f(R - zx(t)), height: BB - BT });
  const target = make("line", { class: "lens-target", x1: f(zx(t)), y1: BT - 6, x2: f(zx(t)), y2: BB + 6 });
  const zoom = make("g", { class: "lens-zoom" });
  zoom.append(make("text", { x: R, y: BT - 10, "text-anchor": "end", class: "lens-note" }, "magnified about " + times.toLocaleString("en-US") + " times"));
  zoom.append(make("text", { x: f(zx(t) - 10), y: BT + 20, "text-anchor": "end", class: "lens-note" }, "below " + targetText));
  zoom.append(make("text", { x: f(zx(t) + 10), y: BT + 20, class: "lens-note lens-good" }, "above " + targetText));
  const ring = make("circle", { class: "lens-ring", cx: f(zx(a)), cy: MID, r: 8 });
  const push = make("line", { class: "lens-push", x1: f(zx(a) + 9), y1: MID, x2: f(zx(a) + 9), y2: MID });
  const dot = make("circle", { class: "lens-dot", cx: f(zx(a)), cy: MID, r: 8 });
  const lowLabel = make("text", { x: f(zx(a)), y: BB + 24, "text-anchor": "end", class: "lens-num" }, "the sign alone: " + lowText);
  const highLabel = make("text", { x: f(zx(b)), y: BB + 24, "text-anchor": "middle", class: "lens-num lens-on-only" }, "with " + (prime || "the prime") + ": above " + highText);
  const say = make("text", { x: L, y: 252, class: "lens-say" });
  zoom.append(ring, push, dot, lowLabel, highLabel);
  svg.append(scale, fan, band, yes, target, zoom, say);
  wrap.append(svg);
  readout.after(wrap);

  let pos = zx(a), raf = 0;
  function draw(x) {
    pos = x;
    dot.setAttribute("cx", f(x));
    push.setAttribute("x2", f(Math.max(zx(a) + 9, x - 9)));
  }
  function set(on, jump) {
    const goal = on ? zx(b) : zx(a), from = pos, t0 = performance.now();
    wrap.classList.toggle("is-on", on);
    far.setAttribute("cx", f(fx(on ? b : a)));
    say.textContent = on
      ? "The guarantee passes " + targetText + " by " + (b - t).toPrecision(2) + ". One verified prime carried it across."
      : "The guarantee stops " + (t - a).toPrecision(2) + " short of " + targetText + ".";
    cancelAnimationFrame(raf);
    if (jump || still) return draw(goal);
    const step = now => {
      const k = Math.min(1, (now - t0) / 700), e = 1 - Math.pow(1 - k, 3);
      draw(from + (goal - from) * e);
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
  }
  choice.addEventListener("change", () => set(choice.checked, false));
  const level = document.getElementById("ef-one-level");   /* the page can also flip the switch itself, from a link */
  if (level) new MutationObserver(() => { if (wrap.classList.contains("is-on") !== choice.checked) set(choice.checked, false); }).observe(level, { childList: true, characterData: true, subtree: true });
  set(choice.checked, true);
})();
