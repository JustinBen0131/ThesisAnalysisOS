/* The pilot decision, in the browser. The rules below mirror taos_core/hpc_pilot.py line for line and write
   the same receipt bytes from the same case file. tests/test_hpc_pilot_browser.py compares the two.
   Nothing here sends a case, a choice or a receipt anywhere. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.TaosPilot = api;
  if (typeof document !== "undefined") api.mount(document);
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const CASE = "taos.hpc.pilot.v1", PLAN = "taos.hpc.pilot.plan.v1", RECEIPT = "taos.hpc.pilot.receipt.v1";
  const ENGINE = "taos.hpc.pilot.engine.v2";
  /* The test the tool composes from priced observations; never the id of an offered pilot. Every combination of
     priced observations is checked, so their number is bounded and a subset fits in a 16-bit mask. */
  const DESIGNED = "designed", MAX_PRICED = 16;
  const PREDICTIONS = ["same", "zero", "positive", "any"], KINDS = ["control", "witness", "observation"];
  const BASIS = ["recipe", "settings", "check"], MAX_ROWS = 64, LIMIT = 1024 * 1024;
  const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
  const WORDS = {same: "the earlier value", zero: "zero", positive: "more than zero", any: "no prediction"};
  const REUSE = {reuse: ["holds", ""], rerun: ["stale", "run again after the fix"], check: ["unknown", "hold until the question is settled"]};

  class PilotError extends Error {}
  const fail = message => { throw new PilotError(message); };
  const isObject = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const text = value => typeof value === "string" && value.trim().length > 0;
  const name = value => typeof value === "string" && NAME.test(value);
  const count = value => typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
  const quote = value => JSON.stringify(value).replace(/^"|"$/g, "'");

  const NUMBERS = "Write every number as a whole number from 0 up, without a decimal point, exponent or sign.";
  const TEXT = "Text must be whole characters, and one piece holds half of a character pair. Save the file as UTF-8 again.";
  function paired(text) {
    for (let i = 0; i < text.length; i++) {
      const unit = text.charCodeAt(i);
      if (unit >= 0xDC00 && unit <= 0xDFFF) return false;
      if (unit >= 0xD800 && unit <= 0xDBFF) {
        const next = text.charCodeAt(++i);
        if (!(next >= 0xDC00 && next <= 0xDFFF)) return false;
      }
    }
    return true;
  }
  /* Python orders text by Unicode code point. The built-in sort orders by UTF-16 unit, which differs past U+FFFF. */
  function byCodePoint(first, second) {
    const a = Array.from(first), b = Array.from(second);
    for (let i = 0; i < a.length && i < b.length; i++)
      if (a[i] !== b[i]) return a[i].codePointAt(0) - b[i].codePointAt(0);
    return a.length - b.length;
  }
  function portable(value, path) {
    let rows;
    if (Array.isArray(value)) rows = value.map((item, i) => [`${path}[${i}]`, item]);
    else if (isObject(value)) {
      const keys = Object.keys(value);
      if (!keys.every(paired)) return `${TEXT} Check the names inside ${path}.`;
      rows = keys.map(key => [`${path}.${key}`, value[key]]);
    } else if (typeof value === "string") return paired(value) ? null : `${TEXT} Check ${path}.`;
    else return value === null || typeof value === "boolean" || count(value) ? null : `${NUMBERS} Check ${path}.`;
    for (const [where, item] of rows) { const found = portable(item, where); if (found) return found; }
    return null;
  }
  /* JSON.parse reads 8.0 as 8 and keeps the last of two fields with one name, so the text is checked before it
     is parsed: Python refuses the same bytes. */
  function parse(source) {
    const open = [];
    for (let i = 0; i < source.length; i++) {
      if (source[i] === "{") open.push(new Set());
      else if (source[i] === "[") open.push(null);
      else if (source[i] === "}" || source[i] === "]") open.pop();
      if (source[i] === '"') {
        const start = i;
        for (i++; i < source.length && source[i] !== '"'; i++) if (source[i] === "\\") i++;
        const names = open[open.length - 1];
        let after = i + 1;
        while (after < source.length && " \t\n\r".includes(source[after])) after++;
        if (names && source[after] === ":") {
          let name;
          try { name = JSON.parse(source.slice(start, i + 1)); } catch (_) { continue; }
          if (names.has(name)) fail(`Conflicting duplicate JSON field: ${JSON.stringify(name)}.`);
          names.add(name);
        }
        continue;
      }
      if (source[i] === "-" || (source[i] >= "0" && source[i] <= "9")) {
        let end = i;
        while (end < source.length && /[-+0-9.eE]/.test(source[end])) end++;
        const token = source.slice(i, end);
        if (!/^(0|[1-9][0-9]*)$/.test(token) || !Number.isSafeInteger(Number(token))) fail(`${NUMBERS} Found ${token}.`);
        i = end - 1;
      }
    }
    return JSON.parse(source);
  }

  function canonical(value) {
    if (value === null || typeof value !== "object") return JSON.stringify(value);
    if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
    return "{" + Object.keys(value).sort(byCodePoint).map(key => JSON.stringify(key) + ":" + canonical(value[key])).join(",") + "}";
  }

  function sha256(message) {
    const bytes = new TextEncoder().encode(message), K = [];
    for (let n = 2, found = 0; found < 64; n++) {
      let prime = true;
      for (let d = 2; d * d <= n; d++) if (n % d === 0) { prime = false; break; }
      if (prime) K[found++] = (Math.cbrt(n) % 1) * 4294967296 >>> 0;
    }
    const H = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    const padded = new Uint8Array(((bytes.length + 8 >> 6) + 1) << 6);
    padded.set(bytes);
    padded[bytes.length] = 0x80;
    const view = new DataView(padded.buffer);
    view.setUint32(padded.length - 8, Math.floor(bytes.length / 536870912));
    view.setUint32(padded.length - 4, bytes.length * 8 >>> 0);
    const w = new Uint32Array(64), rot = (x, n) => x >>> n | x << 32 - n;
    for (let offset = 0; offset < padded.length; offset += 64) {
      for (let i = 0; i < 16; i++) w[i] = view.getUint32(offset + i * 4);
      for (let i = 16; i < 64; i++) {
        const a = w[i - 15], b = w[i - 2];
        w[i] = (rot(b, 17) ^ rot(b, 19) ^ b >>> 10) + w[i - 7] + (rot(a, 7) ^ rot(a, 18) ^ a >>> 3) + w[i - 16] >>> 0;
      }
      let [a, b, c, d, e, f, g, h] = H;
      for (let i = 0; i < 64; i++) {
        const t1 = h + (rot(e, 6) ^ rot(e, 11) ^ rot(e, 25)) + (e & f ^ ~e & g) + K[i] + w[i] >>> 0;
        const t2 = (rot(a, 2) ^ rot(a, 13) ^ rot(a, 22)) + (a & b ^ a & c ^ b & c) >>> 0;
        h = g; g = f; f = e; e = d + t1 >>> 0; d = c; c = b; b = a; a = t1 + t2 >>> 0;
      }
      [a, b, c, d, e, f, g, h].forEach((value, i) => { H[i] = H[i] + value >>> 0; });
    }
    return H.map(value => value.toString(16).padStart(8, "0")).join("");
  }
  const digest = value => sha256(canonical(value));

  function rows(holder, key, minimum) {
    const list = holder[key] === undefined ? [] : holder[key];
    if (!Array.isArray(list) || list.length < minimum || list.length > MAX_ROWS)
      fail(`${key} must list between ${minimum} and ${MAX_ROWS} entries.`);
    const seen = new Set();
    for (const row of list) {
      if (!isObject(row) || !name(row.id) || !text(row.label))
        fail(`Each entry in ${key} needs a label and a short id of letters, digits, dots and hyphens.`);
      if (seen.has(row.id)) fail(`Two entries in ${key} share the id ${quote(row.id)}.`);
      seen.add(row.id);
    }
    return list;
  }

  function readings(values, probes, where) {
    if (!isObject(values)) fail(`${where} must map probe ids to whole-number observations.`);
    for (const [key, value] of Object.entries(values)) {
      if (!Object.prototype.hasOwnProperty.call(probes, key)) fail(`${where} names an unknown probe: ${quote(key)}.`);
      if (!count(value)) fail(`${where} needs a whole number of at least zero for ${quote(key)}. An unknown stays absent.`);
    }
    return values;
  }

  function checkCase(item) {
    if (!isObject(item) || item.format !== CASE) fail(`Expected a ${CASE} case.`);
    if (portable(item, "case")) fail(portable(item, "case"));
    for (const key of ["id", "revision", "title", "question", "units"]) if (!text(item[key])) fail(`The case needs a ${key}.`);
    if (!name(item.id)) fail("The case id must be short: letters, digits, dots and hyphens.");
    if (!count(item.budget)) fail("The case needs a whole-number budget in its declared units.");
    const change = item.change;
    if (!isObject(change) || !text(change.summary) || !isObject(change.basis) || BASIS.some(key => !text(change.basis[key])))
      fail("Describe the change and name the recipe, settings and check under test.");
    const hypotheses = rows(item, "hypotheses", 2);
    if (hypotheses.some(row => !text(row.action)))
      fail("Each explanation needs the action that follows if it is the one left standing.");
    const names = hypotheses.map(row => row.id), regions = rows(change, "regions", 1), probes = {}, probeOrder = [];
    for (const row of rows(item, "probes", 1)) {
      const predict = row.predict;
      if (!KINDS.includes(row.kind) || !isObject(predict) || canonical(Object.keys(predict).sort(byCodePoint)) !== canonical([...names].sort(byCodePoint))
          || Object.values(predict).some(value => !PREDICTIONS.includes(value)))
        fail(`Probe ${quote(row.id)} needs a kind and one prediction for each explanation.`);
      if (Object.values(predict).includes("same") && !count(row.reference))
        fail(`Probe ${quote(row.id)} predicts the earlier value. Record that value as its reference.`);
      if (row.kind === "control" && Object.values(predict).some(value => value !== "same"))
        fail(`Control ${quote(row.id)} must be a quantity every explanation expects to stay at its earlier value. `
             + "A quantity the explanations disagree about is a witness or an observation.");
      if ("region" in row && !regions.some(region => region.id === row.region))
        fail(`Probe ${quote(row.id)} needs its region to be the id of one changed region, as text.`);
      if ("basis" in row && (!isObject(row.basis) || Object.entries(row.basis).some(([key, value]) => !BASIS.includes(key) || !text(value))))
        fail(`Probe ${quote(row.id)} has an unreadable recipe, settings or check.`);
      if ("cost" in row && !count(row.cost))
        fail(`Probe ${quote(row.id)} needs its cost as a whole number in the declared units.`);
      probes[row.id] = row;
      probeOrder.push(row.id);
    }
    if ("launch" in item && !count(item.launch))
      fail("The cost of launching one test must be a whole number in the declared units.");
    const priced = probeOrder.filter(key => "cost" in probes[key]).length;
    if (priced > MAX_PRICED)
      fail(`At most ${MAX_PRICED} observations may carry a cost, because every combination is checked. This case prices ${priced}.`);
    const pilots = {}, offered = rows(item, "pilots", 0);
    if (!offered.length && !priced)
      fail("List at least one pilot, or give observations a cost so a test can be composed from them.");
    for (const row of offered) {
      if (row.id === DESIGNED)
        fail(`The id ${quote(DESIGNED)} is kept for the test composed from priced observations. Rename the pilot.`);
      const members = row.probes;
      if (!Array.isArray(members) || !members.length || new Set(members).size !== members.length
          || members.some(member => typeof member !== "string" || !Object.prototype.hasOwnProperty.call(probes, member)) || !count(row.cost))
        fail(`Pilot ${quote(row.id)} needs distinct known probes, each named by its id as text, and a whole-number cost.`);
      pilots[row.id] = row;
    }
    for (const row of rows(item, "prior_results", 0)) {
      if (!Array.isArray(row.holds_under) || row.holds_under.some(value => !names.includes(value)))
        fail(`Earlier result ${quote(row.id)} must list the explanations under which it still holds.`);
    }
    readings(item.observed === undefined ? {} : item.observed, probes, "observed");
    const worlds = item.worlds === undefined ? {} : item.worlds;
    if (!isObject(worlds) || Object.keys(worlds).length > MAX_ROWS) fail("worlds must map a name to its label and observations.");
    for (const [key, world] of Object.entries(worlds)) {
      if (!name(key) || !isObject(world) || !text(world.label)) fail(`World ${quote(key)} needs a short plain name and a label.`);
      readings(world.observations, probes, `World ${quote(key)}`);
    }
    /* Listed order is kept in arrays: a JavaScript object would move digit-only ids to the front. */
    const index = {hypotheses: {}, probes, pilots, regions, names, probeOrder, order: offered.map(row => row.id)};
    for (const row of hypotheses) index.hypotheses[row.id] = row;
    return index;
  }

  const identity = item => ({id: item.id, revision: item.revision, sha256: digest(item)});
  const fits = (prediction, value, reference) => prediction === "same" ? value === reference
    : prediction === "zero" ? value === 0 : prediction === "any" || value > 0;

  function exclusive(first, second, reference) {
    if (first === "any" || second === "any" || first === second) return false;
    const pair = [first, second].sort().join("+");
    if (pair === "positive+zero") return true;
    return pair === "same+zero" ? reference !== 0 : reference === 0;
  }

  function observationLimit(item, probe) {
    for (const key of Object.keys(probe.basis || {}).sort(byCodePoint))
      if (probe.basis[key] !== item.change.basis[key]) return "Different " + key + " from the batch.";
    if (probe.kind === "witness" && !text(probe.source)) return "The witness has no independent source.";
    return null;
  }

  function excludedEvidence(item, index, values) {
    const limits = {};
    for (const name of Object.keys(values)) {
      const reason = observationLimit(item, index.probes[name]);
      if (reason) limits[name] = reason;
    }
    return limits;
  }

  function standing(item, index, values, among) {
    const names = among === undefined ? index.names : among;
    const usable = Object.entries(values).filter(([key]) => !observationLimit(item, index.probes[key]));
    return names.filter(key => usable.every(([probe, value]) =>
      fits(index.probes[probe].predict[key], value, index.probes[probe].reference)));
  }

  function assess(item, index, pilot, live) {
    const probes = pilot.probes.map(key => index.probes[key]), units = item.units, issues = [];
    if (pilot.cost > item.budget) issues.push(`It costs ${pilot.cost} ${units}. The budget is ${item.budget}.`);
    if (!probes.some(probe => probe.kind === "control" && count(probe.reference)))
      issues.push("It has no control: a quantity the change should leave alone, with its earlier value.");
    const witnesses = probes.filter(probe => probe.kind === "witness" && text(probe.source));
    if (!witnesses.length) issues.push("It has no witness: an input independently known to contain what the change adds.");
    for (const probe of probes) {
      for (const key of Object.keys(probe.basis || {}).sort(byCodePoint))
        if (probe.basis[key] !== item.change.basis[key])
          issues.push(`${probe.label} runs a different ${key}. It would test something other than the batch.`);
      if (live.some(key => probe.predict[key] === "any")) issues.push(`${probe.label} states no prediction for an explanation still standing.`);
    }
    const openPairs = [];
    const usable = probes.filter(probe => !observationLimit(item, probe));
    live.forEach((a, i) => live.slice(i + 1).forEach(b => {
      if (!usable.some(probe => exclusive(probe.predict[a], probe.predict[b], probe.reference))) openPairs.push([a, b]);
    }));
    const covered = new Set(witnesses.map(probe => probe.region));
    const uncovered = index.regions.filter(region => !covered.has(region.id)).map(region => region.id);
    return {id: pilot.id, cost: pilot.cost, admissible: !issues.length, issues, open_pairs: openPairs, uncovered,
            settles: !issues.length && !openPairs.length && !uncovered.length};
  }

  function seal(item, index, pilot) {
    const predictions = {};
    for (const key of pilot.probes) predictions[key] = index.probes[key].predict;
    return digest({case: digest(item), pilot: pilot.id, predictions});
  }

  function gap(item, index, row) {
    const label = key => index.hypotheses[key].label;
    const parts = [...row.issues, ...row.open_pairs.map(([a, b]) => `It cannot tell “${label(a)}” from “${label(b)}”.`)];
    if (row.uncovered.length && row.uncovered.length < index.regions.length)
      parts.push("No witness covers " + row.uncovered.map(key => index.regions.find(region => region.id === key).label).join(", ") + ".");
    return parts.join(" ");
  }

  const needs = item => text(item.needs) ? item.needs : "Name the missing reference or enlarge the budget.";

  /* Every earlier result, judged over the explanations still standing: reuse it when all of them keep it, run it
     again when none does, and hold it when they disagree or when nothing can be said. */
  function ledger(item, live) {
    return (item.prior_results || []).map(result => {
      const keeps = live.filter(key => result.holds_under.includes(key)).length;
      return {id: result.id, action: !live.length || (keeps > 0 && keeps < live.length) ? "check" : keeps ? "reuse" : "rerun"};
    });
  }

  /* What a test must contain to be guaranteed to settle, and for each requirement the priced observations that meet it. */
  function requirements(item, index, live) {
    const priced = index.probeOrder.map(key => index.probes[key]).filter(probe => "cost" in probe
      && !observationLimit(item, probe) && live.every(key => probe.predict[key] !== "any"));
    const table = [{kind: "control", of: [], probes: priced.filter(probe => probe.kind === "control").map(probe => probe.id)}];
    for (const region of index.regions)
      table.push({kind: "region", of: [region.id], probes: priced.filter(probe => probe.kind === "witness"
        && probe.region === region.id).map(probe => probe.id)});
    live.forEach((a, i) => live.slice(i + 1).forEach(b => table.push({kind: "pair", of: [a, b],
      probes: priced.filter(probe => exclusive(probe.predict[a], probe.predict[b], probe.reference)).map(probe => probe.id)})));
    return [priced, table];
  }

  /* The least expensive set of priced observations guaranteed to settle the question, found by checking every
     combination, with a lower bound a person can check by hand. Null when no observation carries a cost or fewer
     than two explanations are standing. Masks hold at most 16 bits; costs are added, never combined bitwise. */
  function design(item, index, live) {
    if (live.length < 2 || !index.probeOrder.some(key => "cost" in index.probes[key])) return null;
    const [priced, table] = requirements(item, index, live);
    const launch = item.launch === undefined ? 0 : item.launch;
    const report = {probes: [], cost: null, launch, within_budget: false, requirements: table,
                    missing: table.filter(row => !row.probes.length), bound: [], bound_total: null, tight: false, checked: 0, cheaper: 0};
    if (report.missing.length) return report;
    const order = priced.map(probe => probe.id), costs = priced.map(probe => probe.cost);
    const masks = table.map(row => row.probes.reduce((mask, key) => mask | (1 << order.indexOf(key)), 0));
    const size = 1 << order.length, total = new Array(size).fill(launch);
    for (let mask = 1; mask < size; mask++) {
      const low = mask & -mask;
      total[mask] = total[mask ^ low] + costs[31 - Math.clz32(low)];
    }
    /* The key is (cost, number of probes, positions in listed order), compared as Python compares tuples. */
    const before = (cost, members) => {
      if (cost !== best.cost) return cost < best.cost;
      if (members.length !== best.members.length) return members.length < best.members.length;
      for (let i = 0; i < members.length; i++) if (members[i] !== best.members[i]) return members[i] < best.members[i];
      return false;
    };
    let best = null;
    for (let mask = 1; mask < size; mask++) {
      if (!masks.every(need => mask & need)) continue;
      const members = [];
      for (let place = 0; place < order.length; place++) if (mask >> place & 1) members.push(place);
      if (best === null || before(total[mask], members)) best = {cost: total[mask], members};
    }
    /* A lower bound by hand: requirements that share no observation each cost at least their cheapest member. */
    const smallest = [], seen = new Set();
    table.forEach((row, i) => {
      const mask = masks[i];
      if (!seen.has(mask) && !masks.some(other => other !== mask && (other & mask) === other)) {
        seen.add(mask);
        smallest.push({row, mask, least: Math.min(...row.probes.map(key => costs[order.indexOf(key)]))});
      }
    });
    let taken = 0;
    const bound = [];
    for (const entry of smallest.slice().sort((a, b) => b.least - a.least)) {
      if (!(entry.mask & taken)) {
        taken |= entry.mask;
        bound.push({kind: entry.row.kind, of: entry.row.of, probes: entry.row.probes, least: entry.least});
      }
    }
    const floor = launch + bound.reduce((sum, row) => sum + row.least, 0);
    let cheaper = 0;
    for (let mask = 1; mask < size; mask++) if (total[mask] < best.cost) cheaper++;
    return Object.assign(report, {probes: best.members.map(place => order[place]), cost: best.cost,
      within_budget: best.cost <= item.budget, bound, bound_total: floor, tight: floor === best.cost, checked: size - 1, cheaper});
  }

  const listed = names => names.length === 1 ? names[0] : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
  const HELD = "A test changes an earlier result only when it is admissible, covers every changed region and has fully returned.";
  const SETTLED = "No earlier result depends on which of these is true. A test would decide the next step only.";

  /* Why the earlier results read as they do when the test could not narrow them. Nothing for a test that could. */
  function judgedText(receipt, label) {
    if (receipt.state === "no_call") return ["Nothing is said about them. No listed explanation fits, so the list itself is in doubt."];
    if (receipt.admissible && !receipt.uncovered.length && !receipt.missing.length) return [];
    const over = (receipt.judged_over || []).map(name => `“${label(name)}”`);
    return ["Judged as before this test" + (over.length ? ", over " + listed(over) : "") + ".", HELD];
  }
  const composedLabel = (index, members) => "A test composed from " + listed(members.map(key => index.probes[key].label));

  /* The designed test in the shape of an offered pilot, or null when none can be composed. */
  function composed(item, index, live) {
    const made = design(item, index, live);
    if (!made || !made.probes.length) return null;
    return {id: DESIGNED, label: composedLabel(index, made.probes), probes: made.probes, cost: made.cost};
  }

  function need(index, row) {
    if (row.kind === "control") return "a control";
    if (row.kind === "region") return "a witness for " + index.regions.find(region => region.id === row.of[0]).label;
    return `an observation that separates “${index.hypotheses[row.of[0]].label}” from “${index.hypotheses[row.of[1]].label}”`;
  }

  /* Why nothing cheaper can settle the question, in words a person can check against the case. */
  function designProof(item, index, made) {
    const units = item.units;
    if (made.missing.length)
      return made.missing.map(row => row.kind === "pair"
        ? `Nothing you can run tells “${index.hypotheses[row.of[0]].label}” from “${index.hypotheses[row.of[1]].label}”.`
        : `No priced observation is ${need(index, row)}.`).join(" ");
    const start = "Any test that settles this needs " + listed(made.bound.map(row => `${need(index, row)} (at least ${row.least})`))
      + (made.launch ? `, and ${made.launch} to launch` : "");
    if (made.tight) return `${start}. Nothing under ${made.cost} ${units} can settle it.`;
    return `${start}, so at least ${made.bound_total} ${units}. All ${made.checked} combinations were checked: `
      + `the ${made.cheaper} that cost less than ${made.cost} each leave a requirement unmet.`;
  }

  function plan(item) {
    const index = checkCase(item), live = standing(item, index, item.observed || {});
    const table = index.order.map(key => assess(item, index, index.pilots[key], live));
    for (const row of table) row.gap = gap(item, index, row);
    const settling = table.filter(row => row.settles).sort((a, b) => a.cost - b.cost
      || index.pilots[a.id].probes.length - index.pilots[b.id].probes.length || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    const result = {format: PLAN, engine: ENGINE, case: identity(item), live,
                    ruled_out: index.names.filter(key => !live.includes(key)), pilots: table, choice: null, seal: null,
                    ledger: ledger(item, live)};
    const made = design(item, index, live);
    if (made !== null) result.design = Object.assign({}, made, {proof: designProof(item, index, made)});
    let built = made && made.within_budget ? composed(item, index, live) : null;
    if (built && settling.length) {
      const cost = settling[0].cost, size = index.pilots[settling[0].id].probes.length;
      /* An offered pilot that costs no more is the one a person already named. */
      if (cost < built.cost || (cost === built.cost && size <= built.probes.length)) built = null;
    }
    const limits = excludedEvidence(item, index, item.observed || {});
    if (Object.keys(limits).length) result.unused_evidence = limits;
    if (!live.length) {
      result.state = "no_call";
      result.reason = "No listed explanation fits what was already observed. Something outside the stated change differs.";
    } else if (live.length === 1) {
      result.state = "single";
      result.reason = "One explanation fits what was already observed: “" + index.hypotheses[live[0]].label + "”.";
    } else if (built) {
      Object.assign(result, {state: "pilot", choice: DESIGNED, seal: seal(item, index, built),
        reason: `${built.label} is the least expensive test that can settle the question, at ${built.cost} ${item.units}. `
          + result.design.proof});
    } else if (settling.length) {
      const choice = index.pilots[settling[0].id];
      Object.assign(result, {state: "pilot", choice: choice.id, seal: seal(item, index, choice),
        reason: `${choice.label} is the least expensive pilot on offer that can settle the question, at ${choice.cost} ${item.units}.`});
    } else {
      let why = "No pilot on offer can settle the question within the budget. ";
      if (made !== null && made.probes.length)
        why = `The least expensive test that can settle the question costs ${made.cost} ${item.units}. The budget is ${item.budget}. `;
      else if (made !== null) why = "No test can be composed that settles the question. " + result.design.proof + " ";
      result.state = "no_call";
      result.reason = why + needs(item);
    }
    return result;
  }

  function nextPilot(item, index, left, used) {
    const remaining = Object.assign({}, item, {budget: Math.max(item.budget - used.cost, 0)});
    const table = index.order.map(key => assess(remaining, index, index.pilots[key], left))
      .sort((a, b) => a.cost - b.cost || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    const offered = table.find(row => row.settles && row.id !== used.id);
    const built = used.id === DESIGNED ? null : composed(remaining, index, left);
    if (built && built.cost <= remaining.budget && (!offered || built.cost < offered.cost))
      return `${built.label} can settle it for ${built.cost} more ${item.units}.`;
    if (offered) return `${index.pilots[offered.id].label} can settle it for ${offered.cost} more ${item.units}.`;
    return "No pilot on offer settles it within the remaining budget. " + needs(item);
  }

  function read(item, pilotId, observations, sealed) {
    const index = checkCase(item);
    const known = item.observed || {}, live = standing(item, index, known);
    let pilot = pilotId === DESIGNED ? composed(item, index, live) : null;
    if (pilot === null && (typeof pilotId !== "string" || !Object.prototype.hasOwnProperty.call(index.pilots, pilotId)))
      fail(`Unknown pilot: ${quote(pilotId)}. The case offers ${index.order.join(", ") || "no pilots"}`
        + (pilotId === DESIGNED ? ", and no test can be composed from it." : "."));
    pilot = pilot || index.pilots[pilotId];
    const members = {};
    for (const key of pilot.probes) members[key] = 1;
    readings(observations, members, "The observations");
    const fingerprint = seal(item, index, pilot);
    if (sealed !== undefined && sealed !== null && sealed !== fingerprint)
      fail("The predictions differ from the ones sealed before the run. Keep the sealed plan, and read these observations as a new case.");
    let left = standing(item, index, observations, live);
    const row = assess(item, index, pilot, live), label = key => index.hypotheses[key].label;
    const missing = pilot.probes.filter(key => !Object.prototype.hasOwnProperty.call(observations, key));
    const moved = pilot.probes.filter(key => Object.prototype.hasOwnProperty.call(observations, key)
      && index.probes[key].kind === "control" && observations[key] !== index.probes[key].reference).map(key => index.probes[key]);
    let state, reason, step, hypothesis = null;
    const reversal = [];
    if (moved.length || !left.length) {
      state = "no_call";
      if (moved.length) left = [];
      reason = "No listed explanation fits these observations.";
      if (moved.length)
        reason = "The pilot cannot be read. " + moved.map(probe => `${probe.label} moved from ${probe.reference} to ${observations[probe.id]}.`).join(" ")
          + " Something outside the stated change differs.";
      step = "Find what else differs before reading the changed range.";
    } else if (missing.length) {
      state = "open";
      reason = "Still waiting for: " + missing.map(key => index.probes[key].label).join(", ") + ".";
      step = "Keep the sealed predictions and read the remaining observations when they return.";
    } else if (left.length > 1 || !row.settles) {
      state = "open";
      reason = left.length > 1
        ? "These observations fit more than one explanation: " + left.map(key => `“${label(key)}”`).join(", ") + "."
        : "These observations fit “" + label(left[0]) + "”. " + gap(item, index, row);
      step = nextPilot(item, index, live, pilot);
    } else {
      state = "decided";
      hypothesis = left[0];
      reason = "Every observation fits “" + label(hypothesis) + "” and no other listed explanation.";
      step = index.hypotheses[hypothesis].action;
      /* What would have reversed it: for each other explanation, every observation whose returned value that
         explanation does not predict. All of them have to change, and nothing else does: this test separates the other
         explanation from each remaining one on some observation, whatever value it takes there. Comparing the two
         predictions alone is not enough. "The earlier value" and "more than zero" can both be met, so an observation
         that returned some other positive number would be left out. */
      for (const key of pilot.probes) {
        const probe = index.probes[key];
        if (observationLimit(item, probe)) continue;
        for (const other of live)
          if (other !== hypothesis && !fits(probe.predict[other], observations[key], probe.reference))
            reversal.push({probe: key, outcome: probe.predict[other], hypothesis: other});
      }
    }
    /* An earlier result is judged over every explanation still standing. A test narrows that set only when it is valid
       and has fully returned: admissible, a witness in every changed region, nothing missing. Any other test adds nothing
       and takes nothing away, so the set is the one the plan stood on. Returns that no listed explanation fits withdraw
       every word: the list itself is in doubt. */
    const trusted = row.admissible && !row.uncovered.length && !missing.length ? left : live;
    /* The receipt names the explanations its earlier results were judged over. "standing" is what fits the returns so
       far; the two differ exactly when the test may not narrow anything yet. */
    const judged = state === "no_call" ? [] : trusted;
    const reuse = ledger(item, judged);
    const body = {format: RECEIPT, engine: ENGINE, case: identity(item), pilot: pilotId, seal: fingerprint,
                  known: Object.assign({}, known), observations: Object.assign({}, observations), state, hypothesis,
                  standing: left, missing, uncovered: row.uncovered, admissible: row.admissible, reason, next: step, reuse,
                  judged_over: judged, reversal};
    const limits = excludedEvidence(item, index, {...known, ...observations});
    if (Object.keys(limits).length) {
      body.unused_evidence = limits;
      if (hypothesis !== null) body.reason = "The eligible observations fit “" + label(hypothesis) + "” and no other listed explanation.";
    }
    return Object.assign({}, body, {receipt_sha256: digest(body)});
  }

  function verify(receipt, item) {
    const recorded = isObject(receipt) ? {state: receipt.state === undefined ? null : receipt.state,
                                           hypothesis: receipt.hypothesis === undefined ? null : receipt.hypothesis} : {};
    const result = (status, message, current) => ({status, message, recorded, current: current === undefined ? null : current});
    if (!isObject(receipt) || receipt.format !== RECEIPT) return result("unreadable", `Expected a ${RECEIPT} receipt.`);
    if (receipt.engine !== ENGINE)
      return result("unreadable", `This receipt was written by ${quote(receipt.engine === undefined ? null : receipt.engine)}. `
        + `This copy reads ${ENGINE}. Use the release that wrote it, or read the pilot again here.`);
    if (portable(receipt, "receipt")) return result("unreadable", portable(receipt, "receipt") + " Ask for the original file.");
    if (typeof receipt.pilot !== "string" || !isObject(receipt.observations))
      return result("unreadable", "The receipt must name its pilot as text and list its observations by probe id. Ask for the original file.");
    const body = {};
    for (const key of Object.keys(receipt)) if (key !== "receipt_sha256") body[key] = receipt[key];
    if (digest(body) !== receipt.receipt_sha256)
      return result("altered", "The receipt no longer matches its own SHA-256. Ask for the original file.");
    let current;
    try { current = read(item, receipt.pilot, receipt.observations); }
    catch (error) {
      if (!(error instanceof PilotError)) throw error;
      return result("changed", "This copy of the case cannot replay the receipt. " + error.message);
    }
    const theirs = isObject(receipt.case) ? receipt.case : {};
    if (theirs.sha256 !== current.case.sha256)
      return result("changed", `The case changed after this receipt was written (it read revision ${theirs.revision}, `
        + `this copy is revision ${current.case.revision}). Its conclusion stands for the earlier case only. `
        + "The same observations read here: " + current.reason, current);
    if (current.receipt_sha256 !== receipt.receipt_sha256)
      return result("altered", "The observations give a different reading here. Ask for the original file.", current);
    return result("reproduced", "This copy reaches the same reading from the same case and observations.", current);
  }

  const said = (probe, prediction) => prediction === "same" ? `${probe.reference}, as before` : WORDS[prediction];

  /* ---- The page. Built with text nodes only, so nothing read from a file is ever treated as markup. ---- */

  function el(tag, attributes, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes || {})) {
      if (value === false || value === null || value === undefined) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else node.setAttribute(key, value === true ? "" : String(value));
    }
    for (const child of children.flat()) if (child !== null && child !== undefined && child !== false)
      node.append(child.nodeType ? child : document.createTextNode(String(child)));
    return node;
  }

  const STATE_WORDS = {decided: "Decided", open: "Still open", no_call: "No call"};
  const KIND_WORDS = {control: "Control", witness: "Witness", observation: "Batch observation"};

  function mount(doc) {
    const host = doc.querySelector("[data-hpc-pilot]"), source = doc.getElementById("hpc-pilot-cases");
    if (!host || !source) return;
    let cases;
    try {
      cases = JSON.parse(source.textContent);
      for (const item of cases) checkCase(item);
    } catch (_) { return; }
    const app = host.querySelector("[data-pilot-app]"), fallback = host.querySelector("[data-pilot-static]");
    if (!app || !cases.length) return;
    const repository = host.dataset.repository || "", pinned = host.querySelector("[data-pilot-source]");
    /* The step is redrawn on every choice. The verifier is built once, so a reviewer who arrives with a
       colleague's receipt can check it from the first screen without playing the case. */
    const stage = el("div", {class: "pilot-stage"});
    const verifier = el("details", {class: "pilot-verify"},
      el("summary", {text: "Check a receipt someone sent you"}),
      el("p", {text: "Choose the file. This page replays it against its own copy of the case. Nothing is sent."}),
      el("label", {class: "pilot-import"}, el("span", {text: "Receipt file"}),
        el("input", {type: "file", accept: "application/json,.json", "data-pilot-import": true})),
      el("p", {class: "pilot-status", role: "status", "data-pilot-verdict": true}));
    app.replaceChildren(stage, verifier);
    const fresh =() => ({item: cases[0].id, step: "first", first: null, pilot: null, world: null, evidence: null});
    let state = fresh(), announced = "";

    const save = push => {
      try { sessionStorage.setItem("wsh-hpc-pilot", JSON.stringify(state)); } catch (_) { /* private windows */ }
      try { history[push ? "pushState" : "replaceState"](Object.assign({}, history.state, {wshPilot: state}), ""); } catch (_) { /* previews */ }
    };
    const valid = candidate => {
      if (!isObject(candidate)) return null;
      const item = cases.find(entry => entry.id === candidate.item);
      if (!item || !["first", "pilot", "finding"].includes(candidate.step)) return null;
      const next = Object.assign(fresh(), {item: item.id, step: candidate.step});
      if (["accept", "rerun", "test"].includes(candidate.first)) next.first = candidate.first;
      if (typeof candidate.pilot === "string" && offer(item, plan(item), candidate.pilot)) next.pilot = candidate.pilot;
      if (typeof candidate.world === "string" && Object.prototype.hasOwnProperty.call(item.worlds || {}, candidate.world)) next.world = candidate.world;
      if (typeof candidate.evidence === "string" && item.probes.some(probe => probe.id === candidate.evidence)) next.evidence = candidate.evidence;
      if (next.step === "finding" && (!next.pilot || !next.world)) next.step = next.pilot ? "pilot" : "first";
      if (next.step !== "pilot") next.evidence = null;
      return next;
    };
    const milestone = word => {
      host.dataset.pilotState = word;
      doc.dispatchEvent(new CustomEvent("wsh:hpc-pilot", {detail: word}));
    };

    function go(change, focus) {
      state = Object.assign({}, state, change);
      save(true);
      render(focus === undefined ? "heading" : focus);
    }

    /* The tests a reader can pick: the pilots the case offers, then the composed test when the plan chose it, or when
       the reader's saved choice is it. An offered pilot that costs no more is kept, so nothing is shown twice.
       The composed test has no entry in item.pilots, so its label, probes and cost come from plan.design. */
    function offers(item, report) {
      const list = (item.pilots || []).slice();
      if (report.design && report.design.probes.length && (report.choice === DESIGNED || state.pilot === DESIGNED || !list.length)) {
        const index = checkCase(item);
        list.push({id: DESIGNED, label: composedLabel(index, report.design.probes), probes: report.design.probes, cost: report.design.cost});
      }
      return list;
    }
    function offer(item, report, pilotId) {
      const pilot = offers(item, report).find(entry => entry.id === pilotId);
      if (!pilot) return null;
      let row = report.pilots.find(entry => entry.id === pilotId);
      if (!row) {
        const index = checkCase(item);
        row = assess(item, index, pilot, report.live);
        row.gap = gap(item, index, row);
      }
      return {pilot, row};
    }

    function receiptFor(item, pilotId, worldName) {
      const pilot = offer(item, plan(item), pilotId).pilot, observed = {};
      for (const [key, value] of Object.entries(item.worlds[worldName].observations)) if (pilot.probes.includes(key)) observed[key] = value;
      return read(item, pilotId, observed, seal(item, checkCase(item), pilot));
    }

    function fields(item) {
      return cases.length < 2 ? null : el("div", {class: "pilot-fields", role: "group", "aria-labelledby": "pilot-fields-label"},
        el("p", {id: "pilot-fields-label", text: "The same decision in another field"}),
        cases.map(entry => el("button", {type: "button", "data-pilot-case": entry.id, "aria-pressed": String(entry.id === item.id)},
          entry.domain || entry.title)));
    }

    function header(item) {
      const facts = el("dl", {class: "pilot-seen"}, Object.entries(item.observed || {}).map(([key, value]) => {
        const probe = item.probes.find(entry => entry.id === key);
        const limit = observationLimit(item, probe);
        return el("div", {}, el("dt", {text: probe.label}), el("dd", {},
          el("strong", {text: value.toLocaleString("en-US")}), limit
            ? " · " + limit : (probe.reference === value ? " as before" : "")));
      }));
      return [item.domain ? el("p", {class: "pilot-kicker pilot-domain", text: item.domain}) : null,
              el("h2", {id: "pilot-title", tabindex: "-1", text: item.title}), facts];
    }

    function firstStep(item, report) {
      const index = checkCase(item), label = key => index.hypotheses[key].label;
      const repeat = (item.pilots || []).find(pilot => pilot.probes.every(key => Object.prototype.hasOwnProperty.call(item.observed || {}, key)));
      const options = [["accept", "Accept the zeros"], ["rerun", "Run the whole batch again"], ["test", "Run one small test first"]];
      const block = el("section", {class: "pilot-step", "data-pilot-step": "first", "aria-labelledby": "pilot-first-heading"},
        el("h3", {id: "pilot-first-heading", tabindex: "-1", text: "What would you do first?"}),
        el("div", {class: "pilot-choices"}, options.map(([key, words]) =>
          el("button", {type: "button", "data-pilot-first": key, "aria-pressed": String(state.first === key)}, words))));
      if (state.first) {
        const standingList = el("ul", {class: "pilot-standing"}, report.live.map(key => el("li", {text: label(key)})));
        const words = state.first === "accept"
          ? "Accepting the zeros is right under one of these explanations and wrong under the other. Nothing observed so far tells them apart."
          : state.first === "rerun"
            ? (repeat ? `${repeat.label} costs ${repeat.cost} ${item.units} against a budget of ${item.budget}. ` : "")
              + "Both explanations predict the same zeros again, so the result would look exactly like the one you have."
            : "A small test can settle it, if it is the right one. It has to return something different under each explanation.";
        const results = {};
        for (const row of item.prior_results || []) results[row.id] = row.label;
        const known = report.live.length > 1 && (report.ledger || []).length
          ? [el("p", {class: "pilot-kicker", text: "Whichever of these is true"}),
             el("ul", {class: "pilot-reuse pilot-known"}, report.ledger.map(row =>
               el("li", {"data-reuse": row.action}, el("strong", {text: REUSE[row.action][0]}),
                 el("span", {text: results[row.id] + (row.action === "check" ? ": they disagree about it" : "")}))))]
            .concat(report.ledger.every(row => row.action !== "check")
              ? [el("p", {class: "pilot-note", "data-settled": true, text: SETTLED})] : [])
          : [];
        block.append(el("div", {class: "pilot-feedback", role: "status"},
          el("p", {class: "pilot-kicker", text: report.live.length + " explanations still fit what came back"}), standingList, el("p", {text: words}),
          known,
          el("button", {type: "button", class: "pilot-go", "data-pilot-continue": true},
            state.first === "test" ? "Choose the test" : "See which small test can settle it")));
      }
      block.append(el("details", {class: "pilot-story"}, el("summary", {text: "Read the whole situation"}),
        el("p", {text: item.question}), el("p", {text: item.change.summary})));
      return block;
    }

    function evidencePanel(item, index, probe, report) {
      const basis = Object.assign({}, item.change.basis, probe.basis || {});
      const facts = [["What it is", KIND_WORDS[probe.kind]], ["Input", probe.input], ["Independent record", probe.source],
                     ["Earlier value", count(probe.reference) ? probe.reference.toLocaleString("en-US") : null],
                     ["Recipe", basis.recipe], ["Settings", basis.settings], ["Check", basis.check]];
      return el("section", {class: "pilot-evidence", "data-pilot-step": "evidence", "aria-labelledby": "pilot-evidence-heading"},
        el("button", {type: "button", class: "pilot-back", "data-pilot-back": true}, "← Back to the predictions"),
        el("h3", {id: "pilot-evidence-heading", tabindex: "-1", text: probe.label}),
        probe.detail ? el("p", {text: probe.detail}) : null,
        el("dl", {class: "pilot-ledger"}, facts.filter(([, value]) => value !== null && value !== undefined).map(([key, value]) =>
          el("div", {}, el("dt", {text: key}), el("dd", {text: value})))),
        el("h4", {text: "What each explanation predicts here"}),
        el("ul", {class: "pilot-predictions"}, report.live.map(key =>
          el("li", {}, el("span", {text: index.hypotheses[key].label}), el("strong", {text: said(probe, probe.predict[key])})))));
    }

    function pilotStep(item, report) {
      const index = checkCase(item);
      if (state.evidence) return evidencePanel(item, index, index.probes[state.evidence], report);
      const block = el("section", {class: "pilot-step", "data-pilot-step": "pilot", "aria-labelledby": "pilot-pick-heading"},
        el("button", {type: "button", class: "pilot-back", "data-pilot-restart": true}, "← Back to the first decision"),
        el("h3", {id: "pilot-pick-heading", tabindex: "-1", text: "Which test can tell them apart?"}),
        el("p", {class: "pilot-budget", text: `Budget: ${item.budget} ${item.units}. Pick one to see what each explanation predicts for it.`}));
      block.append(el("div", {class: "pilot-options", role: "group", "aria-label": "Pilots on offer"}, offers(item, report).map(pilot => {
        const row = offer(item, report, pilot.id).row;
        return el("button", {type: "button", "data-pilot-option": pilot.id, "aria-pressed": String(state.pilot === pilot.id)},
          el("span", {class: "pilot-option-name", text: pilot.label}),
          el("span", {class: "pilot-option-cost", text: `${pilot.cost} ${item.units}`}),
          el("span", {class: "pilot-option-verdict", "data-verdict": row.settles ? "settles" : "gap"},
            state.pilot === pilot.id ? (row.settles ? "Can settle it" : "Cannot settle it") : ""));
      })));
      const made = report.design;
      if (made && made.probes.length) {
        const priced = item.probes.filter(probe => count(probe.cost) && !observationLimit(item, probe));
        block.append(el("details", {class: "pilot-story pilot-least"},
          el("summary", {text: `Why nothing under ${made.cost} ${item.units} can settle it`}),
          el("p", {text: made.proof}),
          el("div", {class: "pilot-matrix", role: "table", "aria-label": "What each explanation predicts for every priced observation"},
            el("div", {role: "row", class: "pilot-matrix-head"}, el("span", {role: "columnheader", text: "Observation"}),
              report.live.map(name => el("span", {role: "columnheader", text: index.hypotheses[name].label}))),
            priced.map(probe => {
              const same = report.live.every(name => !report.live.some(other => other !== name
                && exclusive(probe.predict[name], probe.predict[other], probe.reference)));
              return el("div", {role: "row", "data-in-test": String(made.probes.includes(probe.id)), "data-tells": String(!same)},
                el("span", {role: "rowheader"}, el("b", {text: probe.label.replace(/^(Control|Witness): /, "").replace(/^./, first => first.toUpperCase())}),
                  el("small", {text: `${KIND_WORDS[probe.kind]} · ${probe.cost} ${item.units}` + (made.probes.includes(probe.id) ? " · in the least test" : "")})),
                report.live.map(name => el("span", {role: "cell", text: said(probe, probe.predict[name])})));
            }))));
      }
      if (state.pilot) {
        const {pilot, row} = offer(item, report, state.pilot);
        const verdict = row.settles
          ? (report.choice === pilot.id ? (pilot.id === DESIGNED
              ? "No pilot on offer settles the question for this little. This one is composed from the observations the case prices."
              : "This is the least expensive pilot on offer that can settle the question.")
                                         : "This can settle the question. A cheaper pilot on offer can too.")
          : row.gap;
        block.append(el("div", {class: "pilot-verdict", role: "status", "data-verdict": row.settles ? "settles" : "gap"},
          el("p", {class: "pilot-kicker", text: row.settles ? "Can settle it" : "Cannot settle it"}), el("p", {text: verdict}),
          pilot.note ? el("p", {class: "pilot-note", text: pilot.note}) : null));
        block.append(el("h4", {text: "Predictions, fixed before anything runs"}),
          el("ul", {class: "pilot-probes"}, pilot.probes.map(key => {
            const probe = index.probes[key];
            return el("li", {}, el("button", {type: "button", "data-pilot-evidence": key, "aria-label": `Inspect ${probe.label}`},
              el("span", {class: "pilot-probe-kind", text: KIND_WORDS[probe.kind]}),
              el("span", {class: "pilot-probe-name", text: probe.label.replace(/^(Control|Witness): /, "")}),
              el("span", {class: "pilot-probe-table"}, report.live.map(name => el("span", {},
                el("small", {text: index.hypotheses[name].label}), el("b", {text: said(probe, probe.predict[name])})))),
              el("span", {class: "pilot-probe-open", "aria-hidden": "true", text: "Inspect →"})));
          })));
        const worldNames = Object.keys(item.worlds || {});
        if (worldNames.length) block.append(el("button", {type: "button", class: "pilot-go", "data-pilot-seal": true},
          "Seal these predictions and see what came back"));
      } else if (report.state === "no_call") {
        block.append(el("div", {class: "pilot-verdict", role: "status", "data-verdict": "gap"},
          el("p", {class: "pilot-kicker", text: "No call"}), el("p", {text: report.reason})));
      }
      return block;
    }

    function findingStep(item, report) {
      const index = checkCase(item), receipt = receiptFor(item, state.pilot, state.world), pilot = offer(item, report, state.pilot).pilot;
      const label = key => index.hypotheses[key].label;
      const block = el("section", {class: "pilot-step", "data-pilot-step": "finding", "data-pilot-outcome": receipt.state,
                                   "aria-labelledby": "pilot-finding-heading"},
        el("button", {type: "button", class: "pilot-back", "data-pilot-repick": true}, "← Back to the pilots"),
        el("p", {class: "pilot-kicker", text: `${pilot.label} · ${pilot.cost} ${item.units}`}),
        el("h3", {id: "pilot-finding-heading", tabindex: "-1", text: STATE_WORDS[receipt.state]
          + (receipt.hypothesis ? ": " + label(receipt.hypothesis).replace(/^The /, "the ") : "")}));
      block.append(el("ul", {class: "pilot-returns"}, pilot.probes.map(key => {
        const probe = index.probes[key], value = receipt.observations[key];
        return el("li", {}, el("span", {text: probe.label}), el("strong", {text: value === undefined ? "not returned" : value.toLocaleString("en-US")}),
          el("small", {text: report.live.map(name => `${fits(probe.predict[name], value, probe.reference) ? "fits" : "rules out"} “${label(name)}”`).join(" · ")}));
      })));
      block.append(el("p", {class: "pilot-reason", text: receipt.reason}),
        el("p", {class: "pilot-next"}, el("strong", {text: "Next "}), receipt.next));
      if (receipt.reuse.length) block.append(el("h4", {text: "What still holds"}), el("ul", {class: "pilot-reuse"}, receipt.reuse.map(row =>
        el("li", {"data-reuse": row.action}, el("strong", {text: REUSE[row.action][0]}),
          el("span", {text: item.prior_results.find(entry => entry.id === row.id).label}),
          REUSE[row.action][1] ? el("small", {text: REUSE[row.action][1]}) : null))));
      const judged = judgedText(receipt, label);
      if (receipt.reuse.length && judged.length)
        block.append(el("p", {class: "pilot-note", "data-judged": true, text: judged.join(" ")}));
      /* A reversal is the whole return another explanation predicts. One changed observation alone is a mixed return. */
      if (receipt.reversal.length) block.append(el("h4", {text: "What would have reversed this"}), el("ul", {class: "pilot-reversal"},
        Array.from(new Set(receipt.reversal.map(row => row.hypothesis))).map(name => {
          const told = receipt.reversal.filter(row => row.hypothesis === name)
            .map(row => `${index.probes[row.probe].label} returning ${said(index.probes[row.probe], row.outcome)}`);
          return told.length === 1
            ? el("li", {text: `${told[0]} would point to “${label(name)}”.`})
            : el("li", {}, el("span", {text: `All of these together would point to “${label(name)}”:`}),
                el("ul", {}, told.map(words => el("li", {text: words}))),
                el("small", {text: "One of them alone would not. A mixed return is read on its own."}));
        })));
      if (receipt.uncovered.length) block.append(el("p", {class: "pilot-limit", text: "Where the evidence runs out: no witness covers "
        + receipt.uncovered.map(key => index.regions.find(region => region.id === key).label).join(", ") + "."}));
      const others = Object.keys(item.worlds).filter(key => key !== state.world);
      if (others.length) block.append(el("h4", {text: "The same test, a different return"}),
        el("div", {class: "pilot-worlds"}, others.map(key =>
          el("button", {type: "button", "data-pilot-world": key}, item.worlds[key].label))));
      const command = `./taos hpc pilot read examples/hpc/pilot/${item.id}.json --pilot ${pilot.id} --world ${state.world}`;
      block.append(el("div", {class: "pilot-receipt"},
        el("h4", {text: "Take this decision with you"}),
        el("p", {text: "The receipt holds the case fingerprint, the sealed predictions, what came back and this reading. It stays on your device. A colleague can check it below, or with the command."}),
        el("div", {class: "pilot-receipt-actions"},
          el("button", {type: "button", "data-pilot-export": true}, "Save the receipt")),
        el("p", {class: "pilot-status", role: "status", "data-pilot-status": true}),
        el("details", {class: "pilot-replay"}, el("summary", {text: "Reproduce it on your computer"}),
          el("p", {text: "In the downloaded project, with Python 3.9 or later and no network:"}),
          el("pre", {}, el("code", {text: command})),
          el("p", {}, "It prints this receipt fingerprint: ", el("code", {class: "pilot-sha", text: receipt.receipt_sha256})),
          pinned ? el("p", {}, pinned.cloneNode(true)) : repository ? el("p", {}, el("a", {href: repository}, "Get the project")) : null)));
      block.dataset.receipt = receipt.receipt_sha256;
      return block;
    }

    function render(focus) {
      const item = cases.find(entry => entry.id === state.item), report = plan(item);
      const parts = state.step === "first" ? firstStep(item, report) : state.step === "pilot" ? pilotStep(item, report) : findingStep(item, report);
      stage.replaceChildren(...[...header(item), parts, fields(item)].filter(Boolean));
      app.hidden = false;
      if (fallback) fallback.hidden = true;
      host.dataset.pilotCase = item.id;
      host.dataset.pilotStep = state.evidence ? "evidence" : state.step;
      if (focus) {
        const jump = focus === "heading" || focus === "title";
        const target = focus === "heading" ? parts.querySelector("h3") : focus === "title" ? stage.querySelector("#pilot-title") : app.querySelector(focus);
        if (target) target.focus({preventScroll: !jump});
        if (jump) {
          const top = host.getBoundingClientRect().top;
          if (top < 0 || top > innerHeight * 0.6) host.scrollIntoView({block: "start", behavior: "auto"});
        }
      }
      if (state.step === "finding") {
        const key = state.item + "/" + state.pilot + "/" + state.world;
        if (announced !== key) { announced = key; milestone("finding"); }
      }
    }

    app.addEventListener("click", event => {
      const button = event.target.closest("button");
      if (!button || !app.contains(button)) return;
      const data = button.dataset, item = cases.find(entry => entry.id === state.item);
      if (data.pilotCase) go(Object.assign(fresh(), {item: data.pilotCase}), "title");
      else if (data.pilotFirst) go({first: data.pilotFirst}, '[data-pilot-first="' + data.pilotFirst + '"]');
      else if ("pilotContinue" in data) go({step: "pilot", pilot: state.pilot || null});
      else if ("pilotRestart" in data) go({step: "first", evidence: null});
      else if (data.pilotOption) go({pilot: data.pilotOption}, '[data-pilot-option="' + data.pilotOption + '"]');
      else if (data.pilotEvidence) go({evidence: data.pilotEvidence});
      else if ("pilotBack" in data) go({evidence: null}, '[data-pilot-evidence="' + state.evidence + '"]');
      else if ("pilotRepick" in data) go({step: "pilot", evidence: null});
      else if ("pilotSeal" in data) {
        milestone("prediction");
        go({step: "finding", world: Object.keys(item.worlds)[0], evidence: null});
      } else if (data.pilotWorld) go({world: data.pilotWorld});
      else if ("pilotExport" in data) {
        const receipt = receiptFor(item, state.pilot, state.world), status = app.querySelector("[data-pilot-status]");
        try {
          const link = el("a", {download: `hpc-pilot-receipt-${item.id}-${receipt.receipt_sha256.slice(0, 12)}.json`,
            href: URL.createObjectURL(new Blob([JSON.stringify(receipt, null, 2) + "\n"], {type: "application/json"}))});
          doc.body.append(link);
          link.click();
          link.remove();
          setTimeout(() => URL.revokeObjectURL(link.href), 1000);
          status.textContent = "Saved to your device. Nothing was sent.";
          milestone("receipt");
        } catch (_) { status.textContent = "This browser could not save the file. Use the command below instead."; }
      }
    });

    app.addEventListener("change", event => {
      const input = event.target.closest("[data-pilot-import]");
      if (!input || !input.files || !input.files[0]) return;
      const file = input.files[0], status = app.querySelector("[data-pilot-verdict]");
      const say = (words, verdict) => { status.textContent = words; status.dataset.verdict = verdict || "refused"; input.value = ""; };
      if (file.size > LIMIT) return say("Choose a receipt of at most 1 MiB.");
      file.text().then(content => {
        let receipt;
        try { receipt = parse(content); } catch (error) {
          return say(error instanceof PilotError ? error.message + " Ask for the original file."
            : "That file is not JSON. Choose a receipt saved from this page or printed by the command.");
        }
        const item = cases.find(entry => isObject(receipt) && isObject(receipt.case) && entry.id === receipt.case.id);
        if (!item) return say("This page carries " + cases.map(entry => entry.id).join(", ") + ". For another case, run ./taos hpc pilot verify in the project.");
        const report = verify(receipt, item), heading = {reproduced: "Reproduced", changed: "The case changed", altered: "Altered", unreadable: "Unreadable"}[report.status];
        say(heading + ". " + report.message + (report.recorded.state ? " Recorded when written: " + STATE_WORDS[report.recorded.state]
          + (typeof report.recorded.hypothesis === "string" && item.hypotheses.some(entry => entry.id === report.recorded.hypothesis)
            ? " (" + item.hypotheses.find(entry => entry.id === report.recorded.hypothesis).label + ")" : "") + "." : ""), report.status);
        if (report.status === "reproduced") milestone("replayed");
      }, () => say("The file could not be read."));
    });

    addEventListener("popstate", event => {
      const restored = valid(event.state && event.state.wshPilot);
      state = restored || fresh();
      render("heading");
    });

    let stored = null;
    try { stored = valid(history.state && history.state.wshPilot) || valid(JSON.parse(sessionStorage.getItem("wsh-hpc-pilot"))); } catch (_) { /* start fresh */ }
    if (stored) state = stored;
    save(false);
    host.dataset.pilotState = "invited";
    render(null);
  }

  return {CASE, PLAN, RECEIPT, ENGINE, DESIGNED, canonical, sha256, digest, parse, portable, checkCase, plan, read, verify,
          exclusive, fits, seal, ledger, requirements, design, designProof, composed, mount, PilotError};
});
