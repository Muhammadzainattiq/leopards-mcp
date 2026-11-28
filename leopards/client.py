"""Thin async HTTP client for the Leopards Courier eCom merchant API (v2)."""

from __future__ import annotations

import base64
from typing import Any

import httpx

from . import config


class LeopardsError(RuntimeError):
    """Raised when Leopards rejects a request or returns an unusable response."""


def _clean(data: dict[str, Any] | None) -> dict[str, Any]:
    return {k: v for k, v in (data or {}).items() if v is not None}


async def request(
    method: str,
    endpoint: str,
    api_key: str,
    api_password: str,
    *,
    data: dict[str, Any] | None = None,
    json_format: bool = True,
    expect: str = "json",
) -> Any:
    """Call a Leopards endpoint and normalise the result.

    Leopards authenticates with ``api_key`` / ``api_password`` inside the
    request itself: in the JSON body for POST, in the query string for GET.

    ``json_format`` appends ``/format/json/`` to the endpoint, which every
    endpoint uses except the PDF download of a load sheet. ``expect`` is
    ``"json"`` for the usual status/error envelope or ``"pdf"`` for binary.
    """
    if not api_key or not api_password:
        raise LeopardsError("No Leopards API key / password available.")

    suffix = "/format/json/" if json_format else "/"
    url = f"{config.BASE_URL}/{endpoint}{suffix}"
    payload = {"api_key": api_key, "api_password": api_password, **_clean(data)}

    async with httpx.AsyncClient(
        timeout=config.REQUEST_TIMEOUT, follow_redirects=True
    ) as client:
        try:
            if method == "GET":
                response = await client.get(url, params=payload)
            else:
                response = await client.request(
                    method,
                    url,
                    json=payload,
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise LeopardsError(f"Could not reach Leopards at {url}: {exc}") from exc

    if expect == "pdf":
        return _as_pdf(response, url)
    return _as_json(response, url)


def _as_json(response: httpx.Response, url: str) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        raise LeopardsError(
            f"Leopards returned a non-JSON response from {url} "
            f"(HTTP {response.status_code}): {response.text[:500]}"
        ) from None

    if not isinstance(body, dict):
        return {"status": 1, "error": 0, "data": body}

    # Leopards reports success as status 1 (sometimes the string "1") and puts
    # failures in `error`, which may be a string or a per-field/per-CN object.
    status = str(body.get("status", "")).strip()
    if response.status_code >= 400 or status != "1":
        error = body.get("error") or body.get("message") or response.text[:500]
        raise LeopardsError(
            f"Leopards error from {url} (HTTP {response.status_code}, "
            f"status {status or 'missing'}): {error}"
        )
    return body


def _as_pdf(response: httpx.Response, url: str) -> dict[str, Any]:
    content_type = response.headers.get("content-type", "").lower()
    if response.status_code >= 400 or "pdf" not in content_type:
        # Failures come back as the JSON envelope.
        if not response.content.startswith(b"%PDF"):
            return _as_json(response, url)

    return {
        "status": 1,
        "contentType": "application/pdf",
        "sizeBytes": len(response.content),
        "pdfBase64": base64.b64encode(response.content).decode("ascii"),
    }
