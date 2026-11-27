import json

import pytest

from gaussia_search import cli, mast
from gaussia_search.lightcurve import InputError

L98 = 307210830


def test_parse_sectors():
    assert mast.parse_sectors("61-63,70") == [61, 62, 63, 70]
    assert mast.parse_sectors("5 2 2") == [2, 5]
    for bad in ("", "a", "9-3", "1-500"):
        with pytest.raises(InputError):
            mast.parse_sectors(bad)


def test_list_products_filters_rows(monkeypatch):
    """Offline: feed a canned MAST response and check which rows are kept."""
    rows = [
        {"obs_id": "tess2023018032328-s0061-0000000307210830-0250-s"},
        {"obs_id": "tess2023018032328-s0061-0000000307210830-0250-a_fast"},  # 20 s cadence
        {"obs_id": "tess2018206190142-s0001-s0006-0000000307210830"},  # multi-sector DV
        {"obs_id": "tess2023043185947-s0062-0000000307210830-0254-s"},
        {"obs_id": "tess2023043185947-s0062-0000000307210830-0299-s"},  # reprocessed
        {"obs_id": "tess2023043185947-s0062-0000000000000001-0254-s"},  # other star
    ]
    payload = json.dumps({"status": "COMPLETE", "data": rows}).encode()
    monkeypatch.setattr(mast, "_request", lambda req: payload)
    assert mast.list_products(L98) == {
        61: "tess2023018032328-s0061-0000000307210830-0250-s",
        62: "tess2023043185947-s0062-0000000307210830-0299-s",
    }


def test_missing_sector_is_an_error(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "list_products", lambda tic: {61: "x"})
    with pytest.raises(mast.FetchError, match="sector"):
        cli.fetch_tic(L98, [60], str(tmp_path))


def test_download_rejects_bad_obs_id(tmp_path):
    with pytest.raises(mast.FetchError):
        mast.download("../../etc/passwd", str(tmp_path))


@pytest.mark.network
def test_mast_lists_l98_59():
    products = mast.list_products(L98)
    assert {61, 62, 63, 64, 65} <= set(products)


@pytest.mark.network
def test_real_search_finds_l98_59_c(tmp_path):
    out = tmp_path / "r.json"
    assert (
        cli.main(
            ["tic", str(L98), "--sectors", "61-62", "--no-cache", "--json", str(out), "--top", "1"]
        )
        == 0
    )
    doc = json.loads(out.read_text())
    assert doc["target"]["tic"] == L98
    assert doc["data"]["sectors"] == [61, 62]
    # L 98-59 c, P = 3.6906764 d (NASA Exoplanet Archive, Cadieux et al. 2025)
    assert doc["peaks"][0]["period_days"] == pytest.approx(3.6906764, rel=1e-3)


def _fake_fits(path, tic, sector):
    """Write a tiny but valid SPOC-like light curve with a transit."""
    import numpy as np
    from astropy.io import fits

    from .synth import make_lc

    lc = make_lc(seed=sector, days=20.0, cadence_min=10.0, start=20.0 * sector)
    cols = [
        fits.Column(name="TIME", format="D", array=lc.time),
        fits.Column(name="PDCSAP_FLUX", format="E", array=lc.flux.astype(np.float32)),
        fits.Column(name="QUALITY", format="J", array=lc.quality.astype(np.int32)),
    ]
    hdr = fits.Header()
    hdr["TICID"] = tic
    hdr["SECTOR"] = sector
    fits.HDUList([fits.PrimaryHDU(header=hdr), fits.BinTableHDU.from_columns(cols)]).writeto(path)


def test_cache_hit_skips_mast(monkeypatch, tmp_path):
    from gaussia_search import cache

    d = cache.mast_dir(str(tmp_path))
    for s, oid in (
        (61, "tess2023018032328-s0061-0000000307210830-0250-s"),
        (62, "tess2023043185947-s0062-0000000307210830-0254-s"),
    ):
        _fake_fits(f"{d}/{oid}_lc.fits", L98, s)

    def boom(*a, **k):
        raise AssertionError("MAST must not be contacted on a full cache hit")

    monkeypatch.setattr(cli, "list_products", boom)
    monkeypatch.setattr(cli, "download", boom)
    out = tmp_path / "r.json"
    argv = ["tic", str(L98), "--sectors", "61-62", "--cache-dir", str(tmp_path), "--offline"]
    assert cli.main([*argv, "--json", str(out)]) == 0
    doc = json.loads(out.read_text())
    assert doc["data"]["sectors"] == [61, 62]
    assert doc["peaks"][0]["period_days"] == pytest.approx(3.3, rel=2e-3)
    # Same cached files, same hash: the cache path is not part of the result.
    out2 = tmp_path / "r2.json"
    assert cli.main([*argv, "--json", str(out2)]) == 0
    assert json.loads(out2.read_text())["result_hash"] == doc["result_hash"]


def test_offline_with_missing_sector_fails(tmp_path):
    argv = ["tic", str(L98), "--sectors", "61", "--cache-dir", str(tmp_path), "--offline"]
    assert cli.main(argv) == 3


def test_partial_cache_downloads_only_missing(monkeypatch, tmp_path):
    from gaussia_search import cache

    d = cache.mast_dir(str(tmp_path))
    have = "tess2023018032328-s0061-0000000307210830-0250-s"
    need = "tess2023043185947-s0062-0000000307210830-0254-s"
    _fake_fits(f"{d}/{have}_lc.fits", L98, 61)
    monkeypatch.setattr(cli, "list_products", lambda tic: {61: have, 62: need})
    fetched = []

    def fake_download(obs_id, dest):
        fetched.append(obs_id)
        _fake_fits(f"{dest}/{obs_id}_lc.fits", L98, 62)
        return f"{dest}/{obs_id}_lc.fits"

    monkeypatch.setattr(cli, "download", fake_download)
    paths = cli.fetch_tic(L98, [61, 62], str(tmp_path))
    assert fetched == [need]
    assert len(paths) == 2


@pytest.mark.network
def test_real_search_finds_all_three_l98_59_planets(tmp_path):
    """The README example: sectors 61-65 recover L 98-59 b, c and d.

    Catalog periods: NASA Exoplanet Archive default solutions (Cadieux et al. 2025).
    The tolerance is about two steps of the period grid (step dP/P = 1.0e-4 here).
    """
    out = tmp_path / "r.json"
    assert cli.main(["tic", str(L98), "--sectors", "61-65", "--no-cache", "--json", str(out)]) == 0
    doc = json.loads(out.read_text())
    found = sorted(p["period_days"] for p in doc["peaks"])
    catalog = [2.253114, 3.6906764, 7.450729]  # b, c, d
    for f, c in zip(found, catalog, strict=True):
        assert f == pytest.approx(c, rel=2e-4)
    assert all(p["flags"] == [] for p in doc["peaks"])
