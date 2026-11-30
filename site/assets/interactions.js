/* A new random key for each page load. No browser storage or full URLs are sent. */
(function () {
  "use strict";
  if (location.origin !== "https://whatstillholds.com" || navigator.globalPrivacyControl ||
      navigator.doNotTrack === "1" || !window.crypto || !crypto.randomUUID) return;

  if (document.currentScript?.hasAttribute("data-release")) return;

  const homePath = path => path === "/" || path === "/index.html";
  const evidencePath = path => path === "/evidence" || path.startsWith("/evidence/");
  const home = homePath(location.pathname);
  if (!home && !evidencePath(location.pathname)) return;
  const ref = document.referrer ? new URL(document.referrer) : null;
  const fromHome = ref && ref.origin === location.origin && homePath(ref.pathname);
  const fixture = params => params.get("report_check") === "1";
  const test = fixture(new URLSearchParams(location.search)) || (!home && fromHome && fixture(ref.searchParams));
  const key = crypto.randomUUID();
  const endpoint = "https://whatstillholds-interactions.just0131.workers.dev/v1";
  const HOME = 1, OFFER = 2, START = 4, RESULT = 8, LINK = 16, RESULT_LINK = 32;
  const EVIDENCE = 64, FROM_HOME = 128, WALKTHROUGH = 256;
  let flags = 0;

  function mark(bits) {
    if ((flags & bits) === bits) return;
    flags |= bits;
    fetch(endpoint, {method: "POST", body: key + "|" + flags + "|" + Number(Boolean(test)),
      mode: "cors", credentials: "omit", referrerPolicy: "no-referrer", keepalive: true}).catch(() => {});
  }
  function begin() {
    if (document.hidden || document.prerendering) return;
    mark(home ? HOME : EVIDENCE | (fromHome ? FROM_HOME : 0));
  }
  begin();
  document.addEventListener("visibilitychange", begin);
  document.addEventListener("prerenderingchange", begin);
  if (!home) return;

  // These roles are shared by releases even when the copy or layout changes.
  const role = (name, originalId) => document.querySelector('[data-reader="' + name + '"]') || document.getElementById(originalId);
  const start = role("play", "mind-start");
  const demo = role("example", "mind-demo");
  const outcome = role("conclusion", "swing-reading");
  const headline = role("headline", "mind-title");

  function onScreen(element, eligible, bits) {
    if (!element || !window.IntersectionObserver) return;
    let inView = false, timer = 0;
    function check() {
      clearTimeout(timer);
      if (!document.hidden && inView && eligible()) {
        timer = setTimeout(() => { if (!document.hidden && inView && eligible()) mark(bits); }, 1000);
      }
    }
    const io = new IntersectionObserver(entries => {
      inView = entries[entries.length - 1].intersectionRatio >= 0.5;
      check();
    }, {threshold: [0, 0.5]});
    io.observe(element);
    document.addEventListener("visibilitychange", check);
    if (demo) {
      const changes = new MutationObserver(check);
      changes.observe(demo, {attributes: true, attributeFilter: ["hidden"]});
      if (outcome) changes.observe(outcome, {attributes: true, attributeFilter: ["hidden"]});
    }
  }
  if (start && demo) onScreen(start, () => !start.hidden && demo.hidden, HOME | OFFER);
  if (demo && outcome) onScreen(headline, () => Boolean(flags & START) && !demo.hidden && !outcome.hidden, HOME | OFFER | START | RESULT);

  function action(event) {
    if (!event.isTrusted || event.defaultPrevented || document.hidden || event.button > 1) return;
    const target = event.target;
    if (!(target instanceof Element)) return;
    if (event.type === "click" && start && start.contains(target) && demo && !demo.hidden) mark(HOME | OFFER | START);
    if (event.type === "click" && target.closest(".stepnav button, .walk button")) mark(HOME | WALKTHROUGH);
    const link = target.closest("a[href]");
    if (!link) return;
    const dest = new URL(link.href);
    if (dest.origin !== location.origin || !evidencePath(dest.pathname)) return;
    const atResult = Boolean(flags & START) && outcome && !outcome.hidden && demo && !demo.hidden && outcome.contains(link);
    mark(HOME | LINK | (atResult ? RESULT | RESULT_LINK : 0));
  }
  document.addEventListener("click", action);
  document.addEventListener("auxclick", action);
}());

/* This contract is selected by the release stamp on the public V2 script tag. */
(function () {
  "use strict";
  const loader = document.currentScript;
  const release = loader?.dataset.release;
  const optedOut = () => navigator.globalPrivacyControl || navigator.doNotTrack === "1" || window.doNotTrack === "1";
  if (!/^[0-9a-f]{12}$/.test(release || "") || location.origin !== "https://whatstillholds.com" || optedOut()) return;

  const own = location.origin;
  const params = new URLSearchParams(location.search);
  const ref = document.referrer ? new URL(document.referrer) : null;
  const localRef = ref?.origin === own;
  const tag = params.get("report_check");
  const inherited = localRef && ref.searchParams.get("report_check") === "1";
  let test = tag === "1" || (tag !== "0" && inherited);
  // Only an explicitly labeled QA tab stores a boolean. Ordinary readers get no storage or session ID.
  try {
    if (tag === "0") sessionStorage.removeItem("wsh-report-check");
    else if (test) sessionStorage.setItem("wsh-report-check", "1");
    else test = sessionStorage.getItem("wsh-report-check") === "1";
  } catch (_) {}
  if (test) {
    // Retain the test marker across named tabs, middle-clicks and browsers with storage disabled.
    function carryTag(event) {
      const link = event.target.closest?.("a[href]");
      if (!link) return;
      const target = new URL(link.href);
      if (target.origin !== own || link.hasAttribute("download")) return;
      const sameTabFragment = link.getAttribute("href").startsWith("#") && !link.target &&
        event.type === "click" && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
      if (sameTabFragment) return;
      if (!(target.pathname.endsWith("/") || /\.html$/.test(target.pathname)) || target.searchParams.has("report_check")) return;
      target.searchParams.set("report_check", "1");
      link.href = target.href;
    }
    for (const name of ["click", "auxclick", "contextmenu"]) document.addEventListener(name, carryTag, true);
  } else if (loader.dataset.cfBeacon) {
    const beacon = document.createElement("script");
    beacon.src = "https://static.cloudflareinsights.com/beacon.min.js";
    beacon.dataset.cfBeacon = loader.dataset.cfBeacon;
    beacon.defer = true;
    document.head.append(beacon);
  }

  function surface(path) {
    const name = path.replace(/\/index\.html$/, "/").replace(/\/$/, "");
    if (!name) return "home";
    if (name === "/record.html") return "record";
    if (name === "/hpc" || name === "/decision") return name.slice(1);
    if (name === "/workflows/transit") return "transit";
    if (name.startsWith("/workflows/")) return "workflow";
    if (/^\/(evidence|studies)(\/|$)/.test(name)) return "evidence";
    if (name === "/exchange") return "exchange";
    return null;
  }

  function entryChannel() {
    if (localRef) return "internal";
    const tagged = (params.get("utm_source") || "").toLowerCase();
    if (["github", "youtube", "linkedin"].includes(tagged)) return tagged;
    if (!ref) return "direct_unknown";
    const host = ref.hostname.toLowerCase();
    const under = domain => host === domain || host.endsWith("." + domain);
    if (under("github.com")) return "github";
    if (under("youtube.com") || under("youtu.be")) return "youtube";
    if (under("linkedin.com") || under("lnkd.in")) return "linkedin";
    if (under("google.com") || under("bing.com") || under("duckduckgo.com")) return "search";
    return "other_referral";
  }

  const page = surface(location.pathname);
  if (!page || !window.crypto?.randomUUID) return;
  const key = crypto.randomUUID();
  const entry = entryChannel();
  const layout = matchMedia("(max-width:820px)").matches ? "compact" : "wide";
  const endpoint = "https://whatstillholds-interactions.just0131.workers.dev/v1";
  const OPEN=1, OFFER=2, START=4, CHECKPOINT=8, FINISH=16, PROOF=32, ZIP=64, FEEDBACK=128;
  const FILM_PLAY=256, FILM_END=512, SETUP=1024, PACKET=2048, BUILD=4096, CHECK=8192;
  const CASE=16384, SHEET=32768, REFERENCE=65536, CONTINUE=131072, FILM_OFFER=262144;
  const JOURNEY=524288, ENTRY=1048576, QUESTION=2097152, CHOICE_VISIBLE=4194304, HPC_LINK=8388608;
  const PREDICTION=16777216, FINDING=33554432, RECEIPT=67108864, REPLAYED=134217728;
  const decision = page === "home" || page === "decision";
  const extended = decision || page === "hpc";
  const v4 = loader.dataset.readerProtocol === "4";
  const v4Home = v4 && page === "home";
  const v4Hpc = v4 && page === "hpc";
  const batchEntry = v4Hpc && document.querySelector('.hpc-entry-line a[href^="#"]');
  // Keep the prior 28-bit event mask intact. The upper mask is another small bitset in an exact integer.
  const V4_UNIT = 2 ** 28;
  const V4_LOAD=1, V4_INVITE=2, V4_ENTRY=4, V4_ACTION=8, V4_OUTCOME=16, V4_EVIDENCE=32;
  const V4_RETURN=64, V4_CLI=128, V4_SOURCE=256, V4_GITHUB=512, V4_PROOF=1024, V4_OUTCOME_VISIBLE=2048;
  const EVIDENCE_AVAILABLE=4096, CAMPAIGN_EVIDENCE=8192, TARGET_AVAILABLE=16384, TARGET_VISIBLE=32768;
  const REPORT_VISIBLE=65536, REPORT_AFTER_ENTRY=131072;
  const CAMPAIGN_SOURCE_AVAILABLE=262144, CAMPAIGN_SOURCE=524288;
  const PRACTICE_VISIBLE=2**20, PRACTICE_CHANGE=2**21, PRACTICE_CHECK=2**22;
  const PRACTICE_REPAIR_OFFER=2**23, PRACTICE_REPAIR=2**24;
  // Positions 20 and 21 are interpreted separately on the HPC and home surfaces.
  const BATCH_PACKET_HELP=2**20, BATCH_REVIEW_OPENED=2**21;
  let version = v4 ? 4 : extended ? 3 : 2;
  let flags = 0, milestones = 0, observeOutcome, observeAfterEntry;
  function mark(bits, step = 0) {
    if (optedOut() || document.hidden || document.prerendering) return;
    const legacy = OPEN | bits | (extended ? JOURNEY : 0);
    const extra = v4 ? V4_LOAD | step : 0;
    if ((flags & legacy) === legacy && (version !== 4 || (milestones & extra) === extra)) return;
    flags |= legacy;
    const firstOutcome = (extra & V4_OUTCOME) && !(milestones & V4_OUTCOME);
    const firstReportEntry = v4Hpc && (extra & V4_ENTRY) && !(milestones & V4_ENTRY);
    milestones |= extra;
    if (firstOutcome) observeOutcome?.();
    if (firstReportEntry) observeAfterEntry?.();
    // Complete snapshots merge by page key, including when requests complete out of order.
    const sent = flags, sentMilestones = milestones;
    const current = () => flags === sent && milestones === sentMilestones;
    function send(retryLeft) {
      if (optedOut() || !current()) return;
      const attempted = version;
      const mask = attempted === 4 ? sent + V4_UNIT * sentMilestones
        : attempted === 3 ? sent : sent & (JOURNEY - 1);
      const body = [attempted, key, release, page, entry, layout, Number(test), mask].join("|");
      const options = {method:"POST", body, credentials:"omit", mode:"cors", referrerPolicy:"no-referrer", keepalive:true};
      const retry = () => { if (retryLeft) send(false); };
      fetch(endpoint, options).then(response => {
        if (response.status === 400 && current() && version === attempted) {
          if (attempted === 4 && response.headers?.get("X-Reader-V4") !== "1") {
            version = extended ? 3 : 2;
            send(false);
          } else if (attempted === 3 && response.headers?.get("X-Reader-Protocol") !== "3") {
            version = 2;
            send(false);
          }
        } else if (response.status >= 500) retry();
      }, retry);
    }
    send(true);
  }
  function opened() { mark(OPEN); }
  opened();
  document.addEventListener("visibilitychange", opened);
  document.addEventListener("prerenderingchange", opened);

  function exposure(selector, bit) {
    const element = document.querySelector(selector);
    if (!element || !window.IntersectionObserver) return;
    let visible = false, timer;
    const observe = new IntersectionObserver(entries => {
      visible = entries[entries.length - 1].intersectionRatio >= .5;
      arm();
    }, {threshold:[0, .5]});
    function arm() {
      clearTimeout(timer);
      if (visible && !document.hidden && !document.prerendering) timer = setTimeout(() => {
        if (visible && !document.hidden && element.isConnected && element.getClientRects().length) {
          mark(bit);
          observe.disconnect();
          document.removeEventListener("visibilitychange", arm);
        }
      }, 1000);
    }
    observe.observe(element);
    document.addEventListener("visibilitychange", arm);
  }
  const sheet = page === "hpc" && document.querySelector("[data-run-sheet] [data-result]");
  if (sheet) new MutationObserver(() => {
    if (!sheet.hidden && sheet.getClientRects().length &&
        sheet.closest("[data-run-sheet]").querySelector('[name="reuse"]')?.value === "new") mark(SHEET);
  }).observe(sheet, {attributes:true, attributeFilter:["hidden"]});
  if (decision) exposure("#switch #build", OFFER);
  // These observations describe the opening question. A fast choice records START independently.
  function openingExposure(selector, bit, milliseconds) {
    if (!window.IntersectionObserver) return;
    const header = document.querySelector("header.reading-header");
    const inset = Math.ceil(header?.getBoundingClientRect().height || 0);
    const pending = new Map();
    const seen = new Set();
    function eligible(element) {
      if (document.hidden || document.prerendering || (flags & (START | bit)) ||
          !element.isConnected || element.disabled || element.closest("[hidden]")) return false;
      return element.checkVisibility ? element.checkVisibility({checkOpacity:true, checkVisibilityCSS:true})
        : Boolean(element.getClientRects().length);
    }
    function arm(element) {
      clearTimeout(pending.get(element));
      if (seen.has(element) && eligible(element)) pending.set(element, setTimeout(() => {
        if (seen.has(element) && eligible(element)) {
          mark(bit, v4Home && bit === CHOICE_VISIBLE ? V4_INVITE : 0);
          observer.disconnect();
          document.removeEventListener("visibilitychange", visibilityChanged);
          pending.forEach(clearTimeout);
        }
      }, milliseconds));
    }
    function visibilityChanged() { seen.forEach(arm); }
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (entry.intersectionRatio >= .5) seen.add(entry.target);
        else seen.delete(entry.target);
        arm(entry.target);
      }
    }, {threshold:[0, .5], rootMargin:"-" + inset + "px 0px 0px 0px"});
    document.querySelectorAll(selector).forEach(element => observer.observe(element));
    document.addEventListener("visibilitychange", visibilityChanged);
  }
  if (decision) {
    openingExposure("#tryh", QUESTION, 250);
    openingExposure("#switch button", CHOICE_VISIBLE, 1000);
  }
  if (page === "hpc") document.addEventListener("wsh:hpc-pilot", event => {
    if (event.detail === "prediction") mark(PREDICTION);
    if (event.detail === "finding" && (flags & PREDICTION))
      mark(FINDING, milestones & V4_ACTION ? V4_OUTCOME : 0);
    if (event.detail === "receipt" && (flags & FINDING)) mark(RECEIPT);
    if (event.detail === "replayed") mark(REPLAYED);
  });

  function visibleControl(element) {
    if (!element?.isConnected || element.disabled || element.closest("[hidden]")) return false;
    for (let closed = element.closest("details:not([open])"); closed;
         closed = closed.parentElement?.closest("details:not([open])")) {
      if (!closed.querySelector(":scope > summary")?.contains(element)) return false;
    }
    return element.checkVisibility ? element.checkVisibility({checkOpacity:true, checkVisibilityCSS:true})
      : Boolean(element.getClientRects().length);
  }

  function v4Exposure(selector, bit, prior = 0, stop = 0) {
    if (!window.IntersectionObserver) return;
    const seen = new Map();
    const timers = new Map();
    const top = Math.ceil(document.querySelector("header.reading-header")?.getBoundingClientRect().height || 0);
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!seen.has(entry.target)) continue;
        seen.set(entry.target, entry.intersectionRatio >= .5);
        arm(entry.target);
      }
    }, {threshold:[0, .5], rootMargin:"-" + top + "px 0px 0px 0px"});

    function eligible(element) {
      return seen.get(element) && !optedOut() && !document.hidden && !document.prerendering &&
        (milestones & prior) === prior && !(milestones & stop) && visibleControl(element);
    }
    function cancel(element) {
      clearTimeout(timers.get(element));
      timers.delete(element);
    }
    function arm(element) {
      cancel(element);
      if (eligible(element)) timers.set(element, setTimeout(() => {
        if (!eligible(element)) return;
        mark(0, bit);
        observer.disconnect();
        changes?.disconnect();
        document.removeEventListener("visibilitychange", armAll);
        document.removeEventListener("prerenderingchange", armAll);
        timers.forEach(clearTimeout);
        timers.clear();
        seen.clear();
      }, 1000));
    }
    function armAll() { for (const element of seen.keys()) arm(element); }
    function refresh() {
      const targets = new Set(typeof selector === "string" ? document.querySelectorAll(selector) : [selector]);
      for (const element of seen.keys()) {
        if (targets.has(element)) continue;
        observer.unobserve(element);
        seen.delete(element);
        cancel(element);
      }
      for (const element of targets) {
        if (seen.has(element)) continue;
        seen.set(element, false);
        observer.observe(element);
      }
    }
    const changes = window.MutationObserver && new MutationObserver(refresh);
    changes?.observe(document.body, {subtree:true, childList:true});
    document.addEventListener("visibilitychange", armAll);
    document.addEventListener("prerenderingchange", armAll);
    refresh();
    return armAll;
  }

  if (v4Home || v4Hpc) {
    if (!v4Home) v4Exposure("[data-pilot-first]", V4_INVITE, 0, V4_ACTION);
    observeOutcome = v4Exposure(v4Home ? "#second .hand" : "#pilot-finding-heading",
      V4_OUTCOME_VISIBLE, V4_OUTCOME);
    document.addEventListener("click", event => {
      if (!event.isTrusted || event.defaultPrevented || document.hidden) return;
      const first = v4Home ? !(flags & START) && event.target.closest?.("#switch #build, #switch #check")
        : event.target.closest?.("[data-pilot-first], [data-pilot-seal]");
      if (first) mark(0, V4_ACTION);
    }, true);
    if (!v4Home) document.addEventListener("wsh:reader-v4", event => {
      if (event.target !== document) return;
      if (event.detail === "outcome" && milestones & V4_ACTION) mark(0, V4_OUTCOME);
      if (event.detail === "evidence") mark(0, V4_EVIDENCE);
      if (event.detail === "return") mark(0, V4_RETURN);
    });
  }
  const practice = v4Home && document.querySelector("#standing-board");
  if (practice) {
    v4Exposure("#standing-board [data-input]", PRACTICE_VISIBLE, 0, PRACTICE_CHANGE);
    let pending;
    practice.addEventListener("click", event => {
      pending = undefined;
      if (!event.isTrusted || event.defaultPrevented || event.detail > 1 || document.hidden) return;
      const button = event.target.closest?.("button");
      if (!visibleControl(button)) return;
      const card = button.closest(".sb-result");
      const act = button.hasAttribute("data-input") ? "change" : button.dataset.act;
      const before = act === "change" ? button.getAttribute("aria-pressed") : card?.dataset.state;
      const action = {act, before, button, card};
      pending = action;
      setTimeout(() => { if (pending === action) pending = undefined; }, 0);
    }, true);
    practice.addEventListener("standing-board", event => {
      const action = pending;
      pending = undefined;
      if (event.target !== practice || !action || event.detail?.act !== action.act) return;
      const {act, before, button, card} = action;
      const after = card?.dataset.state;
      const pressed = button.getAttribute("aria-pressed");
      if (act === "change" && ((before === "true" && pressed === "false") ||
                               (before === "false" && pressed === "true"))) {
        mark(0, PRACTICE_CHANGE);
      } else if (act === "check" && (milestones & PRACTICE_CHANGE) && before === "stale" &&
                 (after === "holds" || after === "fails")) {
        const offered = after === "fails" && visibleControl(card.querySelector('[data-act="redo"]'));
        mark(0, PRACTICE_CHECK | (offered ? PRACTICE_REPAIR_OFFER : 0));
      } else if (act === "redo" && (milestones & PRACTICE_REPAIR_OFFER) && before === "fails" && after === "holds") {
        mark(0, PRACTICE_REPAIR);
      }
    });
  }
  const campaignExample = "details[data-record-example]";
  const campaignTarget = campaignExample + " [data-campaign-target]";
  const campaignSource = campaignExample + ' a[href*="/examples/hpc/gpu/"]';
  if (v4Hpc) {
    // The file reader emits these stages only after a trusted selection.
    document.addEventListener("wsh:hpc-batch", event => {
      if (event.target !== document) return;
      if (event.detail === "packet-help") mark(0, BATCH_PACKET_HELP);
      if (event.detail === "review-opened") mark(0, BATCH_REVIEW_OPENED);
    });
    const target = batchEntry && document.getElementById(batchEntry.hash.slice(1));
    const heading = target?.matches("h1,h2,h3,h4") ? target : target?.querySelector("h2,h3,h4");
    if (heading) {
      v4Exposure(heading, REPORT_VISIBLE);
      observeAfterEntry = v4Exposure(heading, REPORT_VISIBLE | REPORT_AFTER_ENTRY, V4_ENTRY);
    }
    v4Exposure(campaignTarget, TARGET_AVAILABLE | TARGET_VISIBLE);
    const available = () => {
      let steps = 0;
      if (visibleControl(document.querySelector(campaignExample + " > summary"))) steps |= EVIDENCE_AVAILABLE;
      if (visibleControl(document.querySelector(campaignTarget))) steps |= TARGET_AVAILABLE;
      if (Array.from(document.querySelectorAll(campaignSource)).some(visibleControl)) steps |= CAMPAIGN_SOURCE_AVAILABLE;
      if (steps) mark(0, steps);
    };
    const example = document.querySelector(campaignExample);
    if (example) {
      const changes = new MutationObserver(available);
      changes.observe(example, {subtree:true, childList:true, attributes:true, attributeFilter:["open","hidden"]});
      for (let parent = example.parentElement?.closest("details"); parent;
           parent = parent.parentElement?.closest("details")) {
        changes.observe(parent, {attributes:true, attributeFilter:["open","hidden"]});
      }
    }
    document.addEventListener("visibilitychange", available);
    document.addEventListener("prerenderingchange", available);
    available();
  }
  if (page === "record") exposure("#mind-start", OFFER);
  if (page === "hpc") exposure('[data-stage="plan"] [data-go="returned"]', OFFER);
  const video = document.querySelector("video#preview-film");
  if (page === "home" && video) {
    exposure(".film-play", FILM_OFFER);
    video.addEventListener("playing", () => { if (!video.paused) mark(FILM_OFFER | FILM_PLAY); });
    video.addEventListener("ended", () => { if (video.ended) mark(FILM_OFFER | FILM_PLAY | FILM_END); });
  }

  const shown = selector => {
    const el = document.querySelector(selector);
    return Boolean(el && !el.closest("[hidden]") && el.getClientRects().length);
  };
  // The story advances on timers as well as clicks and can replace its controls on Back.
  const story = decision && document.querySelector(".visitor-story");
  function readStory() {
    if (!story || !(flags & START) || document.hidden) return;
    if (shown("#stakes") || shown("#track .wrong")) mark(CHECKPOINT);
    if ((flags & CHECKPOINT) && story.dataset.ref === "1" && shown("#meter")) mark(REFERENCE);
    if ((flags & REFERENCE) && shown("#after"))
      mark(FINISH, v4Home && (milestones & V4_ACTION) ? V4_OUTCOME : 0);
  }
  if (story) {
    const changes = new MutationObserver(() => {
      readStory();
      if (flags & FINISH) changes.disconnect();
    });
    changes.observe(story, {subtree:true, childList:true, attributes:true,
      attributeFilter:["hidden", "class", "data-ref"]});
    document.addEventListener("visibilitychange", readStory);
  }
  function controls(target) {
    if (decision && target.closest("#try")) {
      const btn = target.closest("button");
      if (btn && !(flags & START) && ["build", "check"].includes(btn.id) && shown("#recap"))
        mark(OFFER | START | (btn.id === "build" ? BUILD : CHECK));
      readStory();
    }
    if (page === "decision" && target.closest(".rd-case.is-done .rd-choices button")) mark(CASE);
    if (page === "record" && target.closest("#mind-start, #guide-next")) {
      const step = document.querySelector("#architecture-cover")?.dataset.guideStep;
      if (step === "1") mark(OFFER | START);
      if (step === "2" && flags & START) mark(CHECKPOINT);
      if (step === "3" && flags & CHECKPOINT) mark(FINISH);
    }
    if (page === "hpc") {
      const step = target.closest("[data-hpc-board] [data-go]")?.dataset.go;
      if (step === "returned" && shown('[data-stage="returned"]')) mark(OFFER | START);
      if (step === "checked" && flags & START && shown('[data-stage="checked"]')) mark(CHECKPOINT);
      if (step === "resolved" && flags & CHECKPOINT && shown('[data-stage="resolved"]')) mark(FINISH);
    }
  }
  function action(event) {
    if (!event.isTrusted || event.defaultPrevented || document.hidden || event.button > 1 ||
        (event.type === "auxclick" && event.button !== 1)) return;
    const target = event.target;
    if (!(target instanceof Element)) return;
    if (event.type === "click") {
      controls(target);
      if (batchEntry && target.closest(".hpc-entry-line a") === batchEntry) mark(0, V4_ENTRY);
      if (v4) {
        const details = target.closest("summary")?.parentElement;
        const command = details?.matches("details.pilot-replay, details[data-reader-v4-cli], details.recorded-steps") ||
          (v4Home && details?.matches("#start .reading-start details.reading-drawer"));
        const campaign = v4Hpc && details?.matches(campaignExample);
        if ((command || campaign) && !details.open) setTimeout(() => {
          if (details.open && details.isConnected)
            mark(0, (command ? V4_CLI : 0) | (campaign ? EVIDENCE_AVAILABLE | CAMPAIGN_EVIDENCE : 0));
        }, 0);
        if (v4Home && (milestones & V4_OUTCOME) && target.closest("#back, #replay") && !shown("#after"))
          mark(0, V4_RETURN);
        if (page === "hpc" && target.closest("[data-pilot-evidence]") &&
            document.querySelector(".pilot-evidence[data-pilot-step='evidence']")) mark(0, V4_EVIDENCE);
        if (page === "hpc" && target.closest("[data-pilot-back], [data-pilot-repick], [data-pilot-restart]"))
          mark(0, V4_RETURN);
      }
    }
    const link = target.closest("a[href]");
    if (!link) return;
    const dest = new URL(link.href);
    const github = dest.origin === "https://github.com" &&
      /^\/JustinBen0131\/ThesisAnalysisOS(?:\/|$)/i.test(dest.pathname);
    if (github && dest.pathname === "/JustinBen0131/ThesisAnalysisOS/issues/new" && page === "exchange") mark(FEEDBACK);
    if (github && v4) mark(0, V4_GITHUB);
    if (dest.origin !== own) return;
    if (v4Hpc && link.matches(campaignSource)) mark(0, CAMPAIGN_SOURCE_AVAILABLE | CAMPAIGN_SOURCE);
    if (page === "home" && surface(dest.pathname) === "home" && dest.hash === "#try") mark(ENTRY, V4_ENTRY);
    if (page === "home" && surface(dest.pathname) === "hpc") mark(HPC_LINK, V4_ENTRY);
    if (decision && flags & FINISH && link.closest("#after, #second .onward")) mark(CONTINUE);
    if (/^\/(evidence|studies|records)(\/|$)/.test(dest.pathname) &&
        (dest.pathname !== location.pathname || dest.hash && dest.hash !== location.hash)) mark(PROOF, V4_PROOF);
    if (/^\/source\/thesisanalysisos-[a-f0-9]{7,40}\.zip$/.test(dest.pathname)) mark(ZIP, V4_SOURCE);
    if (surface(dest.pathname) === "home" && ["#start", "#run"].includes(dest.hash)) mark(SETUP);
    if (page === "transit" && dest.pathname === "/workflows/transit/handoff.txt") mark(PACKET);
  }
  document.addEventListener("click", action);
  document.addEventListener("auxclick", action);
}());
