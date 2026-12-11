"""Integration tests for Threadwell Milestone 2 local web UI server and API."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterator

import pytest

from tests.conftest import REPO_ROOT, SAMPLE_TRANSCRIPT_PATH
from threadwell.web.server import create_server, detect_lan_ip


@pytest.fixture()
def ui_server(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    """Run an isolated in-process Threadwell HTTP server against a temp workspace."""
    data_dir = tmp_path / ".threadwell-local"
    server = create_server(
        "127.0.0.1",
        0,
        data_dir=data_dir,
        sample_transcript_path=SAMPLE_TRANSCRIPT_PATH,
        ollama_url="http://127.0.0.1:1",
        auto_seed=True,
        quiet_logs=True,
    )
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield (f"http://127.0.0.1:{port}", data_dir)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def _request(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
) -> tuple[int, str, bytes]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return (resp.status, resp.headers.get("Content-Type", ""), resp.read())
    except urllib.error.HTTPError as exc:
        body = exc.read()
        ctype = exc.headers.get("Content-Type", "") if exc.headers else ""
        return (exc.code, ctype, body)


def test_serves_pwa_shell_manifest_and_static_assets(ui_server: tuple[str, Path]) -> None:
    base_url, _ = ui_server

    code, ctype, html_bytes = _request(base_url, "/")
    assert code == 200
    assert "text/html" in ctype
    html = html_bytes.decode("utf-8")
    assert "Threadwell" in html
    assert "/manifest.webmanifest" in html
    assert 'name="color-scheme" content="light dark"' in html
    for tab in ("Capture", "Queue", "Transcript", "People"):
        assert tab in html

    code_m, ctype_m, man_bytes = _request(base_url, "/manifest.webmanifest")
    assert code_m == 200
    assert "manifest+json" in ctype_m
    manifest = json.loads(man_bytes.decode("utf-8"))
    assert manifest["name"] == "Threadwell"
    assert manifest["display"] == "standalone"

    for asset, expected_mime in (
        ("/static/styles.css", "text/css"),
        ("/static/app.js", "javascript"),
        ("/static/icon.svg", "image/svg+xml"),
        ("/static/icon-192.png", "image/png"),
        ("/static/icon-512.png", "image/png"),
        ("/static/apple-touch-icon.png", "image/png"),
    ):
        s_code, s_type, s_body = _request(base_url, asset)
        assert s_code == 200
        assert expected_mime in s_type
        if asset.endswith(".png"):
            assert s_body.startswith(b"\x89PNG\r\n\x1a\n")

    # Reject path traversal outside static directory.
    t_code, _, _ = _request(base_url, "/static/../server.py")
    assert t_code == 404


def test_seeded_status_meetings_and_four_brief_tiers(ui_server: tuple[str, Path]) -> None:
    base_url, data_dir = ui_server
    assert (data_dir / ".seeded").is_file()

    code, _, body = _request(base_url, "/api/status")
    assert code == 200
    status = json.loads(body.decode("utf-8"))
    assert status["local_only"] is True
    assert status["cloud_sharing_enabled"] is False
    assert status["meeting_count"] == 1
    assert status["stakeholder_count"] == 4
    assert status["ollama"]["reachable"] is False

    m_code, _, m_body = _request(base_url, "/api/meetings")
    assert m_code == 200
    meetings = json.loads(m_body.decode("utf-8"))["meetings"]
    assert len(meetings) == 1
    assert meetings[0]["meeting_id"] == "mtg-2026-12-08-q1-field-rollout"
    assert meetings[0]["brief_status"] == "ready"

    d_code, _, d_body = _request(base_url, "/api/meetings/mtg-2026-12-08-q1-field-rollout")
    assert d_code == 200
    detail = json.loads(d_body.decode("utf-8"))
    briefs = detail["briefs"]
    assert set(briefs.keys()) == {"full", "working", "task", "pocket"}
    assert briefs["working"]["token_count"] <= 3000
    assert briefs["task"]["token_count"] <= 1000
    assert briefs["pocket"]["token_count"] <= 300
    assert briefs["pocket"]["reduction_vs_full_pct"] > 90.0
    assert len(detail["analysis"]["decisions"]) >= 5


def test_import_paste_audio_regenerate_and_delete_flows(
    ui_server: tuple[str, Path], minimal_payload: dict[str, Any]
) -> None:
    base_url, _ = ui_server

    # 1. Invalid import (recording consent missing) returns 400.
    bad_payload = json.loads(json.dumps(minimal_payload))
    bad_payload["consent"]["recording_consent_recorded"] = False
    bad_code, _, bad_body = _request(
        base_url, "/api/meetings/import", method="POST", payload={"transcript": bad_payload}
    )
    assert bad_code == 400
    assert "recording_consent_recorded" in json.loads(bad_body.decode("utf-8"))["error"]

    # 2. Valid JSON import creates meeting & updates stakeholder context.
    ok_code, _, ok_body = _request(
        base_url, "/api/meetings/import", method="POST", payload={"transcript": minimal_payload}
    )
    assert ok_code == 201
    imported = json.loads(ok_body.decode("utf-8"))
    assert imported["transcript"]["meeting_id"] == "mtg-2026-12-09-minimal"

    # 3. Paste raw transcript lines into canonical Threadwell pipeline.
    paste_code, _, paste_body = _request(
        base_url,
        "/api/meetings/paste",
        method="POST",
        payload={
            "title": "Dock Readiness Sync",
            "language": "en",
            "raw_text": (
                "Alex Rivera [00:05]: Decision: we will ship the gateway patch Thursday.\n"
                "Mina Sato [00:18]: I will verify the checksum logs before noon."
            ),
            "consent": {
                "participants_notified": True,
                "recording_consent_recorded": True,
                "speaker_matching_consent": True,
                "stakeholder_memory_consent": True,
            },
        },
    )
    assert paste_code == 201
    pasted = json.loads(paste_body.decode("utf-8"))
    assert pasted["brief_status"] == "ready"
    assert len(pasted["transcript"]["utterances"]) == 2
    assert len(pasted["analysis"]["decisions"]) >= 1

    # 4. Audio clip capture & streaming (requires consent, stores bytes faithfully).
    sample_audio = b"OggS-dummy-local-audio-bytes"
    b64_audio = base64.b64encode(sample_audio).decode("ascii")
    no_consent_code, _, _ = _request(
        base_url,
        "/api/meetings/audio",
        method="POST",
        payload={
            "title": "Blocked Clip",
            "filename": "clip.ogg",
            "mime_type": "audio/ogg",
            "audio_base64": b64_audio,
            "consent": {"participants_notified": False, "recording_consent_recorded": False},
        },
    )
    assert no_consent_code == 400

    audio_code, _, audio_body = _request(
        base_url,
        "/api/meetings/audio",
        method="POST",
        payload={
            "title": "Field Audio Note",
            "filename": "field.ogg",
            "mime_type": "audio/ogg",
            "audio_base64": b64_audio,
            "duration_seconds": 14,
            "consent": {"participants_notified": True, "recording_consent_recorded": True},
        },
    )
    assert audio_code == 201
    audio_detail = json.loads(audio_body.decode("utf-8"))
    assert audio_detail["brief_status"] == "audio_only"
    assert audio_detail["audio_url"] is not None

    stream_code, stream_type, stream_bytes = _request(base_url, audio_detail["audio_url"])
    assert stream_code == 200
    assert "audio/ogg" in stream_type
    assert stream_bytes == sample_audio

    # 5. Regenerate with unreachable Ollama falls back cleanly to offline engine.
    regen_code, _, regen_body = _request(
        base_url,
        "/api/meetings/mtg-2026-12-09-minimal/regenerate",
        method="POST",
        payload={"ollama_model": "qwen3.5:9b"},
    )
    assert regen_code == 200
    regen_detail = json.loads(regen_body.decode("utf-8"))
    assert "fallback from ollama:qwen3.5:9b" in regen_detail["briefs"]["working"]["engine"]

    # 6. Delete pasted meeting.
    pasted_id = pasted["transcript"]["meeting_id"]
    del_code, _, _ = _request(base_url, f"/api/meetings/{pasted_id}", method="DELETE")
    assert del_code == 200
    after_code, _, _ = _request(base_url, f"/api/meetings/{pasted_id}")
    assert after_code == 404


def test_stakeholder_context_list_edit_prune_and_delete(ui_server: tuple[str, Path]) -> None:
    base_url, data_dir = ui_server

    code, _, body = _request(base_url, "/api/stakeholders")
    assert code == 200
    stakeholders = json.loads(body.decode("utf-8"))["stakeholders"]
    slugs = {s["slug"] for s in stakeholders}
    assert {"elena-vargas", "kenji-takahashi", "camille-laurent", "lukas-brenner"} <= slugs

    elena = next(s for s in stakeholders if s["slug"] == "elena-vargas")
    assert len(elena["sections"]["communication_style"]) >= 1
    assert len(elena["sections"]["priorities"]) >= 1

    # Save user-confirmed working notes + prune first priority entry.
    put_code, _, put_body = _request(
        base_url,
        "/api/stakeholders/elena-vargas",
        method="PUT",
        payload={
            "user_notes": "Always include worst-case depot swap impact at the top.",
            "prune_entries": [{"section": "priorities", "index": 0}],
        },
    )
    assert put_code == 200
    updated_elena = json.loads(put_body.decode("utf-8"))
    assert "Always include worst-case depot swap impact" in updated_elena["user_notes"]
    assert updated_elena["sections"]["priorities"] == []

    # Delete one stakeholder note and verify INDEX.md updates cleanly.
    del_code, _, _ = _request(base_url, "/api/stakeholders/lukas-brenner", method="DELETE")
    assert del_code == 200
    assert not (data_dir / "stakeholder-context" / "lukas-brenner.md").exists()
    index_text = (data_dir / "stakeholder-context" / "INDEX.md").read_text(encoding="utf-8")
    assert "Lukas Brenner" not in index_text


def test_ui_cli_help_and_lan_ip_detection() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "threadwell", "ui", "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "--port" in proc.stdout
    assert "--data-dir" in proc.stdout

    ip = detect_lan_ip()
    assert isinstance(ip, str) and len(ip.split(".")) == 4
