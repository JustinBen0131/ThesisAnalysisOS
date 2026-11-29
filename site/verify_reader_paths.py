"""Check a built homepage in Chromium at desktop, three phone sizes and double text size."""

import argparse
import json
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
async function waitFor(test) {
  const limit = performance.now() + 3500;
  while (!test()) {
    if (performance.now() > limit) throw new Error("The decision did not reach its next step.");
    await new Promise(resolve => setTimeout(resolve, 25));
  }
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
    check(label + "decision and HPC entrances visible",
          [".decision-entry", ".hpc-entry"].every(s => bounds(s).top >= 0 && bounds(s).bottom <= height));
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
      // Double each original text size once, including the navigation and button labels.
      const nodes = [...doc.body.querySelectorAll("*")].filter(el => el instanceof view.HTMLElement &&
        !["SCRIPT","STYLE","NOSCRIPT"].includes(el.tagName) &&
        [...el.childNodes].some(node => node.nodeType === 3 && node.textContent.trim()));
      const sizes = nodes.map(el => [el, parseFloat(view.getComputedStyle(el).fontSize)]);
      sizes.forEach(([el, size]) => el.style.setProperty("font-size", size * 2 + "px", "important"));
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
  } finally { frame.remove(); }
}
let failure = "";
try {
  for (const size of [[1440,900],[390,844],[375,667],[320,568]]) await checkPage(...size);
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
        # Keep the disposable browser profile outside the served directory.
        with tempfile.TemporaryDirectory(prefix="research-browser-") as profile:
            report = run_browser(browser, version, Path(profile), root, entry="paths.html")
    print(json.dumps({"browser": version, **report}, indent=2))
    return int(bool(report["failure"]) or not report["cases"])


if __name__ == "__main__":
    raise SystemExit(main())
