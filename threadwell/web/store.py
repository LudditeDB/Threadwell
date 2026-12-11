"""Local workspace persistence backed by the core Threadwell Python engine."""

from __future__ import annotations

import json
import re
import shutil
import threading
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from threadwell.briefs import TIER_BUDGETS, TIER_ORDER, generate_briefs, render_brief
from threadwell.context import (
    _SECTION_HEADERS,
    ConsentError,
    _parse_existing_note,
    _render_stakeholder_note,
    _write_store_index,
    update_stakeholder_context,
)
from threadwell.extractor import analyze_transcript
from threadwell.schema import (
    SCHEMA_VERSION,
    Transcript,
    format_date_prefix,
    load_transcript_file,
    raw_transcript_text,
    validate_transcript_data,
)
from threadwell.tokens import active_estimator_name, compression_stats, estimate_tokens

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
_SPEAKER_LINE_RE = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9 ._-]{0,48}?)"
    r"(?:\s*\[(\d{1,2}:\d{2}(?::\d{2})?)\])?\s*:\s+(.+?)\s*$"
)

SECTION_KEY_MAP: dict[str, str] = {
    "communication_style": _SECTION_HEADERS[0],
    "priorities": _SECTION_HEADERS[1],
    "decision_criteria": _SECTION_HEADERS[2],
    "open_commitments": _SECTION_HEADERS[3],
    "evidence_log": _SECTION_HEADERS[4],
}


def _safe_segment(value: str) -> str | None:
    cleaned = value.strip()
    if not _SAFE_ID_RE.match(cleaned) or ".." in cleaned:
        return None
    return cleaned


def _slugify(value: str, fallback: str = "meeting") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:48] or fallback


def _parse_timestamp_seconds(ts: str) -> float:
    parts = [int(p) for p in ts.split(":")]
    if len(parts) == 2:
        return float(parts[0] * 60 + parts[1])
    if len(parts) == 3:
        return float(parts[0] * 3600 + parts[1] * 60 + parts[2])
    return 0.0


def _default_sample_path() -> Path | None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "examples" / "sample-meeting" / "transcript.json"
        if candidate.is_file():
            return candidate
    return None


def _transcript_to_dict(transcript: Transcript) -> dict[str, Any]:
    return {
        "schema_version": transcript.schema_version,
        "meeting_id": transcript.meeting_id,
        "title": transcript.title,
        "recorded_at": transcript.recorded_at,
        "timezone": transcript.timezone,
        "duration_seconds": transcript.duration_seconds,
        "languages": list(transcript.languages),
        "consent": asdict(transcript.consent),
        "source": dict(transcript.source),
        "speakers": [asdict(s) for s in transcript.speakers],
        "utterances": [asdict(u) for u in transcript.utterances],
    }


def _safe_filename(filename: str, default: str = "recording.webm") -> str:
    base = Path(filename or default).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip(".-")
    return cleaned[:96] or default


class LocalWorkspaceStore:
    """Manages local meetings, generated briefs, audio clips, and stakeholder context."""

    def __init__(
        self,
        data_dir: Path,
        *,
        sample_transcript_path: Path | None = None,
    ) -> None:
        self.data_dir = data_dir.resolve()
        self.meetings_dir = self.data_dir / "meetings"
        self.context_dir = self.data_dir / "stakeholder-context"
        self.seeded_marker = self.data_dir / ".seeded"
        self.sample_transcript_path = sample_transcript_path or _default_sample_path()
        self._lock = threading.RLock()
        self.meetings_dir.mkdir(parents=True, exist_ok=True)
        self.context_dir.mkdir(parents=True, exist_ok=True)

    def ensure_seeded(self) -> bool:
        """Seed the sample meeting once when the local workspace starts empty."""
        with self._lock:
            if self.seeded_marker.exists():
                return False
            existing = [p for p in self.meetings_dir.iterdir() if p.is_dir()]
            if existing:
                self.seeded_marker.write_text("seeded\n", encoding="utf-8")
                return False
            if self.sample_transcript_path is None or not self.sample_transcript_path.is_file():
                return False
            res = load_transcript_file(self.sample_transcript_path)
            if not res.valid or res.transcript is None:
                return False
            raw_payload = json.loads(self.sample_transcript_path.read_text(encoding="utf-8"))
            self.import_transcript_payload(raw_payload, source_kind="sample", update_context=True)
            self.seeded_marker.write_text("seeded\n", encoding="utf-8")
            return True

    def _meeting_dir(self, meeting_id: str) -> Path | None:
        safe = _safe_segment(meeting_id)
        if safe is None:
            return None
        candidate = (self.meetings_dir / safe).resolve()
        if candidate.parent != self.meetings_dir:
            return None
        return candidate

    def _read_meta(self, meeting_dir: Path) -> dict[str, Any]:
        meta_path = meeting_dir / "meta.json"
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    return loaded
            except json.JSONDecodeError:
                pass
        return {"meeting_id": meeting_dir.name}

    def _write_meta(self, meeting_dir: Path, meta: dict[str, Any]) -> None:
        (meeting_dir / "meta.json").write_text(
            json.dumps(meta, indent=2) + "\n",
            encoding="utf-8",
        )

    def _compute_tiers_payload(
        self,
        transcript: Transcript,
        briefs_dir: Path,
        engine_fallback: str,
    ) -> dict[str, dict[str, Any]]:
        analysis = analyze_transcript(transcript)
        raw_tokens = estimate_tokens(raw_transcript_text(transcript))
        estimator = active_estimator_name("heuristic")
        rendered: dict[str, dict[str, Any]] = {}

        for tier in TIER_ORDER:
            md_path = briefs_dir / f"{tier}.md"
            if md_path.is_file():
                content = md_path.read_text(encoding="utf-8")
                token_count = estimate_tokens(content)
                ratio, reduction_raw = compression_stats(token_count, raw_tokens)
                eng_match = re.search(r"(?:\*\*Engine:\*\*|Engine:)\s*`([^`]+)`", content)
                tier_engine = eng_match.group(1) if eng_match else engine_fallback
                rendered[tier] = {
                    "tier": tier,
                    "content": content,
                    "token_count": token_count,
                    "raw_token_count": raw_tokens,
                    "compression_ratio": ratio,
                    "reduction_vs_raw_pct": reduction_raw,
                    "budget": TIER_BUDGETS[tier],
                    "estimator": estimator,
                    "engine": tier_engine,
                }
            else:
                art = render_brief(
                    transcript,
                    tier,
                    analysis=analysis,
                    engine=engine_fallback,
                )
                md_path.write_text(art.content, encoding="utf-8")
                rendered[tier] = {
                    "tier": tier,
                    "content": art.content,
                    "token_count": art.token_count,
                    "raw_token_count": art.raw_token_count,
                    "compression_ratio": art.compression_ratio,
                    "reduction_vs_raw_pct": art.reduction_pct,
                    "budget": art.budget,
                    "estimator": art.estimator,
                    "engine": art.engine,
                }

        full_tokens = rendered["full"]["token_count"]
        for tier_data in rendered.values():
            tier_tokens = tier_data["token_count"]
            if full_tokens > 0:
                red_vs_full = round((1.0 - (tier_tokens / full_tokens)) * 100.0, 1)
            else:
                red_vs_full = 0.0
            tier_data["full_token_count"] = full_tokens
            tier_data["reduction_vs_full_pct"] = red_vs_full

        return rendered

    def list_meetings(self) -> list[dict[str, Any]]:
        """List stored meetings newest-first with queue status and metadata."""
        with self._lock:
            items: list[dict[str, Any]] = []
            for entry in sorted(self.meetings_dir.iterdir()):
                if not entry.is_dir():
                    continue
                meta = self._read_meta(entry)
                transcript_path = entry / "transcript.json"
                if transcript_path.is_file():
                    res = load_transcript_file(transcript_path)
                    if res.valid and res.transcript is not None:
                        t = res.transcript
                        briefs_dir = entry / "briefs"
                        briefs_ready = all(
                            (briefs_dir / f"{tier}.md").is_file() for tier in TIER_ORDER
                        )
                        pocket_tokens = None
                        pocket_path = briefs_dir / "pocket.md"
                        if pocket_path.is_file():
                            pocket_tokens = estimate_tokens(pocket_path.read_text(encoding="utf-8"))
                        items.append(
                            {
                                "meeting_id": t.meeting_id,
                                "title": t.title,
                                "recorded_at": t.recorded_at,
                                "timezone": t.timezone,
                                "duration_seconds": t.duration_seconds,
                                "speaker_count": len(t.speakers),
                                "utterance_count": len(t.utterances),
                                "languages": t.languages,
                                "source_kind": meta.get("source_kind", "import"),
                                "brief_status": "ready" if briefs_ready else "pending",
                                "engine": meta.get("engine", "deterministic-local"),
                                "has_audio": bool(meta.get("audio_filename")),
                                "audio_url": (
                                    f"/api/meetings/{t.meeting_id}/audio"
                                    if meta.get("audio_filename")
                                    else None
                                ),
                                "pocket_tokens": pocket_tokens,
                                "stored_at": meta.get("stored_at", t.recorded_at),
                            }
                        )
                        continue
                # Audio-only queue entry without transcript yet.
                items.append(
                    {
                        "meeting_id": meta.get("meeting_id", entry.name),
                        "title": meta.get("title", entry.name),
                        "recorded_at": meta.get("recorded_at", meta.get("stored_at", "")),
                        "timezone": meta.get("timezone", "UTC"),
                        "duration_seconds": meta.get("duration_seconds", 0.0),
                        "speaker_count": 0,
                        "utterance_count": 0,
                        "languages": meta.get("languages", []),
                        "source_kind": meta.get("source_kind", "audio"),
                        "brief_status": meta.get("brief_status", "audio_only"),
                        "engine": meta.get("engine", "local-audio-queue"),
                        "has_audio": bool(meta.get("audio_filename")),
                        "audio_url": (
                            f"/api/meetings/{meta.get('meeting_id', entry.name)}/audio"
                            if meta.get("audio_filename")
                            else None
                        ),
                        "pocket_tokens": None,
                        "stored_at": meta.get("stored_at", ""),
                    }
                )
            items.sort(
                key=lambda m: (m.get("recorded_at", ""), m.get("stored_at", "")), reverse=True
            )
            return items

    def get_meeting_detail(self, meeting_id: str) -> dict[str, Any] | None:
        """Return transcript, structured analysis, and all 4 brief tiers for a meeting."""
        with self._lock:
            meeting_dir = self._meeting_dir(meeting_id)
            if meeting_dir is None or not meeting_dir.is_dir():
                return None
            meta = self._read_meta(meeting_dir)
            transcript_path = meeting_dir / "transcript.json"
            if not transcript_path.is_file():
                return {
                    "meta": meta,
                    "brief_status": meta.get("brief_status", "audio_only"),
                    "transcript": None,
                    "analysis": None,
                    "briefs": {},
                    "audio_url": (
                        f"/api/meetings/{meeting_dir.name}/audio"
                        if meta.get("audio_filename")
                        else None
                    ),
                }

            res = load_transcript_file(transcript_path)
            if not res.valid or res.transcript is None:
                return None
            transcript = res.transcript
            analysis = analyze_transcript(transcript)
            briefs = self._compute_tiers_payload(
                transcript,
                meeting_dir / "briefs",
                meta.get("engine", "deterministic-local"),
            )
            return {
                "meta": meta,
                "brief_status": "ready",
                "transcript": _transcript_to_dict(transcript),
                "analysis": {
                    "decisions": [asdict(d) for d in analysis.decisions],
                    "action_items": [asdict(a) for a in analysis.action_items],
                    "risks": [asdict(r) for r in analysis.risks],
                    "open_questions": [asdict(q) for q in analysis.open_questions],
                    "key_figures": [asdict(f) for f in analysis.key_figures],
                    "key_quotes": [asdict(q) for q in analysis.key_quotes],
                    "review_flags": [asdict(rf) for rf in analysis.review_flags],
                    "utterance_tags": analysis.utterance_tags,
                },
                "briefs": briefs,
                "audio_url": (
                    f"/api/meetings/{transcript.meeting_id}/audio"
                    if meta.get("audio_filename")
                    else None
                ),
            }

    def import_transcript_payload(
        self,
        payload: Any,
        *,
        source_kind: str = "import",
        ollama_model: str | None = None,
        ollama_url: str | None = None,
        update_context: bool = True,
        audio_filename: str | None = None,
        audio_mime: str | None = None,
    ) -> dict[str, Any]:
        """Validate, store, generate all 4 brief tiers, and optionally update context."""
        res = validate_transcript_data(payload)
        if not res.valid or res.transcript is None:
            raise ValueError("; ".join(res.errors) or "Invalid transcript payload.")
        transcript = res.transcript

        with self._lock:
            meeting_dir = self._meeting_dir(transcript.meeting_id)
            if meeting_dir is None:
                raise ValueError(
                    "meeting_id must contain only letters, numbers, dots, underscores, or hyphens."
                )
            existing_meta = self._read_meta(meeting_dir) if meeting_dir.is_dir() else {}
            meeting_dir.mkdir(parents=True, exist_ok=True)
            briefs_dir = meeting_dir / "briefs"
            briefs_dir.mkdir(parents=True, exist_ok=True)

            # Persist normalized canonical JSON with explicit utterance IDs.
            normalized_payload = _transcript_to_dict(transcript)
            (meeting_dir / "transcript.json").write_text(
                json.dumps(normalized_payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

            warnings = list(res.warnings)
            artifacts = generate_briefs(
                transcript,
                "all",
                briefs_dir,
                ollama_model=ollama_model or None,
                ollama_url=ollama_url or None,
                warnings_out=warnings,
            )
            working_art = next((a for a in artifacts if a.tier == "working"), artifacts[0])

            context_updated = False
            if update_context and transcript.consent.stakeholder_memory_consent:
                try:
                    ctx_res = update_stakeholder_context(
                        transcript,
                        self.context_dir,
                        ollama_model=ollama_model or None,
                        ollama_url=ollama_url or None,
                    )
                    warnings.extend(ctx_res.warnings)
                    context_updated = True
                except ConsentError as exc:
                    warnings.append(str(exc))
            elif update_context and not transcript.consent.stakeholder_memory_consent:
                warnings.append(
                    "Living stakeholder context not updated: "
                    "consent.stakeholder_memory_consent is false."
                )

            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            meta = {
                "meeting_id": transcript.meeting_id,
                "title": transcript.title,
                "recorded_at": transcript.recorded_at,
                "timezone": transcript.timezone,
                "duration_seconds": transcript.duration_seconds,
                "stored_at": now_iso,
                "source_kind": source_kind,
                "brief_status": "ready",
                "engine": working_art.engine,
                "ollama_model": ollama_model,
                "context_updated": context_updated,
                "audio_filename": audio_filename or existing_meta.get("audio_filename"),
                "audio_mime": audio_mime or existing_meta.get("audio_mime"),
                "warnings": warnings,
            }
            self._write_meta(meeting_dir, meta)
            detail = self.get_meeting_detail(transcript.meeting_id)
            assert detail is not None
            return detail

    def ingest_pasted_transcript(
        self,
        *,
        title: str,
        raw_text: str,
        language: str = "en",
        consent: dict[str, Any] | None = None,
        ollama_model: str | None = None,
        ollama_url: str | None = None,
        update_context: bool = True,
    ) -> dict[str, Any]:
        """Parse pasted raw transcript lines into canonical Threadwell JSON and process."""
        clean_title = title.strip() or "Untitled Captured Meeting"
        clean_lang = (language or "en").strip() or "en"
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        if not lines:
            raise ValueError("Transcript text cannot be empty.")

        speaker_ids: dict[str, str] = {}
        speakers_list: list[dict[str, Any]] = []
        utterances: list[dict[str, Any]] = []
        cursor_sec = 0.0

        for idx, line in enumerate(lines, start=1):
            match = _SPEAKER_LINE_RE.match(line)
            if match:
                speaker_name = match.group(1).strip()
                ts_raw = match.group(2)
                text = match.group(3).strip()
                if ts_raw:
                    parsed_start = _parse_timestamp_seconds(ts_raw)
                    if parsed_start >= cursor_sec:
                        cursor_sec = parsed_start
            else:
                speaker_name = "Speaker 1"
                text = line

            if speaker_name not in speaker_ids:
                sid = f"SPEAKER_{len(speaker_ids) + 1}"
                speaker_ids[speaker_name] = sid
                status = "unnamed" if speaker_name.startswith("Speaker ") else "confirmed"
                speakers_list.append(
                    {
                        "speaker_id": sid,
                        "display_name": speaker_name,
                        "preferred_languages": [clean_lang],
                        "attribution_status": status,
                    }
                )
            else:
                sid = speaker_ids[speaker_name]

            est_duration = max(4.0, min(45.0, round(len(text.split()) * 0.45, 1)))
            start_sec = round(cursor_sec, 2)
            end_sec = round(start_sec + est_duration, 2)
            cursor_sec = end_sec + 1.0

            utterances.append(
                {
                    "id": f"u{idx:03d}",
                    "speaker_id": sid,
                    "display_name": speaker_name,
                    "language": clean_lang,
                    "start": start_sec,
                    "end": end_sec,
                    "confidence": 0.95,
                    "text": text,
                }
            )

        now = datetime.now(timezone.utc)
        meeting_id = (
            f"mtg-{now.strftime('%Y-%m-%d-%H%M%S')}-"
            f"{_slugify(clean_title, 'pasted')}-{uuid.uuid4().hex[:4]}"
        )
        consent_obj = dict(consent or {})
        payload = {
            "schema_version": SCHEMA_VERSION,
            "meeting_id": meeting_id,
            "title": clean_title,
            "recorded_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timezone": "UTC",
            "duration_seconds": max(1.0, round(cursor_sec, 1)),
            "languages": [clean_lang],
            "consent": {
                "participants_notified": bool(consent_obj.get("participants_notified", False)),
                "recording_consent_recorded": bool(
                    consent_obj.get("recording_consent_recorded", False)
                ),
                "speaker_matching_consent": bool(
                    consent_obj.get("speaker_matching_consent", False)
                ),
                "stakeholder_memory_consent": bool(
                    consent_obj.get("stakeholder_memory_consent", False)
                ),
                "disclosure_method": "Confirmed in Threadwell local web UI prior to import",
            },
            "source": {
                "capture_device": "Threadwell local web UI (pasted transcript)",
                "asr_engine": "manual-paste",
            },
            "speakers": speakers_list,
            "utterances": utterances,
        }
        return self.import_transcript_payload(
            payload,
            source_kind="paste",
            ollama_model=ollama_model,
            ollama_url=ollama_url,
            update_context=update_context,
        )

    def ingest_audio_clip(
        self,
        *,
        title: str,
        filename: str,
        mime_type: str,
        audio_bytes: bytes,
        consent: dict[str, Any] | None = None,
        notes_text: str = "",
        language: str = "en",
        duration_seconds: float = 0.0,
        ollama_model: str | None = None,
        ollama_url: str | None = None,
        update_context: bool = True,
    ) -> dict[str, Any]:
        """Store a locally recorded or uploaded audio clip with explicit consent checks."""
        if not audio_bytes:
            raise ValueError("Audio payload is empty.")
        consent_obj = dict(consent or {})
        if not consent_obj.get("participants_notified") or not consent_obj.get(
            "recording_consent_recorded"
        ):
            raise ValueError(
                "Both participants_notified and recording_consent_recorded must be true "
                "before storing a local audio clip."
            )

        clean_title = title.strip() or "Local Audio Capture"
        safe_name = _safe_filename(filename)
        now = datetime.now(timezone.utc)
        meeting_id = (
            f"mtg-{now.strftime('%Y-%m-%d-%H%M%S')}-"
            f"{_slugify(clean_title, 'audio')}-{uuid.uuid4().hex[:4]}"
        )

        with self._lock:
            meeting_dir = self._meeting_dir(meeting_id)
            assert meeting_dir is not None
            audio_dir = meeting_dir / "audio"
            audio_dir.mkdir(parents=True, exist_ok=True)
            (audio_dir / safe_name).write_bytes(audio_bytes)

            if notes_text.strip():
                # Build transcript from provided speaker notes/transcript and link audio.
                detail = self.ingest_pasted_transcript(
                    title=clean_title,
                    raw_text=notes_text,
                    language=language,
                    consent=consent_obj,
                    ollama_model=ollama_model,
                    ollama_url=ollama_url,
                    update_context=update_context,
                )
                # Move audio into that created meeting's folder for unified storage.
                target_id = detail["meta"]["meeting_id"]
                target_dir = self._meeting_dir(target_id)
                assert target_dir is not None
                target_audio = target_dir / "audio"
                target_audio.mkdir(parents=True, exist_ok=True)
                shutil.move(str(audio_dir / safe_name), str(target_audio / safe_name))
                shutil.rmtree(meeting_dir, ignore_errors=True)
                target_meta = self._read_meta(target_dir)
                target_meta["source_kind"] = "audio"
                target_meta["audio_filename"] = safe_name
                target_meta["audio_mime"] = mime_type or "audio/webm"
                self._write_meta(target_dir, target_meta)
                refreshed = self.get_meeting_detail(target_id)
                assert refreshed is not None
                return refreshed

            meta = {
                "meeting_id": meeting_id,
                "title": clean_title,
                "recorded_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "timezone": "UTC",
                "duration_seconds": max(0.0, float(duration_seconds or 0.0)),
                "stored_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "source_kind": "audio",
                "brief_status": "audio_only",
                "engine": "local-audio-queue",
                "audio_filename": safe_name,
                "audio_mime": mime_type or "audio/webm",
                "audio_size_bytes": len(audio_bytes),
                "warnings": [
                    "Audio saved locally in .threadwell-local/. Run mac/meetingkit on Apple "
                    "silicon to transcribe and diarize this recording into transcript.json."
                ],
            }
            self._write_meta(meeting_dir, meta)
            detail = self.get_meeting_detail(meeting_id)
            assert detail is not None
            return detail

    def regenerate_meeting(
        self,
        meeting_id: str,
        *,
        ollama_model: str | None = None,
        ollama_url: str | None = None,
        update_context: bool = True,
    ) -> dict[str, Any] | None:
        """Re-run brief generation (and optional context merge) on a stored meeting."""
        with self._lock:
            meeting_dir = self._meeting_dir(meeting_id)
            if meeting_dir is None or not meeting_dir.is_dir():
                return None
            transcript_path = meeting_dir / "transcript.json"
            if not transcript_path.is_file():
                raise ValueError(
                    "Audio-only item has no transcript.json yet; "
                    "transcribe locally with mac/meetingkit first."
                )
            payload = json.loads(transcript_path.read_text(encoding="utf-8"))
            existing_meta = self._read_meta(meeting_dir)
            return self.import_transcript_payload(
                payload,
                source_kind=existing_meta.get("source_kind", "import"),
                ollama_model=ollama_model,
                ollama_url=ollama_url,
                update_context=update_context,
                audio_filename=existing_meta.get("audio_filename"),
                audio_mime=existing_meta.get("audio_mime"),
            )

    def delete_meeting(self, meeting_id: str) -> bool:
        """Delete a stored meeting folder safely."""
        with self._lock:
            meeting_dir = self._meeting_dir(meeting_id)
            if meeting_dir is None or not meeting_dir.is_dir():
                return False
            shutil.rmtree(meeting_dir)
            return True

    def get_audio_file(self, meeting_id: str) -> tuple[Path, str] | None:
        """Return (audio_path, mime_type) for a stored meeting audio clip if present."""
        with self._lock:
            meeting_dir = self._meeting_dir(meeting_id)
            if meeting_dir is None or not meeting_dir.is_dir():
                return None
            meta = self._read_meta(meeting_dir)
            fname = meta.get("audio_filename")
            if not isinstance(fname, str) or not fname:
                return None
            safe_name = _safe_filename(fname)
            audio_path = (meeting_dir / "audio" / safe_name).resolve()
            if not audio_path.is_file() or audio_path.parent != (meeting_dir / "audio").resolve():
                return None
            mime = str(meta.get("audio_mime") or "application/octet-stream")
            return (audio_path, mime)

    def _read_stakeholder_record(self, path: Path) -> dict[str, Any]:
        text = path.read_text(encoding="utf-8")
        meta, sections, user_notes = _parse_existing_note(path)

        title_line = next((ln for ln in text.splitlines() if ln.startswith("# ")), path.stem)
        display_name = title_line.lstrip("# ").split(" — ")[0].strip()

        role_match = re.search(r"\*\*Role:\*\*\s*([^\n|]+)", text)
        role = role_match.group(1).strip() if role_match else None

        status_match = re.search(r"\*\*Attribution Status:\*\*\s*`([^`]+)`", text)
        attribution_status = status_match.group(1).strip() if status_match else "confirmed"

        updated_match = re.search(r"\*\*Last Updated:\*\*\s*([^\n|]+)", text)
        last_updated = updated_match.group(1).strip() if updated_match else ""

        structured_sections = {
            key: list(sections.get(header, [])) for key, header in SECTION_KEY_MAP.items()
        }
        return {
            "slug": path.stem,
            "display_name": display_name,
            "role": role,
            "speaker_ids": list(meta.get("speaker_ids", [])),
            "attribution_status": attribution_status,
            "languages": list(meta.get("languages", [])),
            "meeting_ids": list(meta.get("meetings", [])),
            "last_updated": last_updated,
            "sections": structured_sections,
            "user_notes": user_notes,
            "markdown": text,
        }

    def list_stakeholders(self) -> list[dict[str, Any]]:
        """List all living stakeholder context notes stored locally."""
        with self._lock:
            note_files = sorted(
                p for p in self.context_dir.glob("*.md") if p.name not in {"INDEX.md", "README.md"}
            )
            return [self._read_stakeholder_record(path) for path in note_files]

    def get_stakeholder(self, slug: str) -> dict[str, Any] | None:
        """Return a single living stakeholder context record by slug."""
        safe = _safe_segment(slug)
        if safe is None:
            return None
        with self._lock:
            path = (self.context_dir / f"{safe}.md").resolve()
            if path.parent != self.context_dir or not path.is_file():
                return None
            return self._read_stakeholder_record(path)

    def update_stakeholder(
        self,
        slug: str,
        *,
        user_notes: str | None = None,
        prune_entries: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        """Edit user-confirmed working notes or prune specific dated entries."""
        safe = _safe_segment(slug)
        if safe is None:
            return None
        with self._lock:
            path = (self.context_dir / f"{safe}.md").resolve()
            if path.parent != self.context_dir or not path.is_file():
                return None

            existing = self._read_stakeholder_record(path)
            meta, sections, current_user_notes = _parse_existing_note(path)

            if prune_entries:
                for item in prune_entries:
                    if not isinstance(item, dict):
                        continue
                    sec_key = str(item.get("section", ""))
                    header = SECTION_KEY_MAP.get(sec_key)
                    if header is None:
                        continue
                    entries = sections.get(header, [])
                    target_text = item.get("text")
                    target_idx = item.get("index")
                    if isinstance(target_text, str):
                        sections[header] = [e for e in entries if e != target_text]
                    elif isinstance(target_idx, int) and 0 <= target_idx < len(entries):
                        sections[header] = [e for idx, e in enumerate(entries) if idx != target_idx]

            next_user_notes = (
                user_notes.strip()
                if isinstance(user_notes, str) and user_notes.strip()
                else (
                    "_Add or edit explicit working preferences here. "
                    "Incremental updates preserve this section._"
                    if isinstance(user_notes, str)
                    else current_user_notes
                )
            )
            today_str = format_date_prefix(
                datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            )
            rendered = _render_stakeholder_note(
                display_name=existing["display_name"],
                role=existing["role"],
                attribution_status=existing["attribution_status"],
                speaker_ids=meta["speaker_ids"],
                languages=meta["languages"],
                meeting_ids=meta["meetings"],
                last_updated=existing["last_updated"] or today_str,
                sections=sections,
                user_notes=next_user_notes,
            )
            path.write_text(rendered, encoding="utf-8")
            _write_store_index(self.context_dir)
            return self._read_stakeholder_record(path)

    def delete_stakeholder(self, slug: str) -> bool:
        """Delete a living stakeholder context note and refresh INDEX.md."""
        safe = _safe_segment(slug)
        if safe is None:
            return False
        with self._lock:
            path = (self.context_dir / f"{safe}.md").resolve()
            if path.parent != self.context_dir or not path.is_file():
                return False
            path.unlink()
            _write_store_index(self.context_dir)
            return True
