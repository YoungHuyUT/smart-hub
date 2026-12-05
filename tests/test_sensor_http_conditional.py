"""Test HTTP conditional GET (ETag/If-Modified-Since) support."""

import pytest
from unittest.mock import patch, Mock
from modules.sensors.http import get_json_conditional


def test_get_json_conditional_returns_304():
    """Test conditional GET returns 304 with None data when not modified."""
    with patch("modules.sensors.http.urlopen") as mock_urlopen:
        mock_resp = Mock()
        mock_resp.status = 304
        mock_resp.headers = {}
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        data, etag, last_modified, status = get_json_conditional(
            "https://test/feed",
            etag="abc123",
            last_modified="Wed, 01 Jan 2025 00:00:00 GMT"
        )

        assert status == 304
        assert data is None
        assert etag == "abc123"
        assert last_modified == "Wed, 01 Jan 2025 00:00:00 GMT"


def test_get_json_conditional_returns_200_with_new_data():
    """Test conditional GET returns 200 with new data when modified."""
    with patch("modules.sensors.http.urlopen") as mock_urlopen:
        mock_resp = Mock()
        mock_resp.status = 200
        mock_resp.headers = {"ETag": "new-etag-456", "Last-Modified": "Wed, 01 Jan 2025 12:00:00 GMT"}
        mock_resp.read.return_value = b'{"data": "new"}'
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        data, etag, last_modified, status = get_json_conditional(
            "https://test/feed",
            etag="abc123",
            last_modified="Wed, 01 Jan 2025 00:00:00 GMT"
        )

        assert status == 200
        assert data == {"data": "new"}
        assert etag == "new-etag-456"
        assert last_modified == "Wed, 01 Jan 2025 12:00:00 GMT"


def test_get_json_conditional_without_headers():
    """Test conditional GET works without initial headers (first request)."""
    with patch("modules.sensors.http.urlopen") as mock_urlopen:
        mock_resp = Mock()
        mock_resp.status = 200
        mock_resp.headers = {"ETag": "first-etag", "Last-Modified": "Wed, 01 Jan 2025 00:00:00 GMT"}
        mock_resp.read.return_value = b'{"data": "first"}'
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        data, etag, last_modified, status = get_json_conditional("https://test/feed")

        assert status == 200
        assert data == {"data": "first"}
        assert etag == "first-etag"
        # Verify no conditional headers sent
        call_args = mock_urlopen.call_args
        request = call_args[0][0]
        assert "If-None-Match" not in request.headers
        assert "If-Modified-Since" not in request.headers


def test_get_json_conditional_raises_on_error():
    """Test conditional GET raises on 4xx/5xx status."""
    from urllib.error import HTTPError
    from modules.sensors.http import SensorSourceError

    with patch("modules.sensors.http.urlopen") as mock_urlopen:
        mock_resp = Mock()
        mock_resp.status = 404
        mock_resp.read.return_value = b"Not Found"
        mock_urlopen.side_effect = HTTPError("https://test/feed", 404, "Not Found", {}, None)

        with pytest.raises(SensorSourceError):
            get_json_conditional("https://test/feed")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])