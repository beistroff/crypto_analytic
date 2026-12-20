"""What the experiment and Naive Bayes need beyond marketpigeon's settings."""

from __future__ import annotations

import os

# USD per million tokens in and out for the paid models (Anthropic list prices, checked
# 2026-10-25; DeepSeek off-peak, checked 2026-11-04). Gemini runs on the free tier and
# costs nothing.
LLM_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "deepseek-flash": (0.15, 0.60),  # the API's alias for V4.1 Flash
}


def backup_bucket() -> str:
    """The S3 bucket of the Naive Bayes datasets and models (the instance's backup bucket)."""
    return os.environ.get("OPENCLAW_S3_BUCKET") or "openclaw-files"
