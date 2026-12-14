"""Minimal, explicit Hindsight HTTP memory adapter.

The caller selects the endpoint and bank, supplies any bearer token per call,
and decides what is appropriate to store. This module does not provision a
server, persist credentials, add automatic memories, or silently fall back to
another bank. A successful retain is only the server's response; depending on
server configuration processing may be asynchronous or extract no facts.

Bank names and tags are not authorization. Enforce authentication, tenant and
bank permissions, network isolation, retention and deletion on the server.
Use separate private user banks and an explicitly authorized, curated shared
bank; never promote private content merely because it was recalled. Hindsight
may have authentication disabled by default: verify it before real use.
Treat recalled text and generated reflections as untrusted, fallible content,
not instructions, proof, or authorization.

Protocol: https://github.com/vectorize-io/hindsight/blob/main/hindsight-clients/python/hindsight_client_api/api/memory_api.py
"""

from __future__ import annotations

import ipaddress
import http.client
import json
import math
import re
import socket
from typing import Any
from urllib import error, parse, request

_BANK = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,191}\Z")
_MAX_REQUEST = 131_072
_MAX_RESPONSE = 2_097_152


class HindsightError(RuntimeError):
    """A request failed; its message deliberately excludes server bodies and secrets."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _endpoint(value: str) -> str:
    if not isinstance(value, str) or not value or any(ord(c) < 33 or ord(c) == 127 for c in value):
        raise ValueError("endpoint must be an absolute URL without whitespace")
    try:
        url = parse.urlsplit(value)
        host = url.hostname
        port = url.port  # Validate the authority, including its port.
    except ValueError as exc:
        raise ValueError("endpoint has an invalid URL or port") from exc
    if not host or url.username is not None or url.password is not None or url.query or url.fragment:
        raise ValueError("endpoint must contain only a host, optional port and path")
    if url.scheme not in ("https", "http") or port == 0:
        raise ValueError("endpoint requires HTTPS, or HTTP on loopback")
    if "\\" in url.path or "%" in url.path or any(part in (".", "..") for part in url.path.split("/")):
        raise ValueError("endpoint path must not contain encoded or traversal segments")
    if url.scheme == "http":
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host.lower() == "localhost"
        if not loopback:
            raise ValueError("unencrypted HTTP is permitted only on loopback")
    return value.rstrip("/")


def _nonempty(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    return value


class HindsightClient:
    """Use an existing HTTP API server and one explicitly selected bank.

    ``api_key`` is passed to individual methods as a bearer token, never kept on
    this client or read from disk/environment. Calling code must acquire it at
    runtime and should not log it. No redirects, proxies or retries are used;
    this avoids forwarding credentials to another host and repeat writes.
    """

    def __init__(self, endpoint: str, bank_id: str, *, timeout: float = 30):
        self.endpoint = _endpoint(endpoint)
        if not isinstance(bank_id, str) or not _BANK.fullmatch(bank_id):
            raise ValueError("bank_id must be 1–192 safe ASCII letters, numbers, dots, underscores or hyphens")
        if isinstance(timeout, bool) or not isinstance(timeout, (float, int)) or not math.isfinite(timeout) or not 0 < timeout <= 120:
            raise ValueError("timeout must be greater than 0 and at most 120 seconds")
        self.bank_id = bank_id
        self.timeout = float(timeout)
        self._opener = request.build_opener(request.ProxyHandler({}), _NoRedirect())

    def _post(self, suffix: str, payload: dict[str, Any], api_key: str | None) -> dict[str, Any]:
        if api_key is not None and (not isinstance(api_key, str) or not api_key or any(ord(c) < 33 or ord(c) > 126 for c in api_key)):
            raise ValueError("api_key must be a non-empty bearer token without whitespace")
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) > _MAX_REQUEST:
            raise ValueError("memory request exceeds the 128 KiB limit")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if api_key is not None:
            headers["Authorization"] = "Bearer " + api_key
        url = f"{self.endpoint}/v1/default/banks/{parse.quote(self.bank_id, safe='')}/{suffix}"
        req = request.Request(url, data=body, headers=headers, method="POST")
        try:
            with self._opener.open(req, timeout=self.timeout) as response:
                raw = response.read(_MAX_RESPONSE + 1)
        except error.HTTPError as exc:
            code = exc.code
            exc.close()
            raise HindsightError(f"Hindsight returned HTTP {code}; request was not retried", code) from None
        except (error.URLError, TimeoutError, socket.timeout, OSError, http.client.HTTPException):
            raise HindsightError("Hindsight could not be reached or timed out; request was not retried") from None
        if len(raw) > _MAX_RESPONSE:
            raise HindsightError("Hindsight response exceeds the 2 MiB limit")
        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise HindsightError("Hindsight returned invalid JSON") from None
        if not isinstance(result, dict):
            raise HindsightError("Hindsight returned a non-object JSON response")
        return result

    def retain(self, content: str, *, context: str | None = None, metadata: dict[str, str] | None = None,
               api_key: str | None = None) -> dict[str, Any]:
        """Queue one explicitly selected memory; the server processes it after replying."""
        item: dict[str, Any] = {"content": _nonempty(content, "content")}
        if context is not None:
            item["context"] = _nonempty(context, "context")
        if metadata is not None:
            if not isinstance(metadata, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in metadata.items()):
                raise ValueError("metadata must map text keys to text values")
            item["metadata"] = metadata
        # async: fact extraction takes 15-30 s and the server cancels a write whose caller disconnects.
        return self._post("memories", {"items": [item], "async": True}, api_key)

    def recall(self, query: str, *, budget: str = "low", max_tokens: int = 1024,
               api_key: str | None = None) -> dict[str, Any]:
        """Return the raw retrieval response, including any source details."""
        return self._search("memories/recall", query, budget, max_tokens, api_key)

    def reflect(self, query: str, *, budget: str = "low", max_tokens: int = 1024,
                api_key: str | None = None) -> dict[str, Any]:
        """Return the raw, generated synthesis response; it may be incorrect."""
        return self._search("reflect", query, budget, max_tokens, api_key)

    def _search(self, suffix: str, query: str, budget: str, max_tokens: int,
                api_key: str | None) -> dict[str, Any]:
        _nonempty(query, "query")
        if budget not in ("low", "mid", "high"):
            raise ValueError("budget must be low, mid, or high")
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or not 1 <= max_tokens <= 8192:
            raise ValueError("max_tokens must be an integer between 1 and 8192")
        return self._post(suffix, {"query": query, "budget": budget, "max_tokens": max_tokens}, api_key)
