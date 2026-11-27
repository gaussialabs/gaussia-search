"""Fetch TESS SPOC 2-minute light curves from MAST's public HTTP API (no token).

Two endpoints are used:

- ``POST https://mast.stsci.edu/api/v0/invoke`` with service ``Mast.Caom.Filtered`` to list
  the SPOC time series observations of a TIC ID.
- ``GET https://mast.stsci.edu/api/v0.1/Download/file?uri=mast:TESS/product/<obs_id>_lc.fits``
  to download one light curve file (MAST redirects to its public S3 bucket).
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .lightcurve import InputError

INVOKE_URL = "https://mast.stsci.edu/api/v0/invoke"
DOWNLOAD_URL = "https://mast.stsci.edu/api/v0.1/Download/file?uri=mast:TESS/product/{}"
USER_AGENT = f"gaussia-search/{__version__}"
TIMEOUT_S = 60
RETRIES = 3

# Single-sector SPOC 2-minute light curve, e.g.
# tess2023018032328-s0061-0000000307210830-0250-s
# (multi-sector DV products like tess2018206190142-s0001-s0006-... do not match).
OBS_ID_RE = re.compile(r"^tess\d{13}-s(\d{4})-(\d{16})-\d{4}-s$")


class FetchError(RuntimeError):
    """MAST could not be reached or returned something unexpected."""


def parse_sectors(text: str) -> list[int]:
    """Parse ``"61-65,70"`` into ``[61, 62, 63, 64, 65, 70]``."""
    out: set[int] = set()
    for part in text.replace(" ", ",").split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise InputError(f"bad sector list: {text!r}")
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if b < a or b - a > 200:
            raise InputError(f"bad sector range: {part!r}")
        out.update(range(a, b + 1))
    if not out:
        raise InputError("empty sector list")
    return sorted(out)


def _request(req: urllib.request.Request) -> bytes:
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code < 500:
                raise FetchError(f"MAST returned HTTP {e.code} for {req.full_url}") from e
            last = e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
        time.sleep(2.0 * (attempt + 1))
    raise FetchError(f"MAST unreachable after {RETRIES} tries: {last}")


def list_products(tic: int) -> dict[int, str]:
    """Return ``{sector: obs_id}`` for the SPOC 2-minute light curves of ``tic``.

    If MAST lists more than one product for a sector, the highest ``obs_id``
    (latest processing) is used.
    """
    request = {
        "service": "Mast.Caom.Filtered",
        "format": "json",
        "params": {
            "columns": "obs_id,sequence_number,t_exptime,provenance_name",
            "filters": [
                {"paramName": "obs_collection", "values": ["TESS"]},
                {"paramName": "dataproduct_type", "values": ["timeseries"]},
                {"paramName": "provenance_name", "values": ["SPOC"]},
                {"paramName": "target_name", "values": [str(tic)]},
            ],
        },
    }
    body = urllib.parse.urlencode({"request": json.dumps(request)}).encode()
    req = urllib.request.Request(
        INVOKE_URL,
        data=body,
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        payload = json.loads(_request(req))
    except json.JSONDecodeError as e:
        raise FetchError(f"MAST returned invalid JSON: {e}") from e
    if payload.get("status") != "COMPLETE":
        raise FetchError(f"MAST query status {payload.get('status')!r}: {payload.get('msg')}")
    found: dict[int, str] = {}
    for row in payload.get("data", []):
        m = OBS_ID_RE.match(str(row.get("obs_id", "")))
        if not m or int(m.group(2)) != tic:
            continue
        sector = int(m.group(1))
        if sector not in found or row["obs_id"] > found[sector]:
            found[sector] = row["obs_id"]
    return found


def download(obs_id: str, dest_dir: str) -> str:
    """Download ``<obs_id>_lc.fits`` into ``dest_dir`` and return its path.

    The file is written to a temporary name and renamed only after it is checked
    to be a FITS file, so a broken download never leaves a half file behind.
    """
    if not OBS_ID_RE.match(obs_id):
        raise FetchError(f"unexpected obs_id {obs_id!r}")
    name = f"{obs_id}_lc.fits"
    path = os.path.join(dest_dir, name)
    req = urllib.request.Request(DOWNLOAD_URL.format(name), headers={"User-Agent": USER_AGENT})
    data = _request(req)
    if not data.startswith(b"SIMPLE  ="):
        raise FetchError(f"{name}: download is not a FITS file ({len(data)} bytes)")
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return path
