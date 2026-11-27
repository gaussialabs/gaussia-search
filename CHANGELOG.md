# Changelog

## v0.9.2

- Real example: `examples/l98-59-s61-65.json`, the result for TIC 307210830 (L 98-59)
  sectors 61-65. The three peaks are L 98-59 c, b and d at 3.6904983, 2.2530072 and
  7.4507475 d vs catalog 3.6906764, 2.2531140 and 7.4507290 d (NASA Exoplanet Archive).
- Network test re-downloads those sectors and asserts all three periods within 2e-4; the
  network tests now always download (`--no-cache`) instead of passing on a warm cache.
- README rewritten: real run with catalog comparison, map of whitepaper steps to what is
  built and what is planned, why plain astropy instead of lightkurve, honest limits.
- SPEC.md: full config field list, validation rules, and which run options are not hashed.

## v0.9.1

- Fix: invalid search options were accepted. `--window -1` ran with empty windows (numpy
  warnings, then a misleading "zero scatter" error, exit 3), `--top 0` wrote and hashed a
  result with no peaks, and `nan`/`inf` values passed through. The config is now checked
  before any file is read or MAST is contacted: bad values exit 2 with a clear message.
- `--workers` below 1 is rejected.

## v0.9.0

- Dockerfile: `python:3.12.13-slim-trixie` and `uv` 0.12.22 pinned by digest, locked deps,
  non-root user, cache volume at `/cache`. CI builds it and checks that the container output
  on the golden vector is byte-identical to the committed file.
- `--progress jsonl|text|none`: JSON Lines events on stderr (`fetch`, `segment`, `grid`,
  `peak`, `result`, `error` with exit code) for a node to follow a job. Not hashed.
- The text summary now shows SDE and flags.
- Tests: the JSONL stream lists every stage, progress mode does not change the result,
  errors carry the exit code.

## v0.8.0

- `sde` per peak: signal detection efficiency of the periodogram, (max − mean) / std, summed
  with `math.fsum` so it does not depend on numpy's SIMD path.
- `vetting.max_transit_fraction`: share of the signal carried by the strongest single transit.
- `single_transit` flag when fewer than 2 transits have data or one event carries more than
  80% of the signal.
- Tests: a lone 0.6% dip is flagged, a periodic transit is not; SDE is 14.3 for an injected
  transit vs 3.8 for pure noise on the same synthetic light curve.

## v0.7.0

- `--detrend biweight`: sliding Tukey biweight location (c = 5, at most 10 iterations) over
  the same time window as the median. Recorded in `config.detrend` and `config.biweight_c`.
- Measured on TIC 307210830 sectors 61-65: SNR 65.1 / 29.1 / 24.2 with the biweight vs
  64.6 / 29.0 / 24.0 with the median, same periods, about 2x slower. The default stays
  `sliding_median`.
- Tests: the biweight matches the median on clean noise, stays within half the median's
  error next to a +1% bright excursion, follows slow variability, recovers a transit.

## v0.6.0

- Faster search: the BLS period grid is split into chunks run on threads (`--workers`,
  default = CPU count, max 16). astropy's BLS core releases the GIL and periods are
  independent, so the output is bit-identical to one thread. `workers` is not hashed.
- Measured on TIC 307210830 sectors 61-65 (86,979 points, 36,703 periods, 3 peaks):
  42.7 s with `--workers 1`, 9.2 s with 20 threads, same `result_hash`.
- Test: 1, 2, 3 and 8 workers give byte-identical results.

## v0.5.0

- Vetting metrics per peak (`vetting`): odd and even transit depths with errors and their
  difference in σ, plus the depth and σ of a box at phase 0.5 (secondary eclipse).
- `flags`: `odd_even_mismatch` and `secondary_eclipse` when the metric exceeds 3σ (`vet_sigma`).
- Tests: synthetic eclipsing binaries trip the flags (unequal eclipses, a secondary at
  phase 0.5, and the forced half-period fold); a clean transit raises none.

## v0.4.0

- Download cache for `tic`: files are kept under their MAST names in
  `~/.cache/gaussia-search/mast/` (`$GAUSSIA_SEARCH_CACHE`, `$XDG_CACHE_HOME` or `--cache-dir`).
  Writes are atomic (`.part` then rename).
- With `--sectors` and every sector cached, MAST is not contacted at all. With a partial
  cache only the missing files are downloaded.
- `--offline` (cached files only, error if one is missing) and `--no-cache` (temp dir).
- Tests: cache hit makes no network call and gives the same hash twice, partial cache
  downloads only what is missing, `--offline` with a missing sector exits 3.

## v0.3.0

- `gaussia-search tic <TIC> [--sectors 61-65]`: lists the star's SPOC 2-minute light curves
  through MAST's public API, downloads them (no token) and runs the search. Multi-sector DV
  products and 20-second files are skipped; a requested sector that MAST lacks is an error.
- The FITS header TICID is checked against the requested TIC.
- `target` in the result records the TIC, the requested sectors and the product type.
- Network tests (`--run-network`): MAST lists L 98-59's sectors, and sectors 61-62 recover
  L 98-59 c (3.6907 d) within 0.1%.

## v0.2.0

- Multi-sector stitching: `gaussia-search file a.fits b.fits ...` cleans each file on its own
  (mask, normalize, detrend, clip) and merges them before the BLS search.
- Result field `input` is now `inputs` (a list sorted by sha256); `data` gains `n_segments`
  and `sectors`. The output does not depend on the order files are given in.
- The same file given twice is rejected.
- Golden vector regenerated (result hash changes with the new fields).

## v0.1.0

- `gaussia-search file <path>`: BLS transit search over one local SPOC FITS or CSV light curve.
- Pipeline: quality mask, median normalization, 1-day sliding-median detrend, upward 4σ clip,
  log-uniform period grid, 8 durations, iterative top-3 peaks with transit masking.
- Canonical JSON (sorted keys, `%.7e` floats) and `result_hash` = sha256 over it. Format in SPEC.md.
- `gaussia-search hash <result.json>` recomputes and checks the hash (exit 1 on mismatch).
- Tests: injection recovery, two-planet recovery, quality masking, determinism, golden vector,
  canonical JSON vectors. CI (ruff + pytest) and tag-driven GitHub releases.
