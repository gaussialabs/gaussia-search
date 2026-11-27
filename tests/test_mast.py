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
    assert cli.main(["tic", str(L98), "--sectors", "61-62", "--json", str(out), "--top", "1"]) == 0
    doc = json.loads(out.read_text())
    assert doc["target"]["tic"] == L98
    assert doc["data"]["sectors"] == [61, 62]
    # L 98-59 c, P = 3.6906764 d (NASA Exoplanet Archive, Cadieux et al. 2025)
    assert doc["peaks"][0]["period_days"] == pytest.approx(3.6906764, rel=1e-3)
