from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from playwright.sync_api import Page

from ..types import Credentials, ProductInput


@dataclass(slots=True)
class ScrapeData:
    product_price: Optional[float] = None
    freight_value: Optional[float] = None
    free_shipping: Optional[bool] = None
    delivery_time: Optional[str] = None
    delivery_type: Optional[str] = None
    status: str = "ok"
    notes: str = ""
    error_type: Optional[str] = None
    raw_excerpt: str = ""


class PlatformScraper(ABC):
    def __init__(self, platform: str) -> None:
        self.platform = platform

    @property
    def needs_login(self) -> bool:
        return True

    def login(self, page: Page, credentials: Credentials) -> None:
        _ = page
        _ = credentials

    @abstractmethod
    def simulate(
        self,
        page: Page,
        product: ProductInput,
        destination_zip_code: Optional[str],
    ) -> ScrapeData:
        raise NotImplementedError
