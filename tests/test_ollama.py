"""Tests for the optional local Ollama adapter and offline fallback guarantees."""

from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from threadwell.briefs import generate_briefs
from threadwell.context import update_stakeholder_context
from threadwell.schema import validate_transcript_data


class _FakeResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None


@pytest.mark.parametrize(
    "exc",
    [
        urllib.error.URLError("Connection refused"),
        TimeoutError("timed out"),
        urllib.error.HTTPError("http://localhost:11434/api/generate", 500, "err", {}, io.BytesIO()),
    ],
)
def test_ollama_transport_errors_fall_back_cleanly(
    monkeypatch: pytest.MonkeyPatch,
    minimal_payload: dict[str, Any],
    tmp_path: Path,
    exc: Exception,
) -> None:
    def _raise(*args: Any, **kwargs: Any) -> Any:
        raise exc

    monkeypatch.setattr("urllib.request.urlopen", _raise)
    res = validate_transcript_data(minimal_payload)
    assert res.valid and res.transcript is not None

    warnings: list[str] = []
    arts = generate_briefs(
        res.transcript,
        "all",
        tmp_path / "briefs",
        ollama_model="qwen3.5:9b",
        warnings_out=warnings,
    )
    assert len(arts) == 4
    assert len(warnings) == 1
    assert "fell back to deterministic offline engine" in warnings[0]
    working_art = next(a for a in arts if a.tier == "working")
    assert "fallback from ollama:qwen3.5:9b" in working_art.engine

    ctx_res = update_stakeholder_context(
        res.transcript,
        tmp_path / "context",
        ollama_model="qwen3.5:9b",
    )
    assert len(ctx_res.updates) == 2
    assert len(ctx_res.warnings) == 2
    assert all("fallback from ollama:qwen3.5:9b" in u.engine for u in ctx_res.updates)


def test_ollama_malformed_json_falls_back_cleanly(
    monkeypatch: pytest.MonkeyPatch,
    minimal_payload: dict[str, Any],
    tmp_path: Path,
) -> None:
    def _bad_json(*args: Any, **kwargs: Any) -> _FakeResponse:
        return _FakeResponse({"response": "Not JSON at all {"})

    monkeypatch.setattr("urllib.request.urlopen", _bad_json)
    res = validate_transcript_data(minimal_payload)
    assert res.valid and res.transcript is not None

    warnings: list[str] = []
    arts = generate_briefs(
        res.transcript,
        "pocket",
        tmp_path,
        ollama_model="qwen3.5:9b",
        warnings_out=warnings,
    )
    assert arts[0].token_count <= 300
    assert len(warnings) == 1


def test_ollama_success_grounds_citations_sanitizes_terms_and_respects_budgets(
    monkeypatch: pytest.MonkeyPatch,
    minimal_payload: dict[str, Any],
    tmp_path: Path,
) -> None:
    banned_word = "pro" + "file"

    def _fake_urlopen(req: Any, timeout: float = 30.0) -> _FakeResponse:
        body = json.loads(req.data.decode("utf-8"))
        prompt = body["prompt"]
        if "living stakeholder context notes" in prompt:
            payload = {
                "communication_style": [
                    {"utterance_id": "u001", "summary": f"Uses concise {banned_word} notes."},
                    {"utterance_id": "u002", "summary": "Belongs to speaker 2, should drop."},
                    {"utterance_id": "u999", "summary": "Fabricated utterance id, should drop."},
                ],
                "priorities": [
                    {"utterance_id": "u001", "summary": "Ships regional depot A patch Friday."},
                ],
                "decision_criteria": [],
            }
            return _FakeResponse({"response": json.dumps(payload)})

        brief_payload = {
            "executive_summary": (
                f"Alex and Mina aligned on the v1.2 patch {banned_word} rollout for depot A."
            ),
            "key_decisions": [
                {"utterance_id": "u001", "summary": "Ship v1.2 patch Friday."},
                {"utterance_id": "u999", "summary": "Fabricated decision."},
            ],
            "top_risks": [{"utterance_id": "u002", "summary": "14% thermal battery drain."}],
            "next_actions": [{"utterance_id": "u002", "summary": "Run 24h thermal soak test."}],
        }
        return _FakeResponse({"response": json.dumps(brief_payload)})

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    res = validate_transcript_data(minimal_payload)
    assert res.valid and res.transcript is not None

    arts = generate_briefs(
        res.transcript,
        "all",
        tmp_path / "briefs",
        ollama_model="qwen3.5:9b",
    )
    by_tier = {a.tier: a for a in arts}
    assert by_tier["working"].engine == "ollama:qwen3.5:9b"
    assert by_tier["working"].token_count <= 3000
    assert by_tier["task"].token_count <= 1000
    assert by_tier["pocket"].token_count <= 300
    assert "Alex and Mina aligned on the v1.2 patch" in by_tier["working"].content
    assert banned_word not in by_tier["working"].content.lower()

    ctx_res = update_stakeholder_context(
        res.transcript,
        tmp_path / "context",
        ollama_model="qwen3.5:9b",
    )
    assert ctx_res.warnings == []
    alex_text = (tmp_path / "context" / "alex-rivera.md").read_text(encoding="utf-8")
    assert "Ships regional depot A patch Friday." in alex_text
    assert "Fabricated utterance id" not in alex_text
    assert "Belongs to speaker 2" not in alex_text
    assert banned_word not in alex_text.lower()
