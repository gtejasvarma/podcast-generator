"""Bookmark enrichment (linked article extraction) and digest compilation."""

from podcast_generator.enrichment.digest import build_digest
from podcast_generator.enrichment.extractor import ContentEnricher, classify_url

__all__ = ["ContentEnricher", "build_digest", "classify_url"]
