"""Cheap, dependency-free token estimation (~4 characters per token for English text).

Deliberately an estimate: exact counts need a provider-specific tokenizer (and tiktoken downloads
encodings at runtime). The budget carries headroom for this error.
"""
import math


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 4) + 4  # +4: per-message role/format overhead
