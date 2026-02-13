from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

from ..types import Credentials, ProductInput
from ..utils import (
    detect_delivery_type,
    extract_currency_brl,
    is_free_shipping,
    looks_like_block,
    looks_like_captcha,
    trim_excerpt,
)
from .base import PlatformScraper, ScrapeData

DELIVERY_TIME_PATTERN = re.compile(r"(\d+\s*(?:a|-)\s*\d+\s*dias|\d+\s*dias)", re.IGNORECASE)


@dataclass(slots=True)
class SelectorRules:
    login_url: Optional[str] = None
    login_email: Optional[str] = None
    login_password: Optional[str] = None
    login_submit: Optional[str] = None
    post_login_wait_for: Optional[str] = None
    price: Optional[str] = None
    zip_input: Optional[str] = None
    zip_submit: Optional[str] = None
    shipping_text: Optional[str] = None

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "SelectorRules":
        return cls(**{k: v for k, v in payload.items() if k in cls.__annotations__})


class ConfigurableScraper(PlatformScraper):
    def __init__(self, platform: str, rules: SelectorRules) -> None:
        super().__init__(platform)
        self.rules = rules

    @property
    def needs_login(self) -> bool:
        return bool(self.rules.login_url and self.rules.login_email and self.rules.login_password)

    def login(self, page: Page, credentials: Credentials) -> None:
        if not self.needs_login:
            return

        page.goto(self.rules.login_url, wait_until="domcontentloaded", timeout=45000)
        page.locator(self.rules.login_email).first.fill(credentials.email)
        page.locator(self.rules.login_password).first.fill(credentials.password)
        if self.rules.login_submit:
            page.locator(self.rules.login_submit).first.click()

        if self.rules.post_login_wait_for:
            page.wait_for_selector(self.rules.post_login_wait_for, timeout=20000)
        else:
            page.wait_for_load_state("networkidle", timeout=20000)

    def simulate(
        self,
        page: Page,
        product: ProductInput,
        destination_zip_code: Optional[str],
    ) -> ScrapeData:
        page.goto(product.url, wait_until="domcontentloaded", timeout=45000)

        if destination_zip_code and self.rules.zip_input:
            page.locator(self.rules.zip_input).first.fill(destination_zip_code)
            if self.rules.zip_submit:
                page.locator(self.rules.zip_submit).first.click()
                try:
                    page.wait_for_load_state("networkidle", timeout=10000)
                except PlaywrightTimeoutError:
                    page.wait_for_timeout(1200)

        body = page.inner_text("body")
        excerpt = trim_excerpt(body)

        if looks_like_captcha(body):
            return ScrapeData(status="captcha", error_type="captcha", notes="Captcha detectado", raw_excerpt=excerpt)
        if looks_like_block(body):
            return ScrapeData(status="blocked", error_type="blocked", notes="Possivel bloqueio", raw_excerpt=excerpt)

        product_text = self._safe_text(page, self.rules.price)
        shipping_text = self._safe_text(page, self.rules.shipping_text)
        combined_shipping = shipping_text or body

        freight_value = extract_currency_brl(combined_shipping)
        free_shipping = is_free_shipping(combined_shipping)
        if free_shipping and freight_value is None:
            freight_value = 0.0

        delivery_time = self._find_delivery_time(combined_shipping)
        delivery_type = detect_delivery_type(combined_shipping)

        return ScrapeData(
            product_price=extract_currency_brl(product_text or body),
            freight_value=freight_value,
            free_shipping=free_shipping,
            delivery_time=delivery_time,
            delivery_type=delivery_type,
            notes="Configuravel por seletores",
            raw_excerpt=excerpt,
        )

    @staticmethod
    def _safe_text(page: Page, selector: Optional[str]) -> Optional[str]:
        if not selector:
            return None
        locator = page.locator(selector)
        if locator.count() == 0:
            return None
        try:
            return locator.first.inner_text(timeout=3000)
        except PlaywrightTimeoutError:
            return None

    @staticmethod
    def _find_delivery_time(text: str) -> Optional[str]:
        match = DELIVERY_TIME_PATTERN.search(text)
        return match.group(1) if match else None
