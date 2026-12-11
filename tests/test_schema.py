"""Tests for canonical Threadwell transcript schema and consent validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tests.conftest import SAMPLE_TRANSCRIPT_PATH
from threadwell.schema import (
    format_timestamp,
    load_transcript_file,
    validate_transcript_data,
)


def test_sample_meeting_validates_cleanly() -> None:
    result = load_transcript_file(SAMPLE_TRANSCRIPT_PATH)
    assert result.valid is True
    assert result.errors == []
    assert result.warnings == []
    assert result.transcript is not None
    assert result.transcript.meeting_id == "mtg-2026-12-08-q1-field-rollout"
    assert len(result.transcript.utterances) == 44
    assert len(result.transcript.speakers) == 4
    assert result.transcript.languages == ["en", "es", "fr", "de"]


def test_missing_recording_consent_fails_validation(minimal_payload: dict[str, Any]) -> None:
    minimal_payload["consent"]["recording_consent_recorded"] = False
    res = validate_transcript_data(minimal_payload)
    assert res.valid is False
    assert any("recording_consent_recorded" in err for err in res.errors)

    minimal_payload["consent"]["recording_consent_recorded"] = True
    minimal_payload["consent"]["participants_notified"] = False
    res2 = validate_transcript_data(minimal_payload)
    assert res2.valid is False
    assert any("participants_notified" in err for err in res2.errors)


def test_false_stakeholder_memory_consent_warns_not_fails(
    minimal_payload: dict[str, Any],
) -> None:
    minimal_payload["consent"]["stakeholder_memory_consent"] = False
    res = validate_transcript_data(minimal_payload)
    assert res.valid is True
    assert any("stakeholder_memory_consent" in w for w in res.warnings)


def test_false_speaker_matching_consent_warns_when_confirmed(
    minimal_payload: dict[str, Any],
) -> None:
    minimal_payload["consent"]["speaker_matching_consent"] = False
    res = validate_transcript_data(minimal_payload)
    assert res.valid is True
    assert any("speaker_matching_consent" in w for w in res.warnings)


def test_utterance_field_validation_rejects_bad_types_and_bounds(
    minimal_payload: dict[str, Any],
) -> None:
    minimal_payload["utterances"][0]["language"] = "english-invalid-tag!"
    minimal_payload["utterances"][0]["start"] = True
    minimal_payload["utterances"][1]["end"] = 10.0
    minimal_payload["utterances"][1]["confidence"] = 1.5

    res = validate_transcript_data(minimal_payload)
    assert res.valid is False
    assert any("language" in e for e in res.errors)
    assert any("start" in e for e in res.errors)
    assert any("end" in e for e in res.errors)
    assert any("confidence" in e for e in res.errors)


def test_duplicate_utterance_ids_rejected(minimal_payload: dict[str, Any]) -> None:
    minimal_payload["utterances"][1]["id"] = "u001"
    res = validate_transcript_data(minimal_payload)
    assert res.valid is False
    assert any("Duplicate utterance id" in e for e in res.errors)


def test_overlapping_speech_is_valid_while_out_of_order_warns(
    minimal_payload: dict[str, Any],
) -> None:
    # Overlapping turn (starts at 10.0 before u001 ends at 12.0, after u001 starts at 0.0)
    minimal_payload["utterances"][1]["start"] = 10.0
    res_overlap = validate_transcript_data(minimal_payload)
    assert res_overlap.valid is True
    assert res_overlap.warnings == []

    # Out-of-order turn (starts before previous utterance start)
    minimal_payload["utterances"][0]["start"] = 15.0
    minimal_payload["utterances"][0]["end"] = 20.0
    minimal_payload["utterances"][1]["start"] = 10.0
    res_ooo = validate_transcript_data(minimal_payload)
    assert res_ooo.valid is True
    assert any("before previous turn" in w for w in res_ooo.warnings)


def test_auto_assigns_utterance_ids_and_formats_timestamps(
    minimal_payload: dict[str, Any],
) -> None:
    for utt in minimal_payload["utterances"]:
        del utt["id"]
    res = validate_transcript_data(minimal_payload)
    assert res.valid is True
    assert res.transcript is not None
    assert [u.id for u in res.transcript.utterances] == ["u001", "u002"]
    assert format_timestamp(65.0) == "01:05"
    assert format_timestamp(3661.0) == "1:01:01"


def test_load_missing_and_corrupt_json(tmp_path: Path) -> None:
    missing = load_transcript_file(tmp_path / "does-not-exist.json")
    assert missing.valid is False
    assert any("not found" in e for e in missing.errors)

    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    corrupt = load_transcript_file(bad_file)
    assert corrupt.valid is False
    assert any("Invalid JSON" in e for e in corrupt.errors)
