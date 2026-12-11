"""Token-tiered Markdown brief generator for Threadwell."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from threadwell.extractor import MeetingAnalysis, analyze_transcript
from threadwell.ollama import synthesize_brief_with_ollama
from threadwell.schema import Transcript, format_date_prefix, format_timestamp, raw_transcript_text
from threadwell.tokens import active_estimator_name, compression_stats, estimate_tokens

TIER_ORDER = ("full", "working", "task", "pocket")

TIER_BUDGETS: dict[str, int | None] = {
    "full": None,
    "working": 3000,
    "task": 1000,
    "pocket": 300,
}


@dataclass
class BriefArtifact:
    """Rendered Markdown brief along with exact measured token metadata."""

    tier: str
    content: str
    token_count: int
    raw_token_count: int
    compression_ratio: float
    reduction_pct: float
    budget: int | None
    estimator: str
    engine: str
    trimmed_items: int = 0


def _esc_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _clip(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[: max(1, limit - 3)].rsplit(" ", 1)[0]
    return (cut if cut else cleaned[: max(1, limit - 3)]) + "..."


def _consent_summary(transcript: Transcript) -> str:
    c = transcript.consent
    return (
        f"notified={'yes' if c.participants_notified else 'no'}, "
        f"recording={'yes' if c.recording_consent_recorded else 'no'}, "
        f"speaker-matching={'yes' if c.speaker_matching_consent else 'no'}, "
        f"working-style-memory={'yes' if c.stakeholder_memory_consent else 'no'}"
    )


def _header_block(
    transcript: Transcript,
    tier: str,
    token_count: int,
    raw_tokens: int,
    estimator: str,
    engine: str,
    budget: int | None,
) -> list[str]:
    ratio, reduction = compression_stats(token_count, raw_tokens)
    delta_str = (
        f"{reduction:.1f}% reduction"
        if reduction >= 0
        else f"+{abs(reduction):.1f}% expansion vs raw"
    )
    budget_str = f"~{budget:,} tokens max" if budget is not None else "unbounded (full evidence)"
    tier_titles = {
        "full": "Full Evidence Transcript",
        "working": "Working Brief",
        "task": "Task Execution Pack",
        "pocket": "Pocket Brief",
    }
    langs = ", ".join(transcript.languages) if transcript.languages else "unspecified"
    lines = [
        f"# {transcript.title} — {tier_titles[tier]}",
        "",
        f"> **Meeting ID:** `{transcript.meeting_id}` | **Recorded:** {transcript.recorded_at} "
        f"({transcript.timezone}) | **Duration:** {format_timestamp(transcript.duration_seconds)}",
        f"> **Tier:** `{tier}` ({budget_str}) | **Token Estimate:** {token_count:,} tokens "
        f"(`{estimator}`) | **Raw Baseline:** {raw_tokens:,} tokens | "
        f"**Compression:** {ratio:.2f}x ({delta_str})",
        f"> **Languages:** {langs} | **Engine:** `{engine}` | "
        f"**Consent:** {_consent_summary(transcript)}",
        "",
    ]
    return lines


def _pocket_header(
    transcript: Transcript,
    token_count: int,
    raw_tokens: int,
    estimator: str,
    engine: str,
) -> list[str]:
    ratio, reduction = compression_stats(token_count, raw_tokens)
    delta_str = f"-{reduction:.1f}%" if reduction >= 0 else f"+{abs(reduction):.1f}%"
    return [
        f"# {transcript.title} — Pocket Brief",
        "",
        f"> `{transcript.meeting_id}` | {format_date_prefix(transcript.recorded_at)} | "
        f"{format_timestamp(transcript.duration_seconds)} | **{token_count:,} tokens** "
        f"(`{estimator}`, {ratio:.2f}x / {delta_str} vs {raw_tokens:,} raw) | "
        f"Engine: `{engine}`",
        "",
    ]


def _render_full_body(transcript: Transcript, analysis: MeetingAnalysis) -> list[str]:
    lines: list[str] = ["## Provenance & Speakers", ""]
    if transcript.source:
        src_parts = [f"{k}={v}" for k, v in sorted(transcript.source.items())]
        lines.append(f"- **Capture / Pipeline Provenance:** {', '.join(src_parts)}")
    if transcript.consent.disclosure_method:
        lines.append(f"- **Consent Disclosure:** {transcript.consent.disclosure_method}")
    lines.append("")
    lines.append("| Speaker | ID | Role | Languages | Attribution | Turns |")
    lines.append("| --- | --- | --- | --- | --- | --- |")

    turn_counts: dict[str, int] = {}
    for utt in transcript.utterances:
        turn_counts[utt.speaker_id] = turn_counts.get(utt.speaker_id, 0) + 1

    for spk in transcript.speakers:
        langs = ", ".join(spk.preferred_languages) or "—"
        role = spk.role or "—"
        lines.append(
            f"| {_esc_cell(spk.display_name)} | `{spk.speaker_id}` | {_esc_cell(role)} | "
            f"{langs} | `{spk.attribution_status}` | {turn_counts.get(spk.speaker_id, 0)} |"
        )
    lines.append("")

    if analysis.decisions or analysis.action_items or analysis.risks or analysis.open_questions:
        lines.extend(["## Evidence Anchor Index", ""])
        for dec in analysis.decisions:
            lines.append(
                f"- **[DECISION | {dec.utterance_id} @ {dec.timestamp}]** "
                f"{dec.speaker_name}: {dec.summary}"
            )
        for act in analysis.action_items:
            lines.append(
                f"- **[ACTION | {act.utterance_id} @ {act.timestamp}]** "
                f"{act.owner}: {act.task} (Due: {act.due})"
            )
        for risk in analysis.risks:
            lines.append(
                f"- **[RISK:{risk.kind} | {risk.utterance_id} @ {risk.timestamp}]** "
                f"{risk.speaker_name}: {risk.summary}"
            )
        for q in analysis.open_questions:
            lines.append(
                f"- **[QUESTION | {q.utterance_id} @ {q.timestamp}]** {q.raised_by}: {q.question}"
            )
        lines.append("")

    if analysis.review_flags:
        lines.extend(["## Review Flags", ""])
        for flag in analysis.review_flags:
            lines.append(f"- `{flag.category}`: {flag.detail}")
        lines.append("")

    lines.extend(["## Full Timestamped Transcript", ""])
    for utt in transcript.utterances:
        start_ts = format_timestamp(utt.start)
        end_ts = format_timestamp(utt.end)
        tags = analysis.utterance_tags.get(utt.id, [])
        tag_suffix = f" `[{', '.join(tags)}]`" if tags else ""
        low_conf = " `LOW_CONF`" if utt.confidence < 0.80 else ""
        lines.append(
            f"- **[{start_ts}–{end_ts}] `{utt.id}` {utt.display_name}** "
            f"(`{utt.speaker_id}`, `{utt.language}`, conf={utt.confidence:.2f})"
            f"{tag_suffix}{low_conf}: {utt.text}"
        )
    lines.append("")
    return lines


def _speaker_focus_lines(transcript: Transcript, analysis: MeetingAnalysis) -> list[str]:
    lines: list[str] = []
    for spk in transcript.speakers:
        sp_turns = [u for u in transcript.utterances if u.speaker_id == spk.speaker_id]
        sp_actions = [a for a in analysis.action_items if a.speaker_id == spk.speaker_id]
        sp_risks = [r for r in analysis.risks if r.speaker_id == spk.speaker_id]
        langs = ", ".join(spk.preferred_languages) or "—"
        role = f" ({spk.role})" if spk.role else ""
        lines.append(
            f"- **{spk.display_name}{role}** [`{spk.attribution_status}`, langs: {langs}, "
            f"{len(sp_turns)} turns]: {len(sp_actions)} commitment(s), "
            f"{len(sp_risks)} risk/dissent signal(s)."
        )
    return lines


def _render_working_body(
    transcript: Transcript,
    analysis: MeetingAnalysis,
    limits: dict[str, int],
    ollama_synthesis: dict[str, Any] | None = None,
) -> tuple[list[str], int]:
    omitted = 0
    lines: list[str] = ["## Executive Context", ""]
    exec_summary = (
        ollama_synthesis.get("executive_summary")
        if ollama_synthesis and isinstance(ollama_synthesis.get("executive_summary"), str)
        else None
    )
    if exec_summary:
        lines.append(exec_summary.strip())
    else:
        speaker_names = ", ".join(s.display_name for s in transcript.speakers)
        lines.append(
            f"Participants ({speaker_names}) covered {len(transcript.utterances)} turns "
            f"across {format_timestamp(transcript.duration_seconds)}: "
            f"{len(analysis.decisions)} decision(s), {len(analysis.action_items)} action item(s), "
            f"{len(analysis.risks)} risk/dissent item(s), and "
            f"{len(analysis.open_questions)} open question(s)."
        )
    lines.append("")

    # Decisions
    lines.extend(["## Decisions", ""])
    dec_limit = limits["decisions"]
    kept_decisions = analysis.decisions[:dec_limit]
    omitted += max(0, len(analysis.decisions) - len(kept_decisions))
    if kept_decisions:
        for dec in kept_decisions:
            lines.append(
                f"- **[{dec.utterance_id} @ {dec.timestamp}]** {dec.summary} "
                f"*(confirmed by {dec.speaker_name}, `{dec.language}`)*"
            )
    else:
        lines.append("- No explicit decisions detected in transcript.")
    lines.append("")

    # Action items
    lines.extend(["## Owners & Action Items", ""])
    act_limit = limits["actions"]
    kept_actions = analysis.action_items[:act_limit]
    omitted += max(0, len(analysis.action_items) - len(kept_actions))
    if kept_actions:
        lines.append("| Owner | Action | Due | Dependency | Evidence |")
        lines.append("| --- | --- | --- | --- | --- |")
        for act in kept_actions:
            lines.append(
                f"| {_esc_cell(act.owner)} | {_esc_cell(_clip(act.task, 130))} | "
                f"{_esc_cell(act.due)} | {_esc_cell(_clip(act.dependency, 65))} | "
                f"`{act.utterance_id}` @ {act.timestamp} |"
            )
    else:
        lines.append("- No explicit action items detected.")
    lines.append("")

    # Risks & Dissent
    lines.extend(["## Risks, Tradeoffs & Dissent", ""])
    risk_limit = limits["risks"]
    kept_risks = analysis.risks[:risk_limit]
    omitted += max(0, len(analysis.risks) - len(kept_risks))
    if kept_risks:
        for risk in kept_risks:
            lines.append(
                f"- **[{risk.kind} | {risk.utterance_id} @ {risk.timestamp}]** "
                f"{risk.speaker_name}: {risk.summary}"
            )
    else:
        lines.append("- No explicit risks or dissent flagged.")
    lines.append("")

    # Open Questions & Review Flags
    q_limit = limits["questions"]
    kept_questions = analysis.open_questions[:q_limit]
    omitted += max(0, len(analysis.open_questions) - len(kept_questions))
    if kept_questions or analysis.review_flags:
        lines.extend(["## Open Questions & Review Flags", ""])
        for q in kept_questions:
            lines.append(
                f"- **[Question | {q.utterance_id} @ {q.timestamp}]** {q.raised_by}: {q.question}"
            )
        for flag in analysis.review_flags[: limits["flags"]]:
            lines.append(f"- **[Review: `{flag.category}`]** {flag.detail}")
        omitted += max(0, len(analysis.review_flags) - limits["flags"])
        lines.append("")

    # Key Figures
    fig_limit = limits["figures"]
    kept_figures = analysis.key_figures[:fig_limit]
    omitted += max(0, len(analysis.key_figures) - len(kept_figures))
    if kept_figures:
        lines.extend(["## Key Figures & Constraints", ""])
        for fig in kept_figures:
            lines.append(
                f"- **`{fig.figure}`** ({fig.utterance_id} @ {fig.timestamp}, "
                f"{fig.speaker_name}): {fig.context}"
            )
        lines.append("")

    # Key Quotes
    quote_limit = limits["quotes"]
    kept_quotes = analysis.key_quotes[:quote_limit]
    omitted += max(0, len(analysis.key_quotes) - len(kept_quotes))
    if kept_quotes:
        lines.extend(["## Verbatim Key Quotes", ""])
        for qt in kept_quotes:
            lines.append(
                f"- **[{qt.utterance_id} @ {qt.timestamp}] {qt.speaker_name} (`{qt.language}`):** "
                f'"{qt.text}"'
            )
        lines.append("")

    # Speaker snapshot
    if limits["include_speakers"]:
        lines.extend(["## Stakeholder Snapshot", ""])
        lines.extend(_speaker_focus_lines(transcript, analysis))
        lines.append("")

    lines.append(
        "_Evidence link: see [full.md](full.md) for the complete speaker-attributed transcript._"
    )
    if omitted > 0:
        lines.append(
            f"_Budget trim: omitted {omitted} lower-priority items "
            "to fit the 3,000-token working cap._"
        )
    lines.append("")
    return lines, omitted


def _render_task_body(
    transcript: Transcript,
    analysis: MeetingAnalysis,
    limits: dict[str, int],
    ollama_synthesis: dict[str, Any] | None = None,
) -> tuple[list[str], int]:
    omitted = 0
    lines: list[str] = ["## Execution Summary", ""]
    exec_summary = (
        ollama_synthesis.get("executive_summary")
        if ollama_synthesis and isinstance(ollama_synthesis.get("executive_summary"), str)
        else None
    )
    if exec_summary:
        lines.append(_clip(exec_summary, 280))
    else:
        lines.append(
            f"{len(analysis.action_items)} action item(s), {len(analysis.decisions)} decision(s), "
            f"and {len(analysis.risks)} risk/blocker signal(s) extracted for execution."
        )
    lines.append("")

    # Action items table
    lines.extend(["## Action Items & Owners", ""])
    kept_actions = analysis.action_items[: limits["actions"]]
    omitted += max(0, len(analysis.action_items) - len(kept_actions))
    if kept_actions:
        lines.append("| Owner | Task | Due | Evidence |")
        lines.append("| --- | --- | --- | --- |")
        for act in kept_actions:
            lines.append(
                f"| {_esc_cell(act.owner)} | {_esc_cell(_clip(act.task, 110))} | "
                f"{_esc_cell(act.due)} | `{act.utterance_id}` @ {act.timestamp} |"
            )
    else:
        lines.append("- No explicit action items detected.")
    lines.append("")

    # Dependencies
    deps = [a for a in kept_actions if a.dependency != "None stated"]
    kept_deps = deps[: limits["deps"]]
    omitted += max(0, len(deps) - len(kept_deps))
    if kept_deps:
        lines.extend(["## Dependencies & Sequencing", ""])
        for act in kept_deps:
            lines.append(
                f"- **{act.owner}** (`{act.utterance_id}` @ {act.timestamp}): {act.dependency}"
            )
        lines.append("")

    # Blockers & Risks
    kept_risks = analysis.risks[: limits["risks"]]
    omitted += max(0, len(analysis.risks) - len(kept_risks))
    if kept_risks:
        lines.extend(["## Blockers & Risks", ""])
        for risk in kept_risks:
            lines.append(
                f"- **[{risk.kind} | {risk.utterance_id} @ {risk.timestamp}]** "
                f"{_clip(risk.summary, 130)}"
            )
        lines.append("")

    # Governing Decisions
    kept_decisions = analysis.decisions[: limits["decisions"]]
    omitted += max(0, len(analysis.decisions) - len(kept_decisions))
    if kept_decisions:
        lines.extend(["## Governing Decisions", ""])
        for dec in kept_decisions:
            lines.append(f"- **[{dec.utterance_id} @ {dec.timestamp}]** {_clip(dec.summary, 130)}")
        lines.append("")

    # Immediate Open Questions
    kept_questions = analysis.open_questions[: limits["questions"]]
    omitted += max(0, len(analysis.open_questions) - len(kept_questions))
    if kept_questions:
        lines.extend(["## Open Questions", ""])
        for q in kept_questions:
            lines.append(
                f"- **[{q.utterance_id} @ {q.timestamp}]** {q.raised_by}: {_clip(q.question, 120)}"
            )
        lines.append("")

    lines.append(
        "_See [working.md](working.md) for stakeholder quotes "
        "and [full.md](full.md) for raw evidence._"
    )
    if omitted > 0:
        lines.append(
            f"_Budget trim: omitted {omitted} lower-priority items "
            "to fit the 1,000-token task cap._"
        )
    lines.append("")
    return lines, omitted


def _render_pocket_body(
    transcript: Transcript,
    analysis: MeetingAnalysis,
    limits: dict[str, int],
    ollama_synthesis: dict[str, Any] | None = None,
) -> tuple[list[str], int]:
    omitted = 0
    lines: list[str] = []

    exec_summary = (
        ollama_synthesis.get("executive_summary")
        if ollama_synthesis and isinstance(ollama_synthesis.get("executive_summary"), str)
        else None
    )
    if exec_summary:
        bottom_line = _clip(exec_summary, limits["summary_chars"])
    elif analysis.decisions:
        bottom_line = _clip(analysis.decisions[0].summary, limits["summary_chars"])
    else:
        bottom_line = (
            f"{len(transcript.speakers)} speakers reviewed {transcript.title} "
            f"({len(analysis.action_items)} actions)."
        )

    lines.append(f"**Bottom Line:** {bottom_line}")
    lines.append("")

    kept_decisions = analysis.decisions[: limits["decisions"]]
    omitted += max(0, len(analysis.decisions) - len(kept_decisions))
    if kept_decisions:
        lines.append("**Decisions:**")
        for dec in kept_decisions:
            dec_text = _clip(dec.summary, limits["item_chars"])
            lines.append(f"- `{dec.utterance_id}` ({dec.timestamp}): {dec_text}")
        lines.append("")

    kept_actions = analysis.action_items[: limits["actions"]]
    omitted += max(0, len(analysis.action_items) - len(kept_actions))
    if kept_actions:
        lines.append("**Next Actions:**")
        for act in kept_actions:
            due_part = f" [{act.due}]" if act.due != "Unspecified" else ""
            lines.append(
                f"- {act.owner}: {_clip(act.task, limits['item_chars'])}{due_part} "
                f"(`{act.utterance_id}`)"
            )
        lines.append("")

    kept_risks = analysis.risks[: limits["risks"]]
    kept_questions = analysis.open_questions[: limits["questions"]]
    omitted += max(0, len(analysis.risks) - len(kept_risks))
    omitted += max(0, len(analysis.open_questions) - len(kept_questions))
    if kept_risks or kept_questions:
        lines.append("**Watchouts:**")
        for risk in kept_risks:
            lines.append(
                f"- {risk.kind} (`{risk.utterance_id}`): "
                f"{_clip(risk.summary, limits['item_chars'])}"
            )
        for q in kept_questions:
            lines.append(
                f"- Question (`{q.utterance_id}`): {_clip(q.question, limits['item_chars'])}"
            )
        lines.append("")

    lines.append("_Full evidence: [working.md](working.md) · [full.md](full.md)_")
    return lines, omitted


def _build_working_schedule(analysis: MeetingAnalysis) -> list[dict[str, int]]:
    base = {
        "decisions": len(analysis.decisions),
        "actions": len(analysis.action_items),
        "risks": len(analysis.risks),
        "questions": len(analysis.open_questions),
        "flags": len(analysis.review_flags),
        "figures": min(10, len(analysis.key_figures)),
        "quotes": len(analysis.key_quotes),
        "include_speakers": 1,
    }
    schedule = [base]
    steps = [
        {"figures": 6, "quotes": 4},
        {"figures": 4, "quotes": 3, "include_speakers": 0},
        {"decisions": 8, "actions": 10, "risks": 6, "questions": 6, "figures": 3, "quotes": 2},
        {"decisions": 6, "actions": 8, "risks": 4, "questions": 4, "figures": 2, "quotes": 1},
        {"decisions": 5, "actions": 6, "risks": 3, "questions": 3, "figures": 0, "quotes": 0},
        {
            "decisions": 4,
            "actions": 5,
            "risks": 2,
            "questions": 2,
            "flags": 1,
            "figures": 0,
            "quotes": 0,
        },
        {
            "decisions": 3,
            "actions": 3,
            "risks": 1,
            "questions": 1,
            "flags": 0,
            "figures": 0,
            "quotes": 0,
        },
    ]
    for patch in steps:
        nxt = dict(schedule[-1])
        nxt.update(patch)
        schedule.append(nxt)
    return schedule


def _build_task_schedule(analysis: MeetingAnalysis) -> list[dict[str, int]]:
    base = {
        "actions": len(analysis.action_items),
        "deps": len(analysis.action_items),
        "risks": min(6, len(analysis.risks)),
        "decisions": min(6, len(analysis.decisions)),
        "questions": min(5, len(analysis.open_questions)),
    }
    schedule = [base]
    steps = [
        {"actions": 10, "deps": 6, "risks": 4, "decisions": 4, "questions": 3},
        {"actions": 8, "deps": 4, "risks": 3, "decisions": 3, "questions": 2},
        {"actions": 6, "deps": 3, "risks": 2, "decisions": 2, "questions": 1},
        {"actions": 5, "deps": 2, "risks": 2, "decisions": 2, "questions": 0},
        {"actions": 4, "deps": 1, "risks": 1, "decisions": 1, "questions": 0},
        {"actions": 3, "deps": 0, "risks": 1, "decisions": 1, "questions": 0},
        {"actions": 2, "deps": 0, "risks": 0, "decisions": 1, "questions": 0},
    ]
    for patch in steps:
        nxt = dict(schedule[-1])
        nxt.update(patch)
        schedule.append(nxt)
    return schedule


def _build_pocket_schedule() -> list[dict[str, int]]:
    return [
        {
            "decisions": 3,
            "actions": 3,
            "risks": 1,
            "questions": 1,
            "summary_chars": 150,
            "item_chars": 90,
        },
        {
            "decisions": 2,
            "actions": 3,
            "risks": 1,
            "questions": 1,
            "summary_chars": 130,
            "item_chars": 75,
        },
        {
            "decisions": 2,
            "actions": 2,
            "risks": 1,
            "questions": 0,
            "summary_chars": 115,
            "item_chars": 65,
        },
        {
            "decisions": 2,
            "actions": 2,
            "risks": 0,
            "questions": 0,
            "summary_chars": 100,
            "item_chars": 55,
        },
        {
            "decisions": 1,
            "actions": 1,
            "risks": 0,
            "questions": 0,
            "summary_chars": 90,
            "item_chars": 50,
        },
    ]


def _converge_header(
    transcript: Transcript,
    tier: str,
    body_lines: list[str],
    raw_tokens: int,
    estimator: str,
    engine: str,
    token_backend: str,
    budget: int | None,
) -> tuple[str, int]:
    body_text = "\n".join(body_lines)
    guess = estimate_tokens(body_text, backend=token_backend) + 45
    rendered = ""
    measured = guess
    for _ in range(5):
        header_lines = (
            _pocket_header(transcript, guess, raw_tokens, estimator, engine)
            if tier == "pocket"
            else _header_block(transcript, tier, guess, raw_tokens, estimator, engine, budget)
        )
        rendered = "\n".join(header_lines) + "\n" + body_text
        measured = estimate_tokens(rendered, backend=token_backend)
        if measured == guess:
            break
        guess = measured
    return rendered, measured


def render_brief(
    transcript: Transcript,
    tier: str,
    *,
    analysis: MeetingAnalysis | None = None,
    token_backend: str = "heuristic",
    engine: str = "deterministic-local",
    ollama_synthesis: dict[str, Any] | None = None,
) -> BriefArtifact:
    """Render a single token-tiered Markdown brief with exact measured header counts."""
    if tier not in TIER_BUDGETS:
        raise ValueError(f"Unsupported tier {tier!r}; expected one of {', '.join(TIER_ORDER)}.")

    resolved_analysis = analysis or analyze_transcript(transcript)
    estimator = active_estimator_name(token_backend)
    raw_tokens = estimate_tokens(raw_transcript_text(transcript), backend=token_backend)
    budget = TIER_BUDGETS[tier]

    if tier == "full":
        body_lines = _render_full_body(transcript, resolved_analysis)
        content, tok_count = _converge_header(
            transcript, tier, body_lines, raw_tokens, estimator, engine, token_backend, budget
        )
        ratio, reduction = compression_stats(tok_count, raw_tokens)
        return BriefArtifact(
            tier=tier,
            content=content,
            token_count=tok_count,
            raw_token_count=raw_tokens,
            compression_ratio=ratio,
            reduction_pct=reduction,
            budget=budget,
            estimator=estimator,
            engine=engine,
            trimmed_items=0,
        )

    if tier == "working":
        schedule = _build_working_schedule(resolved_analysis)

        def render_fn(lim: dict[str, int]) -> tuple[list[str], int]:
            return _render_working_body(transcript, resolved_analysis, lim, ollama_synthesis)

    elif tier == "task":
        schedule = _build_task_schedule(resolved_analysis)

        def render_fn(lim: dict[str, int]) -> tuple[list[str], int]:
            return _render_task_body(transcript, resolved_analysis, lim, ollama_synthesis)

    else:
        schedule = _build_pocket_schedule()

        def render_fn(lim: dict[str, int]) -> tuple[list[str], int]:
            return _render_pocket_body(transcript, resolved_analysis, lim, ollama_synthesis)

    assert budget is not None
    best_content = ""
    best_tokens = 0
    best_omitted = 0

    for limits in schedule:
        body_lines, omitted = render_fn(limits)
        content, tok_count = _converge_header(
            transcript, tier, body_lines, raw_tokens, estimator, engine, token_backend, budget
        )
        best_content, best_tokens, best_omitted = content, tok_count, omitted
        if tok_count <= budget:
            break

    # Safety fallback if an extremely long title/summary still pushes over budget.
    if best_tokens > budget:
        body_lines, omitted = render_fn(schedule[-1])
        trimmed_lines: list[str] = []
        for line in body_lines:
            candidate_lines = trimmed_lines + [line]
            cand_text, cand_tok = _converge_header(
                transcript,
                tier,
                candidate_lines
                + ["", f"_Budget trim: truncated to fit {budget}-token budget; see full.md._", ""],
                raw_tokens,
                estimator,
                engine,
                token_backend,
                budget,
            )
            if cand_tok <= budget:
                trimmed_lines.append(line)
                best_content, best_tokens = cand_text, cand_tok
            else:
                best_omitted = max(omitted, 1)
                break
        if best_tokens > budget:
            header_only, best_tokens = _converge_header(
                transcript,
                tier,
                [f"**Summary:** {_clip(transcript.title, 80)} — see [full.md](full.md).", ""],
                raw_tokens,
                estimator,
                engine,
                token_backend,
                budget,
            )
            best_content = header_only

    ratio, reduction = compression_stats(best_tokens, raw_tokens)
    return BriefArtifact(
        tier=tier,
        content=best_content,
        token_count=best_tokens,
        raw_token_count=raw_tokens,
        compression_ratio=ratio,
        reduction_pct=reduction,
        budget=budget,
        estimator=estimator,
        engine=engine,
        trimmed_items=best_omitted,
    )


def generate_briefs(
    transcript: Transcript,
    tier: str,
    out_dir: Path,
    *,
    token_backend: str = "heuristic",
    engine: str = "deterministic-local",
    ollama_synthesis_by_tier: dict[str, dict[str, Any]] | None = None,
    ollama_model: str | None = None,
    ollama_url: str | None = None,
    ollama_timeout: float = 30.0,
    warnings_out: list[str] | None = None,
) -> list[BriefArtifact]:
    """Render requested tier(s) and write <tier>.md files into out_dir."""
    tiers = list(TIER_ORDER) if tier == "all" else [tier]
    analysis = analyze_transcript(transcript)
    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[BriefArtifact] = []

    resolved_engine = engine
    synthesis_map: dict[str, dict[str, Any]] = dict(ollama_synthesis_by_tier or {})

    if ollama_model and not synthesis_map:
        compressed_tiers = [t for t in tiers if t != "full"]
        if compressed_tiers:
            anchor_tier = compressed_tiers[0]
            o_res = synthesize_brief_with_ollama(
                transcript,
                analysis,
                anchor_tier,
                ollama_model,
                base_url=ollama_url,
                timeout=ollama_timeout,
            )
            if o_res.ok and o_res.data is not None:
                resolved_engine = f"ollama:{ollama_model}"
                for c_tier in compressed_tiers:
                    synthesis_map[c_tier] = o_res.data
            else:
                resolved_engine = f"deterministic-local (fallback from ollama:{ollama_model})"
                if warnings_out is not None:
                    warnings_out.append(
                        f"Ollama unavailable/invalid ({o_res.error or 'unknown error'}); "
                        "fell back to deterministic offline engine."
                    )

    for current_tier in tiers:
        synthesis = synthesis_map.get(current_tier)
        tier_engine = (
            "deterministic-local"
            if current_tier == "full" and resolved_engine.startswith("ollama:")
            else resolved_engine
        )
        artifact = render_brief(
            transcript,
            current_tier,
            analysis=analysis,
            token_backend=token_backend,
            engine=tier_engine,
            ollama_synthesis=synthesis,
        )
        target_path = out_dir / f"{current_tier}.md"
        target_path.write_text(artifact.content, encoding="utf-8")
        artifacts.append(artifact)

    return artifacts
