/* The standing board and the practice result. Nothing here decides a standing: every word and reason
   is looked up in the record the build made by asking the software on real files. This script only keeps
   track of which inputs differ from the ones each result was last checked on. No network, no storage. */
(function () {
  "use strict";
  var ORDER = ["data", "code", "setting", "unlisted"];
  var MARK = { holds: "✓", stale: "!", fails: "×", unknown: "?" };
  var BITS = { table: ["data"], model: ["data", "code"], simulation: ["code", "setting"] };

  function copy(state) { var out = {}; ORDER.forEach(function (k) { out[k] = Boolean(state[k]); }); return out; }
  function start() {
    var none = copy({}), results = {};
    Object.keys(BITS).forEach(function (id) { results[id] = { base: copy(none), passed: true, says: "" }; });
    return { now: none, results: results, made: false, last: null, own: false };
  }
  function differs(state, id) {
    var out = {}; ORDER.forEach(function (k) { out[k] = state.now[k] !== state.results[id].base[k]; }); return out;
  }
  function answer(record, state, id) {
    var diff = differs(state, id), reads = record.results[id].reads;
    var key = ORDER.filter(function (k) { return diff[k] && (k === "unlisted" || reads.indexOf(k) >= 0); }).join("+");
    var told = record.answers[id][key], result = state.results[id];
    if (told.state !== "holds") { return { state: told.state, reason: told.reason, diff: diff }; }
    return { state: result.passed ? "holds" : "fails", reason: result.says || told.reason, diff: diff };
  }
  function check(record, state, id) {
    var key = BITS[id].map(function (k) { return k.charAt(0) + (state.now[k] ? 1 : 0); }).join("");
    if (id === "table") { key += "m" + (state.made ? 1 : 0); }
    var told = record.checks[id][key], result = state.results[id];
    result.base = copy(state.now); result.passed = told.passed; result.says = told.says;
    return told;
  }
  function redo(record, state) { state.made = state.now.data; return check(record, state, "table"); }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { start: start, answer: answer, check: check, redo: redo, ORDER: ORDER };
  }
  if (typeof document === "undefined") { return; }

  function keep(name, value) {
    try { var all = Object.assign({}, history.state || {}); all[name] = value; history.replaceState(all, ""); } catch (error) { /* a page that cannot keep its place still works */ }
  }
  function kept(name) { try { return (history.state || {})[name] || null; } catch (error) { return null; } }
  function word(node, state) {
    node.setAttribute("data-state", state);
    node.textContent = "";
    var mark = document.createElement("i"); mark.setAttribute("aria-hidden", "true"); mark.textContent = MARK[state];
    node.appendChild(mark); node.appendChild(document.createTextNode(state));
  }
  Array.prototype.forEach.call(document.querySelectorAll(".sb[data-record]"), function (root) {
    if (root.hasAttribute("data-live")) { return; }   // loaded twice must never mean handled twice
    var record = JSON.parse(root.getAttribute("data-record"));
    var cards = Array.prototype.slice.call(root.querySelectorAll(".sb-result"));
    var chips = Array.prototype.slice.call(root.querySelectorAll(".sb-input"));

    var say = root.querySelector(".sb-say"), reset = root.querySelector(".sb-reset"), cue = root.querySelector(".sb-cue"), more = root.querySelector(".sb-note a");
    var first = say.textContent, fresh = !kept("board"), state = kept("board") || start();
    var timer = null, calm = Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

    function list(names) { return names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1]; }
    function sentence(told) {
      var counts = { holds: [], stale: [], fails: [], unknown: [] }, last = state.last;
      Object.keys(BITS).forEach(function (id) { counts[told[id].state].push(record.results[id].label); });
      if (!last) { return first; }
      if (last.act === "check" || last.act === "redo") {
        // What a check is, said with its evidence: the result's own check, run again on the files as they are now.
        var made = last.act === "redo" ? " was made again and its check ran: " : "'s check ran again on the current files: ";
        return "The " + record.results[last.id].label + made + last.says + ". It " + (last.passed ? "holds again." : "fails: redo the result.");
      }
      if (counts.unknown.length) {   // two short beats, in the words on the button that caused it
        var blind = counts.unknown.map(function (name) { return "the " + name; });
        return "A file nobody listed changed. Nothing recorded can say what it touched, so " + (counts.unknown.length === 3 ? "all three read" : list(blind) + (counts.unknown.length === 1 ? " reads" : " read")) + " unknown.";
      }
      if (counts.holds.length === 3) { return "Changed back. The files match what was recorded, so all three still hold."; }
      // The answer to the headline in three beats: what changed, the little that needs a recheck, what still holds.
      var up = function (text) { return text.charAt(0).toUpperCase() + text.slice(1); };
      var the = function (names) { return list(names.map(function (name) { return "the " + name; })); };
      var changed = ORDER.filter(function (k) { return k !== "unlisted" && state.now[k]; });
      var rests = Object.keys(BITS).filter(function (id) { return record.results[id].reads.some(function (k) { return state.now[k]; }); });
      // While no check has redrawn the picture, the stale results are exactly the ones standing on what changed.
      var plain = !counts.fails.length && rests.length === counts.stale.length && rests.every(function (id) { return told[id].state === "stale"; });
      var parts = [changed.length ? up(list(changed.map(function (k) { return record.inputs[k].label; }))) + " changed." : "Something changed."];
      if (counts.stale.length === 3) { parts.push("All three results need a recheck."); }
      else if (counts.stale.length && plain) { parts.push("Only what stands on " + (changed.length === 1 ? "it" : "them") + " needs a recheck."); }
      else if (counts.stale.length) { parts.push("Only " + the(counts.stale) + (counts.stale.length === 1 ? " needs" : " need") + " a recheck."); }
      if (counts.fails.length) { parts.push(up(the(counts.fails)) + (counts.fails.length === 1 ? " failed its check: redo it." : " failed their checks: redo them.")); }
      if (counts.holds.length) { parts.push(up(the(counts.holds)) + " still " + (counts.holds.length === 1 ? "holds." : "hold.")); }
      return parts.join(" ");
    }

    // The cause, on the frame of the press: the stone answers, and the amber starts at the seam under each brick on it.
    function cause() {
      var any = false, told = {};
      cards.forEach(function (card) {
        var id = card.getAttribute("data-result"); told[id] = answer(record, state, id);
        Array.prototype.forEach.call(card.querySelectorAll(".sb-rise"), function (rise) {
          rise.classList.toggle("lit", Boolean(told[id].diff[rise.getAttribute("data-from")]));
        });
        any = any || told[id].state !== "holds" || Boolean(state.results[id].says);
      });
      chips.forEach(function (chip) {
        var id = chip.getAttribute("data-input"), on = state.now[id];
        chip.setAttribute("aria-pressed", on ? "true" : "false");
        chip.textContent = record.inputs[id].label;
        if (on) { var mark = document.createElement("small"); mark.textContent = "changed"; chip.appendChild(mark); }
        any = any || on;
      });
      reset.hidden = !(state.own && any);
      cue.hidden = Boolean(state.own);        // the invitation, until the visitor has pressed something
      more.hidden = !state.own;               // then the one next step takes its place
      root.toggleAttribute("data-touched", Boolean(state.own));
      root.toggleAttribute("data-deeper", state.now.unlisted || Object.keys(BITS).some(function (id) { return Boolean(state.results[id].says); }));
      keep("board", state);
      return told;
    }
    // The verdict follows its cause: words, actions and the sentence change once the amber has arrived.
    function verdict(told) {
      cards.forEach(function (card) {
        var id = card.getAttribute("data-result"), now = told[id].state, act = card.querySelector(".sb-act");
        card.setAttribute("data-state", now);
        word(card.querySelector(".sb-word"), now);
        act.hidden = now === "holds" || (now === "fails" && id !== "table");
        act.textContent = now === "fails" ? "Redo it" : "Check it";
        act.setAttribute("data-act", now === "fails" ? "redo" : "check");
        act.setAttribute("aria-label", act.textContent.replace(" it", " the " + record.results[id].label));
      });
      // The last beat answers the question in the headline, so it wears the italic of that question.
      var sbLine = sentence(told), sbCut = sbLine.search(/ [^.]*still holds?\.$/);
      say.textContent = sbCut > 0 ? sbLine.slice(0, sbCut + 1) : sbLine;
      if (sbCut > 0) { var sbEcho = document.createElement("em"); sbEcho.textContent = sbLine.slice(sbCut + 1); say.appendChild(sbEcho); }
      // One full turn (changed, checked, holds again) earns the one next step: the same thing on the visitor's files.
      root.toggleAttribute("data-done", Boolean(state.last && state.last.passed));
    }
    function paint(wait) {
      var told = cause();
      clearTimeout(timer);
      if (wait && !calm) { timer = setTimeout(function () { verdict(told); }, wait); } else { verdict(told); }
    }

    root.addEventListener("click", function (event) {
      var target = event.target.closest("button");
      if (!target || !root.contains(target)) { return; }
      var input = target.getAttribute("data-input"), act = target.getAttribute("data-act"), card = target.closest(".sb-result");
      if (input) { state.now[input] = !state.now[input]; state.last = { act: "change", id: input }; }
      else if (act === "reset") { state = start(); }
      else if (card && (act === "check" || act === "redo")) {
        var id = card.getAttribute("data-result"), told = act === "redo" ? redo(record, state) : check(record, state, id);
        state.last = { act: act, id: id, passed: told.passed, says: told.says };
      } else { return; }
      state.own = true;
      paint(input ? 200 : 0);
      if (card && target.hidden) { card.setAttribute("tabindex", "-1"); card.focus({ preventScroll: true }); }
      root.dispatchEvent(new CustomEvent("standing-board", { bubbles: true, detail: { act: input ? "change" : act } }));
    });
    chips.forEach(function (chip) { chip.disabled = false; });
    root.setAttribute("data-live", "");
    paint();
    // The opening plays the headline once: something changes, and the wall shows what still holds. It is the same
    // change the visitor can make, with the same recorded answers. No replay on return, none for reduced motion
    // (the state is simply shown), no announcement, and it yields at once to a visitor who presses first.
    var played = function () { say.removeAttribute("aria-live"); root.removeAttribute("data-opening"); root.setAttribute("data-played", ""); };
    var play = function () {
      if (state.own || state.now.code) { played(); return; }
      state.now.code = true; state.last = { act: "change", id: "code" };
      say.setAttribute("aria-live", "off"); root.setAttribute("data-opening", "");
      paint(650);
      if (calm) { played(); } else { setTimeout(played, 1500); }
    };
    if (!fresh || state.own) { played(); }
    else if (calm) { play(); }
    else if ("IntersectionObserver" in window) {
      var watch = new IntersectionObserver(function (entries) {
        if (entries.some(function (entry) { return entry.isIntersecting; })) { watch.disconnect(); setTimeout(play, 1200); }
      }, { threshold: 0.6 });
      watch.observe(root.querySelector(".sb-wall"));
    } else { setTimeout(play, 1200); }
  });

  Array.prototype.forEach.call(document.querySelectorAll(".sb-practice[data-checks]"), function (root) {
    if (root.hasAttribute("data-live")) { return; }
    var checks = JSON.parse(root.getAttribute("data-checks")).table;
    var value = root.querySelector(".sb-value"), badge = root.querySelector(".sb-word"), made = root.querySelector(".sb-made b");
    var means = root.querySelector(".sb-means"), go = root.querySelector(".sb-main");
    var steps = Array.prototype.slice.call(root.querySelectorAll(".sb-steps li"));
    var state = kept("practice") || { data: 0, made: 0, word: "holds", rounds: 0, says: "" };
    var NEXT = { holds: "Change the data", stale: "Check it", fails: "Redo the result" };

    function paint() {
      word(badge, state.word);
      value.textContent = "average = " + (state.made ? "5.0" : "4.0");
      value.setAttribute("data-state", state.word);
      made.textContent = state.data ? "3, 4, 8" : "3, 4, 5";
      means.textContent = state.word === "holds" ? (state.rounds ? "Redone from the new data. It holds again." : "It matches its data, so it holds.")
        : state.word === "stale" ? "data.csv changed. Nobody has checked since." : "Checked. " + state.says + ".";
      go.textContent = NEXT[state.word];
      steps.forEach(function (step, index) { step.classList.toggle("on", index === ["stale", "fails", "holds"].indexOf(state.word) && (state.rounds || state.word !== "holds")); });
      keep("practice", state);
    }
    go.addEventListener("click", function () {
      if (state.word === "holds") { state.data = state.data ? 0 : 1; state.word = "stale"; }
      else if (state.word === "stale") { var told = checks["d" + state.data + "m" + state.made]; state.word = told.passed ? "holds" : "fails"; state.says = told.says; }
      else { state.made = state.data; state.word = "holds"; state.rounds += 1; }
      paint();
    });
    go.hidden = false;
    root.setAttribute("data-live", "");
    paint();
  });
}());
