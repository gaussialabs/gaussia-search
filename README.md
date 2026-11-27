# gaussia-search

The search step of a [Gaussia](https://gaussia.app) node: a deterministic Box Least
Squares (BLS) transit search over TESS light curves that ends in a `result_hash`.

Gaussia is a volunteer search for exoplanet candidates in open NASA TESS data. Every
job runs on two random nodes, and each node commits a hash of its result before it sees
the other's (blind matching). That only works if two honest nodes get byte-identical
results, so this tool defines its output down to the byte ([SPEC.md](SPEC.md)).

Status: v0.9.1, early. Gaussia itself is a concept; the node, coordinator, review page
and contracts described in the whitepaper do not exist yet. This repo is the first piece.

## What it does

- `gaussia-search tic <TIC> --sectors 61-65` fetches the star's SPOC 2-minute light
  curves straight from MAST's public HTTP API (no account, no token) and searches them.
- Downloads are cached in `~/.cache/gaussia-search/mast/` (or `$GAUSSIA_SEARCH_CACHE`,
  or `--cache-dir`) under their MAST file names. With `--sectors` and a full cache, no
  network call is made; `--offline` guarantees it, `--no-cache` keeps nothing.
- Reads local TESS SPOC light curves (FITS, `PDCSAP_FLUX`) or `time,flux[,quality]` CSVs.
- Quality mask → normalize → detrend → upward outlier clip, per file. Detrend is a
  1-day sliding median (default) or a sliding Tukey biweight (`--detrend biweight`,
  as recommended by Hippke et al. 2019, *wotan*).
- Several files (e.g. sectors) are cleaned one by one, then stitched into one series.
- BLS search (`astropy.timeseries.BoxLeastSquares`) over a log-uniform period grid
  (0.5 d to 20 d or half the baseline) and 8 durations (1 h to 6 h).
- The BLS period grid runs on all CPU threads (`--workers`, max 16 by default) with
  bit-identical output to a single thread: 5 sectors of L 98-59 (87k points, 36,703
  periods, 3 peaks) take 9 s with 20 threads vs 43 s with one on the dev machine.
- Iterative peaks: finds the best signal, masks its transits, searches again (top 3).
- Reports period, t0, duration, depth, SNR, power, SDE and transit count per peak.
- Vetting numbers per peak: odd vs even transit depth and a secondary eclipse check at
  phase 0.5, with `odd_even_mismatch` / `secondary_eclipse` flags above 3σ. These are
  the standard eclipsing-binary tests; they flag, they do not decide.
- `single_transit` flag when only one transit has data or one event carries more than
  80% of the signal (a lone dip or a systematic folded with noise).
- Canonical JSON with a `result_hash` (sha256), input file hashes and tool versions.
- `gaussia-search hash` recomputes and checks the hash of any result file.

## What it does not do (yet)

- No transit shape test, no catalog cross-match (known TOIs are not filtered), no AI
  filter, no review, no on-chain seal, no payouts.
- No GPU code. BLS runs on the CPU through astropy.
- Results are **signals**, not candidates and never planets.

## Quickstart

```sh
uv sync --frozen
uv run gaussia-search file tests/vectors/synthetic.csv --json result.json
uv run gaussia-search hash result.json
```

Output of the first command on the bundled synthetic light curve (a 2.8 d, 1600 ppm box
transit injected at t0 = 0.9 into 800 ppm noise):

```
points 2880  baseline 19.99 d  noise 800 ppm  periods searched 4492
#1  P=2.80140 d  t0=0.8940  dur=2.98 h  depth=1422 ppm  SNR=19.4  transits=7
#2  P=2.68434 d  t0=0.0097  dur=1.44 h  depth=492 ppm  SNR=5.0  transits=8
#3  P=1.08017 d  t0=0.4084  dur=0.96 h  depth=409 ppm  SNR=4.7  transits=16
sha256:83dd41667ad4b85deb8494b1f4f47379c4ea1af15c723d054298a0bcd42743e4
```

Peak 1 is the injected transit. Peaks 2 and 3 (SNR ≈ 5) are noise; the tool reports
them because it always returns `top_n` peaks. The full JSON is
[`tests/vectors/synthetic.expected.json`](tests/vectors/synthetic.expected.json).

## Docker

```sh
docker build -t gaussia-search .
docker run --rm -v gaussia-cache:/cache gaussia-search tic 307210830 --sectors 61-65 --progress jsonl > result.json
```

The image is `python:3.12.13-slim-trixie` plus the locked dependencies, both base images
pinned by digest, running as a non-root user, with the download cache at `/cache`. The
container's output on the golden vector is byte-identical to `tests/vectors/synthetic.expected.json`
(checked in CI), and on TIC 307210830 sectors 61-65 it gives the same `result_hash` as a
local `uv` install on the dev machine.

## Progress for nodes

`--progress jsonl` writes one JSON object per line to stderr (`fetch`, `segment`, `grid`,
`peak`, `result`, `error` with the exit code). `--progress none` is silent. Progress is
never part of the hashed result. Exit codes: 0 ok, 1 hash mismatch, 2 bad input, 3 fetch
or search failure.

## Tests

```sh
uv run pytest -q
uv run pytest -q --run-network   # also the tests that call MAST
```

Offline: injected transits are recovered, two planets in one light curve are both found,
quality flags are masked, the output is byte-identical across runs and matches the
committed golden vector, and canonical JSON matches `tests/vectors/canonical.json`.

## Honest limits

- The depth of a box fit with a 1-day sliding median is biased low by roughly 10–15%
  for a 3-hour transit (the median follows part of the dip).
- Byte equality is tested on x86-64 Linux with the versions in `uv.lock`. Other
  platforms are untested.

- A full cache hit skips the MAST query, so a cached file stays in use even if MAST
  later reprocesses that sector. The input `sha256` in the result shows exactly which
  file was searched; delete the cached file to fetch the new one.

- On L 98-59 sectors 61-65 the biweight changes little: SNR 65.1 / 29.1 / 24.2 vs
  64.6 / 29.0 / 24.0 with the median, and it is about 2x slower (16 s vs 9 s). It helps
  most near bright outliers and short systematics that a median follows.

## License

Apache-2.0. See [LICENSE](LICENSE).
