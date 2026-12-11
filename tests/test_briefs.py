"""Tests for token estimation and tiered Markdown brief generation."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from tests.conftest import SAMPLE_DIR, SAMPLE_TRANSCRIPT_PATH
from threadwell.briefs import TIER_BUDGETS, generate_briefs, render_brief
from threadwell.schema import load_transcript_file, validate_transcript_data
from threadwell.tokens import estimate_tokens


def _extract_header_tokens(markdown: str) -> int:
    match = re.search(r"(?:\*\*Token Estimate:\*\*|\*\*)\s*([\d,]+)\s+tokens", markdown)
    assert match is not None, "Expected token count in brief header"
    return int(match.group(1).replace(",", ""))


def test_sample_brief_tiers_respect_budgets_and_compression_order(tmp_path: Path) -> None:
    res = load_transcript_file(SAMPLE_TRANSCRIPT_PATH)
    assert res.valid and res.transcript is not None

    artifacts = generate_briefs(res.transcript, "all", tmp_path)
    by_tier = {art.tier: art for art in artifacts}

    assert set(by_tier.keys()) == {"full", "working", "task", "pocket"}
    assert by_tier["working"].token_count <= 3000
    assert by_tier["task"].token_count <= 1000
    assert by_tier["pocket"].token_count <= 300

    assert (
        by_tier["full"].token_count
        > by_tier["working"].token_count
        > by_tier["task"].token_count
        > by_tier["pocket"].token_count
    )

    for tier, art in by_tier.items():
        header_count = _extract_header_tokens(art.content)
        assert header_count == art.token_count
        assert art.token_count == estimate_tokens(art.content)
        budget = TIER_BUDGETS[tier]
        if budget is not None:
            assert art.token_count <= budget


def test_committed_sample_outputs_match_deterministic_cli_generation(tmp_path: Path) -> None:
    res = load_transcript_file(SAMPLE_TRANSCRIPT_PATH)
    assert res.valid and res.transcript is not None

    generate_briefs(res.transcript, "all", tmp_path)
    outputs_dir = SAMPLE_DIR / "outputs"
    for tier in ("full", "working", "task", "pocket"):
        committed = (outputs_dir / f"{tier}.md").read_text(encoding="utf-8")
        regenerated = (tmp_path / f"{tier}.md").read_text(encoding="utf-8")
        assert regenerated == committed


def test_large_transcript_enforces_hard_token_caps(minimal_payload: dict[str, Any]) -> None:
    # Build a 160-turn transcript (~12k+ raw tokens) to stress-test budget trimming.
    long_utterances = []
    for idx in range(160):
        speaker_idx = (idx % 2) + 1
        speaker_name = "Alex Rivera" if speaker_idx == 1 else "Mina Sato"
        start = float(idx * 15)
        long_utterances.append(
            {
                "id": f"u{idx + 1:03d}",
                "speaker_id": f"SPEAKER_{speaker_idx}",
                "display_name": speaker_name,
                "language": "en",
                "start": start,
                "end": start + 14.0,
                "confidence": 0.95,
                "text": (
                    f"Decision: checkpoint {idx + 1} locks batch {idx + 10} for depot rollout. "
                    f"I will verify telemetry packet {idx + 1} by Friday once hardware clears. "
                    "Risk: thermal variance above 12% remains a blocker for cold bays. "
                    f"What fallback margin covers site {idx + 1}?"
                ),
            }
        )
    minimal_payload["utterances"] = long_utterances
    minimal_payload["duration_seconds"] = 2400.0

    res = validate_transcript_data(minimal_payload)
    assert res.valid and res.transcript is not None

    for tier, cap in (("working", 3000), ("task", 1000), ("pocket", 300)):
        art = render_brief(res.transcript, tier)
        assert art.token_count <= cap
        assert art.token_count == estimate_tokens(art.content)
        assert art.raw_token_count > 9000


def test_missing_owner_and_due_date_never_fabricated(minimal_payload: dict[str, Any]) -> None:
    minimal_payload["utterances"] = [
        {
            "id": "u001",
            "speaker_id": "SPEAKER_1",
            "display_name": "Alex Rivera",
            "language": "en",
            "start": 0.0,
            "end": 10.0,
            "confidence": 0.95,
            "text": "Operations needs to verify the spare gasket inventory after shipping.",
        }
    ]
    res = validate_transcript_data(minimal_payload)
    assert res.valid and res.transcript is not None

    task_brief = render_brief(res.transcript, "task")
    assert "| Unspecified |" in task_brief.content
