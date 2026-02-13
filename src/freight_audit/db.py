from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable, List

from .types import SimulationResult


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, column_ddl: str) -> None:
    if not _column_exists(conn, table, column):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_ddl}")


def init_db(db_path: str | Path) -> None:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                input_file TEXT,
                default_zip_code TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                collected_at TEXT NOT NULL,
                product_id TEXT NOT NULL,
                title TEXT NOT NULL,
                platform TEXT NOT NULL,
                url TEXT NOT NULL,
                tested_zip_code TEXT,
                product_price REAL,
                freight_value REAL,
                free_shipping INTEGER,
                delivery_time TEXT,
                delivery_type TEXT,
                status TEXT NOT NULL,
                notes TEXT,
                error_type TEXT,
                raw_excerpt TEXT,
                FOREIGN KEY (run_id) REFERENCES runs(run_id)
            )
            """
        )

        # Mantem compatibilidade com bancos criados antes da coluna de CEP.
        _ensure_column(conn, "results", "tested_zip_code", "TEXT")

        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_results_lookup
            ON results(product_id, platform, tested_zip_code, collected_at)
            """
        )


def insert_run(db_path: str | Path, run_id: str, started_at: str, input_file: str, default_zip_code: str | None) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO runs(run_id, started_at, input_file, default_zip_code) VALUES (?, ?, ?, ?)",
            (run_id, started_at, input_file, default_zip_code),
        )


def insert_results(db_path: str | Path, rows: Iterable[SimulationResult]) -> None:
    payload = [
        (
            row.run_id,
            row.collected_at.isoformat(),
            row.product_id,
            row.title,
            row.platform,
            row.url,
            row.tested_zip_code,
            row.product_price,
            row.freight_value,
            1 if row.free_shipping else 0 if row.free_shipping is not None else None,
            row.delivery_time,
            row.delivery_type,
            row.status,
            row.notes,
            row.error_type,
            row.raw_excerpt,
        )
        for row in rows
    ]
    with sqlite3.connect(db_path) as conn:
        conn.executemany(
            """
            INSERT INTO results(
                run_id, collected_at, product_id, title, platform, url, tested_zip_code,
                product_price, freight_value, free_shipping, delivery_time, delivery_type,
                status, notes, error_type, raw_excerpt
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            payload,
        )


def query_timeline(
    db_path: str | Path,
    product_id: str | None = None,
    platform: str | None = None,
    zip_code: str | None = None,
    limit: int = 200,
) -> List[tuple]:
    query = """
        SELECT collected_at, product_id, platform, tested_zip_code, freight_value,
               free_shipping, delivery_time, status, notes
        FROM results
        WHERE 1=1
    """
    params: list = []
    if product_id:
        query += " AND product_id = ?"
        params.append(product_id)
    if platform:
        query += " AND platform = ?"
        params.append(platform)
    if zip_code:
        query += " AND tested_zip_code = ?"
        params.append(zip_code)
    query += " ORDER BY collected_at DESC LIMIT ?"
    params.append(limit)

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return rows
