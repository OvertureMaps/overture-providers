"""Tests for the geoBoundaries, LINZ, and Last-Modified division sources."""

import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from overture_dataset_configs.adapters.divisions import (
    GeoBoundariesSource,
    LastModifiedSource,
    LinzSource,
)
from overture_dataset_configs.adapters.divisions import linz as linz_module

_GB_API = "https://www.geoboundaries.org/api/current/gbOpen/AGO/ADM2/"
_GB_DOWNLOAD = "https://www.geoboundaries.org/data/geoBoundaries-AGO-ADM2.geojson"


def _json_response(payload: dict[str, Any]) -> MagicMock:
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode()
    resp.__enter__ = lambda s: s
    resp.__exit__ = MagicMock(return_value=False)
    return resp


def test_geoboundaries_sends_own_user_agent_and_parses_build_date():
    response = _json_response(
        {"gjDownloadURL": _GB_DOWNLOAD, "buildDate": "Nov 02, 2026"}
    )
    source = GeoBoundariesSource(_GB_API)

    with patch("urllib.request.urlopen", return_value=response) as urlopen:
        assert source.resolve_url() == _GB_DOWNLOAD
        assert source.resolve_version() == "20261102"

    request = urlopen.call_args.args[0]
    assert request.full_url == _GB_API
    user_agent = request.get_header("User-agent")
    assert user_agent and not user_agent.startswith("Python-urllib")


def test_linz_version_is_published_date_without_dashes():
    response = _json_response({"published_at": "2026-03-03T00:15:08.890986Z"})
    source = LinzSource("https://example/layers/1/", "https://example/exports/", "k")

    with patch("urllib.request.urlopen", return_value=response) as urlopen:
        assert source.resolve_version() == "20260303"

    request = urlopen.call_args.args[0]
    assert request.get_header("Authorization") == "key k"


def test_linz_url_returns_redirect_location_with_api_key():
    export_url = "https://data.linz.govt.nz/services/api/v1.x/exports/42/"
    download_url = "https://data.linz.govt.nz/downloads/42.zip?token=abc"
    redirect = MagicMock(status=302)
    redirect.getheader.return_value = "https://s3.example/signed?X-Amz=1"
    conn = MagicMock()
    conn.getresponse.return_value = redirect
    responses = [
        _json_response({"url": export_url}),
        _json_response({"state": "complete", "download_url": download_url}),
    ]
    source = LinzSource(
        "https://data.linz.govt.nz/services/api/v1.x/layers/1/",
        "https://data.linz.govt.nz/services/api/v1.x/exports/",
        "test-key",
    )

    with (
        patch.object(linz_module.time, "sleep"),
        patch("urllib.request.urlopen", side_effect=responses),
        patch.object(linz_module.http.client, "HTTPSConnection", return_value=conn),
    ):
        assert source.resolve_url() == "https://s3.example/signed?X-Amz=1"

    assert conn.request.call_args.args[1] == "/downloads/42.zip?token=abc"
    assert conn.request.call_args.kwargs["headers"] == {"Authorization": "key test-key"}


@pytest.mark.parametrize(
    ("crs", "format_type", "expected_formats", "expects_crs"),
    [
        ("EPSG:4326", "vector", {"vector": "text/csv"}, True),
        (None, "table", {"table": "text/csv"}, False),
    ],
)
def test_linz_export_payload_matches_layer_or_table(
    crs: str | None,
    format_type: str,
    expected_formats: dict[str, str],
    expects_crs: bool,
):
    export_url = "https://data.linz.govt.nz/services/api/v1.x/exports/42/"
    redirect = MagicMock(status=302)
    redirect.getheader.return_value = "https://s3.example/signed"
    conn = MagicMock()
    conn.getresponse.return_value = redirect
    responses = [
        _json_response({"url": export_url}),
        _json_response({"state": "complete", "download_url": "https://x/d.zip"}),
    ]
    source = LinzSource(
        "https://example/layers/1/",
        "https://example/exports/",
        "k",
        crs=crs,
        format_type=format_type,
    )

    with (
        patch.object(linz_module.time, "sleep"),
        patch("urllib.request.urlopen", side_effect=responses) as urlopen,
        patch.object(linz_module.http.client, "HTTPSConnection", return_value=conn),
    ):
        source.resolve_url()

    export_request = urlopen.call_args_list[0].args[0]
    payload = json.loads(export_request.data)
    assert export_request.get_method() == "POST"
    assert payload["formats"] == expected_formats
    assert payload["items"] == [{"item": "https://example/layers/1/"}]
    assert ("crs" in payload) is expects_crs
    if expects_crs:
        assert payload["crs"] == crs


def test_linz_url_raises_when_export_errors():
    responses = [
        _json_response({"url": "https://example/exports/42/"}),
        _json_response({"state": "error"}),
    ]
    source = LinzSource("l", "https://example/exports/", "k")

    with (
        patch.object(linz_module.time, "sleep"),
        patch("urllib.request.urlopen", side_effect=responses),
        pytest.raises(RuntimeError, match="LINZ export failed"),
    ):
        source.resolve_url()


def test_last_modified_source_uses_header_date_as_version():
    response = MagicMock()
    response.headers.get.return_value = "Sat, 01 Mar 2025 12:00:00 GMT"
    response.__enter__ = lambda s: s
    response.__exit__ = MagicMock(return_value=False)
    source = LastModifiedSource("https://example.com/data.tsv")

    with patch("urllib.request.urlopen", return_value=response) as urlopen:
        assert source.resolve_version() == "20250301"
    assert "context" not in urlopen.call_args.kwargs
    assert urlopen.call_args.args[0].get_method() == "HEAD"
    assert source.resolve_url() == "https://example.com/data.tsv"
