"""Optional single-organization registry transport, not a production gateway.

Bearer tokens are supplied by the caller, held in memory and never logged. This
service provides authentication and role checks, not a hardened internet-facing
deployment: place it behind an independently secured network and TLS endpoint,
and arrange token rotation, backup, monitoring and request-rate limits.
"""
from __future__ import annotations

import base64
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import error, request
from urllib.parse import urlsplit

from .registry import (Registry, RegistryError, MAX_FILES, MAX_ENTRIES, MAX_FILE_BYTES, MAX_TOTAL_BYTES,
                       _safe_component, _snapshot)

_TOKEN = re.compile(r"[A-Za-z0-9_-]{32,256}\Z")
_MAX_BODY = 16 * 1024 * 1024
_ROLES = {"reader": 0, "contributor": 1, "reviewer": 2}


class RegistryHTTPError(RegistryError):
    """Transport failure or rejected remote operation; never includes secrets."""


class _Denied(Exception):
    pass


def _token_valid(value):
    return isinstance(value, str) and bool(_TOKEN.fullmatch(value))


def _ip(host):
    try:
        return ipaddress.ip_address(host)
    except ValueError as exc:
        raise RegistryHTTPError("host must be an IP address") from exc


def _credentials(credentials):
    if not isinstance(credentials, dict) or not credentials:
        raise RegistryHTTPError("at least one credential is required")
    result, identities = [], set()
    for token, record in credentials.items():
        if not _token_valid(token) or not isinstance(record, dict):
            raise RegistryHTTPError("invalid credential")
        if set(record) != {"identity", "role"}:
            raise RegistryHTTPError("invalid credential record")
        identity, role = record["identity"], record["role"]
        if (not isinstance(identity, str) or not identity.strip() or len(identity) > 256 or
                identity != identity.strip() or any(ord(c) < 32 for c in identity) or role not in _ROLES):
            raise RegistryHTTPError("invalid credential record")
        if identity in identities:
            raise RegistryHTTPError("each identity must have one credential")
        identities.add(identity)
        result.append((token, identity, role))
    return result


def _materialize(files, destination):
    """Validate an entire snapshot and restore it into a new private directory."""
    if not isinstance(files, list) or not files or len(files) > MAX_FILES:
        raise RegistryHTTPError("invalid package")
    total, decoded, seen, paths = 0, [], set(), {}
    for entry in files:
        if not isinstance(entry, dict) or set(entry) != {"path", "content", "executable", "sha256"}:
            raise RegistryHTTPError("invalid package")
        path = entry["path"]
        if not isinstance(path, str) or len(path) > 4096:
            raise RegistryHTTPError("invalid package")
        parts = path.split("/")
        if not parts or any(not _safe_component(part) for part in parts):
            raise RegistryHTTPError("invalid package")
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            folded_prefix = prefix.casefold()
            if (folded_prefix in paths and paths[folded_prefix] != prefix) or len(paths) >= MAX_ENTRIES:
                raise RegistryHTTPError("invalid package")
            paths[folded_prefix] = prefix
        folded = path.casefold()
        if folded in seen:
            raise RegistryHTTPError("invalid package")
        seen.add(folded)
        if not isinstance(entry["content"], str) or len(entry["content"]) > 4 * ((MAX_FILE_BYTES + 2) // 3):
            raise RegistryHTTPError("invalid package")
        if not isinstance(entry["executable"], bool):
            raise RegistryHTTPError("invalid package")
        try:
            data = base64.b64decode(entry["content"], validate=True)
        except (ValueError, TypeError) as exc:
            raise RegistryHTTPError("invalid package") from exc
        import hashlib
        if len(data) > MAX_FILE_BYTES or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise RegistryHTTPError("invalid package")
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise RegistryHTTPError("invalid package")
        decoded.append((parts, data, entry["executable"]))
    # Reject conflicts between files and directories, including case-only changes.
    for parts, _, _ in decoded:
        if any("/".join(parts[:i]).casefold() in seen for i in range(1, len(parts))):
            raise RegistryHTTPError("invalid package")
    destination = Path(destination)
    try:
        destination.mkdir(mode=0o700)
    except FileExistsError as exc:
        raise RegistryHTTPError("destination already exists") from exc
    try:
        for parts, data, executable in decoded:
            path = destination.joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
            if executable:
                path.chmod(0o700)
    except Exception:
        shutil.rmtree(destination)
        raise


def _keys(arguments, required, optional=()):
    if not isinstance(arguments, dict) or not set(required).issubset(arguments) or \
            set(arguments) - set(required) - set(optional):
        raise RegistryHTTPError("invalid request")


class RegistryHTTPServer:
    """HTTP service; call serve_forever from the process that owns its lifetime."""

    def __init__(self, db_path, credentials, host="127.0.0.1", port=0, tls_cert=None, tls_key=None):
        host_ip = _ip(host)
        if (tls_cert is None) != (tls_key is None):
            raise RegistryHTTPError("both TLS certificate and key are required")
        if not host_ip.is_loopback and tls_cert is None:
            raise RegistryHTTPError("non-loopback service requires TLS")
        self.credentials = _credentials(credentials)
        self.registry = Registry(db_path)
        parent = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                self.connection.settimeout(15)

            def log_message(self, format, *args):
                pass

            def _respond(self, status, value):
                body = json.dumps(value, separators=(",", ":")).encode("utf-8")
                self.send_response_only(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                self.close_connection = True

            def do_POST(self):
                try:
                    if self.path != "/v1/registry":
                        self._respond(404, {"error": "request rejected"})
                        return
                    headers = self.headers.get_all("Authorization", [])
                    principal = parent._authenticate(headers[0]) if len(headers) == 1 else None
                    if principal is None:
                        self._respond(401, {"error": "request rejected"})
                        return
                    lengths = self.headers.get_all("Content-Length", [])
                    if (len(lengths) != 1 or self.headers.get("Transfer-Encoding") is not None or
                            not lengths[0].isdigit() or int(lengths[0]) > _MAX_BODY or
                            self.headers.get_content_type() != "application/json"):
                        self._respond(400, {"error": "request rejected"})
                        return
                    raw = self.rfile.read(int(lengths[0]))
                    if len(raw) != int(lengths[0]):
                        raise RegistryHTTPError("incomplete request")
                    data = json.loads(raw)
                    _keys(data, ("operation", "arguments"))
                    result = parent._dispatch(principal, data["operation"], data["arguments"])
                    self._respond(200, {"result": result})
                except _Denied:
                    self._respond(403, {"error": "request rejected"})
                except (RegistryError, ValueError, TypeError, KeyError, UnicodeError, json.JSONDecodeError):
                    self._respond(400, {"error": "request rejected"})
                except Exception:
                    # Suppress exception messages, which can include local paths or data.
                    try:
                        self._respond(500, {"error": "request rejected"})
                    except OSError:
                        pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            address_family = socket.AF_INET6 if host_ip.version == 6 else socket.AF_INET

            def __init__(self, address, handler):
                self._slots = threading.BoundedSemaphore(64)
                self._tls_context = None
                super().__init__(address, handler)

            def process_request(self, connection, address):
                if not self._slots.acquire(blocking=False):
                    self.shutdown_request(connection)
                    return
                try:
                    super().process_request(connection, address)
                except BaseException:
                    self._slots.release()
                    raise

            def process_request_thread(self, connection, address):
                try:
                    if self._tls_context is not None:
                        # TLS runs in the bounded worker, never in the accept loop.
                        connection.settimeout(5)
                        try:
                            connection = self._tls_context.wrap_socket(connection, server_side=True)
                        except (OSError, ssl.SSLError):
                            self.shutdown_request(connection)
                            return
                    super().process_request_thread(connection, address)
                finally:
                    self._slots.release()

            def handle_error(self, request, client_address):
                # The standard implementation prints tracebacks, potentially containing data.
                pass

        self._server = Server((host, port), Handler)
        if tls_cert is not None:
            try:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.minimum_version = ssl.TLSVersion.TLSv1_2
                context.load_cert_chain(str(tls_cert), str(tls_key))
                self._server._tls_context = context
            except Exception:
                self._server.server_close()
                raise
        self.server_address = self._server.server_address

    def _authenticate(self, header):
        if not isinstance(header, str) or not header.startswith("Bearer "):
            return None
        supplied = header[7:]
        if not _token_valid(supplied):
            return None
        found = None
        for token, identity, role in self.credentials:
            if hmac.compare_digest(supplied, token):
                found = (identity, role)
        return found

    def _dispatch(self, principal, op, args):
        identity, role = principal
        rank = _ROLES[role]
        if not isinstance(op, str):
            raise RegistryHTTPError("invalid request")
        if op == "list_revisions":
            _keys(args, (), ("kind", "name"))
            return self.registry.list_revisions(args.get("kind"), args.get("name"))
        if op == "get":
            _keys(args, ("kind", "name"), ("version",))
            return self.registry.get(args["kind"], args["name"], args.get("version"))
        if op == "history":
            _keys(args, ("kind", "name"))
            return self.registry.history(args["kind"], args["name"])
        if op == "list_drafts":
            _keys(args, ())
            if rank < 1:
                raise _Denied()
            drafts = self.registry.list_drafts()
            return drafts if rank >= 2 else [d for d in drafts if d["author"] == identity]
        if op in {"get_draft", "export_draft"}:
            _keys(args, ("draft_id",))
            if rank < 1:
                raise _Denied()
            draft = self.registry.get_draft(args["draft_id"])
            if rank < 2 and draft["author"] != identity:
                raise _Denied()
            if op == "get_draft":
                return draft
            return self._export_files(draft_id=args["draft_id"])
        if op == "propose":
            _keys(args, ("kind", "name", "version", "files", "provenance"))
            if rank < 1:
                raise _Denied()
            with tempfile.TemporaryDirectory(prefix="registry-upload-") as temporary:
                directory = Path(temporary) / "package"
                _materialize(args["files"], directory)
                return self.registry.create_draft(args["kind"], args["name"], args["version"],
                                                  directory, args["provenance"], identity)
        if op == "review":
            _keys(args, ("draft_id", "notes"))
            if rank < 2:
                raise _Denied()
            draft = self.registry.get_draft(args["draft_id"])
            if draft["author"] == identity:
                raise _Denied()
            return self.registry.review(args["draft_id"], identity, args["notes"])
        if op == "publish":
            _keys(args, ("draft_id",))
            if rank < 2:
                raise _Denied()
            return self.registry.publish(args["draft_id"])
        if op == "rollback":
            _keys(args, ("kind", "name", "version"))
            if rank < 2:
                raise _Denied()
            return self.registry.rollback(args["kind"], args["name"], args["version"])
        if op == "export":
            _keys(args, ("kind", "name"), ("version",))
            return self._export_files(kind=args["kind"], name=args["name"], version=args.get("version"))
        raise RegistryHTTPError("invalid operation")

    def _export_files(self, *, draft_id=None, kind=None, name=None, version=None):
        with tempfile.TemporaryDirectory(prefix="registry-download-") as temporary:
            directory = Path(temporary) / "package"
            if draft_id is not None:
                metadata = self.registry.export_draft(draft_id, directory)
            else:
                metadata = self.registry.export(kind, name, directory, version)
            metadata.pop("destination", None)
            return {"metadata": metadata, "files": _snapshot(directory)}

    def serve_forever(self):
        self._server.serve_forever()

    def shutdown(self):
        self._server.shutdown()

    def server_close(self):
        self._server.server_close()


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RegistryHTTPClient:
    def __init__(self, base_url, token, tls_ca=None, timeout=10):
        parsed = urlsplit(base_url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None or
                parsed.password is not None or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
            raise RegistryHTTPError("invalid registry URL")
        if parsed.scheme == "http" and not _ip(parsed.hostname).is_loopback:
            raise RegistryHTTPError("non-loopback registry requires HTTPS")
        if not _token_valid(token):
            raise RegistryHTTPError("invalid credential")
        self.url = base_url.rstrip("/") + "/v1/registry"
        self.token = token
        self.timeout = timeout
        context = ssl.create_default_context(cafile=str(tls_ca) if tls_ca is not None else None)
        self.opener = request.build_opener(request.ProxyHandler({}), _NoRedirect(), request.HTTPSHandler(context=context))

    def _call(self, operation, arguments):
        body = json.dumps({"operation": operation, "arguments": arguments}, separators=(",", ":")).encode("utf-8")
        if len(body) > _MAX_BODY:
            raise RegistryHTTPError("request too large")
        req = request.Request(self.url, data=body, method="POST",
                              headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                raw = response.read(_MAX_BODY + 1)
            if len(raw) > _MAX_BODY:
                raise RegistryHTTPError("response too large")
            value = json.loads(raw)
            return value["result"]
        except error.HTTPError as exc:
            exc.close()
            raise RegistryHTTPError("registry request failed") from None
        except (error.URLError, OSError, ValueError, KeyError, TypeError) as exc:
            raise RegistryHTTPError("registry request failed") from exc

    def list_revisions(self, kind=None, name=None):
        return self._call("list_revisions", {"kind": kind, "name": name})

    def get(self, kind, name, version=None):
        return self._call("get", {"kind": kind, "name": name, "version": version})

    def history(self, kind, name):
        return self._call("history", {"kind": kind, "name": name})

    def list_drafts(self):
        return self._call("list_drafts", {})

    def propose(self, kind, name, version, source, provenance):
        return self._call("propose", {"kind": kind, "name": name, "version": version,
                                      "files": _snapshot(source), "provenance": provenance})

    def get_draft(self, draft_id):
        return self._call("get_draft", {"draft_id": draft_id})

    def review(self, draft_id, notes):
        return self._call("review", {"draft_id": draft_id, "notes": notes})

    def publish(self, draft_id):
        return self._call("publish", {"draft_id": draft_id})

    def rollback(self, kind, name, version):
        return self._call("rollback", {"kind": kind, "name": name, "version": version})

    def _export(self, operation, arguments, destination):
        response = self._call(operation, arguments)
        _materialize(response["files"], destination)
        return {**response["metadata"], "destination": str(destination)}

    def export_draft(self, draft_id, destination):
        return self._export("export_draft", {"draft_id": draft_id}, destination)

    def export(self, kind, name, destination, version=None):
        return self._export("export", {"kind": kind, "name": name, "version": version}, destination)
