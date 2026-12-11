"""Tests for incremental living stakeholder context updates and consent gating."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import SAMPLE_DIR, SAMPLE_TRANSCRIPT_PATH
from threadwell.context import ConsentError, update_stakeholder_context
from threadwell.schema import load_transcript_file, validate_transcript_data


def test_committed_stakeholder_context_matches_deterministic_run(tmp_path: Path) -> None:
    res = load_transcript_file(SAMPLE_TRANSCRIPT_PATH)
    assert res.valid and res.transcript is not None

    ctx_res = update_stakeholder_context(res.transcript, tmp_path)
    assert len(ctx_res.updates) == 4
    assert ctx_res.skipped_unnamed == []

    committed_dir = SAMPLE_DIR / "outputs" / "stakeholder-context"
    for expected_file in committed_dir.glob("*.md"):
        assert (tmp_path / expected_file.name).read_text(
            encoding="utf-8"
        ) == expected_file.read_text(encoding="utf-8")


def test_incremental_merge_preserves_prior_entries_and_user_notes(
    minimal_payload: dict[str, Any], tmp_path: Path
) -> None:
    res1 = validate_transcript_data(minimal_payload)
    assert res1.valid and res1.transcript is not None

    first_run = update_stakeholder_context(res1.transcript, tmp_path)
    assert len(first_run.updates) == 2

    alex_note = tmp_path / "alex-rivera.md"
    original_text = alex_note.read_text(encoding="utf-8")
    assert "mtg-2026-12-09-minimal" in original_text

    # Simulate user adding manual working notes.
    custom_note = "Confirmed preference: keep executive updates to three numbered bullets."
    alex_note.write_text(
        original_text.replace(
            "_Add or edit explicit working preferences here. "
            "Incremental updates preserve this section._",
            custom_note,
        ),
        encoding="utf-8",
    )

    # Re-running the exact same meeting must be idempotent and keep user notes.
    dup_run = update_stakeholder_context(res1.transcript, tmp_path)
    assert all(u.new_entries_added == 0 for u in dup_run.updates)
    assert custom_note in alex_note.read_text(encoding="utf-8")

    # Second meeting later in the week should append without overwriting prior dated entries.
    second_payload = copy.deepcopy(minimal_payload)
    second_payload["meeting_id"] = "mtg-2026-12-11-follow-up"
    second_payload["title"] = "Depot A Follow-Up"
    second_payload["recorded_at"] = "2026-12-11T14:00:00Z"
    second_payload["utterances"][0]["text"] = (
        "My top priority is zero unplanned depot downtime. "
        "I will send the updated weekend shift roster by Friday."
    )
    res2 = validate_transcript_data(second_payload)
    assert res2.valid and res2.transcript is not None

    second_run = update_stakeholder_context(res2.transcript, tmp_path)
    alex_upd = next(u for u in second_run.updates if u.speaker_id == "SPEAKER_1")
    assert alex_upd.total_meetings == 2
    assert alex_upd.new_entries_added >= 2

    merged_text = alex_note.read_text(encoding="utf-8")
    assert "2026-12-09 | mtg-2026-12-09-minimal" in merged_text
    assert "2026-12-11 | mtg-2026-12-11-follow-up" in merged_text
    assert custom_note in merged_text


def test_refuses_context_update_without_stakeholder_memory_consent(
    minimal_payload: dict[str, Any], tmp_path: Path
) -> None:
    minimal_payload["consent"]["stakeholder_memory_consent"] = False
    res = validate_transcript_data(minimal_payload)
    assert res.valid and res.transcript is not None

    store_dir = tmp_path / "blocked-store"
    with pytest.raises(ConsentError):
        update_stakeholder_context(res.transcript, store_dir)
    assert not store_dir.exists()


def test_handles_needs_review_and_skips_unnamed_speakers(
    minimal_payload: dict[str, Any], tmp_path: Path
) -> None:
    minimal_payload["speakers"][1]["attribution_status"] = "needs_review"
    minimal_payload["speakers"].append(
        {
            "speaker_id": "SPEAKER_3",
            "display_name": "Speaker 3",
            "preferred_languages": ["en"],
            "attribution_status": "unnamed",
        }
    )
    minimal_payload["utterances"].append(
        {
            "id": "u003",
            "speaker_id": "SPEAKER_3",
            "display_name": "Speaker 3",
            "language": "en",
            "start": 30.0,
            "end": 35.0,
            "confidence": 0.85,
            "text": "Quick confirmation from the back of the room.",
        }
    )
    res = validate_transcript_data(minimal_payload)
    assert res.valid and res.transcript is not None

    ctx_res = update_stakeholder_context(res.transcript, tmp_path)
    assert ctx_res.skipped_unnamed == ["SPEAKER_3"]
    assert not (tmp_path / "speaker-3.md").exists()
    mina_text = (tmp_path / "mina-sato.md").read_text(encoding="utf-8")
    assert "pending human name verification" in mina_text
