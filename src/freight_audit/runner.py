from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from .db import init_db, insert_results, insert_run
from .io_excel import load_input_workbook
from .platforms import ScraperRegistry
from .reporting import write_output_workbook
from .types import Credentials, ProductInput, SimulationResult
from .utils import normalize_platform, trim_excerpt

SimulationTarget = Tuple[int, ProductInput, Optional[str]]


def run_audit(
    input_file: str | Path,
    output_file: str | Path,
    db_path: str | Path,
    platform_config_file: Optional[str | Path] = None,
    zip_codes_file: Optional[str | Path] = None,
    default_zip_code: Optional[str] = None,
    headless: bool = True,
    max_concurrency: int = 0,
) -> Tuple[str, List[SimulationResult]]:
    if max_concurrency < 0:
        raise ValueError("max_concurrency deve ser >= 0")

    credentials, products, zip_codes = load_input_workbook(input_file, zip_codes_file=zip_codes_file)

    init_db(db_path)
    run_id = uuid.uuid4().hex
    started_at = datetime.now(timezone.utc)
    insert_run(
        db_path=db_path,
        run_id=run_id,
        started_at=started_at.isoformat(),
        input_file=str(input_file),
        default_zip_code=default_zip_code,
    )

    targets = _build_targets(products, zip_codes, default_zip_code)
    resolved_concurrency = _resolve_max_concurrency(max_concurrency, targets)

    if resolved_concurrency == 1:
        registry = ScraperRegistry.from_file(platform_config_file)
        rows = _run_sequential(
            run_id=run_id,
            targets=targets,
            credentials=credentials,
            registry=registry,
            headless=headless,
        )
    else:
        rows = _run_parallel(
            run_id=run_id,
            targets=targets,
            credentials=credentials,
            platform_config_file=platform_config_file,
            headless=headless,
            max_concurrency=resolved_concurrency,
        )

    insert_results(db_path, rows)
    write_output_workbook(output_file, rows)

    return run_id, rows


def _resolve_max_concurrency(max_concurrency: int, targets: List[SimulationTarget]) -> int:
    if not targets:
        return 1

    if max_concurrency > 0:
        return min(max_concurrency, len(targets))

    platform_count = len({normalize_platform(product.platform) for _, product, _ in targets})
    auto_workers = max(1, platform_count)
    return min(auto_workers, len(targets))


def _build_targets(
    products: List[ProductInput],
    zip_codes: List[str],
    default_zip_code: Optional[str],
) -> List[SimulationTarget]:
    targets: List[SimulationTarget] = []
    for product in products:
        target_zip_codes = _resolve_target_zip_codes(product, zip_codes, default_zip_code)
        for zip_code in target_zip_codes:
            targets.append((len(targets), product, zip_code))
    return targets


def _run_sequential(
    run_id: str,
    targets: List[SimulationTarget],
    credentials: Dict[str, Credentials],
    registry: ScraperRegistry,
    headless: bool,
) -> List[SimulationResult]:
    rows: List[SimulationResult] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        contexts: Dict[str, Any] = {}
        logged_in: set[str] = set()

        try:
            for _, product, zip_code in targets:
                row = _process_product(
                    run_id=run_id,
                    product=product,
                    zip_code=zip_code,
                    credentials=credentials,
                    registry=registry,
                    browser=browser,
                    contexts=contexts,
                    logged_in=logged_in,
                )
                rows.append(row)
        finally:
            for context in contexts.values():
                context.close()
            browser.close()
    return rows


def _run_parallel(
    run_id: str,
    targets: List[SimulationTarget],
    credentials: Dict[str, Credentials],
    platform_config_file: Optional[str | Path],
    headless: bool,
    max_concurrency: int,
) -> List[SimulationResult]:
    worker_count = min(max_concurrency, len(targets))
    chunks: List[List[SimulationTarget]] = [[] for _ in range(worker_count)]
    for position, target in enumerate(targets):
        chunks[position % worker_count].append(target)

    rows_with_index: List[Tuple[int, SimulationResult]] = []
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        futures = [
            executor.submit(
                _process_target_batch,
                run_id,
                chunk,
                credentials,
                platform_config_file,
                headless,
            )
            for chunk in chunks
            if chunk
        ]
        for future in as_completed(futures):
            rows_with_index.extend(future.result())

    rows_with_index.sort(key=lambda item: item[0])
    return [item[1] for item in rows_with_index]


def _process_target_batch(
    run_id: str,
    targets: List[SimulationTarget],
    credentials: Dict[str, Credentials],
    platform_config_file: Optional[str | Path],
    headless: bool,
) -> List[Tuple[int, SimulationResult]]:
    registry = ScraperRegistry.from_file(platform_config_file)
    rows_with_index: List[Tuple[int, SimulationResult]] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        contexts: Dict[str, Any] = {}
        logged_in: set[str] = set()

        try:
            for target_index, product, zip_code in targets:
                row = _process_product(
                    run_id=run_id,
                    product=product,
                    zip_code=zip_code,
                    credentials=credentials,
                    registry=registry,
                    browser=browser,
                    contexts=contexts,
                    logged_in=logged_in,
                )
                rows_with_index.append((target_index, row))
        finally:
            for context in contexts.values():
                context.close()
            browser.close()
    return rows_with_index


def _resolve_target_zip_codes(
    product: ProductInput,
    zip_codes: List[str],
    default_zip_code: Optional[str],
) -> List[Optional[str]]:
    if product.destination_zip_code:
        return [product.destination_zip_code]
    if zip_codes:
        return list(zip_codes)
    if default_zip_code:
        return [default_zip_code]
    return [None]


def _process_product(
    run_id: str,
    product: ProductInput,
    zip_code: Optional[str],
    credentials: Dict[str, Credentials],
    registry: ScraperRegistry,
    browser: Any,
    contexts: Dict[str, Any],
    logged_in: set[str],
) -> SimulationResult:
    platform = normalize_platform(product.platform)
    scraper = registry.get_scraper(platform=platform, url=product.url)

    context = contexts.get(platform)
    if context is None:
        context = browser.new_context(locale="pt-BR")
        contexts[platform] = context

    page = context.new_page()
    now = datetime.now(timezone.utc)

    try:
        credential = credentials.get(platform) or credentials.get("*")
        if scraper.needs_login and platform not in logged_in:
            if not credential:
                raise RuntimeError(f"Credencial ausente para plataforma '{platform}'")
            scraper.login(page, credential)
            logged_in.add(platform)

        scrape_data = scraper.simulate(page=page, product=product, destination_zip_code=zip_code)
        return SimulationResult(
            run_id=run_id,
            collected_at=now,
            product_id=product.product_id,
            title=product.title,
            platform=platform,
            url=product.url,
            tested_zip_code=zip_code,
            product_price=scrape_data.product_price,
            freight_value=scrape_data.freight_value,
            free_shipping=scrape_data.free_shipping,
            delivery_time=scrape_data.delivery_time,
            delivery_type=scrape_data.delivery_type,
            status=scrape_data.status,
            notes=scrape_data.notes,
            error_type=scrape_data.error_type,
            raw_excerpt=scrape_data.raw_excerpt,
        )

    except PlaywrightTimeoutError as exc:
        return SimulationResult(
            run_id=run_id,
            collected_at=now,
            product_id=product.product_id,
            title=product.title,
            platform=platform,
            url=product.url,
            tested_zip_code=zip_code,
            status="failed",
            notes=f"Timeout: {trim_excerpt(str(exc), 120)}",
            error_type="timeout",
        )
    except Exception as exc:
        return SimulationResult(
            run_id=run_id,
            collected_at=now,
            product_id=product.product_id,
            title=product.title,
            platform=platform,
            url=product.url,
            tested_zip_code=zip_code,
            status="failed",
            notes=trim_excerpt(str(exc), 220),
            error_type="exception",
        )
    finally:
        page.close()
