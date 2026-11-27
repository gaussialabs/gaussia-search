# Changelog

## v0.1.0

- `gaussia-search file <path>`: BLS transit search over one local SPOC FITS or CSV light curve.
- Pipeline: quality mask, median normalization, 1-day sliding-median detrend, upward 4σ clip,
  log-uniform period grid, 8 durations, iterative top-3 peaks with transit masking.
- Canonical JSON (sorted keys, `%.7e` floats) and `result_hash` = sha256 over it. Format in SPEC.md.
- `gaussia-search hash <result.json>` recomputes and checks the hash (exit 1 on mismatch).
- Tests: injection recovery, two-planet recovery, quality masking, determinism, golden vector,
  canonical JSON vectors. CI (ruff + pytest) and tag-driven GitHub releases.
