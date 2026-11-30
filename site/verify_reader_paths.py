"""Exercise the built homepage and compare the browser's HPC decisions with the public CLI."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from verify_hpc_planner import installed_browser, run_browser


HARNESS = """<!doctype html><meta charset="utf-8"><title>Research decision checks</title>
<style>body{margin:0}iframe{display:block;border:0}</style>
<script type="module">
const cases = [];
function check(name, ok) {
  if (!ok) throw new Error(name);
  cases.push(name);
}
async function waitFor(test, message = "The decision did not reach its next step.") {
  const limit = performance.now() + 3500;
  while (!test()) {
    if (performance.now() > limit) throw new Error(message);
    await new Promise(resolve => setTimeout(resolve, 25));
  }
}
function doubleText(doc) {
  const view = doc.defaultView;
  const rootSize = parseFloat(view.getComputedStyle(doc.documentElement).fontSize);
  const nodes = [...doc.body.querySelectorAll("*")].filter(el => el instanceof view.HTMLElement &&
    !["SCRIPT","STYLE","NOSCRIPT"].includes(el.tagName) &&
    [...el.childNodes].some(node => node.nodeType === 3 && node.textContent.trim()));
  const sizes = nodes.map(el => [el, parseFloat(view.getComputedStyle(el).fontSize)]);
  doc.documentElement.style.setProperty("font-size", (rootSize * 2) + "px", "important");
  sizes.forEach(([el, size]) => el.style.setProperty("font-size", size * 2 + "px", "important"));
}
async function checkPage(width, height) {
  const frame = document.createElement("iframe");
  frame.width = width; frame.height = height;
  const ready = new Promise(resolve => { frame.onload = resolve; });
  frame.src = "site/index.html";
  document.body.append(frame);
  await ready;
  const doc = frame.contentDocument, view = frame.contentWindow;
  const get = selector => doc.querySelector(selector);
  const bounds = selector => get(selector).getBoundingClientRect();
  const label = width + " pixels: ";
  try {
    await waitFor(() => get("#stage")?.dataset.live);
    await doc.fonts.ready;
    const entries = [".decision-entry", ".hpc-entry"];
    const entriesVisible = () => entries.every(selector => {
      const rect = bounds(selector);
      return rect.height >= 44 && rect.top >= 0 && rect.bottom <= height;
    });
    await waitFor(entriesVisible, label + "the two entrance links never fit on the first screen");
    check(label + "decision and HPC entrances visible", entriesVisible());
    if (width <= 640) check(label + "the homepage brand has a full touch target",
                            bounds("header .brand").height >= 44);
    check(label + "HPC entrance resolves to the public case", get(".hpc-entry").pathname.endsWith("/hpc/"));
    get(".decision-entry").click();
    await waitFor(() => view.location.hash === "#try" && bounds("#try").top < 150);
    // A fragment navigation may still be scrolling after the hash changes.
    let previous = view.scrollY;
    await new Promise(resolve => setTimeout(resolve, 100));
    while (view.scrollY !== previous) {
      previous = view.scrollY;
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    const buttonRects = ["#build", "#check"].map(bounds);
    check(label + "both named choices fit below the sticky header",
          buttonRects.every(r => r.top >= bounds("header.reading-header").bottom && r.bottom <= height && r.height >= 44));
    check(label + "first choice is fully opaque and enabled",
          view.getComputedStyle(get("#switch")).opacity === "1" && !get("#build").disabled && !get("#check").disabled);
    if (width === 375) {
      doubleText(doc);
      check(label + "double text reflows without horizontal page scrolling", doc.documentElement.scrollWidth <= width);
      get(".reading-menu summary").click();
      const github = get('.reading-menu a[href^="https://github.com/"]');
      check(label + "menu exposes GitHub at double text size",
            github.getBoundingClientRect().width > 0 && github.getBoundingClientRect().right <= width);
      get(".reading-menu summary").click();
    }
    get("#check").click();
    await waitFor(() => !get("#recap").hidden);
    check(label + "choice advances the real story", get("#switch").hidden && get("#recap").textContent.trim());
    // The return journey: after a reload the answer and the card being read are still there.
    const place = () => frame.contentDocument.querySelector("[data-decision-stop]");
    await waitFor(() => place()?.dataset.decisionStop === "1");
    // The browser's Back steps to the stop before, in place, and Forward returns.
    const before = frame.contentWindow.scrollY;
    frame.contentWindow.history.back();
    await waitFor(() => place()?.dataset.decisionStop === "0");
    check(label + "the browser's Back returns to the stop before, in place",
          Math.abs(frame.contentWindow.scrollY - before) <= 2 && frame.contentWindow.location.pathname.endsWith("index.html"));
    frame.contentWindow.history.forward();
    await waitFor(() => place()?.dataset.decisionStop === "1");
    // The source drawer, once opened, is part of the kept place.
    const drawer = () => frame.contentDocument.querySelector("#try details.inspect");
    drawer().open = true;
    await waitFor(() => frame.contentWindow.history.state?.decision?.open === true);
    const back = new Promise(resolve => { frame.onload = resolve; });
    frame.contentWindow.location.reload();
    await back;
    await waitFor(() => place()?.dataset.decisionStop === "1");
    check(label + "a reload keeps the answer and the card being read",
          place().dataset.decisionRestored === "true" && frame.contentDocument.querySelector("#switch").hidden &&
          Boolean(frame.contentDocument.querySelector("#recap").textContent.trim()));
    // The rebuilt place takes no keyboard focus: the next Tab starts where a fresh page load starts.
    // Focus is where a fresh load of the same address puts it: the page, or the part the address names.
    const held = frame.contentDocument.activeElement, named = frame.contentWindow.location.hash.slice(1);
    const untouched = held === frame.contentDocument.body || (Boolean(named) && held.id === named);
    check(label + "a rebuilt place takes no keyboard focus" +
          (untouched ? "" : " (focus is on " + held.tagName + "#" + held.id + ", address names #" + named + ")"), untouched);
    check(label + "a reload keeps the source drawer open", drawer().open === true);
  } finally { frame.remove(); }
}
async function checkHpc() {
  const expected = await (await fetch("expected.json")).json();
  const frame = document.createElement("iframe");
  frame.width = 320; frame.height = 568;
  const ready = new Promise(resolve => { frame.onload = resolve; });
  frame.src = "site/hpc/";
  document.body.append(frame);
  await ready;
  const doc = frame.contentDocument, view = frame.contentWindow;
  const get = selector => doc.querySelector(selector);
  const events = [];
  doc.addEventListener("wsh:hpc-pilot", event => events.push(event.detail));
  try {
    await waitFor(() => get('[data-hpc-pilot][data-pilot-step="first"]'));
    await doc.fonts.ready;
    await new Promise(resolve => view.requestAnimationFrame(() => view.requestAnimationFrame(resolve)));
    const choices = [...doc.querySelectorAll("[data-pilot-first]")].map(button => button.getBoundingClientRect());
    const headerBottom = get("header.reading-header").getBoundingClientRect().bottom;
    const positions = choices.map(box => [Math.round(box.top), Math.round(box.bottom)]);
    check("All three HPC decisions fit on a 320 by 568 phone at entry " + JSON.stringify(positions),
          choices.length === 3 && choices.every(box => box.top >= headerBottom &&
                                                     box.bottom <= view.innerHeight && box.height >= 44));
    check("The way back from HPC has a full touch target",
          get(".story-return a").getBoundingClientRect().height >= 44);
    const importer = get("[data-pilot-import]");
    check("A reviewer can reach the receipt verifier before playing the case", Boolean(importer));
    const disclosure = importer.closest("details");
    if (disclosure && !disclosure.open) disclosure.querySelector("summary").click();
    function importFile(object) {
      const transfer = new view.DataTransfer();
      transfer.items.add(new view.File([JSON.stringify(object)], "pilot.json", {type:"application/json"}));
      importer.files = transfer.files;
      importer.dispatchEvent(new view.Event("change", {bubbles:true}));
    }
    const status = () => get("[data-pilot-verdict]").textContent;
    importFile({...expected["true-null"], next:"changed after the handoff"});
    await waitFor(() => status().includes("Altered"));
    check("An altered receipt cannot count as a successful replay", !events.includes("replayed"));
    importFile(expected["true-null"]);
    await waitFor(() => status().includes("Reproduced"));
    check("Importing the CLI receipt records only a replay", events.join(",") === "replayed");
    if (disclosure?.open) disclosure.querySelector("summary").click();
    get('[data-pilot-first="test"]').click();
    get("[data-pilot-continue]").click();
    get('[data-pilot-option="both-witnesses"]').click();
    get('[data-pilot-evidence="witness-60-70"]').click();
    check("The witness can be examined and the chosen pilot recovered", Boolean(get("[data-pilot-back]")));
    get("[data-pilot-back]").click();
    get("[data-pilot-seal]").click();
    check("The prediction is committed before the finding opens",
          events.slice(-2).join(",") === "prediction,finding");
    for (const world of ["stale","true-null","half-widened","control-moved"]) {
      if (world !== "stale") get('[data-pilot-world="' + world + '"]').click();
      check(world + " has the same complete receipt as the CLI", get("[data-receipt]").dataset.receipt === expected[world].receipt_sha256);
    }
  } finally { frame.remove(); }
}
async function checkLandscapeNavigation() {
  const frame = document.createElement("iframe");
  frame.width = 844; frame.height = 390;
  const ready = new Promise(resolve => { frame.onload = resolve; });
  frame.src = "site/index.html";
  document.body.append(frame);
  try {
    await ready;
    const arrived = new Promise(resolve => { frame.onload = resolve; });
    frame.contentDocument.querySelector(".hpc-entry").click();
    await arrived;
    const doc = frame.contentDocument;
    await doc.fonts.ready;
    doubleText(doc);
    const width = doc.documentElement.clientWidth;
    const link = doc.querySelector(".rail a.gh");
    const bounds = link.getBoundingClientRect();
    check("From home to HPC in landscape, the GitHub control fits at double text size",
          link.hostname === "github.com" && bounds.width > 0 && bounds.left >= 0 && bounds.right <= width &&
          doc.documentElement.scrollWidth <= width);
  } finally { frame.remove(); }
}
async function checkGpuSources() {
  const frame = document.createElement("iframe");
  frame.width = 375; frame.height = 667;
  frame.setAttribute("sandbox", "allow-same-origin");
  const ready = new Promise(resolve => { frame.onload = resolve; });
  frame.src = "site/hpc/#gpu-outputs";
  document.body.append(frame);
  await ready;
  try {
    const doc = frame.contentDocument;
    const rows = [...doc.querySelectorAll("#gpu-outputs [data-output-id]")];
    check("The repository link resolves to six named output decisions", rows.length === 6);
    // Fragment scrolling follows the native opening of the two disclosures.
    const first = rows[0];
    await waitFor(() => rows.every(row => row.getBoundingClientRect().height > 0) &&
                        first.querySelector("a").getBoundingClientRect().bottom <= frame.contentWindow.innerHeight);
    check("The first output, its reason and its evidence link fit on a phone with scripts disabled",
          first.getBoundingClientRect().top >= doc.querySelector("header").getBoundingClientRect().bottom);
    const report = await (await fetch("site/hpc/gpu-review.json")).json();
    const packet = await (await fetch("site/source/raw/examples/hpc/gpu/campaign.json")).json();
    for (const row of rows) {
      const id = row.dataset.outputId;
      const result = report.outputs.find(item => item.id === id);
      const original = packet.returns.find(item => item.id === id);
      const link = row.querySelector("a");
      check(id + " has a finger-sized evidence link and the recorded reason", link.getBoundingClientRect().height >= 44 &&
            row.querySelector("p").textContent === result.reason);
      const response = await fetch(link.href);
      check(id + " opens a saved source page", response.ok);
      const source = new DOMParser().parseFromString(await response.text(), "text/html");
      if (original.receipt || original.diagnosis) {
        const raw = source.querySelector("a[data-raw-source]");
        const bytes = await (await fetch(new URL(raw.getAttribute("href"), response.url))).arrayBuffer();
        const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
        const hex = Array.from(hash, byte => byte.toString(16).padStart(2, "0")).join("");
        check(id + " opens the actual checked file", hex === (original.receipt || original.diagnosis).sha256);
      } else {
        const line = source.getElementById(link.hash.slice(1))?.querySelector("code")?.textContent;
        const state = original.state === "running" ? "RUNNING" : "COMPLETED";
        check(id + " points at its own scheduler job and state",
              Boolean(line && line.split("|")[1] === id && line.split("|")[2] === state));
      }
    }
  } finally { frame.remove(); }
}
let failure = "";
try {
  for (const size of [[1440,900],[390,844],[375,667],[320,568]]) await checkPage(...size);
  await checkHpc();
  await checkLandscapeNavigation();
  await checkGpuSources();
} catch (error) { failure = String(error); }
await fetch("/verdict", {method:"POST", headers:{"Content-Type":"application/json"},
  body:JSON.stringify({cases, failure})});
</script>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="Directory containing the built index.html")
    parser.add_argument("--browser", help="Path to an installed Chromium or Chrome executable")
    args = parser.parse_args()
    site = args.site.resolve()
    if not (site / "index.html").is_file():
        parser.error("Build the website first and pass its output directory.")
    browser, version = installed_browser(args.browser)
    with tempfile.TemporaryDirectory(prefix="research-reader-") as folder:
        root = Path(folder)
        (root / "site").symlink_to(site, target_is_directory=True)
        (root / "paths.html").write_text(HARNESS, encoding="utf-8")
        project = Path(__file__).resolve().parents[1]
        expected = {}
        for world, state, hypothesis in (("stale","decided","stale"), ("true-null","decided","null"),
                                         ("half-widened","no_call",None), ("control-moved","no_call",None)):
            command = [sys.executable, "taos", "hpc", "pilot", "read", "examples/hpc/pilot/range-change.json",
                       "--world", world, "--json"]
            receipt = json.loads(subprocess.check_output(command, cwd=project, timeout=20))
            if (receipt["state"], receipt["hypothesis"]) != (state, hypothesis):
                raise ValueError(f"Unexpected CLI reading for {world}")
            expected[world] = receipt
        (root / "expected.json").write_text(json.dumps(expected), encoding="utf-8")
        # Keep the disposable browser profile outside the served directory.
        with tempfile.TemporaryDirectory(prefix="research-browser-") as profile:
            report = run_browser(browser, version, Path(profile), root, entry="paths.html")
    print(json.dumps({"browser": version, **report}, indent=2))
    return int(bool(report["failure"]) or not report["cases"])


if __name__ == "__main__":
    raise SystemExit(main())
