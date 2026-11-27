"""Reading light curves from SPOC FITS files or plain CSV files."""

from __future__ import annotations

import csv
import hashlib
import os
from dataclasses import dataclass

import numpy as np


class InputError(ValueError):
    """The input file is missing, unreadable or not a light curve we understand."""


@dataclass
class LightCurve:
    """One light curve segment (one file). Times are in days."""

    time: np.ndarray
    flux: np.ndarray
    quality: np.ndarray
    source: dict  # file metadata that goes into the result (name, sha256, bytes, kind, ...)


def sha256_file(path: str) -> tuple[str, int]:
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def is_fits(path: str) -> bool:
    with open(path, "rb") as f:
        return f.read(9) == b"SIMPLE  ="


def read_spoc_fits(path: str) -> LightCurve:
    """Read TIME, PDCSAP_FLUX and QUALITY from a TESS SPOC light curve file."""
    from astropy.io import fits

    digest, size = sha256_file(path)
    try:
        with fits.open(path, memmap=False) as hdul:
            hdr = hdul[0].header
            data = hdul[1].data
            cols = {c.upper() for c in data.columns.names}
            for need in ("TIME", "PDCSAP_FLUX", "QUALITY"):
                if need not in cols:
                    raise InputError(f"{path}: FITS table has no {need} column (not a SPOC LC?)")
            time = np.asarray(data["TIME"], dtype=np.float64)
            flux = np.asarray(data["PDCSAP_FLUX"], dtype=np.float64)
            quality = np.asarray(data["QUALITY"], dtype=np.int64)
            source = {
                "kind": "spoc_fits",
                "name": os.path.basename(path),
                "sha256": digest,
                "bytes": size,
                "tic": int(hdr["TICID"]) if "TICID" in hdr else None,
                "sector": int(hdr["SECTOR"]) if "SECTOR" in hdr else None,
            }
    except InputError:
        raise
    except Exception as e:  # astropy raises many types for broken files
        raise InputError(f"{path}: cannot read FITS light curve ({e})") from e
    return LightCurve(time=time, flux=flux, quality=quality, source=source)


def read_csv(path: str) -> LightCurve:
    """Read a CSV with a header row: ``time,flux`` and optionally ``quality``.

    Time must be in days. Rows with an empty or non-numeric value become NaN and
    are dropped by the quality mask.
    """
    digest, size = sha256_file(path)
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        try:
            header = [h.strip().lower() for h in next(reader)]
        except StopIteration:
            raise InputError(f"{path}: empty CSV") from None
        if "time" not in header or "flux" not in header:
            raise InputError(f"{path}: CSV header must contain 'time' and 'flux' columns")
        it, iflux = header.index("time"), header.index("flux")
        iq = header.index("quality") if "quality" in header else None
        t, fl, q = [], [], []

        def num(row: list[str], i: int) -> float:
            try:
                return float(row[i])
            except (ValueError, IndexError):
                return float("nan")

        for row in reader:
            if not row:
                continue
            t.append(num(row, it))
            fl.append(num(row, iflux))
            if iq is not None:
                v = num(row, iq)
                q.append(int(v) if np.isfinite(v) else 1)
            else:
                q.append(0)
    if not t:
        raise InputError(f"{path}: CSV has no data rows")
    source = {
        "kind": "csv",
        "name": os.path.basename(path),
        "sha256": digest,
        "bytes": size,
        "tic": None,
        "sector": None,
    }
    return LightCurve(
        time=np.asarray(t, dtype=np.float64),
        flux=np.asarray(fl, dtype=np.float64),
        quality=np.asarray(q, dtype=np.int64),
        source=source,
    )


def read_any(path: str) -> LightCurve:
    if not os.path.isfile(path):
        raise InputError(f"{path}: no such file")
    return read_spoc_fits(path) if is_fits(path) else read_csv(path)
