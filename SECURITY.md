# Security policy

## Reporting a vulnerability

Email **core@gaussia.app** with the details and, if you can, steps to reproduce. Please do
not open a public issue for a security problem.

We aim to reply within three working days and to agree on a fix and disclosure date with you.

## Supported versions

Only the latest release gets security fixes.

## Scope

gaussia-search parses light curve files and writes a JSON result whose hash nodes commit to.
Reports we care about most:

- Input files (FITS or CSV) that make the tool hang, crash or use unbounded memory.
- Two different results that produce the same `result_hash`, or one input that produces
  different hashes on identical setups (this would break blind matching).
- Anything in the CLI output or result JSON that could run code when displayed.
