"""Command-line interface for Threadwell."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from threadwell import __version__
from threadwell.briefs import TIER_ORDER, generate_briefs
from threadwell.schema import ValidationResult, load_transcript_file


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="threadwell",
        description="Local-first meeting validation, token-tiered briefs, and stakeholder context.",
    )
    parser.add_argument("--version", action="version", version=f"threadwell {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_p = subparsers.add_parser(
        "validate",
        help="Validate a canonical Threadwell transcript JSON file.",
    )
    validate_p.add_argument("transcript", type=Path, help="Path to transcript.json")
    validate_p.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit validation output as JSON.",
    )

    brief_p = subparsers.add_parser(
        "brief",
        help="Generate token-budgeted Markdown briefs from a validated transcript.",
    )
    brief_p.add_argument("transcript", type=Path, help="Path to transcript.json")
    brief_p.add_argument(
        "--tier",
        choices=[*TIER_ORDER, "all"],
        default="all",
        help="Brief tier to generate (default: all).",
    )
    brief_p.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output directory for generated Markdown brief files.",
    )
    brief_p.add_argument(
        "--token-backend",
        choices=["heuristic", "tiktoken"],
        default="heuristic",
        help="Token estimation backend (default: heuristic offline estimator).",
    )

    return parser


def _print_validation(result: ValidationResult, as_json: bool) -> None:
    if as_json:
        payload = {
            "valid": result.valid,
            "errors": result.errors,
            "warnings": result.warnings,
            "meeting_id": result.transcript.meeting_id if result.transcript else None,
            "utterance_count": len(result.transcript.utterances) if result.transcript else 0,
            "speaker_count": len(result.transcript.speakers) if result.transcript else 0,
            "languages": result.transcript.languages if result.transcript else [],
        }
        print(json.dumps(payload, indent=2))
        return

    if result.valid and result.transcript is not None:
        t = result.transcript
        print(
            f"VALID: {t.meeting_id} ({len(t.utterances)} utterances, "
            f"{len(t.speakers)} speakers, languages={','.join(t.languages)})"
        )
    else:
        print("INVALID transcript:", file=sys.stderr)
        for err in result.errors:
            print(f"  ERROR: {err}", file=sys.stderr)

    for warn in result.warnings:
        print(f"  WARNING: {warn}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Threadwell CLI and return a POSIX exit code."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "validate":
        result = load_transcript_file(args.transcript)
        _print_validation(result, args.as_json)
        return 0 if result.valid else 1

    if args.command == "brief":
        result = load_transcript_file(args.transcript)
        if not result.valid or result.transcript is None:
            _print_validation(result, as_json=False)
            return 1
        for warn in result.warnings:
            print(f"WARNING: {warn}", file=sys.stderr)
        artifacts = generate_briefs(
            result.transcript,
            args.tier,
            args.out,
            token_backend=args.token_backend,
        )
        for art in artifacts:
            out_file = args.out / f"{art.tier}.md"
            print(
                f"{art.tier:<7} -> {out_file} "
                f"({art.token_count:,} tokens vs {art.raw_token_count:,} raw, "
                f"{art.compression_ratio:.2f}x / -{art.reduction_pct:.1f}%)"
            )
        return 0

    parser.print_help()
    return 2
