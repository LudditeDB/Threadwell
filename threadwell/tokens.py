"""Offline token-count estimation and compression metrics."""

from __future__ import annotations

import math
import re

DEFAULT_ESTIMATOR = "cl100k-approx"

# Mirrors common BPE pre-tokenization boundaries (leading space + word, numbers,
# CJK/non-ASCII runs, punctuation runs, and newlines) using Python stdlib only.
_TOKEN_PIECE_RE = re.compile(
    r" ?[A-Za-z\u00C0-\u024F']+| ?\d+(?:[.,]\d+)?| ?[^\sA-Za-z0-9\u00C0-\u024F\n]+|\n+",
    re.UNICODE,
)


def _heuristic_estimate(text: str) -> int:
    if not text:
        return 0
    total = 0
    for match in _TOKEN_PIECE_RE.finditer(text):
        piece = match.group(0)
        if piece.startswith("\n"):
            total += max(1, math.ceil(len(piece) / 2))
            continue
        stripped = piece.lstrip(" ")
        if stripped.isalpha():
            # Short common words map ~1:1 in cl100k_base; longer words split ~4.2 chars/token.
            total += 1 if len(stripped) <= 6 else math.ceil(len(stripped) / 4.2)
        elif stripped.isdigit():
            total += max(1, math.ceil(len(stripped) / 3.0))
        else:
            total += max(1, math.ceil(len(stripped) / 2.5))
    return max(1, total)


def estimate_tokens(text: str, backend: str = "heuristic") -> int:
    """Estimate token count offline, optionally using tiktoken when installed."""
    if not text:
        return 0
    if backend == "tiktoken":
        try:
            import tiktoken  # type: ignore

            enc = tiktoken.get_encoding("cl100k_base")
            return len(enc.encode(text))
        except Exception:
            return _heuristic_estimate(text)
    return _heuristic_estimate(text)


def active_estimator_name(backend: str = "heuristic") -> str:
    """Return the human-readable name of the active token estimator."""
    if backend == "tiktoken":
        try:
            import tiktoken  # type: ignore

            tiktoken.get_encoding("cl100k_base")
            return "tiktoken:cl100k_base"
        except Exception:
            return DEFAULT_ESTIMATOR
    return DEFAULT_ESTIMATOR


def compression_stats(output_tokens: int, raw_tokens: int) -> tuple[float, float]:
    """Return (compression_ratio, reduction_percentage) vs raw transcript tokens."""
    if raw_tokens <= 0 or output_tokens <= 0:
        return (1.0, 0.0)
    ratio = raw_tokens / output_tokens
    reduction_pct = (1.0 - (output_tokens / raw_tokens)) * 100.0
    return (round(ratio, 2), round(reduction_pct, 1))
