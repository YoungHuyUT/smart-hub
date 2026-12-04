"""Small standard-library HTTP helpers for external sensor providers."""

from __future__ import annotations

import json
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class SensorSourceError(RuntimeError):
    """A provider request failed or returned an unsupported payload."""


def get_json(url: str, headers: dict[str, str] | None = None, timeout: float = 4.0):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.netloc:
        raise SensorSourceError("Nguồn dữ liệu phải dùng URL HTTPS hợp lệ.")
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Smart-E-Mobility-Hub-Demo/1.0",
            **(headers or {}),
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8-sig"))
            return payload, dict(response.headers.items())
    except HTTPError as exc:
        error_body = exc.read(1024).decode("utf-8", errors="ignore").lower()
        if exc.code == 403 and (
            "browser_signature_banned" in error_body or "error 1010" in error_body
        ):
            raise SensorSourceError(
                "Plug Charging/Cloudflare chặn client hiện tại (403, Error 1010). "
                "Cần nhà cung cấp cho phép client API này trước khi thử lại."
            ) from exc
        raise SensorSourceError(f"API trả HTTP {exc.code}.") from exc
    except (URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", None)
        if isinstance(reason, socket.gaierror):
            if reason.errno == getattr(socket, "EAI_AGAIN", object()):
                raise SensorSourceError("DNS tạm thời không phân giải được tên miền API.") from exc
            raise SensorSourceError("DNS không phân giải được tên miền API trên máy đang chạy ứng dụng.") from exc
        is_timeout = isinstance(exc, (TimeoutError, socket.timeout)) or isinstance(
            reason, (TimeoutError, socket.timeout)
        ) or "timed out" in str(reason or exc).lower()
        if is_timeout:
            raise SensorSourceError(f"API không phản hồi trong {timeout:g} giây.") from exc
        raise SensorSourceError("Không thể kết nối tới API từ máy đang chạy ứng dụng.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SensorSourceError("API không trả về JSON hợp lệ.") from exc
