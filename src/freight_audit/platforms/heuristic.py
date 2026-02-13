from __future__ import annotations

import re
from typing import Optional

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError

from ..types import ProductInput
from ..utils import (
    detect_delivery_type,
    extract_currency_brl,
    is_free_shipping,
    looks_like_block,
    looks_like_captcha,
    trim_excerpt,
)
from .base import PlatformScraper, ScrapeData

FREIGHT_PATTERN = re.compile(r"frete[^\n]{0,80}", re.IGNORECASE)
DELIVERY_TIME_PATTERN = re.compile(r"(\d+\s*(?:a|-)\s*\d+\s*dias|\d+\s*dias)", re.IGNORECASE)


class HeuristicScraper(PlatformScraper):
    @property
    def needs_login(self) -> bool:
        return False

    def simulate(
        self,
        page: Page,
        product: ProductInput,
        destination_zip_code: Optional[str],
    ) -> ScrapeData:
        page.goto(product.url, wait_until="domcontentloaded", timeout=45000)

        if destination_zip_code:
            self._try_fill_zip(page, destination_zip_code)

        try:
            page.wait_for_timeout(1500)
        except PlaywrightTimeoutError:
            pass

        body = page.inner_text("body")
        excerpt = trim_excerpt(body)

        if looks_like_captcha(body):
            return ScrapeData(status="captcha", error_type="captcha", notes="Captcha detectado", raw_excerpt=excerpt)
        if looks_like_block(body):
            return ScrapeData(status="blocked", error_type="blocked", notes="Possivel bloqueio", raw_excerpt=excerpt)

        product_price = extract_currency_brl(body)
        freight_line = self._find_freight_line(body)
        freight_value = extract_currency_brl(freight_line) if freight_line else None

        free_shipping = is_free_shipping(freight_line or body)
        if free_shipping and freight_value is None:
            freight_value = 0.0

        delivery_time = self._find_delivery_time(freight_line or body)
        delivery_type = detect_delivery_type(freight_line or body)

        notes = "Heuristico: valide seletores especificos por plataforma"
        return ScrapeData(
            product_price=product_price,
            freight_value=freight_value,
            free_shipping=free_shipping,
            delivery_time=delivery_time,
            delivery_type=delivery_type,
            notes=notes,
            raw_excerpt=excerpt,
        )

    @staticmethod
    def _find_freight_line(text: str) -> Optional[str]:
        match = FREIGHT_PATTERN.search(text)
        return match.group(0) if match else None

    @staticmethod
    def _find_delivery_time(text: str) -> Optional[str]:
        match = DELIVERY_TIME_PATTERN.search(text)
        return match.group(1) if match else None

    @staticmethod
    def _try_fill_zip(page: Page, zip_code: str) -> None:
        selectors = [
            "input[name*='cep']",
            "input[id*='cep']",
            "input[placeholder*='CEP']",
            "input[name*='zip']",
            "input[id*='zip']",
        ]
        for selector in selectors:
            locator = page.locator(selector)
            if locator.count() > 0:
                locator.first.fill(zip_code)
                break

        click_selectors = [
            "button:has-text('Calcular')",
            "button:has-text('OK')",
            "button:has-text('Frete')",
            "button[type='submit']",
        ]
        for selector in click_selectors:
            locator = page.locator(selector)
            if locator.count() > 0:
                locator.first.click()
                break
