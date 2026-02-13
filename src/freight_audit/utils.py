from __future__ import annotations

import re
from typing import Optional

BRL_PATTERN = re.compile(r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]{2})|[0-9]+(?:,[0-9]{2})?)")


def normalize_platform(value: str) -> str:
    return value.strip().lower().replace(" ", "_")


def extract_currency_brl(text: str) -> Optional[float]:
    if not text:
        return None
    match = BRL_PATTERN.search(text)
    if not match:
        return None
    number = match.group(1).replace(".", "").replace(",", ".")
    try:
        return float(number)
    except ValueError:
        return None


def is_free_shipping(text: str) -> bool:
    lowered = text.lower()
    return "frete gratis" in lowered or "gratis" in lowered


def detect_delivery_type(text: str) -> Optional[str]:
    lowered = text.lower()
    if "expresso" in lowered:
        return "expresso"
    if "normal" in lowered or "economica" in lowered:
        return "normal"
    return None


def trim_excerpt(text: str, limit: int = 250) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3] + "..."


def looks_like_captcha(text: str) -> bool:
    lowered = text.lower()
    tokens = [
        "captcha",
        "nao sou um robo",
        "i am not a robot",
        "verify you are human",
    ]
    return any(token in lowered for token in tokens)


def looks_like_block(text: str) -> bool:
    lowered = text.lower()
    tokens = [
        "access denied",
        "forbidden",
        "temporarily blocked",
        "muitas requisicoes",
    ]
    return any(token in lowered for token in tokens)
