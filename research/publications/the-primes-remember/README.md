# The Primes Remember

A finite list of verified contributions to a prime count can give a lower bound on the size of its later error. This repository entry connects the paper and its mathematical proofs to the code that can reproduce the numerical certificates. The edition, manuscript standing, software version and file identities are recorded in the [publication manifest](publication.json). [Cite this study](CITATION.cff)

## Run a calculation

From the repository root, run the following command with Python 3.11 or newer, using the standard library.

```sh
python3 research/publications/the-primes-remember/replay.py
```

The default check verifies 39 source and input identities, optimizes the one-prime cutoff, and checks every certified prefix from zero through sixteen retained entries. It ends with `PASS: 2 scientific checkers and 39 source/input bindings.` In the two-endpoint test the minimum budgets for strict thresholds 9.12, 9.1202, 9.1204 and 9.1206 are one, two, five and ten entries. The written proof gives the optimization over every entry and cutoff. [Budget proof](../../../site/publications/prime-echo/materials/minimum-sufficient-evidence.pdf) · [Exact curve](extensions/witness/curve.json)

The [extension sources](extensions/README.txt) contain the original verified inputs for the absolute bound for every finite extension of number fields, the conditional family law, three Gaussian measurements and a same-observable comparison. To check all seven calculations, run the root command with `--check extensions-full` using an interpreter with python-flint 0.9.0. It ends with `PASS: 7 scientific checkers and 39 source/input bindings.` The [Gaussian candidate list](extensions/gaussian/candidates.json) and the [four original proposal inputs](extensions/proposal-inputs/) are included. The [Gaussian verification guide](extensions/gaussian/README.md) gives the optional NumPy extraction and an exact output comparison.

To reconstruct this edition’s extension archive, run the root command with `--export-extensions Research-extensions.zip` in a directory where that filename is available. The checker verifies its SHA-256 against the publication manifest. Two files use the checker descriptions deposited with the paper. The source comparison lists their previous and deposited hashes. [Compare extension source editions](../../../site/publications/prime-echo/materials/extension-source-editions.json)

## Follow a claim to its evidence

```sh
python3 research/publications/the-primes-remember/replay.py --list
python3 research/publications/the-primes-remember/replay.py --claim ONE-PRIME-CROSS
python3 research/publications/the-primes-remember/replay.py --check certificates
python3 research/publications/the-primes-remember/replay.py --check coverage
python3 research/publications/the-primes-remember/replay.py --check one-prime
```

The claim lookup prints the relevant paper pages, the digest-verified technical source, and the related runnable checks. Some claims arise from a mathematical argument. Their entries point directly to the proof. The full certificate replay reads each archived numerical enclosure and repeats its propagation through the calculation. The coverage replay compares the original six completed first-zero rows with the later complete inventory and also verifies the standing of the real-interval certificate. Each packaged checker runs in a temporary directory. [Claim and page crosswalk](../../../site/publications/prime-echo/materials/claim-crosswalk.json) · [Original claim-dependency experiment](../../../site/publications/prime-echo/materials/claim-support-map.json)

## Paper and source

The [main manuscript](../../../site/publications/prime-echo/materials/wsh_main.pdf) and [detailed research record](../../../site/publications/prime-echo/materials/wsh_supplement.pdf) use PDF links to one another. Keep both sibling filenames together when reading offline. Their [joint manuscript source](../../../site/publications/prime-echo/materials/manuscript-source.tar.gz) contains both TeX entry points and shared figures. The [teaching materials](../../../site/publications/prime-echo/edition.json) and [reproducible numerical evidence](../../../site/publications/prime-echo/materials/evidence-and-replay.zip) belong to the same edition.

The [interactive research article](https://whatstillholds.com/research/beyond-the-riemann-hypothesis-proof/) follows the evidence into the native investigation. The [publication board](../README.md) also preserves the earlier finite-wave study and the original calibration paper. Cite the paper edition and the exact software revision when reporting a replay. In a Git checkout, `git rev-parse HEAD` identifies your commit. The source ZIP served with an edition carries its full Git tree identifier in the ZIP comment.
