"""PII scrubbing for Arabic / Egyptian COD store data."""

from __future__ import annotations

from privacy.scrub import scrub_record, scrub_text

__all__ = ["scrub_text", "scrub_record"]