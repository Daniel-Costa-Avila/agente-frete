from pathlib import Path

from openpyxl import Workbook


def build_template(path: str = "examples/input_template.xlsx") -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()

    cred = wb.active
    cred.title = "credenciais"
    cred.append(["platform", "email", "password"])
    cred.append(["mercado_livre", "conta@exemplo.com", "senha_aqui"])
    cred.append(["amazon", "conta@exemplo.com", "senha_aqui"])

    products = wb.create_sheet("produtos")
    products.append(["product_id", "title", "platform", "url", "destination_zip_code", "quantity"])
    products.append([
        "SKU-001",
        "Produto exemplo 1",
        "mercado_livre",
        "https://www.mercadolivre.com.br/SEU_PRODUTO",
        "01001000",
        1,
    ])
    products.append([
        "SKU-001",
        "Produto exemplo 1",
        "amazon",
        "https://www.amazon.com.br/SEU_PRODUTO",
        "01001000",
        1,
    ])

    wb.save(output)
    print(f"Template criado em: {output}")


if __name__ == "__main__":
    build_template()
