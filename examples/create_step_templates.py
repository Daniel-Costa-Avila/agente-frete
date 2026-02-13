from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook


TEMPLATE_DIR = Path("examples/templates")


def _write_workbook(path: Path, sheets: list[tuple[str, list[str], list[list[object]]]]) -> None:
    wb = Workbook()

    first_name, first_header, first_rows = sheets[0]
    ws = wb.active
    ws.title = first_name
    ws.append(first_header)
    for row in first_rows:
        ws.append(row)

    for name, header, rows in sheets[1:]:
        ws = wb.create_sheet(name)
        ws.append(header)
        for row in rows:
            ws.append(row)

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def build_step_templates(base_dir: Path = TEMPLATE_DIR) -> None:
    base_dir.mkdir(parents=True, exist_ok=True)

    credentials_header = ["platform", "email", "password"]
    credentials_rows = [
        ["mercado_livre", "conta@exemplo.com", "senha_aqui"],
        ["amazon", "conta@exemplo.com", "senha_aqui"],
    ]

    products_header = ["product_id", "title", "platform", "url", "destination_zip_code", "quantity"]
    products_rows = [
        ["SKU-001", "Produto exemplo 1", "mercado_livre", "https://www.mercadolivre.com.br/SEU_PRODUTO", "01001000", 1],
        ["SKU-001", "Produto exemplo 1", "amazon", "https://www.amazon.com.br/SEU_PRODUTO", "01001000", 1],
        ["SKU-002", "Produto exemplo 2", "mercado_livre", "https://www.mercadolivre.com.br/SEU_PRODUTO_2", "", 1],
    ]

    zip_header = ["zip_code", "active", "description"]
    zip_rows = [
        ["01001000", True, "Centro SP"],
        ["20040030", True, "Centro RJ"],
        ["30140071", False, "Exemplo desativado"],
    ]

    _write_workbook(
        base_dir / "step_1_credenciais.xlsx",
        [("credenciais", credentials_header, credentials_rows)],
    )

    _write_workbook(
        base_dir / "step_2_produtos.xlsx",
        [("produtos", products_header, products_rows)],
    )

    _write_workbook(
        base_dir / "step_3_ceps.xlsx",
        [("ceps", zip_header, zip_rows)],
    )

    _write_workbook(
        base_dir / "step_4_entrada_completa.xlsx",
        [
            ("credenciais", credentials_header, credentials_rows),
            ("produtos", products_header, products_rows),
            ("ceps", zip_header, zip_rows),
        ],
    )

    rules = {
        "mercado_livre": {
            "domains": ["mercadolivre.com.br"],
            "login_url": "https://www.mercadolivre.com/jms/mlb/lgz/login",
            "login_email": "input[type='email']",
            "login_password": "input[type='password']",
            "login_submit": "button[type='submit']",
            "post_login_wait_for": "header",
            "price": "[data-testid='price-part']",
            "zip_input": "input[name*='zip'], input[name*='cep']",
            "zip_submit": "button:has-text('Calcular')",
            "shipping_text": "body",
        },
        "amazon": {
            "domains": ["amazon.com.br"],
            "login_url": "https://www.amazon.com.br/ap/signin",
            "login_email": "#ap_email",
            "login_password": "#ap_password",
            "login_submit": "#signInSubmit",
            "post_login_wait_for": "#nav-logo",
            "price": "#corePrice_feature_div",
            "zip_input": "input[name='glowDoneButton']",
            "zip_submit": "#GLUXZipUpdate",
            "shipping_text": "#mir-layout-DELIVERY_BLOCK-slot-PRIMARY_DELIVERY_MESSAGE_LARGE",
        },
    }

    with (base_dir / "platform_rules_template.json").open("w", encoding="utf-8") as handle:
        json.dump(rules, handle, ensure_ascii=False, indent=2)

    print(f"Templates gerados em: {base_dir}")


if __name__ == "__main__":
    build_step_templates()
