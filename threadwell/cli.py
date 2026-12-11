"""Command-line interface for Threadwell."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from threadwell import __version__
from threadwell.briefs import TIER_ORDER, generate_briefs
from threadwell.context import ConsentError, update_stakeholder_context
from threadwell.schema import ValidationResult, load_transcript_file
from threadwell.web.server import run_ui_server


def _add_ollama_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--ollama-model",
        default=None,
        help="Optional local Ollama model name (e.g. qwen3.5:9b); falls back offline if absent.",
    )
    subparser.add_argument(
        "--ollama-url",
        default=None,
        help="Optional local Ollama base URL (default: $OLLAMA_HOST or http://localhost:11434).",
    )
    subparser.add_argument(
        "--ollama-timeout",
        type=float,
        default=30.0,
        help="Timeout in seconds for local Ollama requests (default: 30.0).",
    )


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
    _add_ollama_args(brief_p)

    context_p = subparsers.add_parser(
        "context",
        help="Update local living stakeholder context notes from a consented transcript.",
    )
    context_p.add_argument("transcript", type=Path, help="Path to transcript.json")
    context_p.add_argument(
        "--store",
        type=Path,
        required=True,
        help="Directory holding living stakeholder context Markdown notes.",
    )
    _add_ollama_args(context_p)

    ui_p = subparsers.add_parser(
        "ui",
        help="Launch the local Apple Liquid Glass web UI for Mac and iPhone over Wi-Fi.",
    )
    ui_p.add_argument(
        "--host",
        default="0.0.0.0",
        help="Bind host address (default: 0.0.0.0 for Mac + local Wi-Fi access).",
    )
    ui_p.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Port to serve the local web UI on (default: 8765).",
    )
    ui_p.add_argument(
        "--data-dir",
        type=Path,
        default=Path(".threadwell-local"),
        help="Local workspace directory for stored meetings and stakeholder context.",
    )
    ui_p.add_argument(
        "--ollama-url",
        default=None,
        help="Optional local Ollama base URL (default: $OLLAMA_HOST or http://localhost:11434).",
    )
    ui_p.add_argument(
        "--no-seed",
        action="store_true",
        help="Do not pre-seed the sample meeting when the workspace starts empty.",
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
        ollama_warnings: list[str] = []
        artifacts = generate_briefs(
            result.transcript,
            args.tier,
            args.out,
            token_backend=args.token_backend,
            ollama_model=args.ollama_model,
            ollama_url=args.ollama_url,
            ollama_timeout=args.ollama_timeout,
            warnings_out=ollama_warnings,
        )
        for warn in ollama_warnings:
            print(f"WARNING: {warn}", file=sys.stderr)
        for art in artifacts:
            out_file = args.out / f"{art.tier}.md"
            delta_str = (
                f"-{art.reduction_pct:.1f}%"
                if art.reduction_pct >= 0
                else f"+{abs(art.reduction_pct):.1f}%"
            )
            print(
                f"{art.tier:<7} -> {out_file} "
                f"({art.token_count:,} tokens vs {art.raw_token_count:,} raw, "
                f"{art.compression_ratio:.2f}x / {delta_str})"
            )
        return 0

    if args.command == "context":
        result = load_transcript_file(args.transcript)
        if not result.valid or result.transcript is None:
            _print_validation(result, as_json=False)
            return 1
        for warn in result.warnings:
            print(f"WARNING: {warn}", file=sys.stderr)
        try:
            ctx_res = update_stakeholder_context(
                result.transcript,
                args.store,
                ollama_model=args.ollama_model,
                ollama_url=args.ollama_url,
                ollama_timeout=args.ollama_timeout,
            )
        except ConsentError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

        for warn in ctx_res.warnings:
            print(f"WARNING: {warn}", file=sys.stderr)
        for upd in ctx_res.updates:
            print(
                f"updated -> {upd.file_path} "
                f"(+{upd.new_entries_added} entries, {upd.total_meetings} meeting(s), "
                f"engine={upd.engine})"
            )
        if ctx_res.skipped_unnamed:
            print(
                f"skipped unnamed speaker(s): {', '.join(ctx_res.skipped_unnamed)}",
                file=sys.stderr,
            )
        print(f"index   -> {ctx_res.index_path}")
        return 0

    if args.command == "ui":
        return run_ui_server(
            host=args.host,
            port=args.port,
            data_dir=args.data_dir,
            ollama_url=args.ollama_url,
            auto_seed=not args.no_seed,
        )

    parser.print_help()
    return 2
