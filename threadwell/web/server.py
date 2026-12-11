"""Lightweight local HTTP + PWA server for Threadwell Milestone 2."""

from __future__ import annotations

import base64
import binascii
import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from threadwell import __version__
from threadwell.ollama import resolve_ollama_url
from threadwell.web.store import LocalWorkspaceStore

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_JSON_BODY_BYTES = 35 * 1024 * 1024  # Allows ~25 MB base64-encoded audio clips.

STATIC_MIME_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".json": "application/json; charset=utf-8",
}


def detect_lan_ip() -> str:
    """Detect the host's active local Wi-Fi/LAN IPv4 address without sending packets."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()

    try:
        hostname_ip = socket.gethostbyname(socket.gethostname())
        if hostname_ip and not hostname_ip.startswith("127."):
            return hostname_ip
    except OSError:
        pass
    return "127.0.0.1"


def probe_ollama(base_url: str | None = None, timeout: float = 1.2) -> dict[str, Any]:
    """Check whether a local Ollama instance is reachable and list installed models."""
    resolved = resolve_ollama_url(base_url)
    endpoint = f"{resolved}/api/tags"
    req = urllib.request.Request(endpoint, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {"reachable": False, "url": resolved, "models": []}

    models: list[str] = []
    if isinstance(payload, dict) and isinstance(payload.get("models"), list):
        for item in payload["models"]:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                models.append(item["name"])
    return {"reachable": True, "url": resolved, "models": models}


class ThreadwellHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying Threadwell workspace state."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        *,
        store: LocalWorkspaceStore,
        ollama_url: str | None = None,
        quiet_logs: bool = False,
    ) -> None:
        self.store = store
        self.ollama_url = ollama_url
        self.quiet_logs = quiet_logs
        super().__init__(server_address, handler_cls)


class ThreadwellRequestHandler(BaseHTTPRequestHandler):
    """REST API and static PWA handler for Threadwell."""

    server: ThreadwellHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        if not self.server.quiet_logs:
            super().log_message(format, *args)

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, encoded, "application/json; charset=utf-8")

    def _read_json_body(self) -> dict[str, Any]:
        raw_len = self.headers.get("Content-Length", "0").strip()
        try:
            length = int(raw_len)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if length < 0:
            raise ValueError("Negative Content-Length header.")
        if length > MAX_JSON_BODY_BYTES:
            raise ValueError("Request body exceeds 35 MB local upload limit.")
        if length == 0:
            return {}
        raw_bytes = self.rfile.read(length)
        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid JSON request body: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("JSON request body must be an object.")
        return parsed

    def _serve_static(self, filename: str) -> None:
        if "/" in filename or "\\" in filename or ".." in filename or not filename:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            return
        target = (STATIC_DIR / filename).resolve()
        if target.parent != STATIC_DIR.resolve() or not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Static asset not found."})
            return
        mime = STATIC_MIME_TYPES.get(target.suffix.lower())
        if mime is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unsupported static asset."})
            return
        self._send_bytes(HTTPStatus.OK, target.read_bytes(), mime)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/":
            self._serve_static("index.html")
            return
        if path == "/manifest.webmanifest":
            self._serve_static("manifest.webmanifest")
            return
        if path.startswith("/static/"):
            self._serve_static(path[len("/static/") :])
            return

        if path == "/api/status":
            meetings = self.server.store.list_meetings()
            stakeholders = self.server.store.list_stakeholders()
            ollama_status = probe_ollama(self.server.ollama_url)
            self._send_json(
                HTTPStatus.OK,
                {
                    "version": __version__,
                    "local_only": True,
                    "cloud_sharing_enabled": False,
                    "workspace_dir": str(self.server.store.data_dir),
                    "lan_ip": detect_lan_ip(),
                    "meeting_count": len(meetings),
                    "stakeholder_count": len(stakeholders),
                    "ollama": ollama_status,
                },
            )
            return

        if path == "/api/meetings":
            self._send_json(HTTPStatus.OK, {"meetings": self.server.store.list_meetings()})
            return

        if path.startswith("/api/meetings/"):
            rest = path[len("/api/meetings/") :]
            if rest.endswith("/audio"):
                meeting_id = urllib.parse.unquote(rest[: -len("/audio")])
                audio = self.server.store.get_audio_file(meeting_id)
                if audio is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Audio clip not found."})
                    return
                audio_path, mime = audio
                self._send_bytes(HTTPStatus.OK, audio_path.read_bytes(), mime)
                return

            if "/" not in rest and rest:
                meeting_id = urllib.parse.unquote(rest)
                detail = self.server.store.get_meeting_detail(meeting_id)
                if detail is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Meeting not found."})
                    return
                self._send_json(HTTPStatus.OK, detail)
                return

        if path == "/api/stakeholders":
            self._send_json(
                HTTPStatus.OK,
                {"stakeholders": self.server.store.list_stakeholders()},
            )
            return

        if path.startswith("/api/stakeholders/"):
            slug = urllib.parse.unquote(path[len("/api/stakeholders/") :])
            if "/" not in slug and slug:
                record = self.server.store.get_stakeholder(slug)
                if record is None:
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "Stakeholder context note not found."},
                    )
                    return
                self._send_json(HTTPStatus.OK, record)
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if path == "/api/meetings/import":
            payload = body.get("transcript", body)
            try:
                detail = self.server.store.import_transcript_payload(
                    payload,
                    source_kind="import",
                    ollama_model=body.get("ollama_model") or None,
                    ollama_url=body.get("ollama_url") or self.server.ollama_url,
                    update_context=bool(body.get("update_context", True)),
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.CREATED, detail)
            return

        if path == "/api/meetings/paste":
            try:
                detail = self.server.store.ingest_pasted_transcript(
                    title=str(body.get("title", "")),
                    raw_text=str(body.get("raw_text", "")),
                    language=str(body.get("language", "en")),
                    consent=body.get("consent") if isinstance(body.get("consent"), dict) else {},
                    ollama_model=body.get("ollama_model") or None,
                    ollama_url=body.get("ollama_url") or self.server.ollama_url,
                    update_context=bool(body.get("update_context", True)),
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.CREATED, detail)
            return

        if path == "/api/meetings/audio":
            audio_b64 = body.get("audio_base64")
            if not isinstance(audio_b64, str) or not audio_b64.strip():
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "audio_base64 is required."})
                return
            if "," in audio_b64 and audio_b64.strip().startswith("data:"):
                audio_b64 = audio_b64.split(",", 1)[1]
            try:
                audio_bytes = base64.b64decode(audio_b64, validate=True)
            except (binascii.Error, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid base64 audio: {exc}"})
                return

            try:
                detail = self.server.store.ingest_audio_clip(
                    title=str(body.get("title", "")),
                    filename=str(body.get("filename", "recording.webm")),
                    mime_type=str(body.get("mime_type", "audio/webm")),
                    audio_bytes=audio_bytes,
                    consent=body.get("consent") if isinstance(body.get("consent"), dict) else {},
                    notes_text=str(body.get("notes_text", "")),
                    language=str(body.get("language", "en")),
                    duration_seconds=float(body.get("duration_seconds", 0.0) or 0.0),
                    ollama_model=body.get("ollama_model") or None,
                    ollama_url=body.get("ollama_url") or self.server.ollama_url,
                    update_context=bool(body.get("update_context", True)),
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.CREATED, detail)
            return

        if path.startswith("/api/meetings/") and path.endswith("/regenerate"):
            meeting_id = urllib.parse.unquote(
                path[len("/api/meetings/") : -len("/regenerate")]
            ).strip("/")
            if not meeting_id or "/" in meeting_id:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Meeting not found."})
                return
            try:
                detail = self.server.store.regenerate_meeting(
                    meeting_id,
                    ollama_model=body.get("ollama_model") or None,
                    ollama_url=body.get("ollama_url") or self.server.ollama_url,
                    update_context=bool(body.get("update_context", True)),
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            if detail is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Meeting not found."})
                return
            self._send_json(HTTPStatus.OK, detail)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

    def do_PUT(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if not path.startswith("/api/stakeholders/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})
            return

        slug = urllib.parse.unquote(path[len("/api/stakeholders/") :])
        if not slug or "/" in slug:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Stakeholder context note not found."})
            return

        try:
            body = self._read_json_body()
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        user_notes = body.get("user_notes") if "user_notes" in body else None
        if user_notes is not None and not isinstance(user_notes, str):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "user_notes must be a string."})
            return
        prune_entries = body.get("prune_entries")
        if prune_entries is not None and not isinstance(prune_entries, list):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "prune_entries must be a list."})
            return

        updated = self.server.store.update_stakeholder(
            slug,
            user_notes=user_notes,
            prune_entries=prune_entries,
        )
        if updated is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Stakeholder context note not found."})
            return
        self._send_json(HTTPStatus.OK, updated)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/meetings/"):
            meeting_id = urllib.parse.unquote(path[len("/api/meetings/") :])
            if "/" not in meeting_id and meeting_id:
                deleted = self.server.store.delete_meeting(meeting_id)
                if not deleted:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Meeting not found."})
                    return
                self._send_json(HTTPStatus.OK, {"deleted": True, "meeting_id": meeting_id})
                return

        if path.startswith("/api/stakeholders/"):
            slug = urllib.parse.unquote(path[len("/api/stakeholders/") :])
            if "/" not in slug and slug:
                deleted = self.server.store.delete_stakeholder(slug)
                if not deleted:
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "Stakeholder context note not found."},
                    )
                    return
                self._send_json(HTTPStatus.OK, {"deleted": True, "slug": slug})
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})


def create_server(
    host: str = "0.0.0.0",
    port: int = 8765,
    *,
    data_dir: Path = Path(".threadwell-local"),
    sample_transcript_path: Path | None = None,
    ollama_url: str | None = None,
    auto_seed: bool = True,
    quiet_logs: bool = False,
) -> ThreadwellHTTPServer:
    """Create and seed the Threadwell local HTTP server."""
    store = LocalWorkspaceStore(data_dir, sample_transcript_path=sample_transcript_path)
    if auto_seed:
        store.ensure_seeded()
    return ThreadwellHTTPServer(
        (host, port),
        ThreadwellRequestHandler,
        store=store,
        ollama_url=ollama_url,
        quiet_logs=quiet_logs,
    )


def run_ui_server(
    *,
    host: str = "0.0.0.0",
    port: int = 8765,
    data_dir: Path = Path(".threadwell-local"),
    ollama_url: str | None = None,
    auto_seed: bool = True,
) -> int:
    """Start the Threadwell local web UI and print Mac + iPhone Wi-Fi URLs."""
    server = create_server(
        host,
        port,
        data_dir=data_dir,
        ollama_url=ollama_url,
        auto_seed=auto_seed,
    )
    bound_port = int(server.server_address[1])
    lan_ip = detect_lan_ip()
    print(f"Threadwell local UI v{__version__}")
    print(f"  Mac URL:          http://localhost:{bound_port}")
    print(f"  iPhone Wi-Fi URL: http://{lan_ip}:{bound_port}")
    print(f"  Local workspace:  {server.store.data_dir}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Threadwell local UI.")
    finally:
        server.server_close()
    return 0
