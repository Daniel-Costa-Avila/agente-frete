from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from .types import Credentials, ProductInput
from .utils import normalize_platform


REQUIRED_CREDENTIAL_COLUMNS = {"platform", "email", "password"}
REQUIRED_PRODUCT_COLUMNS = {"product_id", "title", "platform", "url"}
REQUIRED_ZIP_COLUMNS = {"zip_code"}


def _validate_columns(frame: pd.DataFrame, required: set[str], sheet: str) -> None:
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Aba '{sheet}' sem colunas obrigatorias: {', '.join(missing)}")


def _normalize_zip_code(value: object) -> Optional[str]:
    if pd.isna(value):
        return None
    digits = re.sub(r"\D", "", str(value))
    return digits if digits else None


def _extract_zip_codes(frame: pd.DataFrame) -> List[str]:
    _validate_columns(frame, REQUIRED_ZIP_COLUMNS, "ceps")
    zip_codes: List[str] = []

    for _, row in frame.iterrows():
        active_value = row.get("active", True)
        is_active = bool(active_value) if not pd.isna(active_value) else True
        if not is_active:
            continue

        zip_code = _normalize_zip_code(row["zip_code"])
        if not zip_code:
            continue
        if zip_code not in zip_codes:
            zip_codes.append(zip_code)

    return zip_codes


def _read_zip_codes(workbook_path: Path, required: bool) -> List[str]:
    try:
        zip_df = pd.read_excel(workbook_path, sheet_name="ceps")
    except ValueError:
        if required:
            raise ValueError(f"Aba 'ceps' nao encontrada em: {workbook_path}") from None
        return []
    return _extract_zip_codes(zip_df)


def load_input_workbook(
    path: str | Path,
    zip_codes_file: str | Path | None = None,
) -> Tuple[Dict[str, Credentials], List[ProductInput], List[str]]:
    workbook_path = Path(path)
    if not workbook_path.exists():
        raise FileNotFoundError(f"Planilha nao encontrada: {workbook_path}")

    credentials_df = pd.read_excel(workbook_path, sheet_name="credenciais")
    products_df = pd.read_excel(workbook_path, sheet_name="produtos")

    _validate_columns(credentials_df, REQUIRED_CREDENTIAL_COLUMNS, "credenciais")
    _validate_columns(products_df, REQUIRED_PRODUCT_COLUMNS, "produtos")

    credentials: Dict[str, Credentials] = {}
    for _, row in credentials_df.iterrows():
        platform_key = normalize_platform(str(row["platform"]))
        credentials[platform_key] = Credentials(
            platform=platform_key,
            email=str(row["email"]).strip(),
            password=str(row["password"]).strip(),
        )

    products: List[ProductInput] = []
    for _, row in products_df.iterrows():
        zip_code = _normalize_zip_code(row.get("destination_zip_code"))
        quantity_value = row.get("quantity", 1)
        quantity = int(quantity_value) if pd.notna(quantity_value) else 1
        products.append(
            ProductInput(
                product_id=str(row["product_id"]).strip(),
                title=str(row["title"]).strip(),
                platform=normalize_platform(str(row["platform"])),
                url=str(row["url"]).strip(),
                destination_zip_code=zip_code,
                quantity=quantity,
            )
        )

    if not products:
        raise ValueError("Aba 'produtos' sem itens para processar")

    zip_source_path = Path(zip_codes_file) if zip_codes_file else workbook_path
    if zip_codes_file and not zip_source_path.exists():
        raise FileNotFoundError(f"Planilha de CEPs nao encontrada: {zip_source_path}")

    zip_codes = _read_zip_codes(zip_source_path, required=bool(zip_codes_file))

    return credentials, products, zip_codes
