"""Command line interface: ``gaussia-search file|hash``."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .canonical import HASH_FIELD, pretty_json, result_hash
from .lightcurve import InputError, read_any
from .pipeline import Config, SearchError, run

EXIT_OK = 0
EXIT_MISMATCH = 1
EXIT_USAGE = 2
EXIT_DATA = 3


def _add_search_options(p: argparse.ArgumentParser) -> None:
    d = Config()
    p.add_argument("--json", metavar="OUT", help="write the result JSON here (default: stdout)")
    p.add_argument("--top", type=int, default=d.top_n, help=f"peaks to return (default {d.top_n})")
    p.add_argument(
        "--period-min",
        type=float,
        default=d.period_min_days,
        help=f"shortest period in days (default {d.period_min_days})",
    )
    p.add_argument(
        "--period-max",
        type=float,
        default=d.period_max_days,
        help=f"longest period in days, also capped at baseline/2 (default {d.period_max_days})",
    )
    p.add_argument(
        "--window",
        type=float,
        default=d.detrend_window_days,
        help=f"detrend window in days (default {d.detrend_window_days})",
    )


def _config(a: argparse.Namespace) -> Config:
    return Config(
        top_n=a.top,
        period_min_days=a.period_min,
        period_max_days=a.period_max,
        detrend_window_days=a.window,
    )


def _summary(doc: dict) -> str:
    lines = [
        f"points {doc['data']['n_points']}  baseline {doc['data']['baseline_days']:.2f} d  "
        f"noise {doc['data']['noise_ppm']:.0f} ppm  periods searched {doc['grid']['n_periods']}"
    ]
    for p in doc["peaks"]:
        lines.append(
            f"#{p['rank']}  P={p['period_days']:.5f} d  t0={p['t0']:.4f}  "
            f"dur={p['duration_days'] * 24:.2f} h  depth={p['depth_ppm']:.0f} ppm  "
            f"SNR={p['snr']:.1f}  transits={p['n_transits']}"
        )
    lines.append(doc[HASH_FIELD])
    return "\n".join(lines)


def _emit(doc: dict, out: str | None) -> None:
    text = pretty_json(doc)
    if out:
        with open(out, "w", encoding="ascii") as f:
            f.write(text)
        print(_summary(doc), file=sys.stderr)
    else:
        sys.stdout.write(text)
        print(_summary(doc), file=sys.stderr)


def cmd_file(a: argparse.Namespace) -> int:
    lcs = [read_any(p) for p in a.paths]
    _emit(run(lcs, _config(a)), a.json)
    return EXIT_OK


def cmd_hash(a: argparse.Namespace) -> int:
    try:
        with open(a.result, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read {a.result}: {e}", file=sys.stderr)
        return EXIT_USAGE
    if not isinstance(doc, dict):
        print("error: result must be a JSON object", file=sys.stderr)
        return EXIT_USAGE
    h = result_hash(doc)
    print(h)
    stored = doc.get(HASH_FIELD)
    if stored is None:
        print("note: file has no result_hash field", file=sys.stderr)
        return EXIT_OK
    if stored != h:
        print(f"MISMATCH: file says {stored}", file=sys.stderr)
        return EXIT_MISMATCH
    print("ok: matches result_hash in file", file=sys.stderr)
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gaussia-search",
        description="Deterministic BLS transit search over TESS light curves (Gaussia node step).",
    )
    p.add_argument("--version", action="version", version=f"gaussia-search {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    pf = sub.add_parser(
        "file", help="search local SPOC FITS or CSV light curves (several = stitched)"
    )
    pf.add_argument("paths", nargs="+", metavar="path")
    _add_search_options(pf)
    pf.set_defaults(func=cmd_file)

    ph = sub.add_parser("hash", help="recompute and check the result_hash of a result JSON")
    ph.add_argument("result")
    ph.set_defaults(func=cmd_hash)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.func(a)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_USAGE
    except SearchError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_DATA


if __name__ == "__main__":
    sys.exit(main())
