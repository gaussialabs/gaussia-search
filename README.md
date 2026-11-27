# gaussia-search

The search step of a [Gaussia](https://gaussia.app) node: a deterministic Box Least
Squares (BLS) transit search over public NASA TESS light curves that ends in a
`result_hash`.

Gaussia is a volunteer search for exoplanet candidates in open TESS data. In the design,
every job runs on two random nodes, and each node commits a hash of its result before it
sees the other's (blind matching). That only works if two honest nodes get byte-identical
results, so this tool defines its output down to the byte ([SPEC.md](SPEC.md)).

**Status: v0.9.2.** This repo is the first working piece of Gaussia. The rest of the
system in the whitepaper (job coordinator, matching, AI filter, review page, contracts,
payouts) is in progress; see [What is and isn't here](#what-is-and-isnt-here).

## Real run: L 98-59 (TIC 307210830)

```sh
uv run gaussia-search tic 307210830 --sectors 61-65 --json examples/l98-59-s61-65.json
```

```
sector 61: cached tess2023018032328-s0061-0000000307210830-0250-s
...
sector 65: cached tess2023124020739-s0065-0000000307210830-0259-s
points 86979  baseline 132.66 d  noise 788 ppm  periods searched 36703
#1  P=3.69050 d  t0=2965.3421  dur=0.96 h  depth=1687 ppm  SNR=64.6  SDE=41.0  transits=32
#2  P=2.25301 d  t0=2965.8861  dur=0.96 h  depth=583 ppm  SNR=29.0  SDE=30.8  transits=56
#3  P=7.45075 d  t0=2964.6501  dur=0.96 h  depth=883 ppm  SNR=24.0  SDE=27.8  transits=16
sha256:905cb9806da91f68403c2c0bae716033a85928013836826980bfee3c08acc384
```

(On the first run the five files, 1.9 to 2.0 MB each, are downloaded instead of read from the
cache; the result is the same.)

The three peaks are the three known transiting planets, compared with the NASA Exoplanet
Archive default solutions (Cadieux et al. 2025):

| Peak | Found P (d) | Catalog P (d) | Difference | Found depth | Catalog depth |
|---|---|---|---|---|---|
| 1 | 3.6904983 | 3.6906764 (L 98-59 c) | −1.8e-4 d (−0.005%) | 1687 ppm | 1486 ppm |
| 2 | 2.2530072 | 2.2531140 (L 98-59 b) | −1.1e-4 d (−0.005%) | 583 ppm | 589 ppm |
| 3 | 7.4507475 | 7.4507290 (L 98-59 d) | +1.9e-5 d (+0.0002%) | 883 ppm | 1445 ppm |

Each period is within about one step of the period grid (ΔP/P = 1.0e-4 for this
baseline). None of the three trips a vetting flag. The full result, with input file
hashes and every vetting number, is
[`examples/l98-59-s61-65.json`](examples/l98-59-s61-65.json); check it with
`gaussia-search hash examples/l98-59-s61-65.json`. A network test (`--run-network`)
re-downloads these five sectors and asserts all three periods within 2e-4.

These are known planets (TOI-175). Finding them shows the search works; it is not a
discovery. Filtering them out with a catalog cross-match is in progress here (the Gaussia app and gaussia-mcp already do that check).

## What it does

- **Fetch.** `gaussia-search tic <TIC> [--sectors 61-65]` lists the star's SPOC 2-minute
  light curves through MAST's public API and downloads them over plain HTTPS (no account,
  no token). Multi-sector DV files and 20-second files are skipped.
- **Cache.** Files are kept under their MAST names in `~/.cache/gaussia-search/mast/`
  (`$GAUSSIA_SEARCH_CACHE` or `--cache-dir`). With `--sectors` and a full cache, MAST is not
  contacted; `--offline` guarantees that, `--no-cache` keeps nothing.
- **Local files.** `gaussia-search file a.fits b.fits` takes SPOC FITS files
  (`PDCSAP_FLUX`) or `time,flux[,quality]` CSVs.
- **Clean.** Per file: drop flagged cadences (`QUALITY != 0`), normalize by the median,
  detrend with a 1-day sliding median (default) or sliding Tukey biweight
  (`--detrend biweight`), clip upward outliers above 4σ. Dips are never clipped.
- **Stitch.** Cleaned sectors are merged into one series. File order does not matter.
- **Search.** `astropy.timeseries.BoxLeastSquares` over a log-uniform period grid
  (0.5 d to 20 d, at most half the baseline) and 8 durations (1 h to 6 h). The grid is
  spaced so a transit drifts by at most a third of the shortest duration across the
  baseline.
- **Peaks.** Finds the best signal, masks its transits, searches again: top 3 by default.
  Each peak has period, t0, duration, depth, SNR, power, SDE and transit counts.
- **Vetting numbers.** Odd vs even transit depth, depth at phase 0.5 (secondary eclipse),
  and the share of the signal carried by the strongest single event, with
  `odd_even_mismatch`, `secondary_eclipse` and `single_transit` flags. They flag; they do
  not decide.
- **Hash.** Canonical JSON (sorted keys, floats as `%.7e`) with `result_hash` = sha256,
  including input file hashes, every parameter and the tool versions.
  `gaussia-search hash <file>` recomputes and checks it (exit 1 on mismatch).
- **Threads.** The period grid runs on up to 16 threads (`--workers`) with output
  bit-identical to one thread. The L 98-59 run above takes 9 s with 20 threads vs 43 s
  with one on the dev machine (Intel i7-12700H, 20 threads).
- **Node mode.** `--progress jsonl` writes JSON Lines events to stderr (`fetch`,
  `segment`, `grid`, `peak`, `result`, `error`). Exit codes: 0 ok, 1 hash mismatch,
  2 bad input or options, 3 fetch or search failure.
- **Container.** A Dockerfile with both base images pinned by digest.

## What is and isn't here

How this repo maps to the [whitepaper](https://gaussia.app) steps:

| Whitepaper | Here |
|---|---|
| Search: download public TESS light curves, detrend, BLS with pinned open-source tools | Yes: this repo |
| Same container on every node, pinned by digest; anyone can re-run any job | Yes: Dockerfile + `uv.lock`; same input gives the same `result_hash` |
| Hash of the result for blind matching | Yes: `result_hash` (SPEC.md). The commit-reveal protocol itself is not here |
| Standard binary tests: odd/even depths, secondary eclipse | Yes, as metrics and flags. Transit shape test: in progress |
| GPU-accelerated BLS | Planned. BLS runs on the CPU (threaded) today |
| Two-node matching, third-node tiebreak, job coordinator | Planned, not in this repo |
| AI filter, catalog cross-match against TOIs | Planned, not in this repo |
| Review page, sealed votes, on-chain seals, USDG payouts, ExoFOP submission | Planned, not in this repo |

Results are **signals**. Gaussia calls a signal a candidate only after the later stages,
and never a planet: only follow-up observations confirm a planet.

## Quickstart

```sh
git clone <this repo> && cd gaussia-search
uv sync --frozen
uv run gaussia-search tic 307210830 --sectors 61 --json result.json   # one sector
uv run gaussia-search hash result.json
```

Offline, on the bundled synthetic light curve (a 2.8 d, 1600 ppm box transit at t0 = 0.9
in 800 ppm noise):

```
$ uv run gaussia-search file tests/vectors/synthetic.csv --json /dev/null
points 2880  baseline 19.99 d  noise 800 ppm  periods searched 4492
#1  P=2.80140 d  t0=0.8940  dur=2.98 h  depth=1422 ppm  SNR=19.4  SDE=10.8  transits=7
#2  P=2.68434 d  t0=0.0097  dur=1.44 h  depth=492 ppm  SNR=5.0  SDE=4.8  transits=8
#3  P=1.08017 d  t0=0.4084  dur=0.96 h  depth=409 ppm  SNR=4.7  SDE=4.3  transits=16
sha256:2e93670759f33beceaeb91f661dde6a8f09fa1afa79c1f2f70453a929d807642
```

Peak 1 is the injected transit. Peaks 2 and 3 (SNR ≈ 5) are noise: the tool always
returns `top_n` peaks and leaves the cut to later stages.

## Docker

```sh
docker build -t gaussia-search .
docker run --rm -v gaussia-cache:/cache gaussia-search \
  tic 307210830 --sectors 61-65 --progress jsonl > result.json
```

`python:3.12.13-slim-trixie` and `uv` 0.12.22, both pinned by digest, the locked
dependencies, a non-root user and the cache at `/cache`. The image is 371 MB on disk
(85 MB compressed). Its output on the golden vector is byte-identical to
`tests/vectors/synthetic.expected.json` (checked in CI), and its L 98-59 result is
byte-identical to `examples/l98-59-s61-65.json` made with a local `uv` install.

## Why plain astropy, not lightkurve

The pipeline needs four things: a FITS reader, a running median, BLS and an HTTP GET.
astropy already ships the first three, and the standard library does HTTP, so the only
dependencies are `numpy` and `astropy` (plus `pyerfa`, `PyYAML`, `packaging` and
`astropy-iers-data` that astropy pulls in). lightkurve would add 15 more direct dependencies
(scipy, pandas, matplotlib, scikit-learn, astroquery, bokeh, s3fs, ...) to pin and hash, and its defaults can
change between versions. Every step here is a few lines that SPEC.md spells out.

## Tests

```sh
uv run pytest -q                  # offline: 70 tests
uv run pytest -q --run-network    # plus 3 tests that call MAST (2 download sectors)
```

Offline tests cover: injected transits recovered (3 period/depth/duration sets), two
planets in one light curve, quality masking, multi-sector stitching and order
independence, cache behaviour without network, MAST response filtering, vetting flags on
synthetic eclipsing binaries and a lone dip, SDE on signal vs noise, biweight vs median,
byte-identical output across runs and thread counts, the golden vector, canonical JSON
vectors, JSONL progress, CLI exit codes and option validation.

## Honest limits

- TESS has been searched by many pipelines. Most strong signals this finds will be known
  TOIs; this tool does not filter them (the cross-match step is in progress).
- BLS fits a box. The shortest duration is 1 hour, so transits shorter than that (L 98-59
  d, 0.84 h) get a diluted depth (883 vs 1445 ppm above). Depth from a 1-day running
  median plus a box fit is roughly 10% low for a 3-hour transit on synthetic data.
- The period grid needs the baseline: 5 contiguous sectors (133 days) is ~37k periods.
  Sectors years apart make the grid explode; above 2 million periods the tool stops
  and asks for fewer or contiguous sectors.
- A full cache hit skips the MAST query, so a cached file stays in use if MAST later
  reprocesses that sector. The input `sha256` shows which file was searched.
- Byte equality is tested on x86-64 Linux (host venv and the Docker image) with the
  versions in `uv.lock`. Other CPUs and platforms are untested. Rounding to 8
  significant digits hides last-bit noise except when a value sits right on a rounding
  edge.
- Every release changes `result_hash` (the tool version is hashed on purpose), so both
  nodes on a job must run the same release.

## License

Apache-2.0. See [LICENSE](LICENSE).
