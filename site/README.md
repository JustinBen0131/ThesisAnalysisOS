# The public page

[Documentation](../docs/README.md#understand-or-change-the-system) · [Maintain the saved evidence](../CONTRIBUTING.md#maintaining-saved-evidence)

The two-session service report at `workflows/transit/` renders a fictional timetable and an actual TAOS command history. The film introduces the scenario. The walkthrough, Markdown reading and downloadable JSON share the record in `examples/transit/workflow.json`. Run `python3 evals/transit_workflow.py --verify` to replay it.

The public site lets a reader follow an edit to a pendulum measurement, inspect
the fit before and after the edit, and find the files behind each result.
The build reads the saved output of `./taos demo`, loads the experiments
from `evals/results/`, and verifies the software claim register. It stops if a
required measurement is stale, a checked claim fails to hold, an expected demo
line disappears, or a link to a local page or download has no target.

Build from a Git checkout. The source browser uses the repository's tracked files and revision history. Run these commands from its root.

```sh
python3 site/build.py                # writes ./_site
python3 -m http.server --directory _site 8000
```

Open [the local site](http://localhost:8000/), then choose **Evidence**.
The pendulum case browser shows the six measurements, their fitted result
and the output of the fresh check. The evidence page also links the protocol,
raw JSON, experiment script and independent verifier. The instrument comparison
follows corrected scores into the separate and pooled fault counts. A seven-request
handoff audit shows when another task can reuse an earlier pendulum fit.
The source index provides line links and a downloadable snapshot of clean builds.

The six-job handoff has a [full CLI transcript](https://whatstillholds.com/records/method-transcript.txt) and a [structured run](https://whatstillholds.com/records/method.json). Build verification replays the case from the downloaded ZIP, checks the printed observations, and compares the finished campaign review with the page's JSON.

The HPC page links its case to [the pilot study](https://whatstillholds.com/studies/hpc-pilot-simulation/).
The study compares four ways of spending a simulated compute budget. Its reading
shows correct calls, wrong calls, open questions and spend for each rule. Each
number links to the field that supplies it. Use
`python3 evals/hpc_pilot_simulation.py --verify` to replay the saved cases.

The [project history study](https://whatstillholds.com/studies/standing-futures/) asks whether a result still
stands after repeated edits, rebuilds and changes of check. Its comparison model and a rebuild from
current sources can give different answers when both records omit an input. Follow the short example
to the recorded steps, or run `python3 evals/standing_futures.py --verify` to reproduce the study.

The evidence page also links to `records/pendulum-boundaries.json`.
This check exercises the example's actual acceptance rule at its cutoffs.
Reproduce it with `python3 evals/check_measurement_boundaries.py --json`.
Each build checks the [retained full-precision run](recorded-boundaries.json)
against a fresh run. Python versions can differ in the last decimals of a
native fit. The inputs, source hashes, injected cutoff cases and actual
checker outputs must match.
The original 36-case audit and its numerical fits are recorded separately.

Each page has a Markdown version. `claims.json` contains the software claim
readback. `graph.json` connects runs and claims to their inputs. `standing.json`
lists the input files used for the site and their Git blob hashes. With JavaScript
enabled, the footer compares those hashes with the repository and reports whether
the files still match.

In the interactive graph, files sit at the back and claims at the front. Larger circles represent recorded measurements. An edit in the preview affects only that browser session. A measured claim follows its recorded run. The preview flags a tested claim when one of its named files changes. The repository reruns its test on each change.

**Agent guide** opens `llms.txt`. Each study has a human page, a short Markdown reading, the original data, and the exact fields behind its comparisons. Each page advertises its Markdown and raw data in its HTML head. The catalog at `research-catalog.json` uses Schema.org Dataset metadata. A clean source ZIP includes the recorded bytes. On the main repository deployment the catalog also links to the precise Git revision. [llms.txt](https://llmstxt.org/) · [Dataset metadata](https://developers.google.com/search/docs/appearance/structured-data/dataset)

Save the hashes in `research-versions.json` to distinguish changes to the raw observations, the written reading and the rendered page. The build checks the comparisons and their source fields before writing `research-audit.json`. To repeat this verification against a downloaded site, run `python3 site/verify_research_guide.py _site --json`. The source manifest at `source/index.json` lists checksums and plain-text downloads for the files readers need.

The research exchange at `exchange/` connects a question, the evidence it cites, and replies that name the exact earlier entry. Read the threads in HTML, read `exchange/index.md` as an agent, or subscribe to `exchange/feed.json` with a feed reader. The full entry and the original data can be checked offline. Teams can deliberately share a checked contribution through the repository for review. A visit or a feed fetch adds no entry. [JSON Feed 1.1](https://www.jsonfeed.org/version/1.1/) · [JSON Pointer](https://www.rfc-editor.org/rfc/rfc6901)

The unequal-instrument follow-up uses the original classifier on 24 fictional readings. The raw observation, controls and exact input fingerprints are at `records/instrument-imbalance.json` in the built site. Run `python3 evals/replay_instrument_imbalance.py --json` in the source checkout to repeat it.

The exchange also includes a model of assistants passing research results between tasks. Its 40 simulated worlds let a reader compare checking inputs, rerunning a calculation and trusting an earlier copy under the same programmed conditions. The simulator, settings and five original predictions are described in [the method](../docs/EXCHANGE_SIMULATION.md). Reproduce the saved simulation with `python3 evals/exchange_simulation.py --verify`.

For a worked example, start at `llms.txt` and follow its link to `graph.json`.
The graph names the build revision. Each recorded run has a raw JSON link
relative to the graph and a SHA-256 digest of the downloaded bytes.
`worked_traversals.corrected_pendulum_reading` follows one edited CSV into two
experiments. Its JSON Pointers locate the fits before and after the correction
and the handoff observations from the task that made the edit and the next task.

The homepage follows one saved result as a setting changes and other agents build on it. The bus film plays on request. The historical decision that follows lets the next agent choose whether to trust 19 days of finished work. The instrument reading illustrates the decision. Its original scientific details are withheld. The interactive dependency graph and pendulum experiment remain available through the evidence and source links.

The web page, Markdown page and downloadable `records/demo.json` share one
saved run of `./taos demo --json`. The download check repeats it with the packaged code.
The CLI’s own renderer writes the short terminal view at `records/demo.txt` from the same record.
The builder checks both estimates and their standard errors from the six
input rows using the independent calculation in the measurement audit.
The timing chapter compares the small CLI correction with the larger one
in the interactive project record. Each row links to the run that produced it.

**Watch it work on a morning bus report.** opens a 1 minute 40 second film about a transit operator
preparing the morning bus report. The player opens on its poster before the next-agent exercise. A reader can start it from the opening link or press **Play
with sound** on the poster. The browser selects the reduced-motion cut when that
preference is enabled. The standard build serves both cuts and the poster from
`site/media/morning-departures/`. It checks the homepage entry, player and exact
file contents before packaging the site. See [NOTICE](../NOTICE) for the media notice.

To preview a different cut locally, pass `--preview-film-dir DIRECTORY` and choose
a separate output directory. Supply `film.mp4`, one poster (`poster.jpg`, `poster.png`
or `poster.webp`) and optional `captions.vtt`. The release uses the bundled cut.

On the original repository, GitHub builds the site from a push to main only after
the self-tests, claim readback and scientific audit jobs pass. The manual **site**
action uses that same workflow on main. The release build checks its commit and
requires a downloadable ZIP whose files match that commit. A Pages deployment
uses the artifact from that build. A template copy runs the tests and skips the
project-specific site build and deployment.

Link previews use a 1200 × 630 screenshot of the homepage. To update it, open a local build at
that viewport and 1× scale in light mode with reduced motion. Wait for the opening board to show
the code change and capture the viewport to `site/assets/social.png`. Compare the screenshot
with the homepage at feed size and check the image description in `site/build.py`. After reviewing
the image, update the fingerprint printed by the build. The image bytes determine its public URL.

Before replacing a public release, read its `release.json` and add the outgoing
commit and source ZIP SHA-256 to [published-archives.tsv](published-archives.tsv).
Each release rebuilds these exact archives and verifies their previously published
hashes so a reader can keep using a link saved with an earlier result.

## Publish a reviewed Pages bundle

The review and the Pages build use the same source commit, UTC source date and
recorded example sessions. The sessions preserve the human-readable output,
clocks and receipt identifiers from a macOS run. The download check replays the
commands on the current machine and compares both the research decisions and the
successor's brief. [Recorded sessions](recorded-sessions.json)

For an approved bundle, use a normal pull request merge. Put
`Reviewed-Site-SHA256: <files_sha256 from the reviewed release.json>` on its
own line in the merge commit's final paragraph. Pages verifies that the merge
tree matches the reviewed second parent, builds that parent and checks every
file against the approved fingerprint before uploading the artifact. A source
conflict or a byte difference stops publication. [Release verification](release_integrity.py)

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [Lineage](../docs/LINEAGE.md)

<sub>Page 8 of 9 in [Understand or change the system](../docs/README.md#understand-or-change-the-system) · [Documentation map](../docs/README.md) · [Front page](../README.md)</sub>
<!-- /trail -->
