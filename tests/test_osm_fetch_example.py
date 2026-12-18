"""Download-helper tests use mocked responses; they never contact OSM."""
from contextlib import contextmanager
import importlib.util
import io
import json
from pathlib import Path
import urllib.error

import pytest

pytest.importorskip("osm2geojson")
pytest.importorskip("shapely")

spec = importlib.util.spec_from_file_location("osm_fetch_example",
    Path(__file__).resolve().parents[1]/"examples/fetch_osm_test_extract.py")
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)


@contextmanager
def response(payload):
    stream = io.BytesIO(payload)
    stream.status = 200
    yield stream


def test_no_implicit_download(tmp_path,monkeypatch):
    monkeypatch.setattr(fetch.urllib.request,"urlopen",lambda *a,**k: pytest.fail("Network must not run"))
    with pytest.raises(ValueError,match="--download"):
        fetch.main(tmp_path,False)
    assert not list(tmp_path.iterdir())


def test_html_error_kept_not_converted(tmp_path,monkeypatch):
    monkeypatch.setattr(fetch.urllib.request,"urlopen",lambda *a,**k: response(b"<html>Database unavailable</html>"))
    with pytest.raises(ValueError,match="non-JSON"):
        fetch.main(tmp_path,True)
    assert (tmp_path/"overpass.json").read_bytes().startswith(b"<html>")
    assert json.loads((tmp_path/"download-receipt.json").read_text())["http_status"] == 200
    assert not (tmp_path/"landcover.geojson").exists()


def test_http_error_saved_without_retry(tmp_path,monkeypatch):
    calls = []
    def failed(request,**kwargs):
        calls.append(request)
        raise urllib.error.HTTPError(request.full_url,502,"Bad Gateway",{},io.BytesIO(b"Bad Gateway"))
    monkeypatch.setattr(fetch.urllib.request,"urlopen",failed)
    with pytest.raises(ValueError,match="HTTP 502"):
        fetch.main(tmp_path,True)
    assert len(calls) == 1
    assert (tmp_path/"overpass.json").read_bytes() == b"Bad Gateway"
    assert not (tmp_path/"landcover.geojson").exists()


def test_valid_conversion_receipt_and_frozen_output(tmp_path,monkeypatch):
    # A tiny CLOSED way, not a reconstruction or a network acquisition.
    coordinates = [(52.2,4.5),(52.2,4.51),(52.21,4.51),(52.21,4.5),(52.2,4.5)]
    payload = json.dumps(dict(elements=[dict(type="way",id=1,tags=dict(landuse="grass"),
        nodes=[1,2,3,4,1],geometry=[dict(lat=lat,lon=lon) for lat,lon in coordinates])])).encode()
    monkeypatch.setattr(fetch.urllib.request,"urlopen",lambda *a,**k: response(payload))
    fetch.main(tmp_path,True)
    provenance = json.loads((tmp_path/"extract-provenance.json").read_text())
    receipt = json.loads((tmp_path/"download-receipt.json").read_text())
    assert provenance["polygons"] == 1
    assert provenance["retrieved_utc"] == receipt["retrieved_utc"]
    assert provenance["raw_sha256"] == receipt["raw_sha256"]
    with pytest.raises(FileExistsError,match="already exists"):
        fetch.main(tmp_path,False)


def test_cached_endpoint_not_relabelled(tmp_path,monkeypatch):
    monkeypatch.setattr(fetch.urllib.request,"urlopen",lambda *a,**k: response(b"<html>Unavailable</html>"))
    with pytest.raises(ValueError,match="non-JSON"):
        fetch.main(tmp_path,True)
    with pytest.raises(ValueError,match="endpoint or hashes"):
        fetch.main(tmp_path,False,endpoint="https://example.invalid/interpreter")
