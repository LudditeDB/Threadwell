"""End-to-end subprocess CLI integration tests for Threadwell."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from tests.conftest import REPO_ROOT, SAMPLE_TRANSCRIPT_PATH


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "threadwell", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_validate_human_and_json_and_failure(
    minimal_payload: dict[str, Any], tmp_path: Path
) -> None:
    ok_proc = _run_cli("validate", str(SAMPLE_TRANSCRIPT_PATH))
    assert ok_proc.returncode == 0
    assert "VALID: mtg-2026-12-08-q1-field-rollout" in ok_proc.stdout

    json_proc = _run_cli("validate", str(SAMPLE_TRANSCRIPT_PATH), "--json")
    assert json_proc.returncode == 0
    parsed = json.loads(json_proc.stdout)
    assert parsed["valid"] is True
    assert parsed["utterance_count"] == 44
    assert parsed["speaker_count"] == 4

    minimal_payload["consent"]["recording_consent_recorded"] = False
    bad_path = tmp_path / "invalid.json"
    bad_path.write_text(json.dumps(minimal_payload), encoding="utf-8")
    bad_proc = _run_cli("validate", str(bad_path))
    assert bad_proc.returncode == 1
    assert "INVALID transcript" in bad_proc.stderr


def test_cli_brief_all_and_ollama_fallback(tmp_path: Path) -> None:
    out_all = tmp_path / "all-briefs"
    proc = _run_cli(
        "brief",
        str(SAMPLE_TRANSCRIPT_PATH),
        "--tier",
        "all",
        "--out",
        str(out_all),
    )
    assert proc.returncode == 0
    for tier in ("full", "working", "task", "pocket"):
        assert (out_all / f"{tier}.md").is_file()

    out_fb = tmp_path / "fallback-brief"
    fb_proc = _run_cli(
        "brief",
        str(SAMPLE_TRANSCRIPT_PATH),
        "--tier",
        "pocket",
        "--out",
        str(out_fb),
        "--ollama-model",
        "qwen3.5:9b",
        "--ollama-url",
        "http://127.0.0.1:1",
        "--ollama-timeout",
        "1",
    )
    assert fb_proc.returncode == 0
    assert "WARNING:" in fb_proc.stderr
    pocket_text = (out_fb / "pocket.md").read_text(encoding="utf-8")
    assert "fallback from ollama:qwen3.5:9b" in pocket_text


def test_cli_context_success_and_consent_refusal(
    minimal_payload: dict[str, Any], tmp_path: Path
) -> None:
    store_ok = tmp_path / "store-ok"
    proc = _run_cli("context", str(SAMPLE_TRANSCRIPT_PATH), "--store", str(store_ok))
    assert proc.returncode == 0
    assert (store_ok / "INDEX.md").is_file()
    assert (store_ok / "elena-vargas.md").is_file()

    minimal_payload["consent"]["stakeholder_memory_consent"] = False
    no_mem_path = tmp_path / "no-memory.json"
    no_mem_path.write_text(json.dumps(minimal_payload), encoding="utf-8")
    store_blocked = tmp_path / "store-blocked"
    blocked_proc = _run_cli("context", str(no_mem_path), "--store", str(store_blocked))
    assert blocked_proc.returncode == 1
    assert "stakeholder_memory_consent is false" in blocked_proc.stderr
    assert not store_blocked.exists()
