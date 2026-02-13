from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass(slots=True)
class Credentials:
    platform: str
    email: str
    password: str


@dataclass(slots=True)
class ProductInput:
    product_id: str
    title: str
    platform: str
    url: str
    destination_zip_code: Optional[str] = None
    quantity: int = 1


@dataclass(slots=True)
class SimulationResult:
    run_id: str
    collected_at: datetime
    product_id: str
    title: str
    platform: str
    url: str
    tested_zip_code: Optional[str] = None
    product_price: Optional[float] = None
    freight_value: Optional[float] = None
    free_shipping: Optional[bool] = None
    delivery_time: Optional[str] = None
    delivery_type: Optional[str] = None
    status: str = "ok"
    notes: str = ""
    error_type: Optional[str] = None
    raw_excerpt: str = field(default="", repr=False)
