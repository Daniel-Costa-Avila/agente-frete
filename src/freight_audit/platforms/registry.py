from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from ..utils import normalize_platform
from .base import PlatformScraper
from .configurable import ConfigurableScraper, SelectorRules
from .heuristic import HeuristicScraper


class ScraperRegistry:
    def __init__(self, rules: Optional[Dict[str, Any]] = None) -> None:
        self.rules = rules or {}

    @classmethod
    def from_file(cls, path: Optional[str | Path]) -> "ScraperRegistry":
        if not path:
            return cls({})
        config_path = Path(path)
        if not config_path.exists():
            raise FileNotFoundError(f"Arquivo de regras nao encontrado: {config_path}")
        with config_path.open("r", encoding="utf-8-sig") as handle:
            payload = json.load(handle)
        normalized = {normalize_platform(k): v for k, v in payload.items()}
        return cls(normalized)

    def get_scraper(self, platform: str, url: str) -> PlatformScraper:
        platform_key = normalize_platform(platform)
        rule = self.rules.get(platform_key)
        if not rule:
            rule = self._match_by_domain(url)

        if rule:
            selectors = SelectorRules.from_dict(rule)
            return ConfigurableScraper(platform=platform_key, rules=selectors)

        return HeuristicScraper(platform=platform_key)

    def _match_by_domain(self, url: str) -> Optional[Dict[str, Any]]:
        host = urlparse(url).netloc.lower()
        for _, rule in self.rules.items():
            domains = [str(domain).lower() for domain in rule.get("domains", [])]
            if any(domain in host for domain in domains):
                return rule
        return None
