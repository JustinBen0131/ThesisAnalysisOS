/* The showcase from Understanding Riemann: a smooth line plus one wave per zero becomes the staircase of the primes.
   The formula is the explicit formula the Understanding Riemann page itself draws (assets/riemann-reader.js), and the
   zero heights come from that script through zeros.js. Same-origin, no dependencies, no inline style. */
(() => {
  "use strict";
  const svg = document.getElementById("ins-stair"), range = document.getElementById("ins-n");
  const out = document.getElementById("ins-n-out"), play = document.getElementById("ins-play");
  const zeros = window.WSH_ZEROS;
  if (!svg || !range || !Array.isArray(zeros) || !zeros.length) return;
  const NS = "http://www.w3.org/2000/svg";
  const make = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text !== undefined) e.textContent = text; return e; };
  const still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const X0 = 2, X1 = 100, L = 54, R = 704, T = 18, B = 346, YMAX = 100, M = 720;
  const sx = x => L + (x - X0) / (X1 - X0) * (R - L), sy = v => B - v / YMAX * (B - T);
  const f = v => v.toFixed(1);
  range.max = String(zeros.length);

  /* counted directly: psi(x), the sum of log p over prime powers p^k up to x */
  const smallest = n => { for (let d = 2; d * d <= n; d++) if (n % d === 0) return d; return n; };
  const jumps = [];
  let psi = 0;
  for (let n = 2; n <= X1; n++) {
    const p = smallest(n);
    let m = n;
    while (m % p === 0) m /= p;
    if (m === 1) { psi += Math.log(p); jumps.push([n, psi, p === n]); }
  }
  let stair = "M" + f(sx(X0)) + " " + f(sy(0));
  for (const [n, v] of jumps) stair += "H" + f(sx(n)) + "V" + f(sy(v));
  stair += "H" + f(sx(X1));

  /* built from waves: x - log(2 pi) - (1/2) log(1 - 1/x^2) - sum over zeros of 2 Re(x^rho / rho), rho = 1/2 + i gamma */
  const xs = [], sums = [new Float64Array(M + 1)];
  for (let i = 0; i <= M; i++) {
    const x = X0 + (X1 - X0) * i / M;
    xs.push(x);
    sums[0][i] = x - Math.log(2 * Math.PI) - .5 * Math.log1p(-1 / (x * x));
  }
  zeros.forEach((gamma, k) => {
    const next = new Float64Array(M + 1), prev = sums[k];
    for (let i = 0; i <= M; i++) {
      const u = Math.log(xs[i]), phase = gamma * u;
      next[i] = prev[i] - 2 * Math.sqrt(xs[i]) * (.5 * Math.cos(phase) + gamma * Math.sin(phase)) / (.25 + gamma * gamma);
    }
    sums.push(next);
  });
  const curve = n => { let d = ""; const s = sums[n]; for (let i = 0; i <= M; i++) d += (i ? "L" : "M") + f(sx(xs[i])) + " " + f(sy(s[i])); return d; };

  const frame = make("g", { class: "ins-axes" });
  frame.append(make("line", { x1: L, y1: B, x2: R, y2: B }));
  for (const x of [2, 20, 40, 60, 80, 100]) frame.append(make("text", { x: f(sx(x)), y: B + 30, "text-anchor": "middle" }, String(x)));
  for (const v of [0, 25, 50, 75, 100]) {
    frame.append(make("line", { class: "ins-grid", x1: L, y1: f(sy(v)), x2: R, y2: f(sy(v)) }));
    frame.append(make("text", { x: L - 8, y: f(sy(v) + 4), "text-anchor": "end" }, String(v)));
  }
  frame.append(make("text", { x: R, y: B + 48, "text-anchor": "end", class: "ins-note" }, "x"));
  const ticks = make("g", { class: "ins-primes" });   /* where the staircase jumps: the primes, and faintly their powers */
  for (const [n, , prime] of jumps) ticks.append(make("line", { class: prime ? "" : "ins-power", x1: f(sx(n)), y1: B + 3, x2: f(sx(n)), y2: B + (prime ? 11 : 8) }));
  const stairPath = make("path", { class: "ins-count", d: stair });
  const wavePath = make("path", { class: "ins-wave", d: curve(0) });
  svg.append(frame, ticks, stairPath, wavePath);

  let timer = 0;
  function show(n) {
    n = Math.max(0, Math.min(zeros.length, n));
    range.value = String(n);
    wavePath.setAttribute("d", curve(n));
    if (out) out.textContent = String(n);
  }
  function stop() { if (timer) { clearInterval(timer); timer = 0; } if (play) play.textContent = "Play"; }
  function start() {
    stop();
    let n = Number(range.value) >= zeros.length ? 0 : Number(range.value);
    show(n);
    if (play) play.textContent = "Pause";
    timer = setInterval(() => { n += 1; show(n); if (n >= zeros.length) stop(); }, 260);
  }
  range.addEventListener("input", () => { stop(); show(Number(range.value)); });
  if (play) play.addEventListener("click", () => { if (timer) stop(); else start(); });
  /* a reader returning from the chapter with ?pairs=N keeps that number: no automatic play over their choice */
  const asked = new URLSearchParams(window.location.search).get("pairs");
  const given = asked !== null && /^\d{1,3}$/.test(asked) && Number(asked) <= zeros.length ? Number(asked) : null;
  show(given === null ? 0 : given);
  if (given === null && !still && "IntersectionObserver" in window) {   /* play once when the reader first reaches it */
    const seen = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) { seen.disconnect(); start(); }
    }, { threshold: .6 });
    seen.observe(svg);
  }
})();
