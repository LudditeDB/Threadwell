"""Deterministic offline multilingual meeting extractor."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from threadwell.schema import Transcript, Utterance, format_timestamp

LOW_CONFIDENCE_THRESHOLD = 0.80

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

_DECISION_CUES = re.compile(
    r"(?:"
    r"\bdecision:\s|"
    r"\b(?:we(?:'ve| have)?\s+decided|we\s+decided|decided\s+to)\b|"
    r"\b(?:we(?:'re| are)\s+going\s+with|we\s+will\s+go\s+with|let(?:'s| us)\s+lock)\b|"
    r"\b(?:we\s+agree(?:d)?|agreed(?:,|\s+that|\s+to))\b|"
    r"\b(?:we(?:'ll| will)\s+(?:cap|ship|split|expand|maintain|keep))\b|"
    r"\b(?:locked\s+in|settled\s+on)\b|"
    r"\b(?:acordamos|decidimos|vamos\s+con|queda\s+aprobado)\b|"
    r"\b(?:on\s+valide|on\s+part\s+sur|c(?:'est| est)\s+d[eé]cid[eé])\b|"
    r"\b(?:wir\s+entscheiden|wir\s+legen\s+fest|beschlossen)\b"
    r")",
    re.IGNORECASE,
)

_ACTION_CUES = re.compile(
    r"\b("
    r"action item|i(?:'ll| will) (?:send|share|draft|update|prepare|run|file|check|publish|"
    r"coordinate|verify|audit|patch|deliver|review|schedule|open|write|finalize|tag)|"
    r"will (?:send|share|draft|update|prepare|run|file|check|publish|coordinate|verify|"
    r"audit|patch|deliver|review|schedule|open|write|finalize|tag)|"
    r"needs? to (?:send|share|draft|update|prepare|run|file|check|publish|verify|finalize)|"
    r"take ownership|own the|follow up on|me encargo de|voy a enviar|voy a preparar|"
    r"je vais (?:envoyer|pr[eé]parer|v[eé]rifier|publier)|"
    r"ich [uü]bernehme|ich werde .* (?:senden|pr[uü]fen|vorbereiten)"
    r")\b",
    re.IGNORECASE,
)

_RISK_CUES = re.compile(
    r"\b("
    r"risk|blocker|blocked|bottleneck|concern|worried|disagree|pushback|trade-?off|"
    r"slip|delay|single point of failure|cannot ship|won(?:'t| not) pass|battery drain|"
    r"overrun|exposure|liability|"
    r"riesgo|bloqueo|preocupaci[oó]n|retraso|"
    r"risque|bloquant|inqui[eé]tude|d[eé]rapage|"
    r"risiko|einwand|bedenken|engpass|verz[oö]gerung"
    r")\b",
    re.IGNORECASE,
)

_TRIVIAL_QUESTION_RE = re.compile(
    r"^(?:"
    r"can everyone hear me|can you hear me|sound good|are we ready|"
    r"shall we start|how are you|ready to begin|did that come through"
    r")\??$",
    re.IGNORECASE,
)

_DUE_RE = re.compile(
    r"\b("
    r"(?:by|before|on)\s+(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|"
    r"tomorrow|end of (?:day|week|month)|EOD|EOW|Q[1-4]|"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\s+\d{1,2})|"
    r"tomorrow|"
    r"within\s+\d+\s+(?:hours?|days?|weeks?)|"
    r"next\s+(?:Monday|Tuesday|Wednesday|Thursday|Friday|week)|"
    r"para el\s+\w+|antes del\s+\w+|avant\s+\w+|"
    r"bis\s+(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|\w+)"
    r")\b",
    re.IGNORECASE,
)

_DEPENDENCY_RE = re.compile(
    r"\b((?:once|after|blocked on|waiting on|depends on|pending|despu[eé]s de|"
    r"apr[eè]s|nachdem)\s+[^.;!?]{4,70})",
    re.IGNORECASE,
)

_FIGURE_RE = re.compile(
    r"(?:"
    r"(?:\$|€|£|USD|EUR)\s?\d+(?:[.,]\d+)?(?:\s?[kKmMbB])?|"
    r"\d+(?:[.,]\d+)?\s?%|"
    r"\b\d+(?:[.,]\d+)?\s?(?:ms|s|sec|seconds|min|minutes|hours|hrs|days|weeks|"
    r"units|devices|nodes|sites|GB|MB|kB|Wh|mAh|Hz)\b"
    r")",
    re.IGNORECASE,
)


@dataclass
class DecisionItem:
    """Extracted decision with source utterance evidence."""

    summary: str
    speaker_name: str
    speaker_id: str
    utterance_id: str
    timestamp: str
    language: str
    quote: str


@dataclass
class ActionItem:
    """Extracted commitment/action item with optional owner, due date, and dependency."""

    owner: str
    task: str
    due: str
    dependency: str
    speaker_id: str
    utterance_id: str
    timestamp: str
    language: str


@dataclass
class RiskItem:
    """Extracted risk, blocker, or explicit stakeholder dissent."""

    kind: str
    summary: str
    speaker_name: str
    speaker_id: str
    utterance_id: str
    timestamp: str
    language: str


@dataclass
class QuestionItem:
    """Extracted substantive open question."""

    question: str
    raised_by: str
    speaker_id: str
    utterance_id: str
    timestamp: str
    language: str


@dataclass
class FigureItem:
    """Extracted numeric constraint, metric, or budget figure."""

    figure: str
    context: str
    utterance_id: str
    timestamp: str
    speaker_name: str


@dataclass
class QuoteItem:
    """High-signal verbatim quote anchored to an utterance."""

    speaker_name: str
    speaker_id: str
    utterance_id: str
    timestamp: str
    language: str
    text: str


@dataclass
class ReviewFlag:
    """Speaker attribution or ASR confidence item needing human review."""

    category: str
    detail: str
    utterance_id: str | None = None
    timestamp: str | None = None


@dataclass
class MeetingAnalysis:
    """Structured deterministic analysis of a validated transcript."""

    decisions: list[DecisionItem] = field(default_factory=list)
    action_items: list[ActionItem] = field(default_factory=list)
    risks: list[RiskItem] = field(default_factory=list)
    open_questions: list[QuestionItem] = field(default_factory=list)
    key_figures: list[FigureItem] = field(default_factory=list)
    key_quotes: list[QuoteItem] = field(default_factory=list)
    review_flags: list[ReviewFlag] = field(default_factory=list)
    utterance_tags: dict[str, list[str]] = field(default_factory=dict)


def _split_sentences(text: str) -> list[str]:
    parts = [part.strip() for part in _SENTENCE_SPLIT_RE.split(text.strip()) if part.strip()]
    return parts or [text.strip()]


def _clip(text: str, limit: int = 180) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[: limit - 3].rsplit(" ", 1)[0]
    return (cut if cut else cleaned[: limit - 3]) + "..."


def _infer_owner(sentence: str, current_speaker: str, transcript: Transcript) -> str:
    lowered = sentence.lower()
    first_person = (
        "i'll ",
        "i will ",
        "me encargo",
        "voy a ",
        "je vais ",
        "ich übernehme",
        "ich werde ",
    )
    if any(cue in lowered for cue in first_person):
        return current_speaker

    for spk in transcript.speakers:
        if spk.attribution_status == "unnamed":
            continue
        first_name = spk.display_name.split()[0]
        if re.search(rf"\b{re.escape(spk.display_name)}\b", sentence, re.IGNORECASE) or re.search(
            rf"\b{re.escape(first_name)}\b", sentence, re.IGNORECASE
        ):
            return spk.display_name

    return "Unspecified"


def _infer_due(sentence: str) -> str:
    match = _DUE_RE.search(sentence)
    if match:
        return match.group(0).strip()
    return "Unspecified"


def _infer_dependency(sentence: str) -> str:
    match = _DEPENDENCY_RE.search(sentence)
    if match:
        return _clip(match.group(1).strip().rstrip(".,;"), 90)
    return "None stated"


def _add_tag(tags: dict[str, list[str]], utt_id: str, tag: str) -> None:
    bucket = tags.setdefault(utt_id, [])
    if tag not in bucket:
        bucket.append(tag)


def _score_quote(utt: Utterance, tags: list[str]) -> float:
    words = len(utt.text.split())
    if words < 8 or words > 55:
        length_bonus = 0.2
    else:
        length_bonus = 1.5
    tag_bonus = len(tags) * 2.0
    figure_bonus = 1.0 if _FIGURE_RE.search(utt.text) else 0.0
    return (utt.confidence * 2.0) + length_bonus + tag_bonus + figure_bonus


def analyze_transcript(transcript: Transcript) -> MeetingAnalysis:
    """Analyze a validated transcript using deterministic multilingual heuristics."""
    analysis = MeetingAnalysis()
    seen_decisions: set[str] = set()
    seen_actions: set[str] = set()
    seen_risks: set[str] = set()
    seen_questions: set[str] = set()
    seen_figures: set[tuple[str, str]] = set()

    for spk in transcript.speakers:
        if spk.attribution_status != "confirmed":
            analysis.review_flags.append(
                ReviewFlag(
                    category="speaker_attribution",
                    detail=(
                        f"{spk.display_name} ({spk.speaker_id}) has status "
                        f"'{spk.attribution_status}' and needs human review."
                    ),
                )
            )

    for utt in transcript.utterances:
        ts = format_timestamp(utt.start)
        if utt.confidence < LOW_CONFIDENCE_THRESHOLD:
            analysis.review_flags.append(
                ReviewFlag(
                    category="low_confidence",
                    detail=(
                        f"Low ASR confidence ({utt.confidence:.2f}) from {utt.display_name} "
                        f"at {ts} ({utt.id})."
                    ),
                    utterance_id=utt.id,
                    timestamp=ts,
                )
            )

        sentences = _split_sentences(utt.text)
        for sent in sentences:
            norm = sent.lower()

            if _DECISION_CUES.search(sent) and "?" not in sent:
                if norm not in seen_decisions:
                    seen_decisions.add(norm)
                    analysis.decisions.append(
                        DecisionItem(
                            summary=_clip(sent, 165),
                            speaker_name=utt.display_name,
                            speaker_id=utt.speaker_id,
                            utterance_id=utt.id,
                            timestamp=ts,
                            language=utt.language,
                            quote=_clip(sent, 140),
                        )
                    )
                    _add_tag(analysis.utterance_tags, utt.id, "DECISION")

            if _ACTION_CUES.search(sent) and "?" not in sent:
                if norm not in seen_actions:
                    seen_actions.add(norm)
                    owner = _infer_owner(sent, utt.display_name, transcript)
                    due = _infer_due(sent)
                    dep = _infer_dependency(sent)
                    analysis.action_items.append(
                        ActionItem(
                            owner=owner,
                            task=_clip(sent, 155),
                            due=due,
                            dependency=dep,
                            speaker_id=utt.speaker_id,
                            utterance_id=utt.id,
                            timestamp=ts,
                            language=utt.language,
                        )
                    )
                    _add_tag(analysis.utterance_tags, utt.id, "ACTION")

            if _RISK_CUES.search(sent):
                if norm not in seen_risks:
                    seen_risks.add(norm)
                    kind = (
                        "Dissent"
                        if re.search(
                            r"\b(disagree|pushback|einwand|trade-?off)\b", sent, re.IGNORECASE
                        )
                        else ("Blocker" if "block" in norm or "bloquant" in norm else "Risk")
                    )
                    analysis.risks.append(
                        RiskItem(
                            kind=kind,
                            summary=_clip(sent, 165),
                            speaker_name=utt.display_name,
                            speaker_id=utt.speaker_id,
                            utterance_id=utt.id,
                            timestamp=ts,
                            language=utt.language,
                        )
                    )
                    _add_tag(analysis.utterance_tags, utt.id, "RISK")

            if (sent.endswith("?") or "open question" in norm) and not _TRIVIAL_QUESTION_RE.match(
                sent
            ):
                if norm not in seen_questions:
                    seen_questions.add(norm)
                    analysis.open_questions.append(
                        QuestionItem(
                            question=_clip(sent, 165),
                            raised_by=utt.display_name,
                            speaker_id=utt.speaker_id,
                            utterance_id=utt.id,
                            timestamp=ts,
                            language=utt.language,
                        )
                    )
                    _add_tag(analysis.utterance_tags, utt.id, "QUESTION")

            for fig_match in _FIGURE_RE.finditer(sent):
                fig = " ".join(fig_match.group(0).split())
                key = (fig.lower(), utt.id)
                if key not in seen_figures:
                    seen_figures.add(key)
                    analysis.key_figures.append(
                        FigureItem(
                            figure=fig,
                            context=_clip(sent, 120),
                            utterance_id=utt.id,
                            timestamp=ts,
                            speaker_name=utt.display_name,
                        )
                    )

    # Select up to 6 speaker-balanced high-signal verbatim quotes.
    candidates: list[tuple[float, Utterance]] = []
    for utt in transcript.utterances:
        tags = analysis.utterance_tags.get(utt.id, [])
        if utt.confidence >= LOW_CONFIDENCE_THRESHOLD and (tags or len(utt.text.split()) >= 12):
            candidates.append((_score_quote(utt, tags), utt))

    candidates.sort(key=lambda pair: (-pair[0], pair[1].start))
    selected: list[Utterance] = []
    used_ids: set[str] = set()

    # Pass 1: best quote per speaker for balanced representation.
    for spk in transcript.speakers:
        for _, utt in candidates:
            if utt.speaker_id == spk.speaker_id and utt.id not in used_ids:
                selected.append(utt)
                used_ids.add(utt.id)
                break

    # Pass 2: fill up to 6 total quotes chronologically.
    for _, utt in candidates:
        if len(selected) >= 6:
            break
        if utt.id not in used_ids:
            selected.append(utt)
            used_ids.add(utt.id)

    selected.sort(key=lambda u: u.start)
    for utt in selected:
        analysis.key_quotes.append(
            QuoteItem(
                speaker_name=utt.display_name,
                speaker_id=utt.speaker_id,
                utterance_id=utt.id,
                timestamp=format_timestamp(utt.start),
                language=utt.language,
                text=_clip(utt.text, 220),
            )
        )

    return analysis
