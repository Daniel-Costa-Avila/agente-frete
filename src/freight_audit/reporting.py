from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List, Tuple

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference

from .types import SimulationResult


RESULT_HEADERS = [
    "collected_at",
    "run_id",
    "product_id",
    "title",
    "platform",
    "url",
    "tested_zip_code",
    "product_price",
    "freight_value",
    "free_shipping",
    "delivery_time",
    "delivery_type",
    "status",
    "notes",
    "error_type",
]


def write_output_workbook(path: str | Path, rows: Iterable[SimulationResult]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    result_sheet = workbook.active
    result_sheet.title = "resultados"
    result_sheet.append(RESULT_HEADERS)

    row_list = list(rows)
    for item in row_list:
        result_sheet.append(
            [
                item.collected_at.isoformat(timespec="seconds"),
                item.run_id,
                item.product_id,
                item.title,
                item.platform,
                item.url,
                item.tested_zip_code,
                item.product_price,
                item.freight_value,
                item.free_shipping,
                item.delivery_time,
                item.delivery_type,
                item.status,
                item.notes,
                item.error_type,
            ]
        )

    _autosize(result_sheet)
    _build_comparison_sheet(workbook, row_list)

    workbook.save(output_path)


def _build_comparison_sheet(workbook: Workbook, rows: List[SimulationResult]) -> None:
    comparison = workbook.create_sheet("comparativo")
    matrix, platforms = _build_matrix(rows)

    header = ["produto_cep"] + platforms + ["menor_frete", "plataforma_menor_frete"]
    comparison.append(header)

    for product_label, freight_by_platform in matrix.items():
        values = [freight_by_platform.get(platform) for platform in platforms]
        valid = [(platform, value) for platform, value in zip(platforms, values) if value is not None]
        if valid:
            min_platform, min_value = min(valid, key=lambda pair: pair[1])
        else:
            min_platform, min_value = None, None
        comparison.append([product_label, *values, min_value, min_platform])

    _autosize(comparison)

    if len(matrix) == 0 or len(platforms) == 0:
        return

    chart = BarChart()
    chart.type = "col"
    chart.grouping = "clustered"
    chart.style = 10
    chart.title = "Comparativo de frete por produto e CEP"
    chart.y_axis.title = "Frete (R$)"
    chart.x_axis.title = "Produto + CEP"

    max_row = comparison.max_row
    max_col = 1 + len(platforms)
    data = Reference(comparison, min_col=2, max_col=max_col, min_row=1, max_row=max_row)
    categories = Reference(comparison, min_col=1, min_row=2, max_row=max_row)

    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    comparison.add_chart(chart, "A15")


def _build_matrix(rows: List[SimulationResult]) -> Tuple[Dict[str, Dict[str, float]], List[str]]:
    platforms = sorted({row.platform for row in rows})
    matrix: Dict[str, Dict[str, float]] = {}

    for row in rows:
        zip_code = row.tested_zip_code or "SEM_CEP"
        key = f"{row.product_id} - {row.title} | CEP {zip_code}"
        if key not in matrix:
            matrix[key] = {}
        if row.freight_value is None:
            continue
        matrix[key][row.platform] = row.freight_value

    return matrix, platforms


def _autosize(sheet) -> None:
    for column_cells in sheet.columns:
        width = max(len(str(cell.value)) if cell.value is not None else 0 for cell in column_cells)
        adjusted = min(max(width + 2, 10), 80)
        sheet.column_dimensions[column_cells[0].column_letter].width = adjusted
