"""Canonical Threadwell transcript schema and validation."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
VALID_ATTRIBUTION_STATUSES = ("confirmed", "needs_review", "unnamed")
BCP47_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")


@dataclass
class ConsentMetadata:
    """Explicit recording, speaker-matching, and working-style memory consent flags."""

    participants_notified: bool
    recording_consent_recorded: bool
    speaker_matching_consent: bool
    stakeholder_memory_consent: bool
    disclosure_method: str | None = None
    notes: str | None = None


@dataclass
class SpeakerInfo:
    """Metadata for a speaker participating in a meeting."""

    speaker_id: str
    display_name: str
    role: str | None = None
    preferred_languages: list[str] = field(default_factory=list)
    attribution_status: str = "confirmed"


@dataclass
class Utterance:
    """Single timestamped, speaker-attributed, language-tagged transcript turn."""

    id: str
    speaker_id: str
    display_name: str
    language: str
    start: float
    end: float
    confidence: float
    text: str


@dataclass
class Transcript:
    """Validated canonical Threadwell meeting transcript."""

    schema_version: str
    meeting_id: str
    title: str
    recorded_at: str
    timezone: str
    duration_seconds: float
    languages: list[str]
    consent: ConsentMetadata
    source: dict[str, Any]
    speakers: list[SpeakerInfo]
    utterances: list[Utterance]

    def speaker_map(self) -> dict[str, SpeakerInfo]:
        """Return speakers keyed by speaker_id."""
        return {speaker.speaker_id: speaker for speaker in self.speakers}

    def utterance_map(self) -> dict[str, Utterance]:
        """Return utterances keyed by utterance id."""
        return {utterance.id: utterance for utterance in self.utterances}


@dataclass
class ValidationResult:
    """Outcome of validating a transcript JSON payload."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    transcript: Transcript | None = None


def format_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS or H:MM:SS."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_date_prefix(recorded_at: str) -> str:
    """Return YYYY-MM-DD from a validated ISO-8601 timestamp."""
    return recorded_at[:10]


def raw_transcript_text(transcript: Transcript) -> str:
    """Return canonical plain-text transcript baseline for token compression checks."""
    lines = [
        f"[{format_timestamp(u.start)}] {u.display_name} ({u.language}): {u.text}"
        for u in transcript.utterances
    ]
    return "\n".join(lines) + "\n"


def _is_real_number(value: Any) -> bool:
    """Return True for int/float values that are not booleans and are finite."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _is_valid_iso8601(value: str) -> bool:
    """Validate ISO-8601 date or datetime string cleanly on Python 3.9+."""
    normalized = value.strip()
    if not normalized:
        return False
    if normalized.endswith(("Z", "z")):
        normalized = normalized[:-1] + "+00:00"
    try:
        datetime.fromisoformat(normalized)
        return True
    except ValueError:
        pass
    try:
        date.fromisoformat(normalized)
        return True
    except ValueError:
        return False


def _validate_non_empty_str(value: Any, label: str, errors: list[str]) -> str:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{label} must be a non-empty string.")
        return ""
    return value.strip()


def _parse_consent(
    raw_consent: Any, errors: list[str], warnings: list[str]
) -> ConsentMetadata | None:
    if not isinstance(raw_consent, dict):
        errors.append("consent must be a JSON object.")
        return None

    required_bools = (
        "participants_notified",
        "recording_consent_recorded",
        "speaker_matching_consent",
        "stakeholder_memory_consent",
    )
    parsed_bools: dict[str, bool] = {}
    missing_or_invalid = False
    for key in required_bools:
        val = raw_consent.get(key)
        if not isinstance(val, bool):
            errors.append(f"consent.{key} must be a boolean.")
            missing_or_invalid = True
        else:
            parsed_bools[key] = val

    if missing_or_invalid:
        return None

    if not parsed_bools["participants_notified"]:
        errors.append(
            "consent.participants_notified must be true: notify participants before processing."
        )
    if not parsed_bools["recording_consent_recorded"]:
        errors.append("consent.recording_consent_recorded must be true: obtain and record consent.")
    if not parsed_bools["stakeholder_memory_consent"]:
        warnings.append(
            "consent.stakeholder_memory_consent is false: briefs are allowed, "
            "but working-style memory updates are blocked."
        )

    disclosure = raw_consent.get("disclosure_method")
    if disclosure is not None and not isinstance(disclosure, str):
        errors.append("consent.disclosure_method must be a string when provided.")
        disclosure = None

    notes = raw_consent.get("notes")
    if notes is not None and not isinstance(notes, str):
        errors.append("consent.notes must be a string when provided.")
        notes = None

    return ConsentMetadata(
        participants_notified=parsed_bools["participants_notified"],
        recording_consent_recorded=parsed_bools["recording_consent_recorded"],
        speaker_matching_consent=parsed_bools["speaker_matching_consent"],
        stakeholder_memory_consent=parsed_bools["stakeholder_memory_consent"],
        disclosure_method=disclosure.strip() if isinstance(disclosure, str) else None,
        notes=notes.strip() if isinstance(notes, str) else None,
    )


def _parse_utterances(
    raw_utterances: Any, errors: list[str], warnings: list[str]
) -> list[Utterance]:
    if not isinstance(raw_utterances, list) or len(raw_utterances) == 0:
        errors.append("utterances must be a non-empty list.")
        return []

    utterances: list[Utterance] = []
    seen_ids: set[str] = set()
    prev_start: float | None = None

    for idx, item in enumerate(raw_utterances, start=1):
        prefix = f"utterances[{idx - 1}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix} must be an object.")
            continue

        raw_id = item.get("id")
        if raw_id is None:
            utt_id = f"u{idx:03d}"
        elif isinstance(raw_id, str) and raw_id.strip():
            utt_id = raw_id.strip()
        else:
            errors.append(f"{prefix}.id must be a non-empty string when provided.")
            utt_id = f"u{idx:03d}"

        if utt_id in seen_ids:
            errors.append(f"Duplicate utterance id: {utt_id!r}.")
        seen_ids.add(utt_id)

        speaker_id = _validate_non_empty_str(item.get("speaker_id"), f"{prefix}.speaker_id", errors)
        display_name = _validate_non_empty_str(
            item.get("display_name"), f"{prefix}.display_name", errors
        )

        lang_raw = item.get("language")
        language = ""
        if not isinstance(lang_raw, str) or not BCP47_RE.match(lang_raw.strip()):
            errors.append(
                f"{prefix}.language must be a valid BCP-47 language tag (got {lang_raw!r})."
            )
        else:
            language = lang_raw.strip()

        start_raw = item.get("start")
        end_raw = item.get("end")
        start = float(start_raw) if _is_real_number(start_raw) else -1.0
        end = float(end_raw) if _is_real_number(end_raw) else -1.0
        if not _is_real_number(start_raw) or start < 0:
            errors.append(f"{prefix}.start must be a finite number >= 0.")
        if not _is_real_number(end_raw) or end <= start:
            errors.append(f"{prefix}.end must be a finite number > start.")

        if prev_start is not None and start >= 0 and start < prev_start:
            warnings.append(
                f"{prefix} ({utt_id}) starts at {start:.2f}s "
                f"before previous turn ({prev_start:.2f}s)."
            )
        if start >= 0:
            prev_start = start

        conf_raw = item.get("confidence")
        confidence = float(conf_raw) if _is_real_number(conf_raw) else -1.0
        if not _is_real_number(conf_raw) or not (0.0 <= confidence <= 1.0):
            errors.append(f"{prefix}.confidence must be a number between 0.0 and 1.0.")

        text = _validate_non_empty_str(item.get("text"), f"{prefix}.text", errors)

        utterances.append(
            Utterance(
                id=utt_id,
                speaker_id=speaker_id,
                display_name=display_name,
                language=language,
                start=start,
                end=end,
                confidence=confidence,
                text=text,
            )
        )

    return utterances


def _parse_speakers(
    raw_speakers: Any,
    utterances: list[Utterance],
    consent: ConsentMetadata | None,
    errors: list[str],
    warnings: list[str],
) -> list[SpeakerInfo]:
    speakers_by_id: dict[str, SpeakerInfo] = {}

    if raw_speakers is not None:
        if not isinstance(raw_speakers, list):
            errors.append("speakers must be a list when provided.")
        else:
            for idx, item in enumerate(raw_speakers):
                prefix = f"speakers[{idx}]"
                if not isinstance(item, dict):
                    errors.append(f"{prefix} must be an object.")
                    continue
                speaker_id = _validate_non_empty_str(
                    item.get("speaker_id"), f"{prefix}.speaker_id", errors
                )
                display_name = _validate_non_empty_str(
                    item.get("display_name"), f"{prefix}.display_name", errors
                )
                role = item.get("role")
                if role is not None and not isinstance(role, str):
                    errors.append(f"{prefix}.role must be a string when provided.")
                    role = None

                pref_langs_raw = item.get("preferred_languages", [])
                pref_langs: list[str] = []
                if not isinstance(pref_langs_raw, list):
                    errors.append(f"{prefix}.preferred_languages must be a list.")
                else:
                    for lang in pref_langs_raw:
                        if not isinstance(lang, str) or not BCP47_RE.match(lang.strip()):
                            errors.append(
                                f"{prefix}.preferred_languages has invalid BCP-47 tag {lang!r}."
                            )
                        else:
                            pref_langs.append(lang.strip())

                attr = item.get("attribution_status", "confirmed")
                if attr not in VALID_ATTRIBUTION_STATUSES:
                    errors.append(
                        f"{prefix}.attribution_status must be one of "
                        f"{', '.join(VALID_ATTRIBUTION_STATUSES)}."
                    )
                    attr = "needs_review"

                if speaker_id:
                    speakers_by_id[speaker_id] = SpeakerInfo(
                        speaker_id=speaker_id,
                        display_name=display_name or speaker_id,
                        role=role.strip() if isinstance(role, str) and role.strip() else None,
                        preferred_languages=pref_langs,
                        attribution_status=attr,
                    )

    for utt in utterances:
        if not utt.speaker_id:
            continue
        if utt.speaker_id not in speakers_by_id:
            inferred_status = "unnamed" if utt.display_name.startswith("Speaker ") else "confirmed"
            speakers_by_id[utt.speaker_id] = SpeakerInfo(
                speaker_id=utt.speaker_id,
                display_name=utt.display_name or utt.speaker_id,
                preferred_languages=[utt.language] if utt.language else [],
                attribution_status=inferred_status,
            )
        else:
            info = speakers_by_id[utt.speaker_id]
            if utt.language and utt.language not in info.preferred_languages:
                info.preferred_languages.append(utt.language)

    if consent is not None and not consent.speaker_matching_consent:
        if any(s.attribution_status == "confirmed" for s in speakers_by_id.values()):
            warnings.append(
                "consent.speaker_matching_consent is false while confirmed speaker names exist; "
                "verify manual speaker attribution."
            )

    return list(speakers_by_id.values())


def validate_transcript_data(data: Any) -> ValidationResult:
    """Validate a parsed JSON object against the canonical Threadwell transcript schema."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(data, dict):
        return ValidationResult(valid=False, errors=["Transcript root must be a JSON object."])

    schema_version = data.get("schema_version")
    if schema_version != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION!r} (got {schema_version!r}).")

    meeting_id = _validate_non_empty_str(data.get("meeting_id"), "meeting_id", errors)
    title = _validate_non_empty_str(data.get("title"), "title", errors)

    recorded_at_raw = data.get("recorded_at")
    recorded_at = ""
    if not isinstance(recorded_at_raw, str) or not _is_valid_iso8601(recorded_at_raw):
        errors.append("recorded_at must be a valid ISO-8601 date or datetime string.")
    else:
        recorded_at = recorded_at_raw.strip()

    tz_raw = data.get("timezone", "UTC")
    if not isinstance(tz_raw, str) or not tz_raw.strip():
        errors.append("timezone must be a non-empty string when provided.")
        timezone = "UTC"
    else:
        timezone = tz_raw.strip()

    consent = _parse_consent(data.get("consent"), errors, warnings)
    utterances = _parse_utterances(data.get("utterances"), errors, warnings)
    speakers = _parse_speakers(data.get("speakers"), utterances, consent, errors, warnings)

    duration_raw = data.get("duration_seconds")
    if duration_raw is not None:
        if not _is_real_number(duration_raw) or float(duration_raw) <= 0:
            errors.append("duration_seconds must be a positive number when provided.")
            duration_seconds = 0.0
        else:
            duration_seconds = float(duration_raw)
    else:
        duration_seconds = max((u.end for u in utterances), default=0.0)

    languages_raw = data.get("languages")
    languages: list[str] = []
    if languages_raw is not None:
        if not isinstance(languages_raw, list):
            errors.append("languages must be a list of BCP-47 tags when provided.")
        else:
            for lang in languages_raw:
                if not isinstance(lang, str) or not BCP47_RE.match(lang.strip()):
                    errors.append(f"languages contains invalid BCP-47 tag: {lang!r}.")
                elif lang.strip() not in languages:
                    languages.append(lang.strip())
    else:
        for utt in utterances:
            if utt.language and utt.language not in languages:
                languages.append(utt.language)

    source_raw = data.get("source", {})
    if not isinstance(source_raw, dict):
        errors.append("source must be a JSON object when provided.")
        source: dict[str, Any] = {}
    else:
        source = dict(source_raw)

    if errors or consent is None:
        return ValidationResult(valid=False, errors=errors, warnings=warnings, transcript=None)

    transcript = Transcript(
        schema_version=SCHEMA_VERSION,
        meeting_id=meeting_id,
        title=title,
        recorded_at=recorded_at,
        timezone=timezone,
        duration_seconds=duration_seconds,
        languages=languages,
        consent=consent,
        source=source,
        speakers=speakers,
        utterances=utterances,
    )
    return ValidationResult(valid=True, errors=[], warnings=warnings, transcript=transcript)


def load_transcript_file(path: Path) -> ValidationResult:
    """Load and validate a Threadwell transcript JSON file from disk."""
    if not path.exists():
        return ValidationResult(valid=False, errors=[f"Transcript file not found: {path}"])
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return ValidationResult(valid=False, errors=[f"Unable to read {path}: {exc}"])
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        return ValidationResult(valid=False, errors=[f"Invalid JSON in {path}: {exc}"])
    return validate_transcript_data(payload)
