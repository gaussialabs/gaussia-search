# gaussia-search result format and pipeline (v1)

This file defines what a Gaussia node computes for a job and the exact bytes it
hashes. Two nodes that run the same job with the same release must produce the same
`result_hash`; that hash is what each node commits in blind matching.

Schema id: `gaussia-search/result/v1`.

## 1. Canonical JSON

The canonical form of a JSON value is:

| Value | Written as |
|---|---|
| object | `{` + members joined by `,` + `}`; members are `"key":value`, sorted by key (Unicode code point order). No whitespace anywhere. |
| array | `[` + values joined by `,` + `]`, order kept |
| string | JSON string, every non-ASCII character escaped as `\uXXXX` (as Python `json.dumps(s, ensure_ascii=True)`) |
| integer | decimal, no sign for zero, no leading zeros |
| float | C `printf("%.7e")`: one digit, a point, 7 digits, `e`, sign, at least 2 exponent digits. 8 significant digits, round half to even on the exact binary value. |
| `-0.0` | `0.0000000e+00` |
| NaN, +Inf, -Inf | `null` |
| true / false / null | `true` / `false` / `null` |

Examples: `1.0` → `1.0000000e+00`, `2.25311361` → `2.2531136e+00`, `1e-300` → `1.0000000e-300`.

Integers and floats are different types: a count is an integer (`7`), a measured
value is a float even when it is whole (`7.0000000e+00`). A canonical float string
parses back to a double that formats to the same string, so a result file can be
re-read and re-hashed without loss. Vectors: `tests/vectors/canonical.json`.

## 2. `result_hash`

```
result_hash = "sha256:" + hex(sha256(ascii(canonical_json(result without "result_hash"))))
```

Result files are written indented (2 spaces, `": "` after keys) for people, using
the same number strings; `gaussia-search hash <file>` re-parses the file, drops
`result_hash`, re-canonicalizes and compares. The hashed object contains no
timestamps, absolute paths, host names or other machine-specific values.

## 3. Result object

| Field | Meaning |
|---|---|
| `schema` | `gaussia-search/result/v1` |
| `tool` | `gaussia_search`, `python`, `numpy`, `astropy` versions (all hashed: a different version is a different result) |
| `target` | `null` for local files; for `tic`: `{"tic", "sectors_requested" (list or null = all), "product"}` |
| `inputs` | one entry per file, sorted by `sha256` then `name`: `kind` (`spoc_fits` or `csv`), `name` (base name only), `sha256`, `bytes`, `tic`, `sector` (from the FITS header, else `null`), `n_input`, `n_after_quality`, `n_used` |
| `config` | every pipeline parameter below |
| `data` | `n_segments`, `n_points`, `time_start`, `time_end`, `baseline_days`, `noise_ppm`, `sectors` (sorted, from FITS headers) |
| `grid` | `n_periods`, `period_min_days`, `period_max_days`, `log_step` |
| `peaks` | list, see section 5 |
| `result_hash` | section 2 |

## 4. Pipeline

Times are in days (BTJD = BJD − 2457000 for SPOC files). Defaults in brackets.

0. **Fetch** (`tic` only). List the TIC's observations with MAST `Mast.Caom.Filtered`
   (`obs_collection=TESS`, `dataproduct_type=timeseries`, `provenance_name=SPOC`), keep
   single-sector 2-minute products (`obs_id` matching `tess<13 digits>-sNNNN-<TIC 16 digits>-NNNN-s`),
   one per sector (highest `obs_id` if several), download `<obs_id>_lc.fits` from
   `https://mast.stsci.edu/api/v0.1/Download/file?uri=mast:TESS/product/...`, and check
   the header `TICID`. Files are cached under their MAST names (see README); the cache
   location is never part of the result. If `--sectors` is given and every sector is
   already cached, MAST is not contacted and the cached file is used.
1. **Read.** SPOC FITS: `TIME`, `PDCSAP_FLUX`, `QUALITY` from HDU 1. CSV: header row
   with `time`, `flux`, optional `quality`; empty or non-numeric cells become NaN.
2. **Quality mask** [`nonzero`]: drop cadences with `QUALITY != 0` or non-finite
   time/flux. Sort by time (stable).
3. **Normalize:** divide flux by its median.
4. **Detrend** [`sliding_median`, window `1.0` d]: the trend at each point is the median
   of all fluxes with `|t_j − t_i| ≤ window/2`; flux is divided by the trend.
   `biweight` uses the same window with a Tukey biweight location instead of the median:
   start at the median, `u = (x − loc)/(c·MAD)` with `c = 5` (`config.biweight_c`), weights
   `(1 − u²)²` for `|u| < 1` else 0, `loc = Σwx/Σw`, at most 10 iterations, stop when `loc`
   moves by less than 1e-10.
5. **Clip** [`4.0`]: σ = 1.4826 × MAD of the detrended flux; drop points above
   `1 + 4σ` (flares, cosmic rays). Dips are never clipped.
5b. **Stitch.** Steps 2–5 run on each file (segment) separately. The cleaned segments are
   concatenated and sorted by time, ties by flux, so the result does not depend on the
   order files are given in. The same file (same `sha256`) given twice is an error.
   The noise σ used below is recomputed over the merged series.
6. **Period grid:** log-uniform, `P_k = P_min · exp(k · step)` with
   `step = min(durations) / (oversample · baseline)` [`oversample 3`], from `P_min` [`0.5` d]
   to `min(P_max [20 d], baseline/2)`, so a transit drifts by at most
   `min(durations)/oversample` over the baseline between grid points, and every period
   has at least two transits in the baseline. Built with `math.exp` per element. A grid
   above `max_periods` [`2,000,000`] is an error.
7. **Durations** [`0.04 0.06 0.08 0.10 0.125 0.15 0.20 0.25` d].
8. **BLS:** `astropy.timeseries.BoxLeastSquares` with constant `dy = σ` (from step 5),
   objective `likelihood`, method `fast`, bin oversample `10`. The `fast` method snaps
   durations to multiples of `min(durations)/10`, so a reported duration can be e.g.
   `0.124` for the `0.125` grid value. The grid may be split into contiguous chunks run on
   threads (`--workers`); each period is computed independently, the chunks are joined in
   grid order, and the result is bit-identical to one call. `workers` is not hashed.
9. **Peaks** [`top_n 3`]: take the period with the highest power (first one on ties),
   record it, mask every point within `± duration` of its transits (`mask_width_factor 2`
   × duration total), and search the remaining points again. Stop after `top_n` peaks or
   when fewer than `min_points` [`500`] remain.

### Config fields

`quality_mask`, `detrend`, `detrend_window_days`, `biweight_c` (only when `detrend` is
`biweight`), `clip_upper_sigma`, `period_min_days`, `period_max_days`, `durations_days`,
`period_oversample`, `bls_objective`, `bls_method`, `bls_bin_oversample`, `top_n`,
`mask_width_factor`, `max_periods`, `min_points`, `vet_sigma`, `single_event_fraction`.
All are hashed. A config is rejected before any input is read if a float is not finite
and > 0, `period_max_days <= period_min_days`, a duration is not > 0, an integer is
below 1, or `single_event_fraction` is outside (0, 1]. Thread count (`--workers`), cache
location and progress mode are run options, not config, and are never hashed.

## 5. Peak fields

| Field | Meaning |
|---|---|
| `rank` | 1 = found first |
| `period_days`, `duration_days` | BLS best period and duration |
| `t0` | mid-transit time of the first transit at or after `data.time_start` |
| `depth`, `depth_err`, `depth_ppm` | BLS depth (relative flux, positive = dip), its error, depth × 10⁶ |
| `snr` | `depth / depth_err` |
| `power` | BLS log-likelihood improvement |
| `sde` | signal detection efficiency of this search pass: `(max(power) − mean(power)) / std(power)` over the whole period grid, population std, sums with `math.fsum` |
| `n_transits` | transits in the searched data that contain at least one point |
| `n_in_transit` | points inside those transits |
| `vetting` | from astropy `BoxLeastSquares.compute_stats` at the peak: `depth_odd`, `depth_odd_err`, `depth_even`, `depth_even_err` (depth of odd and even numbered transits), `odd_even_sigma` = `|odd − even| / sqrt(err_odd² + err_even²)`, `secondary_depth`, `secondary_depth_err` (box depth at phase 0.5, same duration), `secondary_sigma` = depth / err, `max_transit_fraction` = largest per-transit log-likelihood / sum of the positive ones (how much of the signal one event carries) |
| `flags` | `odd_even_mismatch` if `odd_even_sigma > vet_sigma` [`3`]; `secondary_eclipse` if `secondary_sigma > vet_sigma`; `single_transit` if `n_transits < 2` or `max_transit_fraction > single_event_fraction` [`0.8`]. Empty list if none. |

## 6. Reference environment

The Docker image in this repo (base images pinned by digest, `uv.lock`) is the reference
environment. Its output on `tests/vectors/synthetic.csv` must equal
`tests/vectors/synthetic.expected.json` byte for byte.

## 7. What can break byte equality

- Any library version difference (they are hashed on purpose; use the pinned lock file).
- A different input file: MAST may reprocess a sector; the file `sha256` shows that.
- Floating point: the pipeline uses no randomness or clocks, threads only split independent
  periods (see step 8), and the period grid
  avoids numpy's CPU-specific vectorized `exp`. astropy's BLS and numpy's median run
  compiled code from the pinned wheels. Rounding to 8 significant digits hides last-bit
  noise in all but rare cases where a value sits on a rounding edge. Byte equality is
  tested on x86-64 Linux; other platforms are not tested yet.
