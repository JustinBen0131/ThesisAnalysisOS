"use strict";
/* Film player for the channel film (Fable lead, 2 December 2026).
   Progressive enhancement of <video id="ef-channel-video"> inside .film-frame. The native element stays the player:
   this file only draws controls over it and listens to its events, so research-channel.js (chapter links, scene
   links, prediction pauses) keeps working unchanged. If this file fails or is absent, the browser's own controls stay.
   No dependency, no network request, no markup required beyond what research_channel_film.py already writes.
   Subtitles are off until the viewer turns them on. Text descriptions are a separate switch. */
(() => {
  const video = document.getElementById("ef-channel-video");
  if (!video || video.dataset.fp) return;
  const frame = video.closest(".film-frame") || video.parentElement;
  const hadControls = video.controls;
  const NS = "http://www.w3.org/2000/svg";
  const LINE = ' fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"';
  const SPEAKER = '<path d="M4 9.5v5h3.5L12 19V5L7.5 9.5z"/>';
  const ICON = {
    play: '<path d="M8 5v14l11-7z"/>',
    pause: '<path d="M6.5 5h4v14h-4zM13.5 5h4v14h-4z"/>',
    replay: '<path d="M12 5V2L7.5 6 12 10V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z"/>',
    volHigh: SPEAKER + '<path d="M15 8.5a5 5 0 0 1 0 7M17.6 6a8.5 8.5 0 0 1 0 12"' + LINE + "/>",
    volLow: SPEAKER + '<path d="M15 8.5a5 5 0 0 1 0 7"' + LINE + "/>",
    volOff: SPEAKER + '<path d="M16 9.5l5 5M21 9.5l-5 5"' + LINE + "/>",
    cc: '<rect x="3" y="5.5" width="18" height="13" rx="2.5"' + LINE + '/><path d="M10.6 10.6a2.2 2.2 0 1 0 0 2.8M17 10.6a2.2 2.2 0 1 0 0 2.8"' + LINE + "/>",
    gear: '<circle cx="12" cy="12" r="2.6"' + LINE + '/><circle cx="12" cy="12" r="6"' + LINE + '/><circle cx="12" cy="12" r="7.7" fill="none" stroke="currentColor" stroke-width="3" stroke-dasharray="3.02 3.03"/>',
    pip: '<rect x="3" y="5.5" width="18" height="13" rx="2"' + LINE + '/><rect x="11.5" y="11.5" width="7.5" height="5" rx="1"/>',
    fsEnter: '<path d="M4 9V4.8h4.2M20 9V4.8h-4.2M4 15v4.2h4.2M20 15v4.2h-4.2"' + LINE + "/>",
    fsExit: '<path d="M8.5 4.5v4h-4M15.5 4.5v4h4M8.5 19.5v-4h-4M15.5 19.5v-4h4"' + LINE + "/>",
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"' + LINE + "/>",
    right: '<path d="M9.5 6l6 6-6 6"' + LINE + "/>",
    left: '<path d="M14.5 6l-6 6 6 6"' + LINE + "/>",
    close: '<path d="M6 6l12 12M18 6L6 18"' + LINE + "/>",
  };
  const svg = name => {
    const s = document.createElementNS(NS, "svg");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true"); s.setAttribute("focusable", "false");
    s.innerHTML = ICON[name];
    return s;
  };
  const el = (tag, props, ...kids) => {
    const n = document.createElement(tag);
    for (const k in props || {}) {
      const v = props[k];
      if (v === false || v == null) continue;
      if (k === "class") n.className = v; else if (k === "text") n.textContent = v; else n.setAttribute(k, v === true ? "" : v);
    }
    n.append(...kids.filter(Boolean));
    return n;
  };
  const store = {
    get(k) { try { return localStorage.getItem("wsh.film." + k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem("wsh.film." + k, String(v)); } catch (e) { /* private window */ } },
  };
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const fmt = t => {
    t = Math.max(0, Math.floor(t));
    const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = String(t % 60).padStart(2, "0");
    return h ? h + ":" + String(m).padStart(2, "0") + ":" + s : m + ":" + s;
  };
  const plain = cue => String(cue.text || "").replace(/<[^>]+>/g, "");

  /* The film's own clock: chapters and the length, known before any byte of the film is fetched. */
  let clock = null;
  try { clock = JSON.parse(document.getElementById("ef-channel-clock").textContent); } catch (e) { clock = null; }
  const chapters = (clock && Array.isArray(clock.chapters) ? clock.chapters : [])
    .map(c => ({start: Number(c.start), title: String(c.title || "")})).filter(c => isFinite(c.start) && c.title);
  const dur = () => (isFinite(video.duration) && video.duration > 0 ? video.duration : (clock && clock.durationSeconds > 0 ? clock.durationSeconds : 0));
  const chapterIndex = t => { let i = -1; chapters.forEach((c, n) => { if (t >= c.start - 0.01) i = n; }); return i; };
  const RATES = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
  const rateLabel = r => (r === 1 ? "Normal" : r + "×");
  const title = video.getAttribute("aria-label") || "Film";

  /* ---------- the controls ---------- */
  const tipped = (cls, label, icon, key) => {
    const b = el("button", {type: "button", class: "fp-btn " + cls, "aria-label": label, "data-tip": key ? label + " (" + key + ")" : label, "aria-keyshortcuts": key || null});
    if (icon) b.append(svg(icon));
    return b;
  };
  const capText = el("span", {dir: "auto"});
  const cap = el("div", {class: "fp-cap", hidden: true}, capText);
  const descBox = el("div", {class: "fp-desc", role: "status", "aria-live": "polite", hidden: true});
  const big = el("button", {type: "button", class: "fp-big", "aria-label": "Play " + title}, svg("play"));
  const bz = el("div", {class: "fp-bezel", "aria-hidden": "true"});
  const spin = el("div", {class: "fp-spin", "aria-hidden": "true"});
  const msg = el("p", {class: "fp-msg", role: "alert", hidden: true});

  const track = el("div", {class: "fp-track"});
  const thumb = el("div", {class: "fp-thumb"});
  const tipChap = el("b"), tipTime = el("span");
  const tip = el("div", {class: "fp-tip", hidden: true}, tipChap, tipTime);
  const seek = el("div", {class: "fp-seek", role: "slider", tabindex: "0", "aria-label": "Seek", "aria-valuemin": "0", "aria-valuemax": "0", "aria-valuenow": "0"}, track, thumb, tip);
  let segs = [];
  function buildSegments() {
    const d = dur(), marks = chapters.length && d ? chapters : [{start: 0, title: ""}];
    segs = marks.map((c, i) => {
      const end = i + 1 < marks.length ? marks[i + 1].start : (d || 1);
      const buf = el("i", {class: "fp-buf"}), play = el("i", {class: "fp-play"});
      const node = el("span", {class: "fp-seg"}, buf, play);
      node.style.flexGrow = String(Math.max(0.001, end - c.start));   // through the style object: allowed under any style policy
      return {start: c.start, end, buf, play, node};
    });
    track.replaceChildren(...segs.map(s => s.node));
    seek.setAttribute("aria-valuemax", String(Math.round(d)));
  }

  const playBtn = tipped("fp-playbtn fp-tip-l", "Play", "play", "k");
  const muteBtn = tipped("fp-mute", "Mute", "volHigh", "m");
  const volRange = el("input", {type: "range", class: "fp-volrange", min: "0", max: "1", step: "0.05", value: "1", "aria-label": "Volume"});
  const volBox = el("div", {class: "fp-vol"}, muteBtn, volRange);
  const timeNow = el("span", {class: "fp-now", text: "0:00"}), timeAll = el("span", {class: "fp-all"});
  const time = el("div", {class: "fp-time", "aria-hidden": "true"}, timeNow, el("span", {class: "fp-sep", text: "/"}), timeAll);
  const chipText = el("span");
  const chip = el("button", {type: "button", class: "fp-chip", "aria-haspopup": "menu", "aria-expanded": "false", "aria-label": "Chapters", hidden: !chapters.length}, chipText, svg("right"));
  const ccBtn = tipped("fp-cc", "Subtitles", "cc", "c");
  ccBtn.setAttribute("aria-pressed", "false");
  const gear = tipped("fp-gear", "Settings", "gear");
  gear.setAttribute("aria-haspopup", "menu"); gear.setAttribute("aria-expanded", "false");
  const canPip = !!(document.pictureInPictureEnabled && video.requestPictureInPicture);
  const pipBtn = tipped("fp-pip", "Picture in picture", "pip", "i");
  pipBtn.hidden = !canPip;
  const fsBtn = tipped("fp-fsbtn fp-tip-r", "Full screen", "fsEnter", "f");
  const row = el("div", {class: "fp-row"}, playBtn, volBox, time, chip, el("span", {class: "fp-gap"}), ccBtn, gear, pipBtn, fsBtn);
  const bar = el("div", {class: "fp-bar"}, seek, row);
  const menu = el("div", {class: "fp-menu", role: "menu", hidden: true});
  const help = el("div", {class: "fp-help", role: "dialog", "aria-label": "Keyboard shortcuts", hidden: true});
  const ui = el("div", {class: "fp-ui", role: "group", "aria-label": "Film controls"}, cap, descBox, spin, bz, big, msg, bar, menu, help);

  /* ---------- time, progress, buffering ---------- */
  let pending = null, awaitingMeta = false, scrub = null, dragging = false, raf = 0, lastSecond = -1;
  const position = () => (scrub !== null ? scrub : pending !== null ? pending : video.currentTime);
  function paint() {
    const d = dur(), t = position();
    let b = 0;
    for (let i = 0; i < video.buffered.length; i++) if (video.buffered.start(i) <= t + 0.5 && video.buffered.end(i) > b) b = video.buffered.end(i);
    for (const s of segs) {
      const len = s.end - s.start;
      s.play.style.transform = "scaleX(" + clamp((t - s.start) / len, 0, 1) + ")";
      s.buf.style.transform = "scaleX(" + clamp((b - s.start) / len, 0, 1) + ")";
    }
    thumb.style.left = (d ? clamp(t / d, 0, 1) * 100 : 0) + "%";
    const sec = Math.floor(t);
    if (sec !== lastSecond) {
      lastSecond = sec;
      timeNow.textContent = fmt(t); timeAll.textContent = fmt(Math.round(d));
      const c = chapters[chapterIndex(t)];
      chipText.textContent = c ? c.title : "";
      seek.setAttribute("aria-valuenow", String(sec));
      seek.setAttribute("aria-valuetext", fmt(t) + " of " + timeAll.textContent + (c ? ", " + c.title : ""));
    }
  }
  function loop() { paint(); raf = video.paused || video.ended ? 0 : requestAnimationFrame(loop); }
  function seekTo(t) {
    t = clamp(t, 0, dur());
    if (video.readyState >= 1) { pending = null; video.currentTime = t; }
    else {
      pending = t;
      if (!awaitingMeta) {
        awaitingMeta = true;
        video.addEventListener("loadedmetadata", () => { awaitingMeta = false; if (pending !== null) { video.currentTime = pending; pending = null; } }, {once: true});
        if (video.preload === "none") video.preload = "metadata";
        video.load();
      }
    }
    lastSecond = -1; paint();
  }
  const skip = s => { seekTo(position() + s); bezel((s < 0 ? "−" : "+") + Math.abs(s) + " s"); };
  function toggle() {
    if (video.paused || video.ended) { const p = video.play(); if (p && p.catch) p.catch(() => {}); bezel(svg("play")); }
    else { video.pause(); bezel(svg("pause")); }
  }
  function toChapter(step) {
    if (!chapters.length) return;
    const t = position(), i = chapterIndex(t);
    let n = step > 0 ? i + 1 : (t - chapters[Math.max(i, 0)].start > 3 ? i : i - 1);
    n = clamp(n, 0, chapters.length - 1);
    if (step > 0 && i === chapters.length - 1) return;
    seekTo(chapters[n].start); bezel(chapters[n].title);
  }
  function bezel(content) {
    bz.replaceChildren(typeof content === "string" ? el("span", {text: content}) : content);
    bz.classList.remove("fp-pop"); void bz.offsetWidth; bz.classList.add("fp-pop");
  }

  /* ---------- sound, speed ---------- */
  function setVolume(v, show) {
    v = clamp(Math.round(v * 20) / 20, 0, 1);
    video.volume = v; video.muted = v === 0;
    if (show) bezel(Math.round(v * 100) + "%");
  }
  function syncVolume() {
    const v = video.muted ? 0 : video.volume;
    volRange.value = String(v); volRange.style.setProperty("--fp-v", v * 100 + "%");
    volRange.setAttribute("aria-valuetext", Math.round(v * 100) + "%");
    muteBtn.replaceChildren(svg(v === 0 ? "volOff" : v < 0.5 ? "volLow" : "volHigh"));
    const label = v === 0 ? "Unmute" : "Mute";
    muteBtn.setAttribute("aria-label", label); muteBtn.dataset.tip = label + " (m)";
    store.set("vol", video.volume); store.set("muted", video.muted ? 1 : 0);
  }
  function setRate(r, show) {
    video.defaultPlaybackRate = r; video.playbackRate = r; store.set("rate", r);
    if (show) bezel(r + "×");
  }
  const stepRate = n => { const i = RATES.indexOf(video.playbackRate); setRate(RATES[clamp((i < 0 ? 2 : i) + n, 0, RATES.length - 1)], true); };

  /* ---------- subtitles and descriptions ---------- */
  const subs = () => Array.from(video.textTracks).filter(t => t.kind === "captions" || t.kind === "subtitles");
  const descTrack = () => Array.from(video.textTracks).find(t => t.kind === "descriptions");
  const nameOf = t => { const m = /^(.*?)\s*\(([^)]*)\)\s*$/.exec(t.label || ""); return m ? {name: m[1], note: m[2]} : {name: t.label || t.language, note: ""}; };
  let ccTrack = null, descOn = false;
  function drawCue() {
    const cues = ccTrack && ccTrack.activeCues ? Array.from(ccTrack.activeCues) : [];
    capText.textContent = cues.map(plain).join("\n");
    cap.hidden = !capText.textContent;
  }
  function setSubtitles(t) {
    for (const s of subs()) { s.removeEventListener("cuechange", drawCue); s.mode = s === t ? "hidden" : "disabled"; }
    ccTrack = t || null;
    if (ccTrack) { ccTrack.addEventListener("cuechange", drawCue); capText.lang = ccTrack.language; store.set("cc", ccTrack.language); }
    ccBtn.setAttribute("aria-pressed", String(!!ccTrack));
    drawCue();
  }
  function preferred() {
    const list = subs(), saved = store.get("cc");
    const wanted = [saved].concat(navigator.languages || [navigator.language || ""]).filter(Boolean).map(s => s.toLowerCase());
    for (const w of wanted) {
      const hit = list.find(t => t.language.toLowerCase() === w) || list.find(t => t.language.toLowerCase().split("-")[0] === w.split("-")[0]);
      if (hit) return hit;
    }
    return list.find(t => t.language.toLowerCase().startsWith("en")) || list[0] || null;
  }
  function toggleSubtitles() {
    if (!subs().length) return;
    setSubtitles(ccTrack ? null : preferred());
    bezel(ccTrack ? nameOf(ccTrack).name : "Subtitles off");
  }
  function drawDesc() {
    const t = descTrack(), cues = descOn && t && t.activeCues ? Array.from(t.activeCues) : [];
    descBox.textContent = cues.map(plain).join(" ");
    descBox.hidden = !descBox.textContent;
  }
  function setDescriptions(on) {
    const t = descTrack(); if (!t) return;
    descOn = on; t.mode = on ? "hidden" : "disabled";
    t.removeEventListener("cuechange", drawDesc); if (on) t.addEventListener("cuechange", drawDesc);
    drawDesc();
  }

  /* ---------- menus ---------- */
  let view = null;
  function item(label, right, act, o) {
    o = o || {};
    const b = el("button", {type: "button", class: "fp-item" + (o.head ? " fp-item-head" : ""), role: o.role || "menuitem", "aria-checked": o.checked == null ? null : String(o.checked), lang: o.lang || null},
      el("span", {class: "fp-mark"}, o.head ? svg("left") : o.checked ? svg("check") : null),
      el("span", {class: "fp-label", text: label}, o.note ? el("small", {text: o.note}) : null),
      el("span", {class: "fp-val", text: right || ""}, o.more ? svg("right") : null));
    b.addEventListener("click", act);
    return b;
  }
  function render() {
    const rows = [];
    if (view === "main") {
      if (subs().length) rows.push(item("Subtitles", ccTrack ? nameOf(ccTrack).name : "Off", () => show("subs"), {more: true}));
      rows.push(item("Speed", rateLabel(video.playbackRate), () => show("speed"), {more: true}));
      if (descTrack()) rows.push(item("Text descriptions", descOn ? "On" : "Off", () => { setDescriptions(!descOn); render(); }, {role: "menuitemcheckbox", checked: descOn}));
      rows.push(item("Keyboard shortcuts", "?", () => { closeMenu(); openHelp(); }));
    } else if (view === "subs") {
      rows.push(item("Subtitles", "", () => show("main"), {head: true}));
      rows.push(item("Off", "", () => { setSubtitles(null); show("main"); }, {role: "menuitemradio", checked: !ccTrack}));
      for (const t of subs()) {
        const n = nameOf(t);
        rows.push(item(n.name, n.note, () => { setSubtitles(t); show("main"); }, {role: "menuitemradio", checked: t === ccTrack, lang: t.language}));
      }
    } else if (view === "speed") {
      rows.push(item("Speed", "", () => show("main"), {head: true}));
      for (const r of RATES) rows.push(item(rateLabel(r), "", () => { setRate(r); show("main"); }, {role: "menuitemradio", checked: r === video.playbackRate}));
    } else if (view === "chapters") {
      const now = chapterIndex(position());
      chapters.forEach((c, i) => rows.push(item(c.title, fmt(c.start), () => { closeMenu(); seekTo(c.start); if (video.paused) toggle(); }, {role: "menuitemradio", checked: i === now})));
    }
    menu.replaceChildren(...rows);
    const first = menu.querySelector('[aria-checked="true"]') || menu.querySelector(".fp-item:not(.fp-item-head)") || menu.firstChild;
    if (first) first.focus({preventScroll: true});
  }
  function show(v) {
    view = v; menu.hidden = false; menu.dataset.side = v === "chapters" ? "left" : "right";
    menu.setAttribute("aria-label", v === "chapters" ? "Chapters" : "Settings");
    gear.setAttribute("aria-expanded", String(v !== "chapters")); chip.setAttribute("aria-expanded", String(v === "chapters"));
    frame.classList.add("fp-open"); render(); wake();
  }
  function closeMenu(refocus) {
    if (menu.hidden) return;
    const from = view === "chapters" ? chip : gear;
    menu.hidden = true; view = null; frame.classList.remove("fp-open");
    gear.setAttribute("aria-expanded", "false"); chip.setAttribute("aria-expanded", "false");
    if (refocus) from.focus({preventScroll: true});
    wake();
  }
  function menuKey(e) {
    const items = Array.from(menu.querySelectorAll(".fp-item")), i = items.indexOf(document.activeElement);
    const go = n => { items[(n + items.length) % items.length].focus({preventScroll: true}); };
    if (e.key === "ArrowDown") go(i + 1); else if (e.key === "ArrowUp") go(i - 1);
    else if (e.key === "Home") go(0); else if (e.key === "End") go(items.length - 1);
    else if (e.key === "ArrowLeft" || e.key === "Escape") { if (view === "subs" || view === "speed") show("main"); else closeMenu(true); }
    else if (e.key === "ArrowRight") { if (document.activeElement && document.activeElement.querySelector(".fp-val svg")) document.activeElement.click(); }
    else if (e.key === " " || e.key === "Enter") return true;              // the focused row's own click
    else if (e.key === "Tab") { closeMenu(true); return true; }            // leave the menu, Tab moves on from its button
    else return false;
    e.preventDefault(); e.stopPropagation();
    return true;
  }
  const KEYS = [["Space or K", "Play or pause"], ["J  L", "Back or forward 10 seconds"], ["←  →", "Back or forward 5 seconds"], ["↑  ↓", "Volume"],
    ["M", "Mute"], ["C", "Subtitles"], ["F", "Full screen"], ["I", "Picture in picture"], ["P  N", "Previous or next chapter"],
    ["0 to 9", "Jump to 0% through 90%"], [",  .", "One frame back or forward, while paused"], ["<  >", "Slower or faster"], ["?", "This list"]];
  const helpClose = el("button", {type: "button", class: "fp-btn fp-help-x", "aria-label": "Close"}, svg("close"));
  help.append(el("div", {class: "fp-help-box"}, el("h3", {text: "Keyboard shortcuts"}), helpClose,
    el("dl", null, ...KEYS.flatMap(k => [el("dt", null, el("kbd", {text: k[0]})), el("dd", {text: k[1]})])),
    el("p", {text: "Shortcuts work while the player has focus. Click the film first."})));
  function openHelp() { help.hidden = false; frame.classList.add("fp-open"); helpClose.focus({preventScroll: true}); }
  function closeHelp() { if (help.hidden) return; help.hidden = true; frame.classList.remove("fp-open"); video.focus({preventScroll: true}); wake(); }

  /* ---------- full screen, picture in picture ---------- */
  const fsNow = () => document.fullscreenElement || document.webkitFullscreenElement || null;
  function fullscreen() {
    if (fsNow()) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    else if (frame.requestFullscreen) { const p = frame.requestFullscreen(); if (p && p.catch) p.catch(() => {}); }
    else if (frame.webkitRequestFullscreen) frame.webkitRequestFullscreen();
    else if (video.webkitEnterFullscreen) { if (ccTrack) ccTrack.mode = "showing"; video.webkitEnterFullscreen(); }
  }
  function syncFullscreen() {
    const on = fsNow() === frame, label = on ? "Leave full screen" : "Full screen";
    frame.classList.toggle("fp-fs", on);
    fsBtn.replaceChildren(svg(on ? "fsExit" : "fsEnter")); fsBtn.setAttribute("aria-label", label); fsBtn.dataset.tip = label + " (f)";
    if (on && (document.activeElement === video || document.activeElement === frame)) fsBtn.focus({preventScroll: true});
  }
  function pip() {
    if (!canPip) return;
    const p = document.pictureInPictureElement ? document.exitPictureInPicture() : video.requestPictureInPicture();
    if (p && p.catch) p.catch(() => {});
  }

  /* ---------- showing and hiding the controls ---------- */
  let idleTimer = 0;
  function wake() {
    frame.classList.remove("fp-idle"); clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {
      if (!video.paused && !video.ended && menu.hidden && help.hidden && !dragging && !bar.matches(":hover") && !bar.querySelector(":focus-visible")) frame.classList.add("fp-idle");
    }, 2600);
  }

  /* ---------- wiring ---------- */
  function syncPlay() {
    const icon = video.ended ? "replay" : video.paused ? "play" : "pause", label = video.ended ? "Replay" : video.paused ? "Play" : "Pause";
    playBtn.replaceChildren(svg(icon)); playBtn.setAttribute("aria-label", label); playBtn.dataset.tip = label + " (k)";
    frame.classList.toggle("fp-paused", video.paused || video.ended);
    if (!video.paused && !raf) raf = requestAnimationFrame(loop);
    wake();
  }
  try {
    frame.append(ui);
    frame.classList.add("fp-on", "fp-fresh", "fp-paused");
    video.dataset.fp = "1"; video.controls = false;
    if (!video.hasAttribute("tabindex")) video.tabIndex = -1;
    buildSegments();

    const v0 = parseFloat(store.get("vol")), r0 = parseFloat(store.get("rate"));
    if (isFinite(v0)) video.volume = clamp(v0, 0, 1);
    if (store.get("muted") === "1") video.muted = true;
    if (RATES.includes(r0)) { video.defaultPlaybackRate = r0; video.playbackRate = r0; }
    for (const t of Array.from(video.textTracks)) t.mode = "disabled";   // nothing on until the viewer asks
    ccBtn.hidden = !subs().length;
    syncVolume(); syncPlay(); paint();

    for (const ev of ["play", "pause", "ended"]) video.addEventListener(ev, syncPlay);
    video.addEventListener("play", () => frame.classList.remove("fp-fresh"));
    for (const ev of ["timeupdate", "progress", "seeked"]) video.addEventListener(ev, paint);
    for (const ev of ["loadedmetadata", "durationchange"]) video.addEventListener(ev, () => { buildSegments(); lastSecond = -1; paint(); });
    for (const ev of ["waiting", "seeking"]) video.addEventListener(ev, () => frame.classList.add("fp-wait"));
    for (const ev of ["playing", "canplay", "seeked", "pause", "error"]) video.addEventListener(ev, () => frame.classList.remove("fp-wait"));
    video.addEventListener("volumechange", syncVolume);
    video.addEventListener("ratechange", () => { if (view) render(); });
    video.addEventListener("webkitendfullscreen", () => { if (ccTrack) ccTrack.mode = "hidden"; });
    if (video.textTracks.addEventListener) video.textTracks.addEventListener("addtrack", () => { ccBtn.hidden = !subs().length; });
    const sources = video.querySelectorAll("source"), lastSource = sources[sources.length - 1] || video;
    lastSource.addEventListener("error", () => {
      const href = (sources[0] && sources[0].getAttribute("src")) || video.currentSrc;
      msg.replaceChildren("The film could not be played here. ", href ? el("a", {href, text: "Open the film file"}) : null);
      msg.hidden = false; frame.classList.remove("fp-wait");
    });
    for (const ev of ["fullscreenchange", "webkitfullscreenchange"]) document.addEventListener(ev, syncFullscreen);

    const act = (node, fn) => node.addEventListener("click", e => { fn(e); if (e.detail > 0) video.focus({preventScroll: true}); });
    act(big, toggle); act(playBtn, toggle);
    act(muteBtn, () => { if (video.muted || video.volume === 0) { video.muted = false; if (video.volume === 0) video.volume = 0.5; } else video.muted = true; });
    volRange.addEventListener("input", () => setVolume(parseFloat(volRange.value)));
    act(ccBtn, toggleSubtitles); act(pipBtn, pip); act(fsBtn, fullscreen);
    gear.addEventListener("click", () => (menu.hidden || view === "chapters" ? show("main") : closeMenu(true)));
    chip.addEventListener("click", () => (view === "chapters" ? closeMenu(true) : show("chapters")));
    helpClose.addEventListener("click", closeHelp);
    help.addEventListener("click", e => { if (e.target === help) closeHelp(); });
    document.addEventListener("pointerdown", e => { if (!menu.hidden && !menu.contains(e.target) && !gear.contains(e.target) && !chip.contains(e.target)) closeMenu(); }, true);

    let wasIdle = false;
    video.addEventListener("pointerdown", () => { wasIdle = frame.classList.contains("fp-idle"); });
    video.addEventListener("click", e => {
      video.focus({preventScroll: true});
      if (e.pointerType === "touch" && wasIdle) { wake(); return; }
      toggle();
    });
    video.addEventListener("dblclick", fullscreen);
    for (const ev of ["pointermove", "pointerdown", "focusin"]) frame.addEventListener(ev, wake);
    frame.addEventListener("pointerleave", () => { if (!video.paused && menu.hidden && help.hidden && !dragging) { clearTimeout(idleTimer); idleTimer = setTimeout(() => frame.classList.add("fp-idle"), 500); } });

    /* the scrubber */
    const ratioAt = e => { const r = track.getBoundingClientRect(); return r.width ? clamp((e.clientX - r.left) / r.width, 0, 1) : 0; };
    let lastSet = 0;
    function showTip(x) {
      const d = dur(), t = x * d, c = chapters[chapterIndex(t)];
      tipTime.textContent = fmt(t); tipChap.textContent = c ? c.title : ""; tipChap.hidden = !c; tip.hidden = false;
      const w = seek.clientWidth, half = tip.offsetWidth / 2;
      tip.style.left = clamp(x * w, half, Math.max(half, w - half)) + "px";
    }
    seek.addEventListener("pointermove", e => {
      if (!dur()) return;
      const x = ratioAt(e); showTip(x);
      if (dragging) { scrub = x * dur(); const now = performance.now(); if (now - lastSet > 90 && video.readyState >= 1) { lastSet = now; video.currentTime = scrub; } lastSecond = -1; paint(); }
    });
    seek.addEventListener("pointerdown", e => {
      if ((e.pointerType === "mouse" && e.button !== 0) || !dur()) return;
      dragging = true; frame.classList.add("fp-drag"); seek.setPointerCapture(e.pointerId);
      scrub = ratioAt(e) * dur(); lastSecond = -1; paint(); e.preventDefault();
    });
    const drop = () => {
      if (!dragging) return;
      dragging = false; frame.classList.remove("fp-drag");
      const t = scrub; scrub = null; seekTo(t); video.focus({preventScroll: true}); wake();
    };
    seek.addEventListener("pointerup", drop); seek.addEventListener("pointercancel", drop);
    seek.addEventListener("pointerleave", () => { if (!dragging) tip.hidden = true; });

    /* the keyboard: only while focus is inside the player, never while typing somewhere else on the page */
    frame.addEventListener("keydown", e => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target, tag = t.tagName, range = tag === "INPUT" && t.type === "range", k = e.key;
      if ((tag === "INPUT" && !range) || tag === "TEXTAREA" || tag === "SELECT" || t.isContentEditable) return;
      if (!help.hidden) { if (k === "Escape" || k === "?") { closeHelp(); e.preventDefault(); } return; }
      if (menu.contains(t) && menuKey(e)) return;
      switch (k) {
        case " ": case "Spacebar": case "Enter": if (tag === "BUTTON" || range || tag === "A") return; if (k === "Enter" && t === seek) return; toggle(); break;
        case "k": case "K": toggle(); break;
        case "j": case "J": skip(-10); break;
        case "l": case "L": skip(10); break;
        case "ArrowLeft": if (range) return; skip(-5); break;
        case "ArrowRight": if (range) return; skip(5); break;
        case "PageDown": skip(-30); break;
        case "PageUp": skip(30); break;
        case "ArrowUp": if (range) return; setVolume((video.muted ? 0 : video.volume) + 0.05, true); break;
        case "ArrowDown": if (range) return; setVolume((video.muted ? 0 : video.volume) - 0.05, true); break;
        case "m": case "M": muteBtn.click(); bezel(video.muted ? "Muted" : Math.round(video.volume * 100) + "%"); break;
        case "f": case "F": fullscreen(); break;
        case "c": case "C": toggleSubtitles(); break;
        case "i": case "I": pip(); break;
        case "n": case "N": toChapter(1); break;
        case "p": case "P": toChapter(-1); break;
        case ",": if (!video.paused) return; seekTo(position() - 1 / ((clock && clock.fps) || 30)); break;
        case ".": if (!video.paused) return; seekTo(position() + 1 / ((clock && clock.fps) || 30)); break;
        case "<": stepRate(-1); break;
        case ">": stepRate(1); break;
        case "Home": if (range) return; seekTo(0); break;
        case "End": if (range) return; seekTo(dur()); break;
        case "?": openHelp(); break;
        case "/": if (!e.shiftKey) return; openHelp(); break;
        case "Escape": if (menu.hidden) return; closeMenu(true); break;
        default:
          if (/^[0-9]$/.test(k) && !e.shiftKey) { seekTo(dur() * Number(k) / 10); bezel(fmt(position())); break; }
          return;
      }
      e.preventDefault(); wake();
    });

    if ("mediaSession" in navigator && window.MediaMetadata) {
      video.addEventListener("play", () => {
        try {
          const by = frame.parentElement && frame.parentElement.querySelector(".pub-overline");
          navigator.mediaSession.metadata = new MediaMetadata({title, artist: by ? by.textContent.trim() : "", artwork: video.poster ? [{src: video.poster}] : []});
          navigator.mediaSession.setActionHandler("seekbackward", () => skip(-10));
          navigator.mediaSession.setActionHandler("seekforward", () => skip(10));
          if (chapters.length) {
            navigator.mediaSession.setActionHandler("previoustrack", () => toChapter(-1));
            navigator.mediaSession.setActionHandler("nexttrack", () => toChapter(1));
          }
        } catch (e) { /* optional */ }
      }, {once: true});
    }
  } catch (error) {
    ui.remove(); frame.classList.remove("fp-on", "fp-fresh", "fp-paused");
    delete video.dataset.fp; video.controls = hadControls;
    if (window.console) console.error("film player:", error);
  }
})();
