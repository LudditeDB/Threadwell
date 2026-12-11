"""Shared fixtures and builders for Threadwell tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = REPO_ROOT / "examples" / "sample-meeting"
SAMPLE_TRANSCRIPT_PATH = SAMPLE_DIR / "transcript.json"


def make_minimal_payload() -> dict[str, Any]:
    """Return a minimal valid Threadwell transcript payload for unit tests."""
    return {
        "schema_version": "1.0",
        "meeting_id": "mtg-2026-12-09-minimal",
        "title": "Minimal Sync",
        "recorded_at": "2026-12-09T10:00:00Z",
        "timezone": "UTC",
        "consent": {
            "participants_notified": True,
            "recording_consent_recorded": True,
            "speaker_matching_consent": True,
            "stakeholder_memory_consent": True,
        },
        "speakers": [
            {
                "speaker_id": "SPEAKER_1",
                "display_name": "Alex Rivera",
                "role": "Operations Lead",
                "preferred_languages": ["en"],
                "attribution_status": "confirmed",
            },
            {
                "speaker_id": "SPEAKER_2",
                "display_name": "Mina Sato",
                "role": "Firmware Engineer",
                "preferred_languages": ["en"],
                "attribution_status": "confirmed",
            },
        ],
        "utterances": [
            {
                "id": "u001",
                "speaker_id": "SPEAKER_1",
                "display_name": "Alex Rivera",
                "language": "en",
                "start": 0.0,
                "end": 12.0,
                "confidence": 0.96,
                "text": (
                    "Give me concise bullet updates first. Decision: we will ship the v1.2 "
                    "patch to regional depot A on Friday."
                ),
            },
            {
                "id": "u002",
                "speaker_id": "SPEAKER_2",
                "display_name": "Mina Sato",
                "language": "en",
                "start": 13.0,
                "end": 28.0,
                "confidence": 0.94,
                "text": (
                    "I will run the 24-hour thermal soak test before Thursday. "
                    "Risk: battery drain stays at 14% if telemetry polling is left at 10 seconds. "
                    "Can facilities confirm power availability?"
                ),
            },
        ],
    }


@pytest.fixture()
def minimal_payload() -> dict[str, Any]:
    """Fresh deep copy of a minimal valid transcript dictionary."""
    return copy.deepcopy(make_minimal_payload())


@pytest.fixture()
def sample_payload() -> dict[str, Any]:
    """Loaded JSON payload of the committed anonymized sample meeting."""
    return json.loads(SAMPLE_TRANSCRIPT_PATH.read_text(encoding="utf-8"))
