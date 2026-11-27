"""On-disk cache for downloaded light curves.

Location, first match wins: ``--cache-dir``, ``$GAUSSIA_SEARCH_CACHE``,
``$XDG_CACHE_HOME/gaussia-search``, ``~/.cache/gaussia-search``. MAST files live in
``<cache>/mast/<obs_id>_lc.fits`` under their original MAST names. Files are only
ever written whole (download to ``.part``, check, rename), so a file in the cache is
either complete or absent.
"""

from __future__ import annotations

import glob
import os

from .mast import OBS_ID_RE


def default_dir() -> str:
    env = os.environ.get("GAUSSIA_SEARCH_CACHE")
    if env:
        return env
    xdg = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(xdg, "gaussia-search")


def mast_dir(root: str) -> str:
    d = os.path.join(root, "mast")
    os.makedirs(d, exist_ok=True)
    return d


def cached_path(root: str, obs_id: str) -> str | None:
    p = os.path.join(mast_dir(root), f"{obs_id}_lc.fits")
    return p if os.path.isfile(p) else None


def cached_sector(root: str, tic: int, sector: int) -> str | None:
    """Obs id of a cached 2-min light curve for (tic, sector), highest if several."""
    pattern = os.path.join(mast_dir(root), f"tess*-s{sector:04d}-{tic:016d}-*-s_lc.fits")
    ids = []
    for p in glob.glob(pattern):
        obs_id = os.path.basename(p)[: -len("_lc.fits")]
        if OBS_ID_RE.match(obs_id):
            ids.append(obs_id)
    return max(ids) if ids else None
