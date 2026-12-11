"""Incremental living stakeholder context (working-style memory) engine."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from threadwell.extractor import MeetingAnalysis, analyze_transcript
from threadwell.ollama import extract_context_with_ollama
from threadwell.schema import SpeakerInfo, Transcript, format_date_prefix, format_timestamp

_SECTION_HEADERS = (
    "## Communication Style & Working Preferences",
    "## Recurring Priorities",
    "## Decision Criteria",
    "## Open Commitments",
    "## Dated Meeting Evidence Log",
)
_USER_NOTES_HEADER = "## User-Confirmed Working Notes"

_STYLE_CUES = re.compile(
    r"\b("
    r"i prefer|prefer|send me|keep it to|keep .* to one page|give me|bullet|"
    r"summary first|don't send me|do not send me|numbers first|evidence first|show me the|"
    r"prefiero|env[ií]ame|je pr[eé]f[eè]re|pr[eé]f[eè]rent|ich bevorzuge|kurz und knapp"
    r")\b",
    re.IGNORECASE,
)

_PRIORITY_CUES = re.compile(
    r"\b("
    r"priority|top priority|non-negotiable|most important|focus on|care about|"
    r"protect|must hit|uptime|reliability|margin|compliance|battery|audit|"
    r"prioridad|priorit[eé]|priorit[aä]t"
    r")\b",
    re.IGNORECASE,
)

_CRITERIA_CUES = re.compile(
    r"\b("
    r"before we|only if|won't sign off unless|will not approve unless|criteria|"
    r"threshold|must pass|need to see|require|gate|sign-off|condition|"
    r"non-negotiable|until explicit|"
    r"antes de|avant de|erst wenn|freigabe nur"
    r")\b",
    re.IGNORECASE,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_ENTRY_KEY_RE = re.compile(r"\[(\d{4}-\d{2}-\d{2})\s*\|\s*([^|\]]+?)(?:\s*\|\s*([^\s@\]]+))?")


class ConsentError(RuntimeError):
    """Raised when stakeholder_memory_consent is false for working-style memory updates."""


@dataclass
class StakeholderUpdate:
    """Result for a single updated stakeholder context note."""

    speaker_id: str
    display_name: str
    file_path: Path
    attribution_status: str
    new_entries_added: int
    total_meetings: int
    engine: str


@dataclass
class ContextRunResult:
    """Aggregate result of updating living stakeholder context notes."""

    store_dir: Path
    index_path: Path
    updates: list[StakeholderUpdate] = field(default_factory=list)
    skipped_unnamed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def slugify_speaker(name: str, fallback_id: str) -> str:
    """Create a deterministic filesystem-safe slug for a stakeholder note."""
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    if not slug:
        slug = re.sub(r"[^a-z0-9]+", "-", fallback_id.lower()).strip("-") or "speaker"
    return slug


def _clip(text: str, limit: int = 175) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[: max(1, limit - 3)].rsplit(" ", 1)[0]
    return (cut if cut else cleaned[: max(1, limit - 3)]) + "..."


def _split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(text.strip()) if p.strip()]
    return parts or [text.strip()]


def _format_evidence_bullet(
    *,
    date_str: str,
    meeting_id: str,
    utt_id: str,
    timestamp: str,
    language: str,
    text: str,
    checkbox: bool = False,
) -> str:
    prefix = "- [ ] " if checkbox else "- "
    return f"{prefix}[{date_str} | {meeting_id} | {utt_id} @ {timestamp} | `{language}`] {text}"


def _extract_speaker_signals(
    transcript: Transcript,
    analysis: MeetingAnalysis,
    speaker: SpeakerInfo,
    ollama_data: dict[str, Any] | None,
) -> dict[str, list[str]]:
    date_str = format_date_prefix(transcript.recorded_at)
    utt_map = transcript.utterance_map()
    sp_utts = [u for u in transcript.utterances if u.speaker_id == speaker.speaker_id]

    style_lines: list[str] = []
    priority_lines: list[str] = []
    criteria_lines: list[str] = []
    commitment_lines: list[str] = []

    seen_style: set[str] = set()
    seen_prio: set[str] = set()
    seen_crit: set[str] = set()

    for utt in sp_utts:
        ts = format_timestamp(utt.start)
        for sent in _split_sentences(utt.text):
            if _STYLE_CUES.search(sent) and utt.id not in seen_style:
                seen_style.add(utt.id)
                style_lines.append(
                    _format_evidence_bullet(
                        date_str=date_str,
                        meeting_id=transcript.meeting_id,
                        utt_id=utt.id,
                        timestamp=ts,
                        language=utt.language,
                        text=f"Stated preference: {_clip(sent)}",
                    )
                )
            if _PRIORITY_CUES.search(sent) and "?" not in sent and utt.id not in seen_prio:
                seen_prio.add(utt.id)
                priority_lines.append(
                    _format_evidence_bullet(
                        date_str=date_str,
                        meeting_id=transcript.meeting_id,
                        utt_id=utt.id,
                        timestamp=ts,
                        language=utt.language,
                        text=_clip(sent),
                    )
                )
            if _CRITERIA_CUES.search(sent) and "?" not in sent and utt.id not in seen_crit:
                seen_crit.add(utt.id)
                criteria_lines.append(
                    _format_evidence_bullet(
                        date_str=date_str,
                        meeting_id=transcript.meeting_id,
                        utt_id=utt.id,
                        timestamp=ts,
                        language=utt.language,
                        text=_clip(sent),
                    )
                )

    # Observable multilingual / cadence signal if no explicit preference was extracted.
    langs_used: list[str] = []
    for u in sp_utts:
        if u.language not in langs_used:
            langs_used.append(u.language)
    if len(langs_used) > 1 and sp_utts:
        first_non_en = next((u for u in sp_utts if u.language != "en"), sp_utts[0])
        if first_non_en.id not in seen_style:
            seen_style.add(first_non_en.id)
            style_lines.append(
                _format_evidence_bullet(
                    date_str=date_str,
                    meeting_id=transcript.meeting_id,
                    utt_id=first_non_en.id,
                    timestamp=format_timestamp(first_non_en.start),
                    language=first_non_en.language,
                    text=(
                        f"Observed multilingual switching across {', '.join(langs_used)} "
                        f"in {len(sp_utts)} turn(s)."
                    ),
                )
            )
    elif not style_lines and sp_utts:
        avg_words = round(sum(len(u.text.split()) for u in sp_utts) / len(sp_utts), 1)
        style_lines.append(
            _format_evidence_bullet(
                date_str=date_str,
                meeting_id=transcript.meeting_id,
                utt_id=sp_utts[0].id,
                timestamp=format_timestamp(sp_utts[0].start),
                language=sp_utts[0].language,
                text=(
                    f"Observed cadence: {len(sp_utts)} turn(s), ~{avg_words} words/turn "
                    f"(reviewable observation)."
                ),
            )
        )

    # Merge validated Ollama observations when present (deduped by utterance_id).
    if ollama_data:
        for key, target_list, seen_set in (
            ("communication_style", style_lines, seen_style),
            ("priorities", priority_lines, seen_prio),
            ("decision_criteria", criteria_lines, seen_crit),
        ):
            for item in ollama_data.get(key, []):
                utt_id = item.get("utterance_id")
                summary = item.get("summary")
                if utt_id in utt_map and utt_id not in seen_set and isinstance(summary, str):
                    u = utt_map[utt_id]
                    seen_set.add(utt_id)
                    target_list.append(
                        _format_evidence_bullet(
                            date_str=date_str,
                            meeting_id=transcript.meeting_id,
                            utt_id=u.id,
                            timestamp=format_timestamp(u.start),
                            language=u.language,
                            text=_clip(summary),
                        )
                    )

    # Open commitments owned by or spoken as a commitment by this speaker.
    for act in analysis.action_items:
        if act.speaker_id == speaker.speaker_id or act.owner == speaker.display_name:
            commitment_lines.append(
                _format_evidence_bullet(
                    date_str=date_str,
                    meeting_id=transcript.meeting_id,
                    utt_id=act.utterance_id,
                    timestamp=act.timestamp,
                    language=act.language,
                    text=f"{act.task} *(Due: {act.due}; Dependency: {act.dependency})*",
                    checkbox=True,
                )
            )

    # Dated Meeting Evidence Log entry.
    anchors = [
        u.id for u in sp_utts if u.id in analysis.utterance_tags and analysis.utterance_tags[u.id]
    ]
    avg_conf = sum(u.confidence for u in sp_utts) / len(sp_utts) if sp_utts else 0.0
    anchor_str = ", ".join(anchors[:6]) if anchors else "none"
    evidence_line = (
        f'- [{date_str} | {transcript.meeting_id}] "{transcript.title}" — '
        f"{len(sp_utts)} turns ({', '.join(langs_used) or 'n/a'}), "
        f"avg conf {avg_conf:.2f}, anchors: {anchor_str}"
    )

    return {
        _SECTION_HEADERS[0]: style_lines[:5],
        _SECTION_HEADERS[1]: priority_lines[:5],
        _SECTION_HEADERS[2]: criteria_lines[:5],
        _SECTION_HEADERS[3]: commitment_lines[:8],
        _SECTION_HEADERS[4]: [evidence_line],
    }


def _parse_existing_note(path: Path) -> tuple[dict[str, Any], dict[str, list[str]], str]:
    text = path.read_text(encoding="utf-8")
    meta: dict[str, Any] = {
        "speaker_ids": [],
        "languages": [],
        "meetings": [],
    }
    sections: dict[str, list[str]] = {hdr: [] for hdr in _SECTION_HEADERS}
    user_notes: list[str] = []

    current_section: str | None = None
    in_user_notes = False

    for line in text.splitlines():
        if line.startswith("> **Speaker ID(s):**"):
            ids_part = line.split("**Speaker ID(s):**", 1)[1].split("|")[0]
            meta["speaker_ids"] = re.findall(r"`([^`]+)`", ids_part)
        elif line.startswith("> **Languages Observed:**"):
            langs_raw = line.split("**Languages Observed:**", 1)[1].split("|")[0].strip()
            meta["languages"] = [
                part.strip()
                for part in langs_raw.split(",")
                if part.strip() and part.strip() != "—"
            ]
        elif line.startswith("> **Meetings Indexed:**"):
            meetings_raw = line.split("**Meetings Indexed:**", 1)[1].strip()
            meta["meetings"] = re.findall(r"`([^`]+)`", meetings_raw)

        stripped = line.strip()
        if stripped in _SECTION_HEADERS:
            current_section = stripped
            in_user_notes = False
            continue
        if stripped == _USER_NOTES_HEADER:
            current_section = None
            in_user_notes = True
            continue
        if stripped.startswith("## "):
            current_section = None
            in_user_notes = False
            continue

        if in_user_notes:
            user_notes.append(line)
        elif current_section is not None and (
            stripped.startswith("- [ ] [") or stripped.startswith("- [")
        ):
            sections[current_section].append(stripped)

    user_notes_body = "\n".join(user_notes).strip()
    if not user_notes_body:
        user_notes_body = (
            "_Add or edit explicit working preferences here. "
            "Incremental updates preserve this section._"
        )
    return meta, sections, user_notes_body


def _entry_identity(line: str) -> str:
    match = _ENTRY_KEY_RE.search(line)
    if match:
        date_part = match.group(1).strip()
        meeting_part = match.group(2).strip()
        utt_part = match.group(3).strip() if match.group(3) else ""
        if utt_part:
            return f"{date_part}|{meeting_part}|{utt_part}"
        return f"{date_part}|{meeting_part}"
    return line.strip()


def _merge_section_entries(existing: list[str], incoming: list[str]) -> tuple[list[str], int]:
    merged = list(existing)
    seen_keys = {_entry_identity(item) for item in existing}
    seen_lines = {item.strip() for item in existing}
    added = 0

    for item in incoming:
        key = _entry_identity(item)
        norm = item.strip()
        if key not in seen_keys and norm not in seen_lines:
            merged.append(norm)
            seen_keys.add(key)
            seen_lines.add(norm)
            added += 1

    # Keep chronological ordering by leading [YYYY-MM-DD ...] date tag.
    def sort_key(entry: str) -> tuple[str, str]:
        m = _ENTRY_KEY_RE.search(entry)
        return (m.group(1), entry) if m else ("9999-99-99", entry)

    merged.sort(key=sort_key)
    return merged, added


def _render_stakeholder_note(
    *,
    display_name: str,
    role: str | None,
    attribution_status: str,
    speaker_ids: list[str],
    languages: list[str],
    meeting_ids: list[str],
    last_updated: str,
    sections: dict[str, list[str]],
    user_notes: str,
) -> str:
    status_label = (
        "`needs_review` (pending human name verification)"
        if attribution_status == "needs_review"
        else f"`{attribution_status}`"
    )
    ids_fmt = ", ".join(f"`{sid}`" for sid in speaker_ids)
    langs_fmt = ", ".join(languages) if languages else "—"
    meetings_fmt = ", ".join(f"`{mid}`" for mid in meeting_ids)
    role_line = f" | **Role:** {role}" if role else ""

    lines = [
        f"# {display_name} — Living Stakeholder Context",
        "",
        f"> **Speaker ID(s):** {ids_fmt} | **Attribution Status:** {status_label}{role_line}",
        f"> **Languages Observed:** {langs_fmt} | **Last Updated:** {last_updated}",
        f"> **Meetings Indexed:** {meetings_fmt}",
        "",
        "_Reviewable working-style memory derived from consented meeting transcripts. "
        "Edit or delete entries directly; re-running Threadwell merges new dated evidence "
        "without overwriting prior records._",
        "",
    ]

    for header in _SECTION_HEADERS:
        lines.append(header)
        lines.append("")
        entries = sections.get(header, [])
        if entries:
            lines.extend(entries)
        else:
            lines.append("_No evidence recorded yet._")
        lines.append("")

    lines.append(_USER_NOTES_HEADER)
    lines.append("")
    lines.append(user_notes.strip())
    lines.append("")
    return "\n".join(lines)


def _write_store_index(store_dir: Path) -> Path:
    index_path = store_dir / "INDEX.md"
    note_files = sorted(
        p for p in store_dir.glob("*.md") if p.name not in {"INDEX.md", "README.md"}
    )
    rows: list[str] = []
    for path in note_files:
        text = path.read_text(encoding="utf-8")
        title_line = next((ln for ln in text.splitlines() if ln.startswith("# ")), path.stem)
        name = title_line.lstrip("# ").split(" — ")[0].strip()
        meta, _, _ = _parse_existing_note(path)
        status_match = re.search(r"\*\*Attribution Status:\*\*\s*(`[^`]+`[^|\n]*)", text)
        status = status_match.group(1).strip() if status_match else "`confirmed`"
        langs = ", ".join(meta["languages"]) or "—"
        ids = ", ".join(f"`{s}`" for s in meta["speaker_ids"]) or "—"
        rows.append(
            f"| [{name}]({path.name}) | {ids} | {status} | {langs} | {len(meta['meetings'])} |"
        )

    lines = [
        "# Living Stakeholder Context Store",
        "",
        "Reviewable, local-first working-style memory notes generated from consented transcripts.",
        "",
        "| Stakeholder | Speaker ID(s) | Attribution | Languages | Meetings |",
        "| --- | --- | --- | --- | --- |",
    ]
    if rows:
        lines.extend(rows)
    else:
        lines.append("| _None indexed yet_ | — | — | — | 0 |")
    lines.append("")

    index_path.write_text("\n".join(lines), encoding="utf-8")
    return index_path


def update_stakeholder_context(
    transcript: Transcript,
    store_dir: Path,
    *,
    ollama_model: str | None = None,
    ollama_url: str | None = None,
    ollama_timeout: float = 30.0,
) -> ContextRunResult:
    """Incrementally merge living stakeholder context notes from a consented transcript."""
    if not transcript.consent.stakeholder_memory_consent:
        raise ConsentError(
            "Refusing to update living stakeholder context: "
            "consent.stakeholder_memory_consent is false."
        )

    store_dir.mkdir(parents=True, exist_ok=True)
    analysis = analyze_transcript(transcript)
    result = ContextRunResult(store_dir=store_dir, index_path=store_dir / "INDEX.md")
    date_str = format_date_prefix(transcript.recorded_at)

    for speaker in transcript.speakers:
        if speaker.attribution_status == "unnamed":
            result.skipped_unnamed.append(speaker.speaker_id)
            continue

        ollama_data: dict[str, Any] | None = None
        engine = "deterministic-local"
        if ollama_model:
            o_res = extract_context_with_ollama(
                transcript,
                speaker.speaker_id,
                speaker.display_name,
                ollama_model,
                base_url=ollama_url,
                timeout=ollama_timeout,
            )
            if o_res.ok and o_res.data is not None:
                ollama_data = o_res.data
                engine = f"ollama:{ollama_model}"
            else:
                engine = f"deterministic-local (fallback from ollama:{ollama_model})"
                result.warnings.append(
                    f"Ollama unavailable/invalid for {speaker.display_name}: "
                    f"{o_res.error or 'unknown error'}; used deterministic local engine."
                )

        slug = slugify_speaker(speaker.display_name, speaker.speaker_id)
        note_path = store_dir / f"{slug}.md"

        incoming_sections = _extract_speaker_signals(transcript, analysis, speaker, ollama_data)

        if note_path.exists():
            meta, existing_sections, user_notes = _parse_existing_note(note_path)
            speaker_ids = list(meta["speaker_ids"])
            if speaker.speaker_id not in speaker_ids:
                speaker_ids.append(speaker.speaker_id)
            languages = list(meta["languages"])
            for lang in speaker.preferred_languages:
                if lang not in languages:
                    languages.append(lang)
            meeting_ids = list(meta["meetings"])
            if transcript.meeting_id not in meeting_ids:
                meeting_ids.append(transcript.meeting_id)
        else:
            existing_sections = {hdr: [] for hdr in _SECTION_HEADERS}
            speaker_ids = [speaker.speaker_id]
            languages = list(speaker.preferred_languages)
            meeting_ids = [transcript.meeting_id]
            user_notes = (
                "_Add or edit explicit working preferences here. "
                "Incremental updates preserve this section._"
            )

        merged_sections: dict[str, list[str]] = {}
        added_total = 0
        for hdr in _SECTION_HEADERS:
            merged_list, added = _merge_section_entries(
                existing_sections.get(hdr, []),
                incoming_sections.get(hdr, []),
            )
            merged_sections[hdr] = merged_list
            added_total += added

        rendered = _render_stakeholder_note(
            display_name=speaker.display_name,
            role=speaker.role,
            attribution_status=speaker.attribution_status,
            speaker_ids=speaker_ids,
            languages=languages,
            meeting_ids=meeting_ids,
            last_updated=date_str,
            sections=merged_sections,
            user_notes=user_notes,
        )
        note_path.write_text(rendered, encoding="utf-8")

        result.updates.append(
            StakeholderUpdate(
                speaker_id=speaker.speaker_id,
                display_name=speaker.display_name,
                file_path=note_path,
                attribution_status=speaker.attribution_status,
                new_entries_added=added_total,
                total_meetings=len(meeting_ids),
                engine=engine,
            )
        )

    result.index_path = _write_store_index(store_dir)
    return result
