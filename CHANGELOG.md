# Changelog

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
